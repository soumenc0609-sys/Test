using System.Globalization;
using System.IO.Compression;
using System.Security;
using System.Text;
using AnimatedVideoStudio.Models;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// "Edit in DaVinci Resolve": every finished video keeps a package next to it (videos/&lt;id&gt;.resolve/):
///  • voices/NN_&lt;character&gt;.wav – one track per character (and the narrator), each line at its exact time,
///  • music.wav – the song alone (when the video has music),
///  • subtitles.srt,
///  • &lt;title&gt;.fcpxml – the timeline: the picture on V1 (its own mixed sound muted), every voice and the music on
///    their own audio tracks. Free DaVinci Resolve: File › Import › Timeline… – then every Resolve feature
///    (Color, Fairlight, Fusion, Edit, Deliver) works on it.
/// The Lua script "Animated Video Studio - import.lua" (Workspace › Scripts) imports the package chosen in the portal
/// with one click (it reads latest.txt in the resolve folder).
/// </summary>
public sealed class ResolveExportService
{
    private readonly StudioPaths _paths;
    private readonly ILogger<ResolveExportService> _log;
    private const int Rate = 44100;

    public ResolveExportService(StudioPaths paths, ILogger<ResolveExportService> log)
    {
        _paths = paths;
        _log = log;
    }

    public string PackageDir(string jobId) => Path.Combine(_paths.OutputDir, jobId + ".resolve");
    public string LatestFile => Path.Combine(_paths.OutputDir, "resolve-latest.txt");
    public bool HasPackage(string jobId) => Directory.Exists(PackageDir(jobId)) &&
                                            Directory.EnumerateFiles(PackageDir(jobId), "*.fcpxml").Any();

    /// <summary>the timeline with the whole picture as one clip (the one every Resolve imports)</summary>
    public string? MainTimeline(string jobId) => !Directory.Exists(PackageDir(jobId)) ? null
        : Directory.EnumerateFiles(PackageDir(jobId), "*.fcpxml").Where(f => !Path.GetFileName(f).Contains(" - scenes", StringComparison.Ordinal))
            .OrderBy(f => f.Length).FirstOrDefault();

    /// <summary>the timeline cut at every scene (+ the layers when they were made)</summary>
    public string? SceneTimeline(string jobId) => !Directory.Exists(PackageDir(jobId)) ? null
        : Directory.EnumerateFiles(PackageDir(jobId), "*.fcpxml").FirstOrDefault(f => Path.GetFileName(f).Contains(" - scenes", StringComparison.Ordinal));

