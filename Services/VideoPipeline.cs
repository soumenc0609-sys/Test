using System.Globalization;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;
using AnimatedVideoStudio.Models;
using Microsoft.Extensions.Options;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// Script → voices (edge-tts / Google) → one WAV with timings → lip-sync (Rhubarb)
/// → Blender animation frames → MP4 with sound (ffmpeg) + subtitles + thumbnail.
/// </summary>
public sealed class VideoPipeline
{
    private const int Rate = 44100;
    private readonly StudioOptions _o;
    private readonly StudioPaths _paths;
    private readonly ToolRunner _run;
    private readonly TtsService _tts;
    private readonly LipSyncService _lip;
    private readonly BlenderService _blender;
    private readonly ToolLocator _tools;
    private readonly CharacterStore _characters;
    private readonly ResolveExportService _resolve;
    private readonly AssetLibrary _library;
    private readonly QualityService _quality;
    private readonly VoiceBankService? _bank;

    public VideoPipeline(IOptions<StudioOptions> o, StudioPaths paths, ToolRunner run, TtsService tts,
        LipSyncService lip, BlenderService blender, ToolLocator tools, CharacterStore characters, ResolveExportService resolve,
        AssetLibrary library, QualityService quality, VoiceBankService? bank = null)
    {
        _bank = bank;
        _resolve = resolve;
        _library = library;
        _quality = quality;
        _o = o.Value;
        _paths = paths;
        _run = run;
        _tts = tts;
        _lip = lip;
        _blender = blender;
        _tools = tools;
        _characters = characters;
    }

    /// <summary>Removes the temp folder of a job (frames can be several GB). Called after success AND failure.</summary>
    public void CleanupWork(string jobId)
    {
        if (_o.KeepWorkFiles) return;
        var work = Path.Combine(_paths.WorkDir, jobId);
        try
        {
            if (Directory.Exists(work)) Directory.Delete(work, true);
        }
        catch
        {
            // files may still be locked; harmless
        }
    }

    // ---- picking a video up again after a restart ------------------------------------------------------------------

    /// <summary>⏺ where a recording of your own voice is kept</summary>
    private string RecordingPath(string id) => Path.Combine(_paths.RecordingsDir, id + ".wav");

    private static string Short(string t)
    {
        t = (t ?? "").Trim();
        return t.Length > 40 ? t[..40] + "…" : t;
    }

    /// <summary>What a voice line says and how (the marker next to a finished voice WAV).</summary>
    public static string VoiceKey(string text, string language, string voice, string engine, int pitch, int rate) =>
        Hash($"{text}\u001f{language}\u001f{voice}\u001f{engine}\u001f{pitch}\u001f{rate}");

    /// <summary>The line as written plus, when 📖 My words changes it, the spelling the voice really reads. A line no
    /// word of the list touches gives the text itself, so voices made before stay valid.</summary>
    public static string SpokenKeyText(string text, string say = "")
    {
        // (🔊 the line's own "say it as" spelling is what the voice reads, when one was written)
        var spoken = MyWords.Spoken(say.Length > 0 ? say : text);
        return spoken == text ? text : text + "\u001e" + spoken;
    }

    /// <summary>Everything that decides how the frames look: the plan, the voices (timing), the mouth shapes and the
    /// renderer's own code. The same signature = a frame drawn now is identical to one drawn before.</summary>
    public static string FrameSignature(string planJson, string? audioPath, string? cuesPath, string rendererScript)
    {
        using var sha = System.Security.Cryptography.IncrementalHash.CreateHash(System.Security.Cryptography.HashAlgorithmName.SHA256);
        sha.AppendData(Encoding.UTF8.GetBytes(planJson));
        foreach (var f in new[] { audioPath, cuesPath })
            if (!string.IsNullOrEmpty(f) && File.Exists(f)) sha.AppendData(File.ReadAllBytes(f));
        var dir = Path.GetDirectoryName(rendererScript);
        if (dir is not null && Directory.Exists(dir))
            foreach (var py in Directory.GetFiles(dir, "*.py").OrderBy(x => x, StringComparer.Ordinal))
                sha.AppendData(File.ReadAllBytes(py));
        return Convert.ToHexString(sha.GetHashAndReset());
    }

    /// <summary>
    /// The frames that still have to be drawn: null = all of them (nothing usable from before), else the missing or
    /// broken ones (a frame cut off when the website stopped has no PNG end marker and is drawn again). Remembers
    /// <paramref name="signature"/> for the next time.
    /// </summary>
    public static List<int>? FramesToRedraw(string work, string framesDir, int totalFrames, string signature, bool layers = false)
    {
        var sigPath = Path.Combine(work, "frames.sig");
        bool same = File.Exists(sigPath) && File.ReadAllText(sigPath) == signature && Directory.Exists(framesDir);
        File.WriteAllText(sigPath, signature);
        if (!same) return null;
        var missing = new List<int>();
        for (int f = 1; f <= totalFrames; f++)
        {
            var png = Path.Combine(framesDir, $"frame_{f:00000}.png");
            // (with 🎬 layers a frame is done only when its background and characters layers are there too)
            if (PngComplete(png) && (!layers || (JpgComplete(Path.Combine(framesDir, $"bg_{f:00000}.jpg"))
                                                 && PngComplete(Path.Combine(framesDir, $"ch_{f:00000}.png")))))
                continue;
            try { if (File.Exists(png)) File.Delete(png); } catch (IOException) { }
            missing.Add(f);
        }
        return missing;
    }

    /// <summary>a whole PNG file (ends with its IEND chunk)</summary>
    public static bool PngComplete(string path)
    {
        try
        {
            using var fs = File.OpenRead(path);
            if (fs.Length < 57) return false;
            var head = new byte[8];
            fs.ReadExactly(head);
            if (head[1] != (byte)'P' || head[2] != (byte)'N' || head[3] != (byte)'G') return false;
            fs.Seek(-12, SeekOrigin.End);
            var tail = new byte[12];
            fs.ReadExactly(tail);
            return tail[4] == (byte)'I' && tail[5] == (byte)'E' && tail[6] == (byte)'N' && tail[7] == (byte)'D';
        }
        catch (IOException) { return false; }
        catch (UnauthorizedAccessException) { return false; }
    }

    /// <summary>ffmpeg arguments for a layer video: the background as high-quality H.264, the characters as
    /// ProRes 4444 with its alpha channel (see-through where there is no character)</summary>
    public static string[] LayerArgs(string pattern, int fps, bool alpha, string outFile) => alpha
        ? new[] { "-y", "-hide_banner", "-loglevel", "error", "-framerate", fps.ToString(CultureInfo.InvariantCulture), "-start_number", "1",
            "-i", pattern, "-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le", "-alpha_bits", "8",
            "-vendor", "apl0", "-qscale:v", "11", outFile }
        : new[] { "-y", "-hide_banner", "-loglevel", "error", "-framerate", fps.ToString(CultureInfo.InvariantCulture), "-start_number", "1",
            "-i", pattern, "-c:v", "libx264", "-preset", "medium", "-crf", "14", "-pix_fmt", "yuv420p", "-movflags", "+faststart", outFile };

    /// <summary>a whole JPEG file (ends with its FF D9 end marker)</summary>
    public static bool JpgComplete(string path)
    {
        try
        {
            using var fs = File.OpenRead(path);
            if (fs.Length < 100) return false;
            fs.Seek(-2, SeekOrigin.End);
            return fs.ReadByte() == 0xFF && fs.ReadByte() == 0xD9;
        }
        catch (IOException) { return false; }
        catch (UnauthorizedAccessException) { return false; }
    }