    /// <summary>writes the per-character voice tracks, music, subtitles and the timeline (called by the pipeline)</summary>
    public void SaveStems(VideoJob job, List<Scene> scenes, List<List<WavUtil.Pcm>> voices, double total,
        string? musicBed, string srtPath, int fps, int width, int height, string? layersDir = null)
    {
        var dir = PackageDir(job.Id);
        try
        {
            if (Directory.Exists(dir)) Directory.Delete(dir, true);
            Directory.CreateDirectory(Path.Combine(dir, "voices"));
            long totalBytes = (long)Math.Ceiling(total * Rate) * 2;

            // one file per speaker, written in place (long videos: no huge arrays in memory)
            var speakers = new List<string>();
            var files = new Dictionary<string, FileStream>();
            try
            {
                for (int i = 0; i < scenes.Count; i++)
                    for (int j = 0; j < scenes[i].Lines.Count; j++)
                    {
                        var line = scenes[i].Lines[j];
                        var who = string.IsNullOrWhiteSpace(line.SpeakerName) ? "Narrator" : line.SpeakerName;
                        if (!files.TryGetValue(who, out var fs))
                        {
                            speakers.Add(who);
                            var path = Path.Combine(dir, "voices", $"{speakers.Count:00}_{SafeName(who)}.wav");
                            fs = new FileStream(path, FileMode.Create, FileAccess.ReadWrite);
                            WriteHeader(fs, totalBytes);
                            fs.SetLength(44 + totalBytes);
                            files[who] = fs;
                        }
                        var pcm = voices[i][j];
                        long at = 44 + (long)Math.Round(line.Start * Rate) * 2;
                        int len = (int)Math.Min(pcm.Data.Length, Math.Max(0, 44 + totalBytes - at));
                        if (len <= 0) continue;
                        fs.Seek(at, SeekOrigin.Begin);
                        fs.Write(pcm.Data, 0, len);
                    }
            }
            finally
            {
                foreach (var fs in files.Values) fs.Dispose();
            }

            if (!string.IsNullOrEmpty(musicBed) && File.Exists(musicBed))
                File.Copy(musicBed, Path.Combine(dir, "music.wav"), true);
            if (File.Exists(srtPath)) File.Copy(srtPath, Path.Combine(dir, "subtitles.srt"), true);
            // the 🔊 cartoon sound effects on their own track (same length as the video, starts at 0)
            var fx = Path.Combine(Path.GetDirectoryName(srtPath) ?? "", "sfx.wav");
            if (File.Exists(fx)) File.Copy(fx, Path.Combine(dir, "sound_effects.wav"), true);
            // 🎬 the separate layers (background + see-through characters), when they were made
            bool layers = false;
            if (layersDir is not null && File.Exists(Path.Combine(layersDir, "background.mp4")) && File.Exists(Path.Combine(layersDir, "characters.mov")))
            {
                Directory.CreateDirectory(Path.Combine(dir, "layers"));
                foreach (var f in new[] { "background.mp4", "characters.mov" })
                    File.Move(Path.Combine(layersDir, f), Path.Combine(dir, "layers", f), true);
                layers = true;
            }

            var marks = SceneMarkers(scenes, fps, total);
            WriteTimeline(job, dir, speakers, total, fps, width, height, marks);
            WriteSceneTimeline(job, dir, speakers, total, fps, width, height, marks, layers);
            // for the import script inside Resolve: one scene marker per line (frame, name, what happens)
            File.WriteAllLines(Path.Combine(dir, "markers.txt"), marks.Select(m => $"{m.Frame}\t{m.Name}\t{m.Note}"), new UTF8Encoding(false));
            File.WriteAllText(Path.Combine(dir, "README.txt"), Readme(job), new UTF8Encoding(true));
            job.AddLog($"DaVinci Resolve package ready: {speakers.Count} voice track(s){(File.Exists(Path.Combine(dir, "music.wav")) ? " + music" : "")}" +
                       $"{(File.Exists(Path.Combine(dir, "sound_effects.wav")) ? " + sound effects" : "")} + subtitles, {marks.Count} scene marker(s)" +
                       $"{(layers ? ", background + characters layers" : "")}.");
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            // the video itself is fine – only the editing package is missing
            _log.LogWarning(ex, "Resolve package for {Id} not written", job.Id);
            job.AddLog("Note: the DaVinci Resolve package could not be written (" + ex.Message + ").");
        }
    }

    private static void WriteHeader(Stream s, long dataBytes)
    {
        using var bw = new BinaryWriter(s, Encoding.ASCII, leaveOpen: true);
        bw.Write(Encoding.ASCII.GetBytes("RIFF"));
        bw.Write((int)Math.Min(int.MaxValue, 36 + dataBytes));
        bw.Write(Encoding.ASCII.GetBytes("WAVEfmt "));
        bw.Write(16);
        bw.Write((short)1);
        bw.Write((short)1);
        bw.Write(Rate);
        bw.Write(Rate * 2);
        bw.Write((short)2);
        bw.Write((short)16);
        bw.Write(Encoding.ASCII.GetBytes("data"));
        bw.Write((int)Math.Min(int.MaxValue, dataBytes));
    }

    private static string SafeName(string s)
    {
        var b = new StringBuilder();
        foreach (var ch in s.Trim())
            b.Append(char.IsLetterOrDigit(ch) || ch is '-' or '_' ? ch : ch == ' ' ? '_' : '-');
        var r = b.ToString().Trim('_', '-');
        return r.Length == 0 ? "voice" : r.Length > 40 ? r[..40] : r;
    }

    private static string Url(string path) => new Uri(Path.GetFullPath(path)).AbsoluteUri;

    public sealed record SceneMark(long Frame, long EndFrame, string Name, string Note);

    /// <summary>one marker per scene: where it starts, "Scene 2 – village, evening", who speaks</summary>
    public static List<SceneMark> SceneMarkers(List<Scene> scenes, int fps, double total)
    {
        long last = Math.Max(1, (long)Math.Round(total * fps));
        var list = new List<SceneMark>();
        for (int i = 0; i < scenes.Count; i++)
        {
            var s = scenes[i];
            long f0 = i == 0 ? 0 : Math.Clamp((long)Math.Round(s.Start * fps), 0, last - 1);
            long f1 = i == scenes.Count - 1 ? last : Math.Clamp((long)Math.Round(scenes[i + 1].Start * fps), f0 + 1, last);
            var place = s.BackgroundAsset is not null ? "your place" : s.Background;
            var who = string.Join(", ", s.Lines.Select(l => l.SpeakerName).Where(n => !string.IsNullOrWhiteSpace(n)).Distinct().Take(4));
            var first = s.Lines.FirstOrDefault()?.Text ?? "";
            if (first.Length > 80) first = first[..80] + "…";
            list.Add(new SceneMark(f0, f1, $"Scene {i + 1} – {place}, {s.Time}", (who.Length > 0 ? who + ": " : "") + first));
        }
        return list;
    }

    private static int Channels(string wav)
    {
        try
        {
            using var fs = File.OpenRead(wav);
            var h = new byte[24];
            return fs.Read(h, 0, 24) == 24 ? Math.Max(1, (int)BitConverter.ToInt16(h, 22)) : 1;
        }
        catch (IOException) { return 1; }
    }

    /// <summary>every separate sound file of the package: the voices (one per speaker), the music, the sound effects</summary>
    private static List<(string Id, string Name, string File, int Channels)> AudioTracks(string dir, List<string> speakers, ref int n)
    {
        var audio = new List<(string, string, string, int)>();
        foreach (var f in Directory.EnumerateFiles(Path.Combine(dir, "voices"), "*.wav").OrderBy(f => f, StringComparer.Ordinal))
        {
            var idx = int.TryParse(Path.GetFileName(f)[..2], out var k) ? k - 1 : 0;
            var who = idx >= 0 && idx < speakers.Count ? speakers[idx] : Path.GetFileNameWithoutExtension(f);
            audio.Add(($"r{n++}", "Voice – " + who, f, 1));
        }
        foreach (var (file, name) in new[] { ("music.wav", "Music"), ("sound_effects.wav", "Sound effects") })
        {
            var p = Path.Combine(dir, file);
            if (File.Exists(p)) audio.Add(($"r{n++}", name, p, Channels(p)));
        }
        return audio;
    }