    private static string Hash(string s) =>
        Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(Encoding.UTF8.GetBytes(s)));

    /// <summary>ffmpeg arguments for the H.265 / HEVC copy: the same frames (and finishing-touch grade), the sound
    /// copied from the H.264 video (already mixed and levelled), tagged hvc1 so Apple players and editors open it.</summary>
    public static string[] HevcArgs(string framesPattern, int fps, string h264Mp4, string? grade, string outMp4, bool big = false)
    {
        var a = new List<string>
        {
            "-y", "-hide_banner", "-loglevel", "error", "-nostats", "-progress", "pipe:1",
            "-framerate", fps.ToString(CultureInfo.InvariantCulture), "-start_number", "1", "-i", framesPattern,
            "-i", h264Mp4, "-map", "0:v:0", "-map", "1:a:0?",
        };
        if (grade is not null) a.AddRange(new[] { "-vf", grade });
        a.AddRange(new[]
        {
            // 4K: the "fast" preset (x265 "medium" on the processor needs hours for a long 4K video)
            "-c:v", "libx265", "-preset", big ? "fast" : "medium", "-crf", "22", "-pix_fmt", "yuv420p", "-tag:v", "hvc1",
            "-x265-params", "log-level=error",
            // no -shortest: with the sound copied it dropped the last frame (430 of 431)
            "-c:a", "copy", "-movflags", "+faststart", outMp4,
        });
        return a.ToArray();
    }

    public async Task RunAsync(VideoJob job, CancellationToken ct)
    {
        var req = job.Request;
        var work = Path.Combine(_paths.WorkDir, job.Id);
        Directory.CreateDirectory(work);

        if (req.SceneChange is not null)
        {
            await RunSceneAsync(job, work, ct);
            return;
        }

        // Fail in seconds (not after the voices are made) when a tool is missing
        var missing = _tools.MissingRequired(req.TtsEngine, req.Style);
        if (missing.Count > 0) throw new ToolMissingException(string.Join(", ", missing));

        // 1. Plan scenes -------------------------------------------------------------
        job.Update(2, "Reading your script and explanation");
        try { await ScenePlanner.LookUpUnknownWordsAsync(req, _characters, ct); }   // 🌐 (already answered when the page checked the script)
        catch (Exception) when (!ct.IsCancellationRequested) { /* no internet: the studio's own rules decide */ }
        var story = ScenePlanner.Plan(req, _characters);
        // 🤖 only while an AI key is saved in ⚙ Settings: a person the story names and the library does not have is
        // designed with the AI (from the studio's own parts), saved in My characters for good, and the story is read
        // again with them in it. Without a key - or when the AI does not answer - the studio's own rules design them.
        if (await DesignMissingWithAiAsync(job, req, story, ct)) story = ScenePlanner.Plan(req, _characters);
        var scenes = story.Scenes;
        if (scenes.Count == 0) throw new InvalidOperationException("The script is empty.");
        // 📑 the plan is checked before the voices are made and anything is drawn (Services/ScenePlanDocument.cs): what is
        // wrong and can be put right is put right and said; a scene with nothing left is taken out; one bad scene never
        // stops the others
        var planIssues = ScenePlanCheck.Check(story);
        // 🎶 rhymes: the scenes whose lines rhyme (or all of them, when the user says the video is a rhyme) get the
        // studio's rhyme tune instead of mood music (Services/SoundDirector.cs)
        var rhymeScenes = SoundDirector.MarkRhymes(story, req.RhymeMusic);
        job.SceneCount = scenes.Count;
        // 📋 before anything is drawn: every sentence is read once more - what it names must be in the picture (a named
        // thing the plan left out is put in), what the studio has no picture for is listed, and the number of picture
        // moments the story needs is counted (Services/StoryReview.cs). Written into the log below.
        (string Body, string Summary)? review = null;
        try
        {
            job.Update(2, "Reading every sentence before drawing");
            review = StoryReview.Describe(story, StoryReview.Read(story, req, _characters));
        }
        catch (Exception ex) when (ex is not OperationCanceledException) { job.AddLog("📋 The sentence-by-sentence review could not be made (" + ex.Message + ") – the video is drawn as planned."); }
        // 📄 the video's log file: what was asked, what was understood, where they differ (then every step below)
        try { GenerationLog.Describe(job, req, story); } catch (Exception) { /* the log never stops a video */ }
        if (req.SampleOf is not null)
            job.AddLog($"🎞 You chose the type “{Catalog.Styles.FirstOrDefault(x => x.Id == req.SampleOf)?.Label.Split(" – ")[0] ?? req.SampleOf}”, which carries your own sample video. " +
                       $"The video is drawn by the 2D engine in the look of that sample (“{Catalog.Styles.FirstOrDefault(x => x.Id == req.Style)?.Label.Split(" – ")[0] ?? req.Style}”), " +
                       "not as 3D people – only the 2D engine can follow a sample video. (⚙ Settings → “Draw like the sample video of the type I choose” switches this off.)");
        KeepDesignedCharacters(job, req, story);
        if (review is { } rv)
        {
            job.AddLog(rv.Summary);
            try { GenerationLog.Section(job.Id, "EVERY SENTENCE, BEFORE DRAWING (what each one shows)", rv.Body); } catch (Exception) { /* the log never stops a video */ }
        }
        foreach (var note in story.Notes) job.AddLog("Note: " + note);
        foreach (var issue in planIssues) job.AddLog($"{(issue.Severity == "error" ? "⛔" : "⚠")} Scene {issue.Scene}: {issue.Message}");
        if (rhymeScenes.Count > 0)
            job.AddLog($"🎶 Rhyme: scene(s) {string.Join(", ", rhymeScenes)} {(req.RhymeMusic == "on" ? "are told as a rhyme (your choice)" : "are verses – their lines rhyme")}; " +
                       "the studio composes a rhyme tune with a clear beat for them. (🎶 Rhymes on the Make-a-video page: Auto / On / Off.)");
        job.AddLog(planIssues.Count == 0 ? "📑 Scene plan checked: every scene has its place, people, objects and lines."
            : $"📑 Scene plan checked: {planIssues.Count} thing(s) were put right or left out (listed above).");
        // 🚫 what made this video: said plainly, every time
        job.AddLog(PictureAi.NonAi
            ? "🚫 Non-AI production mode: no AI model was asked for any part of this video – story, places, people and objects are the studio's own rules and drawings."
            : PictureAi.Ready ? $"🤖 AI is switched ON in ⚙ Settings ({PictureAi.Provider}): it may read the story, pictures and design characters for this video."
            : "No AI: non-AI mode is switched off in ⚙ Settings, but no AI is chosen or no key is saved – the studio's own rules made this video.");
        if (req.TtsEngine is "edge" or "edgechat")
            job.AddLog("🔊 Voice: Microsoft Edge online voices are used (your choice of voice engine). They are neural voices made on Microsoft's servers – " +
                       "not offline and not rule-based. For a video with no such part choose the voice engine “Studio voice” or your own recordings.");
        foreach (var s in scenes)
        {
            var cast = string.Join(", ", s.Cast.Select(c => $"{story.Characters[c.Id].Name} ({c.Action})"));
            var props = s.Props.Count > 0 ? " + " + string.Join(", ", s.Props.Select(p => p.Label ?? p.Name)) : "";
            var place = s.BackgroundAsset is { } ba
                ? "your place “" + (req.Imports.Values.FirstOrDefault(a => a.Id == ba)?.Name ?? ba) + "”" : s.Background;
            job.AddLog($"Scene {s.Index + 1}: {place}, {s.Time}{props} – {(cast.Length > 0 ? cast : "narrator only")}, {s.Lines.Count} line(s)");
        }

        // 🌐 reference pictures from the internet for every sentence (Indian subjects), redrawn as cartoon drawings:
        // the place behind the characters while that sentence is spoken (Services/ReferenceFinder.cs)
        if (Renderer2DService.Is2D(req.Style) && ReferenceFinder.Enabled)
        {
            if (ReferenceFinder.Photos) job.Update(3, "Searching the internet for reference pictures", "for every sentence – Indian subjects only");
            try { await ReferenceFinder.PrepareAsync(story, req.Language, job.AddLog, ct); }
            catch (Exception ex) when (!ct.IsCancellationRequested)
            {
                job.AddLog("🌐 Reference pictures could not be searched (" + ex.Message + ") – the studio draws the scenes itself.");
            }
        }

        if (!Renderer2DService.Is2D(req.Style))
        {
            if (scenes.Select(s => s.BackgroundImage).Where(p => p is not null).Distinct().Count() > 1)
                job.AddLog("Note: the 3D types show one picture background – every imported place is drawn as the first one. The 2D types show each.");
            if (scenes.Any(s => s.Props.Any(p => p.Image is not null)))
                job.AddLog("Note: imported objects are drawn by the 2D types only – this 3D video leaves them out.");
        }

        // 2. Voices (one per line, in the speaker's own voice) --------------------------
        using var audio = new MemoryStream();
        double cursor = 0;
        void AddSilence(double sec)
        {
            var b = WavUtil.Silence(Rate, 1, 16, sec);
            audio.Write(b);
            cursor += b.Length / (Rate * 2.0);
        }

        // 2a. make every voice first, so each scene's natural length is known
        // (several lines at once: the voice service answers each line in 1–3 s, mostly waiting on the internet)
        int totalLines = scenes.Sum(s => s.Lines.Count), done = 0;
        var made = scenes.Select(s => new WavUtil.Pcm[s.Lines.Count]).ToArray();
        var todo = scenes.SelectMany((s, i) => s.Lines.Select((_, j) => (i, j))).ToList();
        job.Update(4, "Generating voices", $"{totalLines} line(s), 4 at a time");
        var voiceWatch = System.Diagnostics.Stopwatch.StartNew();
        int reusedVoices = 0, ownVoices = 0;
        var tones = new List<string>();
        await Parallel.ForEachAsync(todo, new ParallelOptions { MaxDegreeOfParallelism = 4, CancellationToken = ct },
            async (ij, token) =>
            {
                var (i, j) = ij;
                var line = scenes[i].Lines[j];
                var mp3 = Path.Combine(work, $"voice_{i:00}_{j:00}.mp3");
                var wav = Path.Combine(work, $"voice_{i:00}_{j:00}.wav");
                // a finished voice line is marked with what it says and how; after a restart it is reused (the
                // same sound -> the same timing -> the frames drawn before the restart still fit)
                var okFile = Path.Combine(work, $"voice_{i:00}_{j:00}.ok");
                // ⏺ your own recording of this line (when it is still there), else the made voice with its 🎭 emotion
                var rec = Prosody.IsRecordingId(line.Recording) ? RecordingPath(line.Recording!) : null;
                if (rec is not null && !File.Exists(rec))
                {
                    job.AddLog($"⏺ The recording of “{Short(line.Text)}” is gone – the made voice reads it.");
                    rec = null;
                }
                var (ep, er, ev) = req.VoiceEmotion && rec is null ? Prosody.Emotion(line.Tone) : (0, 0, 0);
                // 🎙 a recorded line takes the character's kind of voice (man → girl …) when asked; real audio stays the source
                bool fit = rec is not null && req.FitRecordings && _bank is not null && VoiceBankService.Kinds.Contains(line.Voice);
                var key = rec is not null ? VoiceKey("rec:" + line.Recording + (fit ? ":" + line.Voice + line.Pitch : ""), "", "", "", 0, 0)
                    // (📖 My words: a changed "say it as" spelling changes what the voice reads, so the line is
                    // spoken again - before, the old sound was reused and the correction seemed not to work)
                    : VoiceKey(SpokenKeyText(line.Text, line.Say), req.Language, line.Voice,
                          req.TtsEngine == "myvoice" && _bank is not null ? "myvoice:" + _bank.Fingerprint(line.Voice) : req.TtsEngine,
                          line.Pitch + ep, line.Rate + er) + (ev != 0 ? $"v{ev}" : "") + Prosody.SweetVersion + "-trim1-clean2";   // (clean2: lines made again with the cleaned text / part-by-part retry)
                WavUtil.Pcm? pcm = null;
                if (File.Exists(okFile) && File.Exists(wav) && File.ReadAllText(okFile) == key)
                {
                    try { pcm = WavUtil.Read(wav); Interlocked.Increment(ref reusedVoices); }
                    catch (Exception ex) when (ex is IOException or InvalidDataException or ArgumentException or EndOfStreamException) { pcm = null; }
                }
                if (pcm is null)
                {
                    if (rec is null)
                        await _tts.SynthesizeAsync(line.Say.Length > 0 ? line.Say : line.Text, req.Language, line.Voice, req.TtsEngine, mp3, job.AddLog, token,
                            line.Pitch + ep, line.Rate + er, ev);
                    else if (fit)
                    {
                        var fitted = Path.Combine(work, $"voice_{i:00}_{j:00}.fit.wav");
                        try
                        {
                            if (await _bank!.FitAsync(rec, line.Voice, fitted, token, line.Pitch))
                            {
                                rec = fitted;
                                job.AddLog($"🎙 Your recording of “{Short(line.Text)}” was given {line.SpeakerName}'s kind of voice ({line.Voice}).");
                            }
                        }
                        catch (InvalidOperationException ex)
                        {
                            job.AddLog($"🎙 {ex.Message} – the recording is used as it is.");
                        }
                    }
                    // 🍯 every made voice gets the storyteller's finish (your own recordings stay as they are)
                    var sweet = rec is null ? Prosody.SweetFilter(req.TtsEngine, line.Voice) : null;
                    var conv = new List<string> { "-y", "-hide_banner", "-loglevel", "error", "-i", rec ?? mp3 };
                    // ✂ a made voice comes with silence around it (measured on Edge voices: 0.2 s before, 0.9 s after every
                    // line). It is cut off here: left in, "no gaps between sentences" still had 1.3 s of dead air after
                    // every sentence, and whatever is placed on a word of the line (who comes in, which object, the
                    // picture moment) came up to a second late. The pauses are the ones set below, nothing hidden.
                    const string trim = "silenceremove=start_periods=1:start_silence=0.03:start_threshold=-50dB,areverse," +
                                        "silenceremove=start_periods=1:start_silence=0.09:start_threshold=-50dB,areverse";
                    if (rec is null) conv.AddRange(new[] { "-af", sweet is not null ? trim + "," + sweet : trim });
                    else if (sweet is not null) conv.AddRange(new[] { "-af", sweet });
                    conv.AddRange(new[] { "-ac", "1", "-ar", Rate.ToString(), "-c:a", "pcm_s16le", "-map_metadata", "-1", wav });
                    await FfmpegAsync(conv.ToArray(), work, token);
                    pcm = WavUtil.Read(wav);
                    await File.WriteAllTextAsync(okFile, key, token);
                }
                if (rec is not null) Interlocked.Increment(ref ownVoices);
                else if (ev != 0 || ep != 0 || er != 0) lock (tones) tones.Add(line.Tone);
                made[i][j] = pcm;
                int n = Interlocked.Increment(ref done);
                job.Update(4 + 18 * n / Math.Max(1, totalLines), "Generating voices",
                    $"{n} of {totalLines} line(s) ready – scene {i + 1}, {line.SpeakerName}");
            });
        var voices = made.Select(a => a.ToList()).ToList();
        job.AddLog($"{totalLines} voice line(s) made in {voiceWatch.Elapsed:m\\:ss}." +
                   (reusedVoices > 0 ? $" {reusedVoices} of them were already made before the restart and are reused." : ""));
        if (ownVoices > 0) job.AddLog($"⏺ {ownVoices} line(s) in your own recorded voice.");
        if (tones.Count > 0)
            job.AddLog("🎭 " + tones.Count + " line(s) spoken with feeling: " +
                       string.Join(", ", tones.GroupBy(t => t).Select(g => $"{g.Key} ×{g.Count()}")) + ".");

        // 2b. the wanted video length: spread the extra time over the scenes (a calm lead-in before the first
        // line - the place, the characters acting - and the rest after the last line)
        // ⏱ the silence between two lines and between two scenes: 0.3 s / 0.6 s, or - "no gaps" (Stories page, a story told
        // sentence by sentence) - only a breath: 0.12 s / 0.3 s. Every line's start comes from this same clock, and the
        // mouth shapes and the picture moments are placed on the line's start, so the picture stays with the voice.
        // (the voices are cut clean of their own silence now, so these are the real pauses: a breath between sentences)
        double lineGap = req.TightPauses ? 0.24 : 0.45, sceneGap = req.TightPauses ? 0.42 : 0.75;
        // 🎬 no scene flashes by: a moment needs time to be seen - longer when somebody walks in or out, sits or lies
        // down in it (the story is cut into short moments now: "He walked home," is a scene of its own)
        static double OnScreen(Scene sc) => Math.Max(sc.MinDuration,
            sc.Cast.Any(c => c.Action is "enter" or "exit" or "sit" or "sleep" or "fall" or "walk" or "run" or "ride" or "drive" or "cross") ? 3.2 : 2.6);
        var natural = new double[scenes.Count];
        for (int i = 0; i < scenes.Count; i++)
        {
            double speech = voices[i].Sum(v => v.Seconds) + lineGap * Math.Max(0, voices[i].Count - 1) + scenes[i].Lines.Sum(l => l.PauseAfter);
            natural[i] = Math.Max(speech, OnScreen(scenes[i]));
        }
        double naturalTotal = 0.5 + natural.Sum() + sceneGap * Math.Max(0, scenes.Count - 1) + 1.0;
        var lead = new double[scenes.Count];
        var tail = new double[scenes.Count];
        if (req.TargetSeconds > 0)
        {
            double extra = req.TargetSeconds - naturalTotal;
            if (extra > 0.5)
            {
                // longer scenes get a little more, but every scene gets its share
                double weights = natural.Sum(n => n + 4.0);
                for (int i = 0; i < scenes.Count; i++)
                {
                    double e = extra * (natural[i] + 4.0) / weights;
                    lead[i] = voices[i].Count > 0 ? Math.Min(e * 0.35, 8.0) : 0;
                    tail[i] = e - lead[i];
                }
                job.AddLog($"Video length: {req.TargetSeconds / 60:0.#} min asked, the script needs {naturalTotal / 60:0.#} min – " +
                           $"{extra:0} s are spread over the {scenes.Count} scene(s) (characters keep acting, the camera shows the place).");
            }
            else if (extra < -1)
            {
                job.AddLog($"Note: the script needs {naturalTotal / 60:0.#} min, longer than the {req.TargetSeconds / 60:0.#} min asked – " +
                           "nothing is cut, the video is longer. Shorten the script for a shorter video.");
            }
        }

        int timedLines = 0;
        AddSilence(0.5);
        for (int i = 0; i < scenes.Count; i++)
        {
            var s = scenes[i];
            s.SpeechStart = cursor;
            if (lead[i] > 0) AddSilence(lead[i]);
            for (int j = 0; j < s.Lines.Count; j++)
            {
                var line = s.Lines[j];
                var pcm = voices[i][j];
                line.Start = cursor;
                // head nods on the stressed syllables (a character's line; the narrator has no head on screen)
                line.Nods = line.SpeakerId is null ? new List<double>()
                    : Prosody.NodTimes(pcm).Select(x => Math.Round(cursor + x, 2)).ToList();
                audio.Write(pcm.Data);
                cursor += pcm.Seconds;
                line.End = cursor;
                // 🗣 when each word of the line is spoken (the Edge voices say; else empty and the moments are estimated)
                line.Words = WordsOf(line.Text, Path.Combine(work, $"voice_{i:00}_{j:00}.words.json"), line.Start, line.End);
                if (line.Words.Count > 0) timedLines++;
                // ⏱ what somebody does while this line is told starts with the sentence that tells of it
                TimeActs(line);
                if (j < s.Lines.Count - 1) AddSilence(lineGap);
                // 🎬 storyboard: the pause set by hand after this line
                if (line.PauseAfter > 0) AddSilence(line.PauseAfter);
            }
            // the scene lasts at least as long as you asked ([dur=…]); the characters keep moving meanwhile
            if (cursor - s.SpeechStart < OnScreen(s)) AddSilence(OnScreen(s) - (cursor - s.SpeechStart));
            if (tail[i] > 0) AddSilence(tail[i]);
            s.SpeechEnd = cursor;
            AddSilence(i == scenes.Count - 1 ? 1.0 : sceneGap);
        }

        job.AddLog(timedLines > 0
            ? $"🗣 Word by word: the voice told when it speaks each word in {timedLines} of {totalLines} line(s) – what a word names comes into the picture at that moment."
            : "🗣 Word by word: this voice does not tell when it speaks each word – the moments are estimated from the place of the word in its sentence. (The Microsoft Edge voices do tell.)");
        var fullWav = Path.Combine(work, "full.wav");
        WavUtil.Write(fullWav, Rate, 1, 16, audio.ToArray());
        double total = cursor;
        job.DurationSeconds = total;
        job.AddLog($"Total voice length {total:0.0} seconds.");
        SetSceneTimes(scenes, total);

        var srtPath = Path.Combine(work, "subtitles.srt");
        await File.WriteAllTextAsync(srtPath, BuildSrt(scenes), new UTF8Encoding(true), ct);

        // 3. Lip-sync (voices only, so the music can't confuse it) ------------------------
        job.Update(24, "Creating lip-sync mouth shapes");
        // every line's own audio + the exact text the voice read -> syllables -> mouth shapes (Rhubarb as fallback)
        var lipLines = new List<LipLine>();
        for (int i = 0; i < scenes.Count; i++)
            for (int j = 0; j < scenes[i].Lines.Count; j++)
            {
                var lw = Path.Combine(work, $"voice_{i:00}_{j:00}.wav");
                var ln = scenes[i].Lines[j];
                if (File.Exists(lw))
                {
                    // the words as the voice read them (📖 My words "say it as"), not as they are written: the mouth
                    // follows the sound. A recorded line was spoken as written.
                    // (🔊 a "say it as" spelling written on the line says how it sounds - also for a recording)
                    var said = Prosody.IsRecordingId(ln.Recording) && ln.Say.Length == 0 ? ln.Text : Storyboard.SpokenText(ln);
                    lipLines.Add(new LipLine(lw, said, TtsService.LanguageForText(said, req.Language), ln.Start));
                }
            }
        var cues = await _lip.AnalyzeAsync(lipLines, total, fullWav, work, job, ct);
        // 👄 the mouth timing corrected by hand on a line ("{lip:…}")
        if (cues is not null)
        {
            try
            {
                int movedLines = Storyboard.ShiftMouth(cues, scenes.SelectMany(s => s.Lines));
                if (movedLines > 0) job.AddLog($"👄 Mouth timing set by hand on {movedLines} line(s): their mouth shapes were moved earlier / later as you chose.");
            }
            catch (Exception ex) when (ex is IOException or System.Text.Json.JsonException or InvalidOperationException or FormatException)
            {
                job.AddLog("👄 The mouth timing set by hand could not be applied (" + ex.Message + ") – the computer's timing is used.");
            }
        }

        // 3b. Music: beats for the dancers + the song mixed under the voices ---------------
        var soundtrack = fullWav;
        if (!string.IsNullOrEmpty(req.MusicPath) && File.Exists(req.MusicPath))
        {
            job.Update(26, "Listening to your music (finding the beat)");
            soundtrack = await PrepareMusicAsync(req, scenes, fullWav, total, work, job, ct);
        }

        // 4. Blender -----------------------------------------------------------------
        var (w, h, fps, eevee, cycles) = Catalog.Render(req.Quality, req.Aspect, req.Fps);
        int totalFrames = Math.Max(2, (int)Math.Ceiling(total * fps));
        if (fps != 24) job.AddLog($"{fps} frames per second: {totalFrames} frames to draw ({fps / 24.0:0.##}× the frames of 24 fps).");
        var framesDir = Path.Combine(work, "frames");
        // 🌐 when each reference picture comes in, now that the voices have their real times (for the log: the
        // second the picture starts, and the second its word is said)
        if (Renderer2DService.Is2D(req.Style))
            foreach (var s in scenes.Where(s => s.Shots.Count > 0))
            {
                var times = ShotTimes(s);
                if (times.Count == 0)
                {
                    // ✏ the studio's own 2D drawing: what comes into it when (and the second its word is said)
                    var sets = SetTimes(s);
                    if (sets.Count == 0) continue;
                    var parts = new List<string>();
                    for (int i = 0; i < sets.Count; i++)
                    {
                        var came = i == 0 ? s.Props.Where(p => !sets[0].Hidden.Contains(p.Name)).Select(p => p.Name).ToList()
                                          : sets[i - 1].Hidden.Except(sets[i].Hidden).ToList();
                        var words = came.Select(n => s.Shots.FirstOrDefault(q => q.Thing == n && q.Line >= 0 && q.Line < s.Lines.Count) is { } x
                            ? $"{n} (word said at {s.Lines[x.Line].TimeAtPart(x.From):0.0} s)" : n).ToList();
                        bool moved = i == 0 || sets[i].Background != sets[i - 1].Background;
                        parts.Add($"{sets[i].Start:0.0} s {(moved ? "place " + sets[i].Background : "")}{(moved && words.Count > 0 ? " with " : "")}{(words.Count > 0 ? (moved ? "" : "+ ") + string.Join(", ", words) : "")}".TrimEnd());
                    }
                    job.AddLog($"✏ Scene {s.Index + 1} ({s.Start:0.0}–{s.End:0.0} s) drawn by the studio in time with the words: {string.Join("; ", parts)}.");
                    continue;
                }
                job.AddLog($"🌐 Scene {s.Index + 1} ({s.Start:0.0}–{s.End:0.0} s) pictures in time with the words: " + string.Join("; ", times.Select(t =>
                {
                    var x = s.Shots.FirstOrDefault(x => x.File == t.File && x.Line >= 0 && x.Line < s.Lines.Count) ?? s.Shots.First(x => x.File == t.File);
                    string what = Regex.Replace(x.Query, @"\s+(India|West Bengal)$", "");
                    return x.Line >= 0 && x.Line < s.Lines.Count
                        ? $"{t.Start:0.0} s {what} (word said at {s.Lines[x.Line].TimeAtPart(x.From):0.0} s)"
                        : $"{t.Start:0.0} s {what} (from the picture box)";
                })) + ".");
            }
        // 👣 who comes into each scene when (for the log)
        if (Renderer2DService.Is2D(req.Style))
            foreach (var s in scenes)
            {
                var late = s.Cast.Select(c => (c, T: AppearTime(story, s, c))).Where(x => x.T > 0).ToList();
                if (late.Count == 0) continue;
                var first = s.Cast.Where(c => AppearTime(story, s, c) <= 0).Select(c => story.Characters[c.Id].Name).ToList();
                job.AddLog($"👣 Scene {s.Index + 1}: on screen from the start – {(first.Count > 0 ? string.Join(", ", first) : "nobody (the place alone)")}; " +
                           string.Join("; ", late.OrderBy(x => x.T).Select(x => $"{story.Characters[x.c.Id].Name} comes in at {x.T:0.0} s " +
                               (s.Lines[x.c.AppearLine].SpeakerId == x.c.Id && x.c.AppearFrom <= 0 ? "(speaks first at " : "(first named at ") +
                               $"{s.Lines[x.c.AppearLine].Start + x.c.AppearFrom * (s.Lines[x.c.AppearLine].End - s.Lines[x.c.AppearLine].Start):0.0} s)")) + ".");
            }
        // 3°. 🔍 the AI look-over BEFORE drawing (with an AI key saved in ⚙ Settings): one small picture of every scene
        // is shown to the AI with the scene's words; what it finds wrong with the place, the time of day or the things
        // is put right in the plan, and the video is drawn from the corrected plan (Services/AiReview.cs)
        if (Renderer2DService.Is2D(req.Style))
            await AiLookOverAsync(job, req, story, fps, w, h, totalFrames, eevee, cycles, fullWav, cues, work, null, ct);
        var plan = BlenderPlan(_characters, story, req, fps, w, h, totalFrames, eevee, cycles, fullWav, cues, framesDir, null, layers: true);
        var planPath = Path.Combine(work, "plan.json");
        var planJson = JsonSerializer.Serialize(plan, new JsonSerializerOptions { WriteIndented = true });
        await File.WriteAllTextAsync(planPath, planJson, new UTF8Encoding(false), ct);
        // 📑 the checked plan as a versioned document: in the work folder and beside the video's log
        try
        {
            var sceneDoc = ScenePlanDocument.From(job.Id, req, story, fps, w, h, planIssues).ToJson();
            await File.WriteAllTextAsync(Path.Combine(work, "sceneplan.json"), sceneDoc, new UTF8Encoding(false), ct);
            if (GenerationLog.PathOf(job.Id) is { } logFile)
                await File.WriteAllTextAsync(Path.ChangeExtension(logFile, ".sceneplan.json"), sceneDoc, new UTF8Encoding(false), ct);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException) { job.AddLog("📑 The scene plan document could not be saved (" + ex.Message + ") – the video goes on."); }

        // after a restart: the 2D frames drawn before it are kept when nothing that decides how they look has
        // changed (the plan, the voices, the mouth shapes, the renderer); only the missing ones are drawn
        var resume = Renderer2DService.Is2D(req.Style)
            ? FramesToRedraw(work, framesDir, totalFrames, FrameSignature(planJson, fullWav, cues, _paths.Renderer2DScript), req.Layers)
            : null;
        if (resume is { Count: 0 })
        {
            job.AddLog($"All {totalFrames} frames were already drawn before the restart – reused.");
            job.EngineUsed = "2D";
        }
        else if (resume is not null && resume.Count < totalFrames)
        {
            job.AddLog($"{totalFrames - resume.Count} of {totalFrames} frames were already drawn before the restart – " +
                       $"only the other {resume.Count} are drawn now.");
            var rest = BlenderPlan(_characters, story, req, fps, w, h, totalFrames, eevee, cycles, fullWav, cues, framesDir, resume.ToArray(), layers: true);
            var restPath = Path.Combine(work, "plan_rest.json");
            await File.WriteAllTextAsync(restPath, JsonSerializer.Serialize(rest, new JsonSerializerOptions { WriteIndented = true }),
                new UTF8Encoding(false), ct);
            int from = 28 + 64 * (totalFrames - resume.Count) / totalFrames;
            job.EngineUsed = await _blender.RenderAsync(restPath, framesDir, resume.Count, job, from, 92, ct, keepExisting: true);
        }
        else
        {
            job.EngineUsed = await _blender.RenderAsync(planPath, framesDir, totalFrames, job, 28, 92, ct);
        }

        // 3°°. 🔍 the AI look-over AFTER drawing: the same moments from the finished frames; what it still finds is
        // written to the log and to <video id>.aireview-after.json beside it
        if (Renderer2DService.Is2D(req.Style))
            await AiLookOverAsync(job, req, story, fps, w, h, totalFrames, eevee, cycles, fullWav, cues, work, framesDir, ct);

        // 4°. 🖼 every scene this video drew is kept in the gallery (Asset Library → Places) under the name of its
        // place, time of day and objects, with a small picture of it - so you can see what the studio has made and
        // delete what you do not want. (Its painted background is in the place cache: the same place, time and
        // objects are not painted again in the next video.)
        try
        {
            int kept = 0;
            var sceneDir = Path.Combine(_characters.PreviewDir, "scenes");
            Directory.CreateDirectory(sceneDir);
            foreach (var s in story.Scenes.Where(s => s.Background is not ("image" or "plain") && s.End - s.Start > 0.5))
            {
                var things = s.Props.Where(p => p.Image is null).Select(p => p.Name).Distinct().OrderBy(x => x).ToList();
                var key = $"{req.Style}|{s.Background}|{s.Time}|{string.Join(",", things)}";
                var hash = Convert.ToHexString(System.Security.Cryptography.SHA1.HashData(Encoding.UTF8.GetBytes(key)))[..12].ToLowerInvariant();
                var frame = Path.Combine(framesDir, $"frame_{Math.Clamp((int)((s.Start + s.End) / 2 * fps) + 1, 1, totalFrames):00000}.png");
                var thumb = Path.Combine(sceneDir, hash + ".jpg");
                if (!File.Exists(frame)) continue;
                // 🏞 the picture of a kept place shows the PLACE ALONE - no people, no animals in it (it used to be a
                // frame of the video, so every kept place had that video's characters standing in it). The place as the
                // renderer painted it is in the place cache: the part of it the camera usually shows is taken.
                var painted = PaintedPlace(work, s.Background, s.Time);
                if (!File.Exists(thumb) || (painted is not null && File.GetLastWriteTimeUtc(thumb) < File.GetLastWriteTimeUtc(painted)))
                {
                    if (painted is not null)
                        await FfmpegAsync(new[] { "-y", "-hide_banner", "-loglevel", "error", "-i", painted,
                            "-vf", "crop=iw*0.56:ih*0.48:iw*0.22:ih*0.41,scale=480:-2", "-frames:v", "1", "-q:v", "4", thumb }, work, ct);
                    else
                        await FfmpegAsync(new[] { "-y", "-hide_banner", "-loglevel", "error", "-i", frame, "-vf", "scale=480:-2", "-q:v", "4", thumb }, work, ct);
                }
                var place = Catalog.Backgrounds.FirstOrDefault(b => b.Id == s.Background)?.Label ?? s.Background;
                var name = $"{place.Split('(')[0].Trim()} – {s.Time}" + (things.Count > 0 ? $" ({string.Join(", ", things.Take(4))}{(things.Count > 4 ? " …" : "")})" : "");
                if (name.Length > 80) name = name[..80];
                _library.Upsert("env:scene-" + hash, "environment", name,
                    $"✨ A scene the studio drew for “{req.Title}” on {DateTime.Now:d MMM yyyy}: {place}, {s.Time}" +
                    (things.Count > 0 ? ", with " + string.Join(", ", things) : "") + ". Kept so the same scene is not painted again; delete it here if you do not want it.",
                    "scene", s.Background, new { background = s.Background, time = s.Time, props = things, style = req.Style },
                    new[] { s.Background, s.Time, "scene", "made by the studio" }.Concat(things), "previews/scenes/" + hash + ".jpg", "kept after a video");
                kept++;
            }
            if (kept > 0) job.AddLog($"🖼 {kept} scene(s) of this video are kept in the gallery (Asset Library → Places).");
        }
        catch (Exception ex) when (ex is not OperationCanceledException)
        {
            job.AddLog("The scenes could not be added to the gallery: " + ex.Message);
        }

        // 4·. 📎 pictures attached to lines, in the 3D types: the 2D types show them while they draw; for every other
        // type the frames of those lines are replaced by the pictures now (same camera, Renderer2D/linepics.py).
        // Before, "perfect & realistic" ignored the pictures altogether and showed its own people instead.
        if (!Renderer2DService.Is2D(req.Style) && story.Scenes.Any(s => s.Lines.Any(l => l.Images.Count > 0)))
        {
            try
            {
                job.Update(92, "Putting your pictures in", "");
                var picScript = Path.Combine(Path.GetDirectoryName(_paths.Renderer2DScript)!, "linepics.py");
                var py = _tools.Python ?? throw new ToolMissingException("Python");
                var pr = await _run.RunAsync(py, new[] { "-u", picScript, planPath }, work, null, TimeSpan.FromMinutes(30), ct);
                var last = ToolRunner.LastLines(pr.OutputTail, 1).Trim();
                job.AddLog(pr.ExitCode == 0 && last.StartsWith("PICTURES:", StringComparison.Ordinal)
                    ? "📎 Your attached pictures are shown during their lines: " + last[9..].Trim() + "."
                    : "📎 The attached pictures could not be put into this video: " + ToolRunner.LastLines(pr.OutputTail, 3));
            }
            catch (Exception ex) when (ex is not OperationCanceledException)
            {
                job.AddLog("📎 The attached pictures could not be put into this video: " + ex.Message);
            }
        }

        // 4a. 🌙 the quiet sound of each place (crickets, wind, room tone) far under everything ---------------
        if (req.SoundEffects)
        {
            try
            {
                var bedWav = Path.Combine(work, "ambience.wav");
                int nBed = AmbienceService.WriteTrack(scenes, total, Rate, bedWav);
                if (nBed > 0)
                {
                    var withBed = Path.Combine(work, "soundtrack_bed.wav");
                    await FfmpegAsync(new[] { "-y", "-hide_banner", "-loglevel", "error", "-i", soundtrack, "-i", bedWav,
                        "-filter_complex", "[0:a][1:a]amix=inputs=2:normalize=0:duration=first,alimiter=limit=0.95[out]",
                        "-map", "[out]", "-c:a", "pcm_s16le", withBed }, work, ct);
                    soundtrack = withBed;
                    job.AddLog($"🌙 Sound of the place under {nBed} scene(s): crickets / wind / room tone, far under the voices.");
                }
            }
            catch (Exception ex) when (ex is not OperationCanceledException)
            {
                job.AddLog("The sound of the place was left out: " + ex.Message);
            }
        }

        // 4a2. 🎼 the studio's own background score, by each scene's mood, quiet under the voices ------------
        bool userBackground = !string.IsNullOrEmpty(req.MusicPath) && File.Exists(req.MusicPath) &&
                              (req.MusicMode == "background" || !scenes.Any(s => s.Music));
        if (req.Score && req.ScoreMood != "off" && req.ScoreVolume > 0 && !userBackground && _tools.Python is not null)
        {
            try
            {
                var scoreWav = Path.Combine(work, "score.wav");
                var jobJson = Path.Combine(work, "score.json");
                bool userDance = !string.IsNullOrEmpty(req.MusicPath) && File.Exists(req.MusicPath);
                var payload = new
                {
                    total, rate = Rate, voice = fullWav, seed = (int)((uint)(req.Title ?? "").Aggregate(17, (h, c) => unchecked(h * 31 + c)) % 100000u),   // the same music for the same story
                    scenes = scenes.Select((s, i) => new { start = s.Start, end = s.End, mood = userDance && s.Music ? "none" : SteadyMoods(scenes, req.Style, req.ScoreMood)[i] }),
                    speech = scenes.SelectMany(s => s.Lines).Where(l => l.End > l.Start).Select(l => new[] { l.Start, l.End }),
                };
                await File.WriteAllTextAsync(jobJson, JsonSerializer.Serialize(payload), new UTF8Encoding(false), ct);
                var r = await _run.RunAsync(_tools.Python!, new[] { "-s", Path.Combine(Path.GetDirectoryName(_paths.Renderer2DScript)!, "score.py"), jobJson, scoreWav },
                    work, null, TimeSpan.FromMinutes(10), ct,
                    new Dictionary<string, string> { ["PYTHONPATH"] = _paths.PyLibDir, ["PYTHONNOUSERSITE"] = "1" });
                if (r.ExitCode == 0 && File.Exists(scoreWav))
                {
                    var withScore = Path.Combine(work, "soundtrack_score.wav");
                    await FfmpegAsync(new[] { "-y", "-hide_banner", "-loglevel", "error", "-i", soundtrack, "-i", scoreWav,
                        "-filter_complex", "[1:a]aresample=" + Rate + ",volume=" + (req.ScoreVolume / 100.0).ToString("0.##", System.Globalization.CultureInfo.InvariantCulture) +
                            "[s];[0:a][s]amix=inputs=2:normalize=0:duration=first,alimiter=limit=0.95[out]",
                        "-map", "[out]", "-c:a", "pcm_s16le", withScore }, work, ct);
                    soundtrack = withScore;
                    var moods = scenes.Select((s, i) => userDance && s.Music ? "your song" : SteadyMoods(scenes, req.Style, req.ScoreMood)[i]).Distinct();
                    job.AddLog("🎼 Background music composed by the studio for each scene (" + string.Join(", ", moods) + ") – its own notes, no recordings, under the voices.");
                }
                else job.AddLog("The background score was left out: " + ToolRunner.LastLines(r.OutputTail, 2));
            }
            catch (Exception ex) when (ex is not OperationCanceledException)
            {
                job.AddLog("The background score was left out: " + ex.Message);
            }
        }

        // 4b. 🔊 sound effects on the movements, mixed under the voices (and the music) -------------------
        if (req.SoundEffects)
        {
            try
            {
                var events = SfxService.Events(work, scenes);
                // 🔔 the sounds you chose on the lines: each right after its line
                var chosen = SfxService.LineEvents(scenes);
                // 📝 what of your written sound directions could not be read (a word that is not in the line, an unknown sound)
                foreach (var ln in scenes.SelectMany(sc => sc.Lines).Where(x => x.SoundPlan.Length > 0))
                {
                    var bad = new List<string>();
                    SfxService.PlanEvents(ln, bad);
                    if (bad.Count > 0)
                        job.AddLog($"📝 Sound directions not understood on the line “{(ln.Text.Length > 40 ? ln.Text[..40] + "…" : ln.Text)}”: {string.Join(" | ", bad)} – name the sound (walking, laughing, jump …) and put the line's words in quotes.");
                }
                if (chosen.Count > 0)
                    job.AddLog($"🔔 {chosen.Count} sound moment(s) from the sounds you chose beside the lines (during the line or right after it): " +
                               string.Join(", ", chosen.GroupBy(e => e.Kind).Select(g => $"{g.Key} ×{g.Count()}")) + ".");
                // 🐾 animals call when they come in and wherever the words say so ("শিয়াল ডাকছে", "the dog barked")
                var calls = AnimalSounds.Events(story, scenes);
                if (calls.Count > 0)
                {
                    var appData = Path.GetDirectoryName(_paths.PyLibDir)!;
                    int recorded = await AnimalSounds.PrepareAsync(appData, _tools.Ffmpeg, Rate, _run, ct);
                    events = events.Concat(calls).OrderBy(e => e.T).ToList();
                    var who = calls.GroupBy(c => c.Kind[7..]).Select(g => $"{g.Key} ×{g.Count()}");
                    job.AddLog($"🐾 Animal calls: {string.Join(", ", who)} – " + (recorded > 0
                        ? $"{recorded} real recording(s) from App_Data/{AnimalSounds.Folder} are used where they fit, the rest made by the studio."
                        : $"made by the studio. For real animal sounds put CC0 / royalty-free recordings in App_Data/{AnimalSounds.Folder} (cat.mp3, jackal.wav …)."));
                }
                // 🔊 the kinds of sound the user ticked off are left out; what is in the video is said by kind
                int before = events.Count;
                events = events.Where(e => SfxService.KindGroup(e.Kind) is not { } g || !req.SfxOff.Contains(g)).ToList();
                // (what you chose on a line is always played, whatever kinds are ticked off)
                events = events.Concat(chosen).OrderBy(e => e.T).ToList();
                var kinds = events.Select(e => SfxService.KindGroup(e.Kind)).Where(g => g is not null).GroupBy(g => g!).Select(g => $"{g.Key} ×{g.Count()}").ToList();
                if (kinds.Count > 0 || before > events.Count)
                    job.AddLog("🔊 Sounds placed by the studio where the picture has them: " + (kinds.Count > 0 ? string.Join(", ", kinds) : "none") +
                               (req.SfxOff.Count > 0 ? $". Switched off by you: {string.Join(", ", req.SfxOff)} ({before - events.Count} left out)." : "."));
                // 👥 a gathering murmurs: a soft babble of voices (made here, no words in it) under the whole scene
                var murmur = SfxService.Murmur(scenes);
                if (murmur.Count > 0)
                {
                    events = events.Concat(murmur).OrderBy(e => e.T).ToList();
                    job.AddLog($"👥 {scenes.Count(s => s.Formation == "circle")} scene(s) with people gathered: they stand round in a ring and a soft murmur of voices is added.");
                }
                if (events.Count > 0)
                {
                    var fxWav = Path.Combine(work, "sfx.wav");
                    int nFx = SfxService.WriteTrack(events, total, Rate, fxWav, Path.GetDirectoryName(_paths.PyLibDir));
                    var withFx = Path.Combine(work, "soundtrack_fx.wav");
                    await FfmpegAsync(new[] { "-y", "-hide_banner", "-loglevel", "error", "-i", soundtrack, "-i", fxWav,
                        "-filter_complex", "[1:a]volume=0.8[fx];[0:a][fx]amix=inputs=2:normalize=0:duration=first,alimiter=limit=0.95[out]",
                        "-map", "[out]", "-c:a", "pcm_s16le", withFx }, work, ct);
                    soundtrack = withFx;
                    job.AddLog(Renderer2DService.Is2D(req.Style)
                        ? $"🔊 {nFx} natural sound effect(s) added (footsteps, landings, hits, claps …)."
                        : $"🔊 {nFx} cartoon sound effect(s) added.");
                }
            }
            catch (Exception ex) when (ex is not OperationCanceledException)
            {
                job.AddLog("Sound effects skipped: " + ex.Message);
            }
        }

        // 5. Video + sound -------------------------------------------------------------
        var joinStep = job.Request.Polish ? "Joining frames and sound into MP4 (✨ with the finishing touch)" : "Joining frames and sound into MP4";
        job.Update(93, joinStep);
        var mp4Work = Path.Combine(work, "video.mp4");
        int lastPct = -1;
        var joinArgs = new List<string>
        {
            "-y", "-hide_banner", "-loglevel", "error", "-nostats", "-progress", "pipe:1",
            "-framerate", fps.ToString(CultureInfo.InvariantCulture), "-start_number", "1",
            "-i", Path.Combine(framesDir, "frame_%05d.png"),
            "-i", soundtrack,
        };
        if (job.Request.Polish)
        {
            // ✨ the finishing touch (what a colourist + sound mixer would do in DaVinci Resolve's Color and Fairlight
            // pages), in this one encode: a little more contrast and colour, crisper lines, voices cleaned up and
            // evened out, YouTube loudness (-14 LUFS), and a higher-quality encode
            joinArgs.AddRange(new[]
            {
                "-vf", PolishGrade(job.Request.Quality),
                "-af", "highpass=f=70,equalizer=f=3000:t=q:w=1.2:g=2,acompressor=threshold=-20dB:ratio=2.5:attack=10:release=200:makeup=1.5," +
                       // (one pass of loudnorm lands under what it is asked for - measured -15.8 for "-14" - because
                       // the peaks of the voices stop it; asked for -12.2 it comes out at about -15.2. The peak stays
                       // at -1.5 dB: -1.0 was flagged "close to clipping" by the quality check.)
                       "loudnorm=I=-12.2:TP=-1.5:LRA=11,aresample=48000,alimiter=limit=0.79:level=disabled",
                "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k",
            });
            job.AddLog("✨ Finishing touch: colour, crisper lines, clearer voices, YouTube loudness, high-quality encode.");
        }
        else
        {
            joinArgs.AddRange(new[] { "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k" });
        }
        joinArgs.AddRange(new[] { "-shortest", "-movflags", "+faststart", mp4Work });
        await FfmpegAsync(joinArgs.ToArray(), work, ct, line =>
        {
            // "frame=1234" progress lines: 93 % … 99 % while joining (so the time-left estimate keeps moving)
            if (!line.StartsWith("frame=", StringComparison.Ordinal) || !int.TryParse(line.AsSpan(6), out int f)) return;
            int pct = 93 + 6 * Math.Min(f, totalFrames) / Math.Max(1, totalFrames);
            if (pct == lastPct && f % 240 != 0) return;
            lastPct = pct;
            job.Update(pct, joinStep, $"{Math.Min(f, totalFrames)} / {totalFrames} frames");
        });

        var thumbWork = Path.Combine(work, "thumb.jpg");
        try
        {
            await FfmpegAsync(new[] { "-y", "-hide_banner", "-loglevel", "error", "-ss",
                Math.Min(1.0, total / 2).ToString("0.0", CultureInfo.InvariantCulture),
                "-i", mp4Work, "-frames:v", "1", "-q:v", "3", thumbWork }, work, ct);
        }
        catch (Exception ex) when (ex is not OperationCanceledException)
        {
            job.AddLog("Thumbnail skipped: " + ex.Message);
        }

        // 5c. ⚠ the warning card at the start and 🌅 the sunset ending (as in the night-story references) --------
        var bookends = await AddBookendsAsync(job, req, mp4Work, work, w, h, fps, ct);

        // 6. Publish to the videos folder ----------------------------------------------
        PublishWithBookends(job.Id, mp4Work, srtPath, bookends);
        try
        {
            // 🌐 whose pictures the backgrounds were drawn from (for the description of the video)
            // 📌 … and, for a story from the story library, where the story was collected from (first in the file)
            var credits = ReferenceFinder.Credits(story);
            var from = job.Request.StorySource;
            if (from.Length > 0)
                credits = "WHERE THE STORY WAS COLLECTED FROM (put this into the description of the video):" + Environment.NewLine + from +
                          (credits is null ? "" : Environment.NewLine + Environment.NewLine + credits);
            if (credits is not null)
            {
                await File.WriteAllTextAsync(Path.Combine(_paths.OutputDir, job.Id + ".credits.txt"), credits, ct);
                job.AddLog(from.Length > 0
                    ? $"📌 Where the story was collected from: {job.Id}.credits.txt (next to the video) – copy it into the video's description. {from}"
                    : $"🌐 Credits of the reference pictures: {job.Id}.credits.txt (next to the video) – copy them into the video's description.");
            }
        }
        catch (IOException) { /* the log lists them too */ }
        job.VideoUrl = $"videos/{job.Id}.mp4";
        job.SubtitleUrl = $"videos/{job.Id}.srt";
        if (File.Exists(thumbWork))
        {
            File.Copy(thumbWork, Path.Combine(_paths.OutputDir, job.Id + ".jpg"), true);
            job.ThumbnailUrl = $"videos/{job.Id}.jpg";
        }

        // 6b. the H.265 / HEVC copy (smaller file, same picture) – from the same frames, not from the H.264 video
        if (req.Codec == "h265")
        {
            const string hevcStep = "Making the H.265 (HEVC) copy";
            job.Update(99, hevcStep);
            var hevcWork = Path.Combine(work, "video.hevc.mp4");
            var hw = System.Diagnostics.Stopwatch.StartNew();
            try
            {
                await FfmpegAsync(HevcArgs(Path.Combine(framesDir, "frame_%05d.png"), fps, mp4Work,
                    req.Polish ? PolishGrade(req.Quality) : null, hevcWork, (long)w * h > 1920L * 1080), work, ct, line =>
                {
                    if (line.StartsWith("frame=", StringComparison.Ordinal) && int.TryParse(line.AsSpan(6), out int f) && f % 48 == 0)
                        job.Update(99, hevcStep, $"{Math.Min(f, totalFrames)} / {totalFrames} frames");
                });
                File.Copy(hevcWork, Path.Combine(_paths.OutputDir, job.Id + ".hevc.mp4"), true);
                job.HevcUrl = $"videos/{job.Id}.hevc.mp4";
                long a = new FileInfo(mp4Work).Length, b = new FileInfo(hevcWork).Length;
                job.AddLog($"H.265 copy made in {hw.Elapsed:m\\:ss}: {b / 1048576.0:0.0} MB (the H.264 video is {a / 1048576.0:0.0} MB).");
            }
            catch (Exception ex) when (ex is not OperationCanceledException)
            {
                job.AddLog("The H.265 copy could not be made (the H.264 video is fine): " + ex.Message);
            }
        }

        // 6c. 🎬 separate layers for DaVinci Resolve: the background (H.264) and the characters on a see-through
        // layer (ProRes 4444 with alpha - DaVinci Resolve reads its transparency), straight from the renderer (not graded)
        string? layersDir = null;
        if (req.Layers && Renderer2DService.Is2D(req.Style))
        {
            if (File.Exists(Path.Combine(framesDir, "ch_00001.png")))
            {
                const string layerStep = "Making the layers for DaVinci Resolve";
                job.Update(99, layerStep);
                layersDir = Path.Combine(work, "layers");
                Directory.CreateDirectory(layersDir);
                try
                {
                    await FfmpegAsync(LayerArgs(Path.Combine(framesDir, "bg_%05d.jpg"), fps, false, Path.Combine(layersDir, "background.mp4")), work, ct);
                    await FfmpegAsync(LayerArgs(Path.Combine(framesDir, "ch_%05d.png"), fps, true, Path.Combine(layersDir, "characters.mov")), work, ct);
                    job.AddLog($"🎬 Layers made: background.mp4 ({new FileInfo(Path.Combine(layersDir, "background.mp4")).Length / 1048576.0:0.0} MB) and " +
                               $"characters.mov with transparency ({new FileInfo(Path.Combine(layersDir, "characters.mov")).Length / 1048576.0:0.0} MB).");
                }
                catch (Exception ex) when (ex is not OperationCanceledException)
                {
                    job.AddLog("The layers could not be made (the video and the editing package are fine): " + ex.Message);
                    layersDir = null;
                }
            }
            else job.AddLog("Note: no layers were drawn (all frames came from before a restart without layers) – the package has the finished picture.");
        }
        else if (req.Layers)
            job.AddLog("Note: separate layers are made by the 2D cartoon types only – this video's package has the finished picture.");

        // 7. the editing package for DaVinci Resolve (every voice and the music on their own tracks) -------
        _resolve.SaveStems(job, scenes, voices, total, Path.Combine(work, "music_bed.wav"), srtPath, fps, w, h, layersDir);

        // 7b. the scene kit: what is needed to draw one scene again later, exactly like the rest of the video
        SaveSceneKit(job, story, new RenderMeta(req.Style, req.Quality, req.Aspect, fps, w, h, totalFrames, total, eevee, cycles, req.Polish),
            fullWav, cues);

        // 8. the project record (Animation_DB): scenes + the exact version of every character / place / object used,
        // so the video can be re-rendered later with the same character identities
        var usage = RecordProject(job, story);

        // 9. quality report: frames, picture/sound sync, lip-sync, sound level, frozen / black picture, assets, identity
        await QualityStepAsync(job, story, framesDir, totalFrames, fps, cues, usage, ct);
    }

    /// <summary>
    /// Re-render one scene of a finished video: only that scene's frames are drawn again (with the changes) and put
    /// into a copy of the video. Voices, lip-sync, music, sound effects and all other scenes stay as they were.
    /// </summary>
    private async Task RunSceneAsync(VideoJob job, string work, CancellationToken ct)
    {
        var req = job.Request;
        var change = req.SceneChange!;
        var origId = req.RerenderOf ?? throw new InvalidOperationException("Which video should be changed?");
        // (a video with a warning card / ending: its story part is spliced, the cards are put round it again after)
        var origMp4 = StoryMp4(_paths.OutputDir, origId);
        bool origBookended = !string.Equals(origMp4, Path.Combine(_paths.OutputDir, origId + ".mp4"), StringComparison.OrdinalIgnoreCase);
        var kitDir = SceneRerender.KitDir(_paths.OutputDir, origId);
        if (!File.Exists(origMp4)) throw new InvalidOperationException("The original video is gone (deleted?) – its scenes cannot be changed.");
        if (!SceneRerender.HasKit(_paths.OutputDir, origId))
            throw new InvalidOperationException("This video was made before single scenes could be re-rendered – re-render the whole video instead.");

        job.Update(2, "Loading the video's scenes");
        var (story, meta, voices, cues) = SceneRerender.LoadKit(kitDir);
        var changes = SceneRerender.Apply(story, change);
        var scene = story.Scenes[change.Scene];
        job.SceneCount = story.Scenes.Count;
        job.DurationSeconds = meta.TotalSeconds;
        job.AddLog($"Scene {change.Scene + 1} of {story.Scenes.Count} is drawn again" +
                   (changes.Count > 0 ? ": " + string.Join("; ", changes) + "." : " as it was (no changes)."));
        if (change.Mouth is not null)
        {
            // 👄 the mouth shapes of this scene, set by hand: a copy of the cue file with this scene's shapes replaced
            if (cues is null) throw new InvalidOperationException("This video has no mouth-shape file – its mouth timing cannot be set by hand.");
            var edited = Path.Combine(work, "cues_edited.json");
            int shapes = MouthEdit.Replace(cues, scene.Start, scene.End, change.Mouth, edited);
            cues = edited;
            job.AddLog($"👄 Mouth timing of scene {change.Scene + 1} set by hand: {shapes} mouth shape(s). The voices are untouched.");
        }
        job.AddLog(change.Mouth is not null
            ? "Kept as they were: the voices, the music, the sound effects and every other scene (and their lip-sync)."
            : "Kept as they were: the voices, the lip-sync, the music, the sound effects and every other scene.");
        if (req.BackgroundImagePath is not null && !File.Exists(req.BackgroundImagePath))
        {
            job.AddLog("Note: the uploaded background picture is gone – the scene is drawn without it.");
            req.BackgroundImagePath = null;
        }

        // only this scene's frames (+ the dissolves into its neighbours)
        var (first, last) = SceneRerender.FrameRange(scene, meta.Fps, meta.TotalFrames);
        var frames = Enumerable.Range(first, last - first + 1).ToArray();
        var framesDir = Path.Combine(work, "frames");
        var plan = BlenderPlan(_characters, story, req, meta.Fps, meta.Width, meta.Height, meta.TotalFrames, meta.Eevee, meta.Cycles,
            voices, cues, framesDir, frames);
        var planPath = Path.Combine(work, "plan.json");
        await File.WriteAllTextAsync(planPath, JsonSerializer.Serialize(plan, new JsonSerializerOptions { WriteIndented = true }),
            new UTF8Encoding(false), ct);
        job.AddLog($"Drawing frames {first}–{last} ({frames.Length} of {meta.TotalFrames}, {frames.Length * 100.0 / meta.TotalFrames:0}% of the video).");
        job.EngineUsed = await _blender.RenderAsync(planPath, framesDir, frames.Length, job, 5, 85, ct);

        // put the new frames into a copy of the video (frame-exact; the sound is copied untouched)
        const string step = "Putting the new scene into the video";
        job.Update(86, step);
        var mp4Work = Path.Combine(work, "video.mp4");
        var args = SceneRerender.SpliceArgs(origMp4, framesDir, first, last, meta.TotalFrames, meta.Fps,
            meta.Polish ? PolishGrade(meta.Quality) : null, mp4Work);
        await FfmpegAsync(args, work, ct, line =>
        {
            if (line.StartsWith("frame=", StringComparison.Ordinal) && int.TryParse(line.AsSpan(6), out int f))
                job.Update(86 + 11 * Math.Min(f, meta.TotalFrames) / Math.Max(1, meta.TotalFrames), step, $"{f} / {meta.TotalFrames} frames");
        });

        var thumbWork = Path.Combine(work, "thumb.jpg");
        try
        {
            await FfmpegAsync(new[] { "-y", "-hide_banner", "-loglevel", "error", "-ss",
                Math.Min(1.0, meta.TotalSeconds / 2).ToString("0.0", CultureInfo.InvariantCulture),
                "-i", mp4Work, "-frames:v", "1", "-q:v", "3", thumbWork }, work, ct);
        }
        catch (Exception ex) when (ex is not OperationCanceledException)
        {
            job.AddLog("Thumbnail skipped: " + ex.Message);
        }

        var reBook = origBookended ? await AddBookendsAsync(job, req, mp4Work, work, meta.Width, meta.Height, meta.Fps, ct) : null;
        var storyCopy = Path.Combine(_paths.OutputDir, job.Id + ".story.mp4");
        if (reBook is { } rb)
        {
            File.Copy(mp4Work, storyCopy, true);
            File.Copy(rb.Mp4, Path.Combine(_paths.OutputDir, job.Id + ".mp4"), true);
            File.WriteAllText(Path.Combine(_paths.OutputDir, job.Id + ".story.json"), JsonSerializer.Serialize(new { lead = rb.Lead }));
        }
        else
        {
            File.Copy(mp4Work, Path.Combine(_paths.OutputDir, job.Id + ".mp4"), true);
        }
        job.VideoUrl = $"videos/{job.Id}.mp4";
        var origSrt = Path.Combine(_paths.OutputDir, origId + ".srt");
        if (File.Exists(origSrt))
        {
            // (the original's subtitles were moved by its warning card; when the cards could not be made again now,
            // they are moved back so they still fall on the words)
            double origLead = SrtLead(origId);
            if (reBook is null && origLead > 0) ShiftSrt(origSrt, Path.Combine(_paths.OutputDir, job.Id + ".srt"), -origLead);
            else if (reBook is { } rb2 && Math.Abs(rb2.Lead - origLead) > 1e-6)
                ShiftSrt(origSrt, Path.Combine(_paths.OutputDir, job.Id + ".srt"), rb2.Lead - origLead);
            else File.Copy(origSrt, Path.Combine(_paths.OutputDir, job.Id + ".srt"), true);
            job.SubtitleUrl = $"videos/{job.Id}.srt";
        }
        if (File.Exists(thumbWork))
        {
            File.Copy(thumbWork, Path.Combine(_paths.OutputDir, job.Id + ".jpg"), true);
            job.ThumbnailUrl = $"videos/{job.Id}.jpg";
        }
        job.AddLog("Note: no DaVinci Resolve package for a scene re-render – the original video's package has the same sound tracks.");
        if (req.Codec == "h265") job.AddLog("Note: no H.265 copy for a scene re-render (only the H.264 video).");

        // its own kit (so another scene can be changed next) + project record + quality report
        SaveSceneKit(job, story, meta, voices, cues);
        var usage = RecordProject(job, story);
        await QualityStepAsync(job, story, "", meta.TotalFrames, meta.Fps, cues, usage, ct);
    }

    private void SaveSceneKit(VideoJob job, StoryPlan story, RenderMeta meta, string? voicesWav, string? cues)
    {
        try
        {
            SceneRerender.SaveKit(SceneRerender.KitDir(_paths.OutputDir, job.Id), story, meta, voicesWav, cues);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or NotSupportedException)
        {
            job.AddLog("Scene kit not saved (single scenes of this video cannot be re-rendered): " + ex.Message);
        }
    }

    private async Task QualityStepAsync(VideoJob job, StoryPlan story, string framesDir, int totalFrames, int fps, string? cues,
        List<(int, string, int)> usage, CancellationToken ct)
    {
        job.Update(99, "Checking the quality of the video");
        try
        {
            // (the story itself is checked - without the warning card and the ending, so its times match the scenes)
            var qc = await _quality.RunAsync(new QcInput(job, story, StoryMp4(_paths.OutputDir, job.Id), framesDir,
                totalFrames, fps, cues, usage), ct);
            var json = JsonSerializer.Serialize(qc, new JsonSerializerOptions { PropertyNamingPolicy = JsonNamingPolicy.CamelCase });
            try { _library.SaveQc(job.Id, json); }
            catch (Exception ex) { job.AddLog("Quality report not saved in the database: " + ex.Message); }
            await File.WriteAllTextAsync(Path.Combine(_paths.OutputDir, job.Id + ".qc.json"), json, ct);
            job.QcOverall = qc.Overall;
            job.QcSummary = QualityService.Summary(qc);
            job.AddLog(job.QcSummary);
            foreach (var c in qc.Checks.Where(c => c.Status != "pass"))
                job.AddLog($"   {(c.Status == "fail" ? "❌" : "⚠")} {c.Name}: {c.Detail}");
        }
        catch (Exception ex) when (ex is not OperationCanceledException)
        {
            job.AddLog("Quality check skipped: " + ex.Message);
        }
    }

    private List<(int, string, int)> RecordProject(VideoJob job, StoryPlan story)
    {
        var usage = new List<(int, string, int)>();
        try
        {
            var req = job.Request;
            var rows = new List<ProjectScene>();
            var versions = new Dictionary<string, int?>();
            int? Ver(string assetId)
            {
                if (!versions.TryGetValue(assetId, out var v)) versions[assetId] = v = _library.CurrentVersion(assetId);
                return v;
            }
            foreach (var s in story.Scenes)
            {
                rows.Add(new ProjectScene(s.Index, s.Background, s.Time, JsonSerializer.Serialize(new
                {
                    cast = s.Cast.Select(c => new { c.Id, c.Action }),
                    props = s.Props.Select(p => p.Name),
                    lines = s.Lines.Select(l => new { speaker = l.SpeakerName, l.Text, l.Start, l.End }),
                })));
                foreach (var c in s.Cast)
                {
                    // a pinned (re-rendered) character used its pinned version, the others today's version
                    var v = req.PinnedCharacters.TryGetValue(c.Id, out var pin) ? pin.Version : Ver("char:" + c.Id);
                    if (v is not null) usage.Add((s.Index, "char:" + c.Id, v.Value));
                }
                // your imported places / objects: the version this video used (saved with the request)
                int? ImportVer(string? id) => id is null ? null
                    : req.Imports.Values.FirstOrDefault(a => a.Id == id)?.Version ?? Ver(id);
                if (s.BackgroundAsset is not null)
                {
                    if (ImportVer(s.BackgroundAsset) is { } iv) usage.Add((s.Index, s.BackgroundAsset, iv));
                }
                else if (Ver("env:" + s.Background) is { } bv) usage.Add((s.Index, "env:" + s.Background, bv));
                foreach (var p in s.Props)
                {
                    var pid = p.AssetId ?? "prop:" + p.Name;
                    if ((p.AssetId is not null ? ImportVer(p.AssetId) : Ver(pid)) is { } pv) usage.Add((s.Index, pid, pv));
                }
            }
            if (req.MusicAsset is not null && ImportVerAll(req.MusicAsset) is { } mv) usage.Add((0, req.MusicAsset, mv));
            int? ImportVerAll(string id) => req.Imports.Values.FirstOrDefault(a => a.Id == id)?.Version ?? Ver(id);
            // one row per scene and asset (two trees in a scene are one use of "tree")
            usage = usage.GroupBy(u => (u.Item1, u.Item2)).Select(g => g.First()).ToList();
            _library.RecordProject(job.Id, req.Title, req.Language, req.Style, req.Script, rows, usage);
            var chars = usage.Where(u => u.Item2.StartsWith("char:", StringComparison.Ordinal)).Select(u => u.Item2).Distinct().Count();
            job.AddLog($"🗂 Saved as a project: {rows.Count} scene(s), {chars} character(s) with their exact versions" +
                       (req.PinnedCharacters.Count > 0 ? " (same character versions as the original video)." : "."));
        }
        catch (Exception ex)
        {
            job.AddLog("Project record skipped: " + ex.Message);
        }
        return usage;
    }

    /// <summary>
    /// <summary>the mood of a scene's background score: tense / sad / happy, else by the time of day</summary>
    /// <summary>
    /// 🎵 The music of a scene for the look of the video. The night-story look keeps its quiet drone-and-flute bed;
    /// the bright cartoon looks (comic, folk tale) get composed tunes with rhythm that follow the story: a chase or
    /// fight → fast, a palace → stately court music, anger / fear / sneaking → tiptoe music, sad stays sad, anything
    /// else → a playful tune. Dancing and celebrating get the playful tune in every look.
    /// </summary>
    /// <summary>the moods the form offers for the studio's music (auto = by scene, off = none)</summary>
    public static readonly string[] ScoreMoods = { "auto", "playful", "happy", "royal", "chase", "sneaky", "day", "evening", "night", "sad", "tense", "rhyme", "off" };

    /// <summary>the music of a scene: the mood you chose for the whole video, or (auto) the one its story asks for</summary>
    /// <summary>🎼 The music of every scene, held steady: a moment of a few seconds ("He walked home," - the story is cut
    /// into short moments) keeps the music of the scene before it (the first one: of the next longer scene). Scored
    /// each for itself, three moments of 3.5 s got three pieces of music in ten seconds.</summary>
    public static string[] SteadyMoods(IReadOnlyList<Scene> scenes, string? style, string? choice)
    {
        var raw = scenes.Select(s => SceneMood(s, style, choice)).ToArray();
        // (a scene whose music was chosen by hand keeps it, however short the scene is)
        bool Short(int i) => scenes[i].End - scenes[i].Start < 8.0 && scenes[i].Score.Length == 0;
        for (int i = 0; i < raw.Length; i++)
        {
            if (!Short(i)) continue;
            if (i > 0) raw[i] = raw[i - 1];
            else if (Enumerable.Range(1, raw.Length - 1).Where(k => !Short(k)).Select(k => (int?)k).FirstOrDefault() is { } next) raw[i] = raw[next];
        }
        return raw;
    }

    public static string SceneMood(Scene s, string? style, string? choice) =>
        // (🎶 a rhyme scene has its own tune, whatever mood the rest of the video has)
        // (🎼 the music chosen on the scene's own card comes first: "[score=sad]")
        s.Score.Length > 0 && s.Score is not ("auto" or "off") && ScoreMoods.Contains(s.Score) ? s.Score
        : s.Rhyme ? "rhyme" : !string.IsNullOrEmpty(choice) && choice is not ("auto" or "off") && ScoreMoods.Contains(choice) ? choice : SceneMood(s, style);

    public static string SceneMood(Scene s, string? style)
    {
        var mood = SceneMood(s);
        var acts = s.Cast.Select(c => (c.Action ?? "").ToLowerInvariant()).Concat(s.Lines.Select(l => (l.Action ?? "").ToLowerInvariant())).ToHashSet();
        // the composed tunes (court music, playful, chase …) belong to the bright looks - and to the story look's
        // daytime scenes too: its quiet drone bed is night-story music, and under a palace comedy it was "tense"
        // because the minister is angry, and too soft to be heard at all
        var time0 = (s.Time ?? "day").ToLowerInvariant();
        var bg0 = (s.Background ?? "").ToLowerInvariant();
        bool bright = style is "comic2d" or "folktale2d"
                      || (style == "bangla2d" && time0 is "day" or "evening" && bg0 is not ("haunted" or "abandoned" or "night"));
        if (!bright) return acts.Overlaps(new[] { "dance", "celebrate" }) && mood == "happy" ? "playful" : mood;
        if (mood == "sad" || mood == "night") return mood;
        if (acts.Overlaps(new[] { "fight", "chase", "run" })) return "chase";
        // (a palace keeps its court music also when somebody there is angry)
        if ((s.Background ?? "").ToLowerInvariant() == "palace") return "royal";
        if (mood == "tense") return "sneaky";
        return "playful";
    }

    public static string SceneMood(Scene s)
    {
        var acts = s.Cast.Select(c => (c.Action ?? "").ToLowerInvariant()).Concat(s.Lines.Select(l => (l.Action ?? "").ToLowerInvariant())).ToHashSet();
        var tones = s.Lines.Select(l => (l.Tone ?? "").ToLowerInvariant()).ToHashSet();
        var time = (s.Time ?? "day").ToLowerInvariant();
        var bg = (s.Background ?? "").ToLowerInvariant();
        if (acts.Overlaps(new[] { "fight", "scared", "chase", "angry" }) || tones.Overlaps(new[] { "angry", "shout", "scared" }) ||
            time == "spooky" || bg is "haunted" or "abandoned")
            return "tense";
        if (acts.Overlaps(new[] { "cry", "sad" }) || tones.Contains("sad")) return "sad";
        if (acts.Overlaps(new[] { "laugh", "celebrate", "dance", "jump" }) || tones.Overlaps(new[] { "happy", "excited" })) return "happy";
        return time switch { "night" => "night", "evening" => "evening", _ => "day" };
    }

    /// Finds the beat of the song, gives every [music] scene its beat times, and mixes the song with the voices.
    /// "dance" mode: the song plays only in [music] scenes (continuing from scene to scene).
    /// "background" mode (or no [music] scene): quietly under the whole video, loud in [music] scenes.
    /// The song always gets quieter while someone speaks (ducking).
    /// </summary>
    private async Task<string> PrepareMusicAsync(VideoRequest req, List<Scene> scenes, string voiceWav, double total, string work,
        VideoJob job, CancellationToken ct)
    {
        var small = Path.Combine(work, "music_11k.wav");
        await FfmpegAsync(new[] { "-y", "-hide_banner", "-loglevel", "error", "-i", req.MusicPath!, "-ac", "1", "-ar", "11025",
            "-c:a", "pcm_s16le", "-map_metadata", "-1", small }, work, ct);
        var beats = MusicService.Analyze(small);
        if (beats.Length < 1) throw new InvalidOperationException("The music file is empty or could not be read.");
        job.AddLog($"Music: {beats.Length:0} s long, about {beats.Bpm:0} beats per minute.");

        var musicScenes = scenes.Where(s => s.Music).ToList();
        bool background = req.MusicMode == "background" || musicScenes.Count == 0;
        double start = Math.Clamp(req.MusicStart, 0, Math.Max(0, beats.Length - 1));
        double vol = Math.Clamp(req.MusicVolume, 5, 100) / 100.0;

        // where in the song each [music] scene starts
        var songAt = new Dictionary<Scene, double>();
        double cursor = start;
        foreach (var s in musicScenes)
        {
            songAt[s] = background ? start + s.Start : cursor;
            cursor += s.End - s.Start;
        }
        // beat times of the song → video times (the song repeats if it is too short)
        foreach (var s in musicScenes)
        {
            double s0 = songAt[s];
            double v = s.Start;
            while (v < s.End)
            {
                double songT = (s0 + (v - s.Start)) % beats.Length;
                double next = beats.Times.FirstOrDefault(b => b >= songT - 0.001, -1);
                double nextV = next < 0 ? v + (beats.Length - songT) : v + (next - songT);
                if (next >= 0 && nextV < s.End) s.Beats.Add(Math.Round(nextV, 3));
                v = nextV + 0.01;
            }
        }

        var ci = CultureInfo.InvariantCulture;
        string F(double x) => x.ToString("0.###", ci);
        var graph = new StringBuilder();
        if (background)
        {
            var loud = musicScenes.Count == 0 ? "0" : string.Join("+", musicScenes.Select(s => $"between(t\\,{F(s.Start)}\\,{F(s.End)})"));
            graph.Append($"[1:a]aformat=channel_layouts=stereo:sample_rates=44100,atrim=start={F(start)}:duration={F(total)},asetpts=PTS-STARTPTS,");
            graph.Append($"volume='{F(vol)}*if({loud}\\,1\\,0.22)':eval=frame,afade=t=out:st={F(Math.Max(0, total - 1.5))}:d=1.5[m];");
        }
        else
        {
            int i = 0;
            foreach (var s in musicScenes)
            {
                double len = s.End - s.Start, from = songAt[s] % beats.Length;
                graph.Append($"[1:a]aformat=channel_layouts=stereo:sample_rates=44100,atrim=start={F(from)}:duration={F(len)},asetpts=PTS-STARTPTS,");
                graph.Append($"afade=t=in:d=0.4,afade=t=out:st={F(Math.Max(0, len - 0.7))}:d=0.7,volume={F(vol)},");
                graph.Append($"adelay={(int)(s.Start * 1000)}:all=1[s{i}];");
                i++;
            }
            graph.Append(string.Concat(Enumerable.Range(0, i).Select(k => $"[s{k}]")));
            graph.Append($"amix=inputs={i}:normalize=0:duration=longest,apad,atrim=duration={F(total)}[m];");
        }
        graph.Append("[0:a]aformat=channel_layouts=stereo:sample_rates=44100,asplit=2[v1][v2];");
        graph.Append("[m]asplit=2[mA][mB];");   // [mB]: the song alone, for the DaVinci Resolve package
        graph.Append("[mA][v2]sidechaincompress=threshold=0.02:ratio=5:attack=30:release=400[duck];");
        graph.Append("[v1][duck]amix=inputs=2:normalize=0:duration=first,alimiter=limit=0.95[out]");

        var mixed = Path.Combine(work, "soundtrack.wav");
        var args = new List<string> { "-y", "-hide_banner", "-loglevel", "error", "-i", voiceWav };
        if (background) args.AddRange(new[] { "-stream_loop", "-1" });
        args.AddRange(new[] { "-i", req.MusicPath!, "-filter_complex", graph.ToString(), "-map", "[out]", "-c:a", "pcm_s16le", mixed,
            "-map", "[mB]", "-c:a", "pcm_s16le", Path.Combine(work, "music_bed.wav") });
        await FfmpegAsync(args, work, ct);
        job.AddLog(background
            ? $"Music plays under the whole video{(musicScenes.Count > 0 ? $", loud in {musicScenes.Count} dance scene(s)" : "")}."
            : $"Music plays in {musicScenes.Count} dance scene(s) with {musicScenes.Sum(s => s.Beats.Count)} dance beats.");
        return mixed;
    }

    /// <summary>The painted picture of a place (no characters) that the 2D renderer keeps in App_Data/cache/places:
    /// the newest one of this place and time of day, or null (a 3D type, or the cache was cleared).</summary>
    private static string? PaintedPlace(string work, string background, string time)
    {
        try
        {
            var dir = Path.Combine(Path.GetFullPath(Path.Combine(work, "..", "..")), "cache", "places");
            if (!Directory.Exists(dir)) return null;
            var stem = new string(background.ToLowerInvariant().Where(c => c is >= 'a' and <= 'z' or >= '0' and <= '9').Take(20).ToArray());
            if (stem.Length == 0) return null;
            return Directory.EnumerateFiles(dir, $"{stem}-{time}-*.back.png").OrderByDescending(File.GetLastWriteTimeUtc).FirstOrDefault();
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or ArgumentException) { return null; }
    }

    // ===================================================================== 🔍 the AI look-over (Services/AiReview.cs)

    /// <summary>
    /// 🔍 Shows one picture of every scene to the AI saved in ⚙ Settings. <paramref name="drawnFrames"/> null = before
    /// drawing: small test pictures are drawn, and what the AI finds wrong with a place / time of day / thing the
    /// computer chose is put right in <paramref name="story"/>. With the frames folder = after drawing: the finished
    /// frames are shown and the findings only written down. Never stops the video: no key, no internet, a used-up
    /// daily allowance or an answer that cannot be read are noted in the log and the video goes on.
    /// </summary>
    private async Task AiLookOverAsync(VideoJob job, VideoRequest req, StoryPlan story, int fps, int w, int h, int totalFrames, int eevee,
        int cycles, string? fullWav, string? cues, string work, string? drawnFrames, CancellationToken ct)
    {
        if (!AiReview.Enabled || story.Scenes.Count == 0 || _tools.Python is null) return;
        bool after = drawnFrames is not null;
        try
        {
            job.Update(after ? 92 : 27, after ? "AI look-over of the finished pictures" : "AI look-over: one picture of every scene, before drawing");
            var pick = AiReview.Pick(story.Scenes.Count);
            var frameOf = pick.ToDictionary(i => i, i => Math.Clamp((int)Math.Round(AiReview.MomentOf(story.Scenes[i]) * fps) + 1, 1, totalFrames));
            var dir = Path.Combine(work, after ? "aireview-after" : "aireview-before");
            if (Directory.Exists(dir)) Directory.Delete(dir, true);
            Directory.CreateDirectory(dir);
            var env = new Dictionary<string, string> { ["PYTHONPATH"] = _paths.PyLibDir, ["PYTHONNOUSERSITE"] = "1", ["PYTHONIOENCODING"] = "utf-8" };
            var stills = drawnFrames ?? Path.Combine(dir, "stills");
            if (!after)
            {
                Directory.CreateDirectory(stills);
                int pw = 640, ph = Math.Max(2, (int)Math.Round(640.0 * h / Math.Max(1, w) / 2) * 2);
                var proof = BlenderPlan(_characters, story, req, fps, pw, ph, totalFrames, eevee, cycles, fullWav, cues, stills,
                    frameOf.Values.Distinct().OrderBy(f => f).ToArray());
                var proofPath = Path.Combine(dir, "plan.json");
                await File.WriteAllTextAsync(proofPath, JsonSerializer.Serialize(proof), new UTF8Encoding(false), ct);
                var r = await _run.RunAsync(_tools.Python!, new[] { "-u", _paths.Renderer2DScript, proofPath, "1" }, dir, null,
                    TimeSpan.FromMinutes(10), ct, env);
                if (r.ExitCode != 0) throw new InvalidOperationException("the test pictures could not be drawn: " + ToolRunner.LastLines(r.OutputTail, 3));
            }
            var shown = pick.Where(i => File.Exists(Path.Combine(stills, $"frame_{frameOf[i]:00000}.png"))).ToList();
            if (shown.Count == 0) throw new InvalidOperationException("no pictures to show");
            var sheetScript = Path.Combine(Path.GetDirectoryName(_paths.Renderer2DScript)!, "proof_sheet.py");
            var findings = new List<AiReview.Finding>();
            var answers = new List<string>();          // (kept as they came, in the review file: to see what the AI really said)
            int asked = 0;
            for (int at = 0; at < shown.Count; at += AiReview.PerSheet)
            {
                ct.ThrowIfCancellationRequested();
                var part = shown.Skip(at).Take(AiReview.PerSheet).ToList();
                var sheet = Path.Combine(dir, $"sheet{at / AiReview.PerSheet + 1}.jpg");
                var args = new List<string> { "-s", sheetScript, sheet };
                args.AddRange(part.Select(i => Path.Combine(stills, $"frame_{frameOf[i]:00000}.png")));
                var sr = await _run.RunAsync(_tools.Python!, args, dir, null, TimeSpan.FromMinutes(2), ct, env);
                if (sr.ExitCode != 0 || !File.Exists(sheet)) throw new InvalidOperationException("the picture sheet could not be made: " + ToolRunner.LastLines(sr.OutputTail, 2));
                var answer = await PictureAi.AskAboutPicture(AiReview.Question(story, part, after), sheet);
                if (answer is null)
                {
                    // (a refused key or a used-up daily allowance: asking again for the next sheet would fail the same way)
                    job.AddLog($"🔍 AI look-over: {PictureAi.ProviderName} gave no answer ({PictureAi.LastError}) – " +
                               (findings.Count > 0 ? "the scenes already checked are used." : "the video goes on without it."));
                    break;
                }
                asked += part.Count;
                answers.Add(answer);
                var read = AiReview.Parse(answer, part);
                if (read.Count == 0) job.AddLog("🔍 AI look-over: an answer could not be read (it is kept in the review file beside the log).");
                findings.AddRange(read);
            }
            if (asked == 0) return;
            int good = findings.Count(f => f.Ok);
            var notes = AiReview.Notes(story, findings);
            if (!after)
            {
                var changed = AiReview.Apply(story, findings);
                job.AddLog($"🔍 AI look-over before drawing ({PictureAi.ProviderName}, {PictureAi.Model}): {asked} scene(s) shown, {good} of {findings.Count} answered fine" +
                           (changed.Count > 0 ? $", {changed.Count} thing(s) put right in the plan:" : ", nothing to change in the plan."));
                foreach (var c in changed) job.AddLog("   🔧 " + c);
            }
            else
            {
                job.AddLog($"🔍 AI look-over of the finished pictures ({PictureAi.ProviderName}, {PictureAi.Model}): {asked} scene(s) shown, {good} of {findings.Count} answered fine" +
                           (notes.Count > 0 ? $", {notes.Count} with a remark:" : " – no remarks."));
            }
            foreach (var n in notes) job.AddLog((after ? "   👁 " : "   ✏ to draw better – ") + n);
            if (GenerationLog.PathOf(job.Id) is { } logFile)
                await File.WriteAllTextAsync(Path.ChangeExtension(logFile, after ? ".aireview-after.json" : ".aireview-before.json"),
                    JsonSerializer.Serialize(new { video = job.Id, provider = PictureAi.ProviderName, model = PictureAi.Model, when = DateTime.UtcNow, findings, answers },
                        new JsonSerializerOptions { WriteIndented = true, PropertyNamingPolicy = JsonNamingPolicy.CamelCase,
                            Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping }), new UTF8Encoding(false), ct);
        }
        catch (Exception ex) when (ex is not OperationCanceledException)
        {
            job.AddLog("🔍 AI look-over skipped: " + ex.Message);
        }
    }

    // ===================================================================== ⚠ warning card + 🌅 ending (bookends)

    /// <summary>The story part of a published video: <c>&lt;id&gt;.story.mp4</c> when the video has a warning card /
    /// ending round it, else <c>&lt;id&gt;.mp4</c>. Everything that works with the story's own times (quality check,
    /// re-rendering one scene, the DaVinci Resolve timeline) uses this one.</summary>
    public static string StoryMp4(string outputDir, string id)
    {
        var story = Path.Combine(outputDir, id + ".story.mp4");
        return File.Exists(story) ? story : Path.Combine(outputDir, id + ".mp4");
    }

    /// <summary>How many seconds the warning card puts before the story in the published video (0 = none).</summary>
    private double SrtLead(string id) => StoryLead(_paths.OutputDir, id);

    /// <summary>How many seconds the warning card puts before the story in the published video (0 = none). Whatever
    /// works on the published video with the story's own scene times adds this.</summary>
    public static double StoryLead(string outputDir, string id)
    {
        try
        {
            var f = Path.Combine(outputDir, id + ".story.json");
            if (!File.Exists(f)) return 0;
            using var doc = JsonDocument.Parse(File.ReadAllText(f));
            return doc.RootElement.TryGetProperty("lead", out var l) ? l.GetDouble() : 0;
        }
        catch (Exception ex) when (ex is IOException or JsonException) { return 0; }
    }

    /// <summary>The texts of the warning card and the ending in the video's language.</summary>
    public static (string Title, string Text, string Thanks) BookendTexts(string language) =>
        language.StartsWith("bn", StringComparison.OrdinalIgnoreCase)
        ? ("সংবিধিবদ্ধ সতর্কীকরণ",
           "এই গল্পে দেখানো সমস্ত চরিত্র, স্থান ও বিষয়বস্তু কাল্পনিক। মৃত বা জীবিত কোনো ব্যক্তি বা ধর্মের সাথে এই গল্পের কোনো মিল নেই। " +
           "স্থান, কাল, পাত্র বা কোনো ঘটনার সাথে মিল পেলে তা সম্পূর্ণ কাকতালীয়। এই গল্পের বিষয়বস্তু প্রাপ্তবয়স্কদের জন্য।",
           "দেখার জন্য ধন্যবাদ")
        : language.StartsWith("hi", StringComparison.OrdinalIgnoreCase)
        ? ("वैधानिक चेतावनी",
           "इस कहानी के सभी पात्र, स्थान और घटनाएँ काल्पनिक हैं। किसी जीवित या मृत व्यक्ति या धर्म से इस कहानी का कोई संबंध नहीं है। " +
           "किसी स्थान, समय या घटना से समानता केवल संयोग है। यह कहानी वयस्कों के लिए है।",
           "देखने के लिए धन्यवाद")
        : ("Statutory warning",
           "All characters, places and events in this story are imaginary. Any resemblance to a living or dead person, religion " +
           "or real event is purely coincidental. This story is meant for adults.",
           "Thanks for watching");

    /// <summary>Whether this video gets the warning card / the ending: "on", "off", or "auto" = only for a horror or
    /// ghost story (as the night-story references; the folk tales and the comic cartoons have neither).</summary>
    public static (bool Intro, bool Outro) WantsBookends(VideoRequest req)
    {
        bool scary = false;
        if (req.Disclaimer == "auto" || req.Outro == "auto")
        {
            try { scary = StoryMind.Of(req.Script).Kind is "horror" or "ghostlore"; }
            catch (Exception) { scary = false; }
        }
        return (req.Disclaimer == "on" || (req.Disclaimer == "auto" && scary),
                req.Outro == "on" || (req.Outro == "auto" && scary));
    }

    /// <summary>
    /// ⚠ / 🌅 Makes the warning card and the ending (Renderer2D/bookends.py) and joins them round the story video.
    /// Returns the joined MP4 and how long the card before the story is, or null (none wanted, or they could not be
    /// made - the story video is then published as it is).
    /// </summary>
    private async Task<(string Mp4, double Lead)?> AddBookendsAsync(VideoJob job, VideoRequest req, string storyMp4, string work,
        int w, int h, int fps, CancellationToken ct)
    {
        var (intro, outro) = WantsBookends(req);
        if (!intro && !outro) return null;
        if (_tools.Python is null || _tools.Ffmpeg is null)
        {
            job.AddLog("Warning card / ending skipped: Python or ffmpeg is missing.");
            return null;
        }
        try
        {
            job.Update(99, "Adding the warning card and the ending");
            var dir = Path.Combine(work, "bookends");
            Directory.CreateDirectory(dir);
            var fontDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows), "Fonts");
            string? Font(params string[] names) => names.Select(n => Path.Combine(fontDir, n)).FirstOrDefault(File.Exists);
            var font = Font("Nirmala.ttc", "Nirmala.ttf", "vrinda.ttf", "mangal.ttf", "arial.ttf");
            var fontBold = Font("NirmalaB.ttf", "Nirmala.ttc", "arialbd.ttf") ?? font;
            if (font is null)
            {
                job.AddLog("Warning card / ending skipped: no Bengali / Hindi font (Nirmala UI) found in the Windows Fonts folder.");
                return null;
            }
            var (title, text, thanks) = BookendTexts(req.Language);
            if (!string.IsNullOrWhiteSpace(req.DisclaimerText)) text = req.DisclaimerText.Trim();
            var script = Path.Combine(Path.GetDirectoryName(_paths.Renderer2DScript)!, "bookends.py");
            const double secs = 6.0;
            var files = new List<string>();
            double lead = 0;
            foreach (var kind in new[] { "intro", "outro" })
            {
                if (kind == "intro" ? !intro : !outro) continue;
                var outFile = Path.Combine(dir, kind + ".mp4");
                var jobJson = Path.Combine(dir, kind + ".json");
                await File.WriteAllTextAsync(jobJson, JsonSerializer.Serialize(new
                {
                    ffmpeg = _tools.Ffmpeg, font, fontBold, w, h, fps, kind, seconds = secs, @out = outFile,
                    title, text, thanks, name = req.ChannelName, logo = req.ChannelLogoPath ?? "",
                }), new UTF8Encoding(false), ct);
                var r = await _run.RunAsync(_tools.Python!, new[] { "-s", script, jobJson }, dir, null, TimeSpan.FromMinutes(5), ct,
                    new Dictionary<string, string> { ["PYTHONPATH"] = _paths.PyLibDir, ["PYTHONNOUSERSITE"] = "1" });
                if (r.ExitCode != 0 || !File.Exists(outFile))
                    throw new InvalidOperationException(ToolRunner.LastLines(r.OutputTail, 3));
                if (kind == "intro") { files.Add(outFile); lead = secs; }
                else { files.Add(storyMp4); files.Add(outFile); }
            }
            if (!files.Contains(storyMp4)) files.Add(storyMp4);
            // (all parts are brought to one size, frame rate and sound format, then joined in one encode)
            var args = new List<string> { "-y", "-hide_banner", "-loglevel", "error" };
            foreach (var f in files) { args.Add("-i"); args.Add(f); }
            var g = new StringBuilder();
            for (int i = 0; i < files.Count; i++)
                g.Append($"[{i}:v]scale={w}:{h},setsar=1,fps={fps},format=yuv420p[v{i}];[{i}:a]aresample=48000,aformat=channel_layouts=stereo[a{i}];");
            for (int i = 0; i < files.Count; i++) g.Append($"[v{i}][a{i}]");
            g.Append($"concat=n={files.Count}:v=1:a=1[v][a]");
            var final = Path.Combine(dir, "final.mp4");
            args.AddRange(new[] { "-filter_complex", g.ToString(), "-map", "[v]", "-map", "[a]",
                "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
                "-movflags", "+faststart", final });
            await FfmpegAsync(args, work, ct);
            job.AddLog((intro ? "⚠ Warning card at the start (6 s)" : "") + (intro && outro ? " and " : "") +
                       (outro ? "🌅 sunset ending with your channel" + (req.ChannelLogoPath is null ? "'s name" : "'s logo") + " (6 s)" : "") +
                       " added, as in the night-story references.");
            if (req.Codec == "h265") job.AddLog("Note: the H.265 copy is the story without the warning card and the ending.");
            return (final, lead);
        }
        catch (Exception ex) when (ex is not OperationCanceledException)
        {
            job.AddLog("Warning card / ending skipped: " + ex.Message);
            return null;
        }
    }

    /// <summary>Publishes the video (with its warning card / ending when made) and its subtitles (moved later by the
    /// warning card's length, so they still fall on the words). The story alone is kept as &lt;id&gt;.story.mp4.</summary>
    private void PublishWithBookends(string id, string storyMp4, string srtPath, (string Mp4, double Lead)? bookends)
    {
        var outMp4 = Path.Combine(_paths.OutputDir, id + ".mp4");
        var storyCopy = Path.Combine(_paths.OutputDir, id + ".story.mp4");
        var storyJson = Path.Combine(_paths.OutputDir, id + ".story.json");
        if (bookends is { } b)
        {
            File.Copy(storyMp4, storyCopy, true);
            File.Copy(b.Mp4, outMp4, true);
            File.WriteAllText(storyJson, JsonSerializer.Serialize(new { lead = b.Lead }));
            ShiftSrt(srtPath, Path.Combine(_paths.OutputDir, id + ".srt"), b.Lead);
        }
        else
        {
            if (File.Exists(storyCopy)) File.Delete(storyCopy);
            if (File.Exists(storyJson)) File.Delete(storyJson);
            File.Copy(storyMp4, outMp4, true);
            File.Copy(srtPath, Path.Combine(_paths.OutputDir, id + ".srt"), true);
        }
    }

    /// <summary>Copies an SRT file with every time moved by <paramref name="seconds"/> (never below 0).</summary>
    public static void ShiftSrt(string from, string to, double seconds)
    {
        var text = File.ReadAllText(from);
        var moved = Math.Abs(seconds) < 1e-6 ? text : Regex.Replace(text, @"(\d{2}):(\d{2}):(\d{2}),(\d{3})", m =>
        {
            double t = int.Parse(m.Groups[1].Value) * 3600 + int.Parse(m.Groups[2].Value) * 60 + int.Parse(m.Groups[3].Value)
                       + int.Parse(m.Groups[4].Value) / 1000.0 + seconds;
            var ts = TimeSpan.FromMilliseconds(Math.Max(0, Math.Round(t * 1000)));
            return $"{(int)ts.TotalHours:00}:{ts.Minutes:00}:{ts.Seconds:00},{ts.Milliseconds:000}";
        });
        File.WriteAllText(to, moved, new UTF8Encoding(false));
    }

    private async Task FfmpegAsync(IEnumerable<string> args, string work, CancellationToken ct, Action<string>? onLine = null)
    {
        var ffmpeg = _tools.Ffmpeg ?? throw new ToolMissingException("ffmpeg");
        var r = await _run.RunAsync(ffmpeg, args, work, onLine, TimeSpan.FromMinutes(60), ct);
        if (r.ExitCode != 0)
            throw new InvalidOperationException("ffmpeg failed: " + ToolRunner.LastLines(r.OutputTail, 4));
    }

    /// <summary>The picture part of the ✨ finishing touch (also given to re-drawn scene frames, so they match).</summary>
    public static string PolishGrade(string quality) => quality == "cinema"
        // 🌟 Cinema: a film grade – slightly warm highlights / cool shadows, soft dark corners, fine grain
        ? "eq=contrast=1.05:saturation=1.06,colorbalance=rs=-0.03:bs=0.03:rh=0.04:bh=-0.03," +
          "unsharp=5:5:0.35:5:5:0,vignette=PI/6,noise=alls=3:allf=t,format=yuv420p"
        // (+3 % colour only: the renderer grades each scene by its time of day to match the reference; +10 % on top
        // pushed the colours past it)
        : "eq=contrast=1.05:saturation=1.04,unsharp=3:3:0.28:3:3:0,format=yuv420p";   // (3x3, light: the 5x5 at 0.45 left a pale fringe - "lines" - round every figure)

    /// <summary>Scene borders lie in the middle of the pause between the last line of one scene and the first of the next.</summary>
    public static void SetSceneTimes(List<Scene> scenes, double total)
    {
        for (int i = 0; i < scenes.Count; i++)
        {
            scenes[i].Start = i == 0 ? 0 : (scenes[i - 1].SpeechEnd + scenes[i].SpeechStart) / 2;
            scenes[i].End = i == scenes.Count - 1 ? total : (scenes[i].SpeechEnd + scenes[i + 1].SpeechStart) / 2;
        }
    }

    /// <summary>
    /// ✨ Gallery: every character the computer designed for this story ("Ramu" the poor farmer, "Sultan" the king) is
    /// saved to My characters / the asset library under its name the first time a video uses it. The next video that
    /// names it finds it there and draws the same person - made once, used afterwards, like a cache. Nothing is ever
    /// overwritten: a name that is already in the library is left alone, and deleting is done by hand on the
    /// Characters page.
    /// </summary>
    /// <summary>How many missing characters one video may have designed by the AI (each is one question to the AI
    /// service; a free key allows only a few questions a day). The others are designed by the studio's rules.</summary>
    public const int MaxAiCharactersPerVideo = 4;

    /// <summary>
    /// 🤖 Characters the story names that are not in the library, designed with the AI - only while an AI key is saved
    /// (PictureAi.AssetsEnabled). The AI chooses body, clothes, hair, colours and what they carry from the studio's own
    /// parts, reading what the story says about that person; the studio draws and animates them. Each one is saved in
    /// My characters at once, so the next story finds it there. True: at least one was saved (read the story again).
    /// </summary>
    private async Task<bool> DesignMissingWithAiAsync(VideoJob job, VideoRequest req, StoryPlan story, CancellationToken ct)
    {
        if (!PictureAi.AssetsEnabled) return false;
        var made = new List<string>();
        try
        {
            var have = _characters.All().Select(c => CharacterStore.Normalize(c.Name)).ToHashSet();
            var missing = story.Characters
                .Where(kv => !kv.Value.Builtin && kv.Key.Length == 7 && kv.Key[0] == 'x' && kv.Key.Skip(1).All(char.IsDigit))
                .Select(kv => kv.Value)
                .Where(c => StoryToScenes.RoleKeyFor(c.Name) is null && !ScenePlanner.IsNarrator(c.Name) && !have.Contains(CharacterStore.Normalize(c.Name)))
                .Take(MaxAiCharactersPerVideo).ToList();
            if (missing.Count == 0) return false;
            job.Update(2, "Designing the story's new characters with the AI", string.Join(", ", missing.Select(c => c.Name)));
            // what the story says about each: the sentences that name them (never the title or anything else)
            var sentences = System.Text.RegularExpressions.Regex.Split(
                System.Text.RegularExpressions.Regex.Replace(req.Script ?? "", @"\[[^\]]*\]|\{[^}]*\}", " "), @"(?<=[।॥.!?])\s+|\n+");
            foreach (var c in missing)
            {
                ct.ThrowIfCancellationRequested();
                var said = string.Join(" ", sentences.Where(s => s.Contains(c.Name, StringComparison.OrdinalIgnoreCase)).Take(6));
                if (said.Length > 700) said = said[..700];
                var body = Catalog.PeopleBases.Concat(Catalog.AnimalBases).Concat(Catalog.BirdBases).FirstOrDefault(o => o.Id == c.Base)?.Label ?? c.Base;
                var design = await PictureAi.DesignAssetAsync(
                    $"Type: character\nName: {c.Name}\nA character of a story set in a Bengal village around 1960. " +
                    $"The story reader takes it for: {body}." + (said.Length > 0 ? $"\nWhat the story says about them: {said}" : ""), "");
                if (design?.Character is not { } ch)
                {
                    job.AddLog($"🤖 The AI did not design “{c.Name}” ({PictureAi.LastError ?? "no answer"}) – the studio's own rules design the new characters of this story.");
                    break;      // (busy or out of its daily allowance: not asked again for the others)
                }
                ch.Id = "";
                ch.Name = c.Name;
                ch.Proportion = "realistic";
                ch.Description = $"🤖 Designed with the AI for the story “{req.Title}” on {DateTime.Now:d MMM yyyy}" +
                                 (design.Summary.Length > 0 ? ": " + design.Summary : ".") + " Change or delete it on the Characters page.";
                try { _characters.Save(ch); made.Add(c.Name); }
                catch (ArgumentException) { /* a name the library cannot take: the rules design it for this video */ }
            }
            if (made.Count > 0)
            {
                _library.SyncCharacters(_characters);
                job.AddLog($"🤖 {made.Count} character(s) the library did not have were designed with the AI and saved in My characters for good: {string.Join(", ", made)}.");
            }
        }
        catch (Exception ex) when (ex is not OperationCanceledException)
        {
            job.AddLog("🤖 The AI could not design the new characters (" + ex.Message + ") – the studio's own rules design them.");
        }
        return made.Count > 0;
    }

    private void KeepDesignedCharacters(VideoJob job, VideoRequest req, StoryPlan story)
    {
        var kept = new List<string>();
        try
        {
            var have = _characters.All().Select(c => CharacterStore.Normalize(c.Name)).ToHashSet();
            foreach (var (id, c) in story.Characters.ToList())
            {
                // (designed ones have ids "x000000"; a look changed for this video only is not the saved character)
                if (c.Builtin || !id.StartsWith('x') || id.Length != 7 || !id.Skip(1).All(char.IsDigit)) continue;
                // (a stand-in called by its role - "Farmer", "ভিখারি" - is not a person of its own: it is designed the
                // same way every time, and saved under that word it would meet the role's own stand-in as a twin)
                if (StoryToScenes.RoleKeyFor(c.Name) is not null || ScenePlanner.IsNarrator(c.Name)) continue;   // ("Narrator" is the voice, never a person to keep)
                if (!have.Add(CharacterStore.Normalize(c.Name))) continue;
                var copy = c.Clone();
                copy.Id = "";
                copy.Description = $"✨ Made by the computer for the story “{req.Title}” on {DateTime.Now:d MMM yyyy}. Change or delete it on the Characters page.";
                try
                {
                    _characters.Save(copy);
                    kept.Add(c.Name);
                }
                catch (ArgumentException) { /* a name the library cannot take: the video still draws it */ }
            }
            if (kept.Count > 0)
            {
                _library.SyncCharacters(_characters);
                job.AddLog($"✨ Added to your gallery (My characters) for next time: {string.Join(", ", kept)}.");
            }
        }
        catch (Exception ex)
        {
            job.AddLog("The designed characters could not be added to the gallery: " + ex.Message);
        }
    }

    /// <summary>The plan.json the Blender script reads.</summary>
    public static object BlenderPlan(CharacterStore photos, StoryPlan story, VideoRequest req, int fps, int w, int h, int totalFrames, int eevee,
        int cycles, string? audioPath, string? cuesPath, string framesDir, int[]? renderFrames, string mode = "video",
        bool layers = false) => new
    {
        mode,
        fps,
        width = w,
        height = h,
        totalFrames,
        aspect = req.Aspect,
        samples = new { eevee, cycles },
        cinema = req.Quality == "cinema",
        audioPath = audioPath ?? "",
        cuesPath,
        framesDir,
        bgColor = req.BgColor,
        // the uploaded picture of this video; else the first imported place (the 3D styles show one picture
        // background - the 2D renderer reads each scene's own "bgImage")
        bgImage = req.BackgroundImagePath ?? story.Scenes.Select(s => s.BackgroundImage).FirstOrDefault(p => p is not null),
        style = req.Style,
        // 🎞 the look of this type's sample video, if it has one: the 2D renderer draws towards it
        sampleLook = StyleSampleStore.LookOf(req.SampleOf ?? req.Style),
        renderFrames,
        // 🎬 the 2D renderer also writes each frame's background and characters (see-through) for DaVinci Resolve
        layers = layers && req.Layers && Renderer2DService.Is2D(req.Style) && mode == "video",
        water = req.MovingWater,        // 🌊 rivers and the sea move (Renderer2D/water.py)
        // 🎞 the characters get a new drawing every frame ("ones") or every 2nd frame ("twos", the hand-drawn TV
        // cartoon of reference4 / reference6); the camera moves on every frame either way
        animStep = req.AnimationStep == "auto" ? Catalog.ReferenceStep(req.Style) : req.AnimationStep,
        // 🏷 your channel's logo in one corner of every frame (as every reference video carries its channel's mark);
        // without a logo the channel's name is drawn there
        logo = mode == "video" && ChannelBrand.CornerFor(req.LogoCorner, req.Style) != "off"
                   && (req.ChannelLogoPath is not null || req.ChannelName.Length > 0)
            ? new { path = req.ChannelLogoPath ?? "", text = req.ChannelName, corner = ChannelBrand.CornerFor(req.LogoCorner, req.Style) }
            : null,
        characters = story.Characters.ToDictionary(kv => kv.Key, kv => photos.ToSpec(kv.Value)),
        scenes = story.Scenes.Select(s =>
        {
            // 🌐 the reference pictures of this scene (redrawn as cartoon), each with its time: the place behind the
            // characters changes with the sentences. A scene without people shows them by themselves, with the
            // moving camera and the wind / water / mist of an attached picture.
            // 🌐 A reference picture from the internet is LOOKED AT, never shown: the studio draws the place itself, in
            // the same hand as the characters (ReferenceFinder.PrepareAsync notes what the picture told). Before, the
            // picture - redrawn - was the backdrop: a photo behind drawn people, which never looked like one drawing.
            var shots = new List<(double Start, double End, string File)>();
            bool pictured = shots.Count > 0, alone = pictured && s.Cast.Count == 0;
            // (the pictures a line of such a scene shows, each with the second it comes in)
            List<(double Start, double End, string File)> ShotsFor(Line l)
            {
                double a = l == s.Lines[0] ? s.Start : l.Start - 0.2;
                double b = s.Lines.Where(x => x.Start > l.Start + 0.01).Select(x => x.Start).DefaultIfEmpty(s.End).Min();
                var f = shots.Where(x => x.Start < b - 0.3 && x.End > a + 0.3).ToList();
                return f.Count > 0 ? f : new() { shots.Last(x => x.Start <= a + 0.3 || x == shots[0]) };
            }
            return new
            {
            start = s.Start,
            end = s.End,
            // (the 1960s town street and the village market are painted by the 2D types; the 3D types show their village)
            background = pictured ? "image" : !Renderer2DService.Is2D(req.Style) && s.Background is "oldtown" or "haat" ? "village" : s.Background,
            bgImage = pictured ? shots[0].File : s.BackgroundImage,
            shots = pictured && !alone ? shots.Select(x => new { start = x.Start, end = x.End, file = x.File }) : null,
            // ✏ the studio's own drawing in time with the words: the place and which objects are there, stretch by stretch
            sets = !pictured && Renderer2DService.Is2D(req.Style) && SetTimes(s) is { Count: > 0 } drawn
                ? drawn.Select(d => new
                {
                    start = d.Start, end = d.End, background = d.Background,
                    props = s.Props.Select(p => new { name = p.Name, pos = p.Pos, count = p.Count, image = p.Image, hidden = d.Hidden.Contains(p.Name) }),
                })
                : null,
            time = s.Time,
            // (the picture shows the place and its things; drawn on top stay only your own objects and what people sit in)
            props = s.Props.Where(p => !pictured || p.Image is not null || !ReferenceFinder.IsScenery(p.Name))
                .Select(p => new { name = p.Name, pos = p.Pos, count = p.Count, image = p.Image }),
            // 👣 "from" = the second this character comes in (0 = there from the first frame)
            // (in front of a picture there is no road to walk along - the picture ends at its edges, and a walker
            // stopped at the edge and stood there: somebody who walks or runs comes walking in to their place instead)
            cast = s.Cast.Select(c => new { id = c.Id, action = (pictured || s.Background is "room" or "school" or "palace" or "abandoned" or "eatinghouse" or "boatcabin") && c.Action is "walk" or "run" ? "enter" : c.Action, from = AppearTime(story, s, c), via = c.Via }),
            // (insert = ✨ a cut-away to what the words speak of, give = 🎁 something handed over: Services/StoryMoments.cs)
            lines = s.Lines.Select(l => new
            {
                speaker = l.SpeakerId, start = l.Start, end = l.End, action = l.Action, nods = l.Nods, tone = l.Tone,
                // ✋ the hand sign the words are said with (a finger on the lips, a flat hand, three fingers …)
                sign = l.SpeakerId is null ? null : HandSigns.Of(l.Text) is { Length: > 0 } hs ? hs : null,
                // 🎬 storyboard: the camera of this line and what the others do, set by hand
                shot = l.Shot.Length > 0 ? l.Shot : null, shotTarget = l.ShotTarget,
                // (⏱ "start" / "end" in video seconds when the movement belongs to one sentence of the line; without
                // them the renderer plays it during the whole line, as before)
                acts = l.Acts.Count > 0 ? l.Acts.Select(a => new { id = a.Id, action = a.Action, start = a.Start, end = a.End }) : null,
                // 📎 pictures attached to the line come before a cut-away the words would ask for
                insert = l.Images.Count > 0
                    // (🎨 "redraw": the cartoon drawing made from the picture, shown with the moving camera)
                    ? (object?)new { kind = "image", at = 0.0, camera = l.ImageCamera == "redraw" ? "auto" : l.ImageCamera,
                        files = l.Images.Select(id => l.ImageCamera == "redraw" ? LinePictures.ToonOf(id) : LinePictures.PathOf(id)).Where(p => p is not null).ToArray() }
                    : alone ? new { kind = "image", at = 0.0, camera = "auto", files = ShotsFor(l).Select(x => x.File).ToArray(),
                                    cuts = ShotsFor(l).Select(x => x.Start).ToArray() }
                    : pictured ? null
                    : StoryMoments.Insert(l, s),
                give = l.Images.Count > 0 || alone ? null : StoryMoments.Give(l, s, story),
            }),
            music = s.Music,
            beats = s.Beats,
            formation = s.Formation,          // 👥 "circle": standing round in a ring, murmuring
            stand = s.Stand.Count > 0 ? s.Stand : null,   // 🎬 where each one stands, set by hand (-100 … 100)
            refImage = s.ReferenceImage,      // 📐 the picture this scene takes its time of day, light and colours from
            autoTime = s.AutoTime,
            };
        }),
    };

    /// <summary>
    /// 👣 The second a character comes into a scene (0 = there from its first frame). Somebody a line names walks in
    /// so that they stand there as the word is said (1.6 s before it); a speaker 2.2 s before their first line.
    /// There from the start: the ones named in the picture box or never named (AppearLine -1), anybody whose moment
    /// falls in the scene's first 2.5 s, people who walk through the scene, and somebody who was already on screen
    /// at the end of the scene before in the same place (they do not vanish at the cut to walk in again).
    /// </summary>
    public static double AppearTime(StoryPlan story, Scene s, CastMember c)
    {
        if (c.AppearLine < 0 || c.AppearLine >= s.Lines.Count || s.Music) return 0;
        if (c.Action is "enter" or "exit" or "walk" or "run" or "fly" or "ride" or "swim" or "dance") return 0;
        var l = s.Lines[c.AppearLine];
        double t = l.SpeakerId == c.Id && c.AppearFrom <= 0 ? l.Start - 2.2 : l.Start + Math.Clamp(c.AppearFrom, 0, 1) * (l.End - l.Start) - 1.6;
        if (t - s.Start < 2.5 || s.End - t < 1.5) return 0;
        int i = story.Scenes.IndexOf(s);
        if (i > 0 && story.Scenes[i - 1] is { } before && before.Background == s.Background && before.Cast.Any(x => x.Id == c.Id)) return 0;
        return Math.Round(t, 3);
    }

    /// <summary>How long before its word a picture starts to come in (seconds): the change takes 0.7 s, so the new
    /// picture is clearly there as the word is said.</summary>
    public const double ShotLead = 0.45;

    /// <summary>✏ One stretch of a scene in the studio's own 2D drawing: the place, and the objects of the scene that
    /// are not there yet (their word has not been spoken).</summary>
    public sealed record DrawnSet(double Start, double End, string Background, List<string> Hidden);

    // places under the open sky: the drawing can change from one to another while the people stay where they are
    private static readonly HashSet<string> OpenAir = new(StringComparer.OrdinalIgnoreCase)
    {
        "village", "forestvillage", "forest", "jungle", "river", "field", "mountain", "beach", "haunted", "road", "oldtown", "haat",
        "sky", "temple", "night",
    };

    /// <summary>
    /// 🗣 The words of a made voice line with the moment each is spoken, from the file the voice wrote
    /// (Renderer2D/edge_words.py: [{"w","t","d"}], times in the sound as it was sent). The studio cuts the silence
    /// before the first and after the last word away, so the first word begins at <paramref name="start"/> and the
    /// last one ends at <paramref name="end"/>; the others lie between them as the voice spoke them.
    /// </summary>
    /// <summary>
    /// ⏱ Gives every side action of a line its own stretch of the line (2026-11-29): from the moment the sentence that
    /// tells of it begins to be spoken (<see cref="LineAct.At"/>; the voice's own word times when it gave them, else
    /// the place of the sentence in the text) to the end of the line. An action of the line's FIRST sentence, one
    /// whose sentence is not known, and one that would be left with less than 0.6 s keep the whole line (Start / End
    /// null) - exactly what every action did before.
    /// </summary>
    /// <summary>
    /// ⏱ Several movements of ONE person on a line (2026-11-29, "Ramu opened the door, looked around and ran away."):
    /// they are played one after the other - each from the moment its own part of the line is spoken to the moment
    /// the next one starts, the last one to the end of the line. The first one starts with the line when its part
    /// opens the line. A step that would be left with less than 0.5 s is dropped (its time goes to its neighbour).
    /// </summary>
    public static void TimeActs(Line line)
    {
        const double MinStep = 0.5;
        double dur = line.End - line.Start;
        int n = Math.Max(1, line.Text.Length);
        // (the moment the part of the line at this place is spoken, a breath before its first word: the body starts first)
        double SpokenAt(int at)
        {
            double t = line.Words.Count > 0 && line.Words.FirstOrDefault(w => w.At >= at) is { } w0
                ? w0.T
                : line.Start + dur * at / n;
            return Math.Clamp(t - 0.12, line.Start, line.End);
        }
        foreach (var a in line.Acts) a.Start = a.End = null;
        foreach (var own in line.Acts.GroupBy(a => a.Id).Select(g => g.ToList()).ToList())
        {
            if (own.Count == 1)
            {
                var a = own[0];
                if (a.At <= 0 || a.At >= line.Text.Length || dur < 1.2) continue;
                double t = SpokenAt(a.At);
                if (line.End - t < 0.6 || t - line.Start < 0.3) continue;
                a.Start = Math.Round(t, 3);
                a.End = Math.Round(line.End, 3);
                continue;
            }
            // a sequence: in the order it is told
            var steps = own.Select((a, i) => (Act: a, I: i)).OrderBy(x => Math.Max(0, x.Act.At)).ThenBy(x => x.I).Select(x => x.Act).ToList();
            if (dur < 2 * MinStep)
            {
                // (no room for two movements: the first one, for the whole line)
                foreach (var a in steps.Skip(1)) line.Acts.Remove(a);
                continue;
            }
            var kept = new List<(LineAct Act, double From)>();
            foreach (var a in steps)
            {
                double t = a.At <= 0 || a.At >= line.Text.Length ? line.Start : SpokenAt(a.At);
                if (kept.Count == 0 && t - line.Start < 0.3) t = line.Start;
                if (kept.Count > 0 && t - kept[^1].From < MinStep)
                {
                    // the step before would be over at once: it is dropped, this one takes its place
                    t = kept[^1].From;
                    line.Acts.Remove(kept[^1].Act);
                    kept.RemoveAt(kept.Count - 1);
                }
                kept.Add((a, t));
            }
            while (kept.Count > 1 && line.End - kept[^1].From < MinStep)
            {
                line.Acts.Remove(kept[^1].Act);
                kept.RemoveAt(kept.Count - 1);
            }
            // (one left, from the first word or with too little of the line: the whole line, as a single movement has it)
            if (kept.Count == 1 && (kept[0].From <= line.Start + 0.001 || line.End - kept[0].From < 0.6)) continue;
            for (int i = 0; i < kept.Count; i++)
            {
                kept[i].Act.Start = Math.Round(kept[i].From, 3);
                kept[i].Act.End = Math.Round(i + 1 < kept.Count ? kept[i + 1].From : line.End, 3);
            }
        }
    }

    public static List<WordTime> WordsOf(string? text, string wordsFile, double start, double end)
    {
        var list = new List<WordTime>();
        try
        {
            if (string.IsNullOrEmpty(text) || !File.Exists(wordsFile)) return list;
            using var doc = JsonDocument.Parse(File.ReadAllText(wordsFile));
            var raw = doc.RootElement.EnumerateArray()
                .Select(x => (W: (x.GetProperty("w").GetString() ?? "").Trim().Normalize(NormalizationForm.FormC), T: x.GetProperty("t").GetDouble(), D: x.GetProperty("d").GetDouble()))
                .Where(x => x.W.Length > 0).ToList();
            if (raw.Count == 0) return list;
            double t0 = raw[0].T, t1 = raw[^1].T + raw[^1].D;
            if (t1 - t0 < 0.05) return list;
            double At(double t) => Math.Round(start + (t - t0) / (t1 - t0) * (end - start), 3);
            // (the words of the text as written, with where each one stands)
            var written = Regex.Matches(text, @"[\p{L}\p{M}\p{N}]+").Select(m => m.Index).ToList();
            int cursor = 0, wi = 0;
            var pending = new List<double>();              // spoken words not found as written, since the last one found
            void Settle(int upTo)
            {
                // 🗣 "say it as" / a spelling the voice reads differently (2026-11-29): the spoken words between two
                // words that WERE found are given, in order, to the written words that stand between those two - so a
                // line read from its pronunciation spelling still has a time for each of its written words. (Before,
                // every such word was dropped, and an object or action of that word had no moment of its own.)
                var free = new List<int>();
                while (wi < written.Count && written[wi] < upTo) { if (written[wi] >= cursor) free.Add(written[wi]); wi++; }
                for (int k = 0; k < pending.Count && free.Count > 0; k++)
                    list.Add(new WordTime(free[Math.Min(free.Count - 1, k * free.Count / pending.Count)], At(pending[k])));
                pending.Clear();
            }
            foreach (var (w, t, _) in raw)
            {
                int at = text.IndexOf(w, cursor, StringComparison.OrdinalIgnoreCase);
                if (at < 0) { pending.Add(t); continue; }
                Settle(at);
                list.Add(new WordTime(at, At(t)));
                cursor = at + w.Length;
                while (wi < written.Count && written[wi] < cursor) wi++;
            }
            Settle(text.Length + 1);
            // (one time for one place in the text, in the order of the text)
            list = list.GroupBy(x => x.At).Select(g => g.First()).OrderBy(x => x.At).ToList();
        }
        catch (Exception ex) when (ex is IOException or JsonException or InvalidOperationException or KeyNotFoundException or ArgumentException) { list.Clear(); }
        return list;
    }
    /// <summary>Where a word stands in a line (-1 = not there): whole words for Latin letters ("well" is not in "dwell").</summary>
    private static int WordStart(string text, string word)
    {
        for (int i = text.IndexOf(word, StringComparison.OrdinalIgnoreCase); i >= 0; i = text.IndexOf(word, i + 1, StringComparison.OrdinalIgnoreCase))
        {
            if (word.Any(c => c >= 128)) return i;
            bool before = i == 0 || !char.IsLetter(text[i - 1]);
            int end = i + word.Length;
            if (before && (end >= text.Length || !char.IsLetter(text[end]))) return i;
        }
        return -1;
    }

    /// <summary>
    /// ✏ The studio's 2D drawing in time with the words: a scene's big objects (a canal, a ghat, a banyan tree …)
    /// come into the drawing just before the word that names them is spoken, and in a scene told by its spoken lines
    /// alone the place changes when a line names another one ("… reached the river bank" → the river). Objects named
    /// only in the picture box, and everything people sit in or hold, are there from the first frame. Empty when
    /// nothing changes during the scene (then it is drawn as planned).
    /// </summary>
    public static List<DrawnSet> SetTimes(Scene s)
    {
        var list = new List<DrawnSet>();
        // (a room stays one drawing: what stands in it is few and was there before the people came in)
        if (s.End - s.Start < 3 || s.Music || s.BackgroundImage is not null || !OpenAir.Contains(s.Background)) return list;
        // (a place chosen by hand or described in the picture box stays: only its objects are timed)
        bool placeFree = s.AutoBg && string.IsNullOrWhiteSpace(s.Picture) && OpenAir.Contains(s.Background);
        var events = new List<(double T, string Thing, string Place)>();
        // 🗣 WORD BY WORD: every object of the scene that a line NAMES comes into the picture just before that word is
        // spoken - worked out from the words themselves. (It used to depend on an internet reference picture having
        // been found for the sentence: without one - offline, or nothing found - everything stood there from the
        // first frame and the picture did not follow the telling.) An object no line names - put there by the picture
        // box, or needed by what is done, like the bed of a sleeper - is there from the start.
        foreach (var thing in s.Props.Where(p => p.Image is null).Select(p => p.Name).Distinct())
        {
            var words = KeywordDetector.WordsForProp(thing);
            if (words.Count == 0) continue;
            for (int li = 0; li < s.Lines.Count; li++)
            {
                var text = s.Lines[li].Text ?? "";
                int at = words.Select(w => WordStart(text, w)).Where(i => i >= 0).DefaultIfEmpty(-1).Min();
                if (at < 0) continue;
                var l = s.Lines[li];
                events.Add((Math.Max(s.Start, l.TimeAt(at) - ShotLead), thing, ""));
                break;
            }
        }
        foreach (var x in s.Shots)
        {
            if (x.Line < 0 || x.Line >= s.Lines.Count) continue;
            var l = s.Lines[x.Line];
            double t = Math.Max(s.Start, l.TimeAtPart(x.From) - ShotLead);
            if (x.Thing.Length > 0 && s.Props.Any(p => p.Name == x.Thing && p.Image is null)) events.Add((t, x.Thing, ""));
            else if (x.Place.Length > 0 && placeFree && OpenAir.Contains(x.Place)) events.Add((t, "", x.Place));
        }
        if (events.Count == 0) return list;
        var hidden = events.Where(e => e.Thing.Length > 0).Select(e => e.Thing).Distinct().ToList();
        string bg = s.Background;
        list.Add(new DrawnSet(s.Start, s.End, bg, hidden.ToList()));
        foreach (var e in events.OrderBy(e => e.T))
        {
            if (e.Thing.Length > 0 ? !hidden.Contains(e.Thing) : e.Place == bg) continue;
            if (e.Thing.Length > 0) hidden.Remove(e.Thing); else bg = e.Place;
            // a word in the scene's first moments, right after another change, or in its last second: no change of
            // its own - it is in the drawing together with the one before
            if (e.T - s.Start < 1.5 || e.T - list[^1].Start < 1.4 || s.End - e.T < 1.0) list[^1] = list[^1] with { Background = bg, Hidden = hidden.ToList() };
            else list.Add(new DrawnSet(Math.Round(e.T, 3), s.End, bg, hidden.ToList()));
        }
        for (int i = 0; i + 1 < list.Count; i++) list[i] = list[i] with { End = list[i + 1].Start };
        if (list.Count == 1 && list[0].Hidden.Count == 0 && list[0].Background == s.Background) list.Clear();
        return list;
    }

    /// <summary>
    /// 🌐 A scene's reference pictures with their times in the video (seconds). A picture named by a spoken word
    /// starts just before that word is said (the word's place in its line → the line's real voice time) and stays
    /// until the next one. Pictures that only the picture box asks for fill the time no spoken word claims: one
    /// before the first word-picture when that comes late, the others after the last. Nothing flashes by: a picture
    /// that would follow another within 1.4 s is left out (the earlier word keeps the screen).
    /// </summary>
    public static List<(double Start, double End, string File)> ShotTimes(Scene s)
    {
        var list = new List<(double Start, double End, string File)>();
        if (s.Shots.Count == 0 || s.End - s.Start < 0.5) return list;
        var said = new List<(double T, string File)>();
        var free = new List<string>();
        foreach (var x in s.Shots)
        {
            if (!File.Exists(x.File)) continue;
            if (x.Line >= 0 && x.Line < s.Lines.Count)
            {
                var l = s.Lines[x.Line];
                said.Add((Math.Max(s.Start, l.TimeAtPart(x.From) - ShotLead), x.File));
            }
            else if (!free.Contains(x.File)) free.Add(x.File);
        }
        var cuts = new List<(double T, string File)>();
        foreach (var c in said.OrderBy(c => c.T))
        {
            if (cuts.Count > 0 && (cuts[^1].File == c.File || c.T - cuts[^1].T < 1.4 || s.End - c.T < 1.0)) continue;
            cuts.Add(c);
        }
        free.RemoveAll(f => cuts.Any(c => c.File == f));
        if (cuts.Count == 0)
        {
            // no spoken word names anything: the picture box's pictures share the scene equally
            int n = Math.Min(free.Count, Math.Max(1, (int)((s.End - s.Start) / 2.6)));
            for (int i = 0; i < n; i++) cuts.Add((s.Start + i * (s.End - s.Start) / n, free[i]));
        }
        else
        {
            // the scene opens with a picture-box picture when the first word-picture comes late - else with that one
            if (cuts[0].T - s.Start >= 2.5 && free.Count > 0) { cuts.Insert(0, (s.Start, free[0])); free.RemoveAt(0); }
            else cuts[0] = (s.Start, cuts[0].File);
            double tail = cuts[^1].T + 3.0;
            int n = Math.Min(free.Count, (int)((s.End - tail) / 2.6));
            for (int i = 0; i < n; i++) cuts.Add((tail + i * (s.End - tail) / n, free[i]));
        }
        foreach (var c in cuts)
            if (list.Count == 0 || list[^1].File != c.File) list.Add((Math.Round(c.T, 3), s.End, c.File));
        for (int i = 0; i + 1 < list.Count; i++) list[i] = (list[i].Start, list[i + 1].Start, list[i].File);
        return list;
    }

    /// <summary>
    /// Subtitles: each sentence of a line (a long sentence also at its commas) is shown from the moment its first word
    /// is SPOKEN - the word times the voice service sent (line.Words) - until the next one starts. Before, the line's
    /// time was only shared out by the number of letters, so the text ran ahead of or behind the voice and words
    /// seemed to be missing. Lines without word times (other voices, own recordings) are shared out as before.
    /// </summary>
    public static string BuildSrt(List<Scene> scenes)
    {
        var sb = new StringBuilder();
        int n = 1;
        foreach (var line in scenes.SelectMany(s => s.Lines))
        {
            foreach (var (t0, t1, text) in SubtitleCues(line))
            {
                sb.AppendLine((n++).ToString());
                sb.AppendLine($"{Srt(t0)} --> {Srt(t1)}");
                sb.AppendLine(text);
                sb.AppendLine();
            }
        }
        return sb.ToString();
    }

    /// <summary>The subtitle pieces of one line with their times (see BuildSrt).</summary>
    public static List<(double Start, double End, string Text)> SubtitleCues(Line line)
    {
        var text = line.Text ?? "";
        var cues = new List<(double, double, string)>();
        if (text.Trim().Length == 0 || line.End <= line.Start) return cues;
        // the pieces and where each starts in the line
        var pieces = new List<(int At, string Text)>();
        void Add(int at, string piece)
        {
            int lead = piece.Length - piece.TrimStart().Length;
            piece = piece.Trim();
            if (piece.Length == 0) return;
            // ("…" or "!!" alone is not a piece of its own: it stays with the words before it)
            if (!piece.Any(char.IsLetterOrDigit) && pieces.Count > 0) { pieces[^1] = (pieces[^1].At, pieces[^1].Text + " " + piece); return; }
            pieces.Add((at + lead, piece));
        }
        foreach (Match m in Regex.Matches(text, @"[^।॥!?.]+[।॥!?.]*|[।॥!?.]+"))
        {
            if (m.Value.Trim().Length > 90)
                foreach (Match c in Regex.Matches(m.Value, @"[^,;،]+[,;،]*|[,;،]+")) Add(m.Index + c.Index, c.Value);
            else Add(m.Index, m.Value);
        }
        if (pieces.Count == 0) return cues;
        double len = line.End - line.Start;
        var starts = new double[pieces.Count];
        for (int i = 0; i < pieces.Count; i++)
        {
            int from = pieces[i].At, to = i + 1 < pieces.Count ? pieces[i + 1].At : text.Length;
            var spoken = line.Words.Where(w => w.At >= from && w.At < to).Select(w => (double?)w.T).FirstOrDefault();
            double t = i == 0 ? line.Start : spoken ?? line.Start + len * from / Math.Max(1, text.Length);
            starts[i] = Math.Clamp(i == 0 ? t : Math.Max(t, starts[i - 1] + 0.25), line.Start, Math.Max(line.Start, line.End - 0.1));
        }
        for (int i = 0; i < pieces.Count; i++)
        {
            double e = i + 1 < pieces.Count ? starts[i + 1] : line.End;
            // (a piece with no time of its own is never dropped: it joins the piece before it)
            if (e - starts[i] < 0.05 && cues.Count > 0)
            {
                var (ps, pe, pt) = cues[^1];
                cues[^1] = (ps, Math.Max(pe, e), pt + " " + pieces[i].Text);
                continue;
            }
            cues.Add((starts[i], Math.Max(e, starts[i] + 0.05), pieces[i].Text));
        }
        return cues;
    }

    private static string Srt(double sec)
    {
        var ts = TimeSpan.FromSeconds(Math.Max(0, sec));
        return $"{(int)ts.TotalHours:00}:{ts.Minutes:00}:{ts.Seconds:00},{ts.Milliseconds:000}";
    }
}