    /// <summary>
    /// The second timeline: the picture cut at every scene (so every scene is its own clip on the Color page - a
    /// grade per scene, shot matching), named scene markers, and - when the layers were made - the background on V1,
    /// the see-through characters on V2 and the finished picture on V3, switched off (for comparing). The first
    /// timeline (one clip) stays as it is: if this one can't be imported, that one still works.
    /// </summary>
    private void WriteSceneTimeline(VideoJob job, string dir, List<string> speakers, double total, int fps, int width, int height,
        List<SceneMark> marks, bool layers)
    {
        var mp4 = VideoPipeline.StoryMp4(_paths.OutputDir, job.Id);   // (the story itself: its times match the voice tracks)
        long frames = Math.Max(1, (long)Math.Round(total * fps));
        string D(long f) => $"{f}/{fps}s";
        string X(string s) => SecurityElement.Escape(s) ?? "";
        var title = string.IsNullOrWhiteSpace(job.Title) ? "Animated video" : job.Title;
        var x = new StringBuilder();
        x.AppendLine("<?xml version=\"1.0\" encoding=\"UTF-8\"?>");
        x.AppendLine("<!DOCTYPE fcpxml>");
        x.AppendLine("<fcpxml version=\"1.9\">");
        x.AppendLine("  <resources>");
        x.AppendLine($"    <format id=\"r0\" name=\"FFVideoFormat{height}p{fps}\" frameDuration=\"1/{fps}s\" width=\"{width}\" height=\"{height}\"/>");
        x.AppendLine($"    <asset id=\"r1\" name=\"{X(title)} (picture)\" start=\"0s\" duration=\"{D(frames)}\" hasVideo=\"1\" hasAudio=\"1\" format=\"r0\" audioSources=\"1\" audioChannels=\"2\" audioRate=\"44100\">");
        x.AppendLine($"      <media-rep kind=\"original-media\" src=\"{X(Url(mp4))}\"/>");
        x.AppendLine("    </asset>");
        if (layers)
        {
            x.AppendLine($"    <asset id=\"rb\" name=\"{X(title)} (background)\" start=\"0s\" duration=\"{D(frames)}\" hasVideo=\"1\" format=\"r0\">");
            x.AppendLine($"      <media-rep kind=\"original-media\" src=\"{X(Url(Path.Combine(dir, "layers", "background.mp4")))}\"/>");
            x.AppendLine("    </asset>");
            x.AppendLine($"    <asset id=\"rc\" name=\"{X(title)} (characters)\" start=\"0s\" duration=\"{D(frames)}\" hasVideo=\"1\" format=\"r0\">");
            x.AppendLine($"      <media-rep kind=\"original-media\" src=\"{X(Url(Path.Combine(dir, "layers", "characters.mov")))}\"/>");
            x.AppendLine("    </asset>");
        }
        int n = 2;
        var audio = AudioTracks(dir, speakers, ref n);
        foreach (var a in audio)
        {
            x.AppendLine($"    <asset id=\"{a.Id}\" name=\"{X(a.Name)}\" start=\"0s\" duration=\"{D(frames)}\" hasAudio=\"1\" audioSources=\"1\" audioChannels=\"{a.Channels}\" audioRate=\"44100\">");
            x.AppendLine($"      <media-rep kind=\"original-media\" src=\"{X(Url(a.File))}\"/>");
            x.AppendLine("    </asset>");
        }
        x.AppendLine("  </resources>");
        x.AppendLine("  <library>");
        x.AppendLine("    <event name=\"Animated Video Studio\">");
        x.AppendLine($"      <project name=\"{X(title)} – scenes{(layers ? " + layers" : "")}\">");
        x.AppendLine($"        <sequence format=\"r0\" duration=\"{D(frames)}\" tcStart=\"0s\" tcFormat=\"NDF\" audioLayout=\"stereo\" audioRate=\"48k\">");
        x.AppendLine("          <spine>");
        for (int i = 0; i < marks.Count; i++)
        {
            var m = marks[i];
            long len = Math.Max(1, m.EndFrame - m.Frame);
            var main = layers ? "rb" : "r1";
            x.AppendLine($"            <asset-clip ref=\"{main}\" name=\"{X(m.Name)}\" offset=\"{D(m.Frame)}\" start=\"{D(m.Frame)}\" duration=\"{D(len)}\" format=\"r0\" tcFormat=\"NDF\">");
            if (!layers) x.AppendLine("              <adjust-volume amount=\"-96dB\"/>");
            x.AppendLine($"              <marker start=\"{D(m.Frame)}\" duration=\"1/{fps}s\" value=\"{X(m.Name)}\" note=\"{X(m.Note)}\"/>");
            if (layers)
            {
                x.AppendLine($"              <asset-clip ref=\"rc\" lane=\"1\" name=\"Characters – {X(m.Name)}\" offset=\"{D(m.Frame)}\" start=\"{D(m.Frame)}\" duration=\"{D(len)}\" format=\"r0\"/>");
                x.AppendLine($"              <asset-clip ref=\"r1\" lane=\"2\" enabled=\"0\" name=\"Finished picture – {X(m.Name)}\" offset=\"{D(m.Frame)}\" start=\"{D(m.Frame)}\" duration=\"{D(len)}\" format=\"r0\">");
                x.AppendLine("                <adjust-volume amount=\"-96dB\"/>");
                x.AppendLine("              </asset-clip>");
            }
            if (i == 0)
            {
                // the sound tracks hang on the first scene's clip and run the whole video
                int lane = -1;
                foreach (var a in audio)
                    x.AppendLine($"              <asset-clip ref=\"{a.Id}\" lane=\"{lane--}\" name=\"{X(a.Name)}\" offset=\"0s\" start=\"0s\" duration=\"{D(frames)}\"/>");
            }
            x.AppendLine("            </asset-clip>");
        }
        x.AppendLine("          </spine>");
        x.AppendLine("        </sequence>");
        x.AppendLine("      </project>");
        x.AppendLine("    </event>");
        x.AppendLine("  </library>");
        x.AppendLine("</fcpxml>");
        File.WriteAllText(Path.Combine(dir, SafeName(title) + " - scenes" + (layers ? " + layers" : "") + ".fcpxml"), x.ToString(), new UTF8Encoding(false));
    }

    /// <summary>FCPXML 1.9 (DaVinci Resolve: File › Import › Timeline). Every track starts at 0 and lasts the whole video.</summary>
    private void WriteTimeline(VideoJob job, string dir, List<string> speakers, double total, int fps, int width, int height,
        List<SceneMark>? marks = null)
    {
        var mp4 = VideoPipeline.StoryMp4(_paths.OutputDir, job.Id);   // (the story itself: its times match the voice tracks)
        long frames = Math.Max(1, (long)Math.Round(total * fps));
        string D(long f) => $"{f}/{fps}s";
        string X(string s) => SecurityElement.Escape(s) ?? "";
        var title = string.IsNullOrWhiteSpace(job.Title) ? "Animated video" : job.Title;
        var x = new StringBuilder();
        x.AppendLine("<?xml version=\"1.0\" encoding=\"UTF-8\"?>");
        x.AppendLine("<!DOCTYPE fcpxml>");
        x.AppendLine("<fcpxml version=\"1.9\">");
        x.AppendLine("  <resources>");
        x.AppendLine($"    <format id=\"r0\" name=\"FFVideoFormat{height}p{fps}\" frameDuration=\"1/{fps}s\" width=\"{width}\" height=\"{height}\"/>");
        x.AppendLine($"    <asset id=\"r1\" name=\"{X(title)} (picture)\" start=\"0s\" duration=\"{D(frames)}\" hasVideo=\"1\" hasAudio=\"1\" format=\"r0\" audioSources=\"1\" audioChannels=\"2\" audioRate=\"44100\">");
        x.AppendLine($"      <media-rep kind=\"original-media\" src=\"{X(Url(mp4))}\"/>");
        x.AppendLine("    </asset>");
        int n = 2;
        // the voices (one track per speaker), the music and - new - the sound effects, each on its own track
        var audio = AudioTracks(dir, speakers, ref n);
        foreach (var a in audio)
        {
            int ch = a.Channels;
            x.AppendLine($"    <asset id=\"{a.Id}\" name=\"{X(a.Name)}\" start=\"0s\" duration=\"{D(frames)}\" hasAudio=\"1\" audioSources=\"1\" audioChannels=\"{ch}\" audioRate=\"44100\">");
            x.AppendLine($"      <media-rep kind=\"original-media\" src=\"{X(Url(a.File))}\"/>");
            x.AppendLine("    </asset>");
        }
        x.AppendLine("  </resources>");
        x.AppendLine("  <library>");
        x.AppendLine("    <event name=\"Animated Video Studio\">");
        x.AppendLine($"      <project name=\"{X(title)}\">");
        x.AppendLine($"        <sequence format=\"r0\" duration=\"{D(frames)}\" tcStart=\"0s\" tcFormat=\"NDF\" audioLayout=\"stereo\" audioRate=\"48k\">");
        x.AppendLine("          <spine>");
        x.AppendLine($"            <asset-clip ref=\"r1\" name=\"{X(title)} (picture)\" offset=\"0s\" start=\"0s\" duration=\"{D(frames)}\" format=\"r0\" tcFormat=\"NDF\">");
        x.AppendLine("              <adjust-volume amount=\"-96dB\"/>");   // the finished mix is muted: the separate tracks below are heard
        foreach (var m in marks ?? new List<SceneMark>())
            x.AppendLine($"              <marker start=\"{D(m.Frame)}\" duration=\"1/{fps}s\" value=\"{X(m.Name)}\" note=\"{X(m.Note)}\"/>");
        int lane = -1;
        foreach (var a in audio)
            x.AppendLine($"              <asset-clip ref=\"{a.Id}\" lane=\"{lane--}\" name=\"{X(a.Name)}\" offset=\"0s\" start=\"0s\" duration=\"{D(frames)}\"/>");
        x.AppendLine("            </asset-clip>");
        x.AppendLine("          </spine>");
        x.AppendLine("        </sequence>");
        x.AppendLine("      </project>");
        x.AppendLine("    </event>");
        x.AppendLine("  </library>");
        x.AppendLine("</fcpxml>");
        File.WriteAllText(Path.Combine(dir, SafeName(title) + ".fcpxml"), x.ToString(), new UTF8Encoding(false));
    }

    private static string Readme(VideoJob job) =>
        $"""
        {job.Title} – package for DaVinci Resolve
        ==========================================

        On this PC (fastest):
          1. In the website, press "Send to Resolve" on the video (or keep the folder path it shows).
          2. In DaVinci Resolve: Workspace > Scripts > Animated Video Studio - import
             (install the script once from the website: "Install the Resolve script"),
             or File > Import > Timeline… and choose the .fcpxml file in this folder.

        On another PC: unpack the zip anywhere, import the .fcpxml file, then use
          "Relink Media" (right-click the clips in the Media Pool) and point to this folder.

        Two timelines:
          <title>.fcpxml           V1 the picture as one clip (its own finished sound is muted)
          <title> - scenes….fcpxml the picture cut at every scene (one clip per scene: grade each scene on the
                                   Color page, match shots). With "separate layers": V1 the background,
                                   V2 the characters on a see-through layer, V3 the finished picture (switched off,
                                   for comparing). During the 0.35 s dissolves between scenes the layers are mixed
                                   one by one, so they differ a little from the finished picture there.
          Audio: one track per character's voice (each line at its exact time), the music, the sound effects.
          A blue marker at the start of every scene, named "Scene 2 – village, evening" (who speaks in its note).
          subtitles.srt: import it into the Media Pool and drag it onto the timeline.

        Files: voices\, music.wav, sound_effects.wav, layers\ (background.mp4, characters.mov – ProRes 4444 with
        transparency), subtitles.srt, markers.txt, grade.txt (the colour preset you chose, if any).
        The website never changes the original video: everything here is a copy for editing.

        Then every DaVinci Resolve page works on it: Cut / Edit, Fusion, Color, Fairlight, Deliver.
        """;

    // ---- the package as a zip: made in the background (progress + ✕ Cancel), then saved by the browser
    private sealed class ZipTask
    {
        public string State = "running", Message = "Starting…", JobId = "";
        public int Percent;
        public string? File;
        public long Bytes;
        public readonly CancellationTokenSource Cts = new();
    }

    private readonly System.Collections.Concurrent.ConcurrentDictionary<string, ZipTask> _zips = new();
    private string ZipDir => Path.Combine(_paths.WorkDir, "resolve-zips");

    /// <summary>starts making the zip (picture + every voice track + music + timeline + subtitles); null = no package</summary>
    public string? StartZip(string jobId)
    {
        var dir = PackageDir(jobId);
        var mp4 = VideoPipeline.StoryMp4(_paths.OutputDir, jobId);
        if (!Directory.Exists(dir) || !File.Exists(mp4)) return null;
        Directory.CreateDirectory(ZipDir);
        // zips not saved within a few hours are removed
        foreach (var old in Directory.EnumerateFiles(ZipDir, "*.zip"))
            try { if (File.GetLastWriteTimeUtc(old) < DateTime.UtcNow.AddHours(-6)) File.Delete(old); } catch (IOException) { }
        var id = Guid.NewGuid().ToString("N")[..12];
        var t = new ZipTask { JobId = jobId };
        _zips[id] = t;
        _ = Task.Run(() => MakeZip(t, id, dir, mp4));
        return id;
    }

    private void MakeZip(ZipTask t, string id, string dir, string mp4)
    {
        var zip = Path.Combine(ZipDir, id + ".zip");
        var ct = t.Cts.Token;
        try
        {
            var files = new List<(string Path, string Name, CompressionLevel Level)> { (mp4, Path.GetFileName(mp4), CompressionLevel.NoCompression) };
            foreach (var f in Directory.EnumerateFiles(dir, "*", SearchOption.AllDirectories))
                files.Add((f, Path.GetRelativePath(dir, f).Replace('\\', '/'),
                    f.EndsWith(".wav", StringComparison.OrdinalIgnoreCase) ? CompressionLevel.Fastest : CompressionLevel.Optimal));
            long total = Math.Max(1, files.Sum(f => new FileInfo(f.Path).Length)), done = 0;
            var buf = new byte[1 << 20];
            using (var z = ZipFile.Open(zip, ZipArchiveMode.Create))
            {
                foreach (var (path, name, level) in files)
                {
                    using var src = File.OpenRead(path);
                    using var dst = z.CreateEntry(name, level).Open();
                    int n;
                    while ((n = src.Read(buf, 0, buf.Length)) > 0)
                    {
                        ct.ThrowIfCancellationRequested();
                        dst.Write(buf, 0, n);
                        done += n;
                        lock (t)
                        {
                            t.Percent = (int)(99 * done / total);
                            t.Message = $"Packing {name} – {done / 1048576.0:0} of {total / 1048576.0:0} MB";
                        }
                    }
                }
            }
            lock (t)
            {
                t.File = zip;
                t.Bytes = new FileInfo(zip).Length;
                t.State = "done";
                t.Percent = 100;
                t.Message = $"Ready – {t.Bytes / 1048576.0:0.#} MB";
            }
        }
        catch (Exception ex)
        {
            try { if (File.Exists(zip)) File.Delete(zip); } catch (IOException) { }   // no half-made zip is left
            lock (t)
            {
                if (t.State != "cancelled")
                {
                    t.State = "error";
                    t.Message = "The package could not be made: " + ex.Message;
                }
            }
            if (!ct.IsCancellationRequested) _log.LogWarning(ex, "Resolve zip failed");
        }
    }

    public object? ZipStatus(string id)
    {
        if (!_zips.TryGetValue(id, out var t)) return null;
        lock (t) return new { state = t.State, percent = t.Percent, message = t.Message, bytes = t.Bytes };
    }

    /// <summary>✕ Cancel: stops the packing – and when it had just finished, the zip is deleted too (you didn't want it)</summary>
    public bool CancelZip(string id)
    {
        if (!_zips.TryGetValue(id, out var t)) return false;
        string? finished = null;
        lock (t)
        {
            if (t.State is "cancelled" or "error") return false;
            if (t.State == "done") finished = t.File;
            t.State = "cancelled";
            t.Message = "Cancelled.";
            t.File = null;
        }
        t.Cts.Cancel();
        if (finished != null)
            try { File.Delete(finished); } catch (IOException) { /* being saved right now – removed by the 6-hour clean-up */ }
        return true;
    }

    /// <summary>(file, job id) of a finished zip</summary>
    public (string File, string JobId)? ZipFileOf(string id) =>
        _zips.TryGetValue(id, out var t) && t.State == "done" && t.File != null && File.Exists(t.File) ? (t.File, t.JobId) : null;

    /// <summary>"Send to Resolve": the import script imports this video's timeline next time it runs</summary>
    public string? MarkLatest(string jobId)
    {
        var fcp = MainTimeline(jobId);
        if (fcp is null) return null;
        File.WriteAllText(LatestFile, fcp, new UTF8Encoding(false));
        return fcp;
    }

    public void DeletePackage(string jobId)
    {
        try
        {
            if (Directory.Exists(PackageDir(jobId))) Directory.Delete(PackageDir(jobId), true);
        }
        catch (IOException)
        {
        }
    }

    /// <summary>
    /// The import script for DaVinci Resolve (Lua – runs in the free version from Workspace › Scripts): imports the
    /// timeline chosen with "Send to Resolve" and the subtitles into the current project.
    /// </summary>
    public string LuaScript()
    {
        var latest = LatestFile.Replace("\\", "\\\\");
        return $$"""
        -- Animated Video Studio - import the video chosen with "Send to Resolve" in the website.
        -- Install: copy this file to  %APPDATA%\Blackmagic Design\DaVinci Resolve\Support\Fusion\Scripts\Utility\
        -- Run in DaVinci Resolve: Workspace > Scripts > Animated Video Studio - import
        local latestFile = "{{latest}}"
        local f = io.open(latestFile, "r")
        if not f then
          print("Animated Video Studio: press 'Send to Resolve' on a video in the website first (" .. latestFile .. " is missing).")
          return
        end
        local timelinePath = f:read("*l")
        f:close()
        local resolve = Resolve()
        local pm = resolve:GetProjectManager()
        local project = pm:GetCurrentProject()
        if not project then
          project = pm:CreateProject("Animated Video Studio")
        end
        local mediaPool = project:GetMediaPool()
        local name = timelinePath:match("([^\\/]+)%.fcpxml$") or "Animated video"
        local folder = timelinePath:match("^(.*)[\\/][^\\/]+$")
        local report = {}
        local function try(what, fn)
          local ok, err = pcall(fn)
          table.insert(report, (ok and "  ok   " or "  --   ") .. what .. (ok and "" or (" (" .. tostring(err) .. ")")))
          return ok
        end
        local function exists(p) local h = io.open(p, "r"); if h then h:close(); return true end; return false end

        -- 1. a bin of its own: Animated Video Studio - <title>
        local bin = nil
        try("bin 'Animated Video Studio - " .. name .. "'", function()
          bin = mediaPool:AddSubFolder(mediaPool:GetRootFolder(), "Animated Video Studio - " .. name)
          mediaPool:SetCurrentFolder(bin)
        end)

        -- 2. the timeline (the whole picture as one clip - works in every Resolve)
        local timeline = mediaPool:ImportTimelineFromFile(timelinePath, { timelineName = name, importSourceClips = true })
        if not timeline then
          print("Animated Video Studio: could not import " .. timelinePath .. " - try File > Import > Timeline.")
          return
        end
        table.insert(report, "  ok   timeline '" .. name .. "'")

        -- 3. the second timeline: cut at every scene (+ background / characters layers when they were made)
        local sceneTimeline = nil
        for _, n in ipairs({ " - scenes + layers.fcpxml", " - scenes.fcpxml" }) do
          local p = folder .. "\\" .. name .. n
          if not sceneTimeline and exists(p) then
            try("timeline '" .. name .. n:gsub("%.fcpxml$", "") .. "'", function()
              sceneTimeline = mediaPool:ImportTimelineFromFile(p, { timelineName = name .. n:gsub("%.fcpxml$", ""), importSourceClips = true })
              assert(sceneTimeline, "not imported")
            end)
          end
        end

        -- 4. the clips sorted into bins: Picture / Layers / Voices / Music / Sound effects
        if bin then
          try("clips sorted into bins", function()
            local sub = {}
            local function into(label) if not sub[label] then sub[label] = mediaPool:AddSubFolder(bin, label) end; return sub[label] end
            for _, clip in ipairs(bin:GetClipList()) do
              local n = clip:GetName() or ""
              local target = nil
              if n:find("Voice") then target = "Voices"
              elseif n:find("Music") or n:find("music") then target = "Music"
              elseif n:find("ound effects") or n:find("ound_effects") then target = "Sound effects"
              elseif n:find("background") or n:find("characters") then target = "Layers"
              elseif n:find("%.mp4") or n:find("picture") then target = "Picture" end
              if target then mediaPool:MoveClips({ clip }, into(target)) end
            end
          end)
        end

        -- 5. the subtitles into the Media Pool
        local srt = folder .. "\\subtitles.srt"
        if exists(srt) then try("subtitles in the Media Pool", function() mediaPool:ImportMedia({ srt }) end) end

        -- 6. a named marker at the start of every scene (both timelines)
        local markers = folder .. "\\markers.txt"
        if exists(markers) then
          try("scene markers", function()
            for _, tl in ipairs({ timeline, sceneTimeline }) do
              if tl then
                for line in io.lines(markers) do
                  local frame, mname, note = line:match("^(%d+)\t([^\t]*)\t?(.*)$")
                  if frame then tl:AddMarker(tonumber(frame), "Blue", mname, note or "", 1) end
                end
              end
            end
          end)
        end

        -- 7. the colour preset chosen in the website (a LUT on every video clip; undo: right-click the node > LUT)
        local grade = folder .. "\\grade.txt"
        if exists(grade) then
          local g = io.open(grade, "r"); local lut = g:read("*l"); g:close()
          if lut and exists(lut) then
            try("colour preset " .. (lut:match("([^\\/]+)%.cube$") or lut), function()
              for _, tl in ipairs({ timeline, sceneTimeline }) do
                if tl then
                  for track = 1, tl:GetTrackCount("video") do
                    for _, item in ipairs(tl:GetItemListInTrack("video", track) or {}) do item:SetLUT(1, lut) end
                  end
                end
              end
            end)
          end
        end

        project:SetCurrentTimeline(sceneTimeline or timeline)
        resolve:OpenPage("edit")
        print("Animated Video Studio: imported " .. name)
        for _, r in ipairs(report) do print(r) end
        print("(ok = done, -- = not possible in this Resolve - do that step by hand; the website's guide shows how)")
        """;
    }

    /// <summary>Resolve's script folder of the user the website runs as (null under IIS: a service has no Resolve)</summary>
    public static string? ScriptFolder()
    {
        if (InstallerService.UnderIis) return null;
        var appData = Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData);
        return string.IsNullOrEmpty(appData) ? null
            : Path.Combine(appData, "Blackmagic Design", "DaVinci Resolve", "Support", "Fusion", "Scripts", "Utility");
    }

    public const string ScriptFileName = "Animated Video Studio - import.lua";

    /// <summary>removes the import script from Resolve's Scripts folder again (true = it was there)</summary>
    public bool UninstallScript()
    {
        var folder = ScriptFolder() ?? throw new InvalidOperationException(
            "The website runs under IIS – delete the script from Resolve's Scripts\\Utility folder yourself.");
        var path = Path.Combine(folder, ScriptFileName);
        if (!File.Exists(path)) return false;
        File.Delete(path);
        return true;
    }

    public string InstallScript()
    {
        var folder = ScriptFolder() ?? throw new InvalidOperationException(
            "The website runs under IIS – download the script and copy it into Resolve's Scripts\\Utility folder yourself.");
        Directory.CreateDirectory(folder);
        var path = Path.Combine(folder, ScriptFileName);
        File.WriteAllText(path, LuaScript(), new UTF8Encoding(false));
        return path;
    }

    public static string Num(double v) => v.ToString("0.###", CultureInfo.InvariantCulture);
}
