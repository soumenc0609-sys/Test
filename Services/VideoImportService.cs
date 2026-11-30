using System.Collections.Concurrent;
using System.Globalization;
using System.Text;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;
using AnimatedVideoStudio.Models;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// "Copy a video": analyses an uploaded video (PhotoAnalysis/analyze_video.py: scenes, people, speech, who speaks)
/// and turns it into full-body characters in the library + a script with the same scenes, places, lines and
/// timing. The user can then render it in any cartoon type, or change the story.
/// The first time, the website installs faster-whisper (speech-to-text) into App_Data/pylibs and the model
/// downloads itself into App_Data/whisper-models - no Administrator rights, also under IIS.
/// </summary>
public sealed class VideoImportService
{
    public const long MaxBytes = 1024L * 1024 * 1024;
    private static readonly TimeSpan Keep = TimeSpan.FromHours(2);

    private readonly ToolRunner _run;
    private readonly ToolLocator _tools;
    private readonly StudioPaths _paths;
    private readonly CharacterStore _store;
    private readonly PhotoAnalysisService _photos;
    private readonly ILogger<VideoImportService> _log;
    private readonly SemaphoreSlim _gate = new(1, 1);
    private readonly IHostApplicationLifetime? _life;
    /// <summary>the website is shutting down: a copy that breaks off now is kept and started again next time</summary>
    private bool Stopping => _life?.ApplicationStopping.IsCancellationRequested == true;
    private readonly ConcurrentDictionary<string, Entry> _items = new();

    public VideoImportService(ToolRunner run, ToolLocator tools, StudioPaths paths, CharacterStore store,
        PhotoAnalysisService photos, ILogger<VideoImportService> log, IHostApplicationLifetime? life = null)
    {
        _life = life;
        _run = run;
        _tools = tools;
        _paths = paths;
        _store = store;
        _photos = photos;
        _log = log;
    }

    private sealed class Entry
    {
        public string State = "queued";
        public int Percent;
        public string Message = "Waiting…";
        public JsonObject? Result;
        public string Title = "";
        public DateTime CreatedUtc = DateTime.UtcNow;
        public readonly CancellationTokenSource Cts = new();
    }

    /// <summary>"Cancel": stops the analysis; characters already made from this video are removed again.</summary>
    public bool Cancel(string id)
    {
        if (!_items.TryGetValue(id, out var e)) return false;
        lock (e)
        {
            if (e.State is "done" or "error" or "cancelled") return false;
            e.State = "cancelled";
            e.Message = "Cancelled.";
        }
        e.Cts.Cancel();
        return true;
    }

    private string VideoScript => Path.Combine(Path.GetDirectoryName(_paths.PhotoScript)!, "analyze_video.py");
    private string WhisperMarker => Path.Combine(_paths.PyLibDir, ".ok-whisper");

    /// <summary>installed = the marker AND the packages are there; a marker without them is removed (reinstall)</summary>
    private bool WhisperInstalled
    {
        get
        {
            if (!File.Exists(WhisperMarker)) return false;
            if (Directory.Exists(Path.Combine(_paths.PyLibDir, "faster_whisper")) &&
                Directory.Exists(Path.Combine(_paths.PyLibDir, "ctranslate2"))) return true;
            try { File.Delete(WhisperMarker); } catch (IOException) { }
            return false;
        }
    }
    public string WhisperModels => Path.Combine(Path.GetDirectoryName(_paths.PyLibDir)!, "whisper-models");
    private readonly SemaphoreSlim _whisperInstall = new(1, 1);

    /// <summary>speech-to-text (Whisper) ready? Installs it the first time (also used by "tell the story with the mic")</summary>
    public async Task<bool> EnsureWhisperAsync(Action<string>? status, CancellationToken ct)
    {
        if (WhisperInstalled) return true;
        var py = _tools.Python ?? throw new ToolMissingException("Python");
        await _whisperInstall.WaitAsync(ct);
        try
        {
            if (WhisperInstalled) return true;
            status?.Invoke("Preparing speech-to-text – one-time download of Whisper (about 100 MB, the speech model about 500 MB " +
                           "follows on first use). This can take several minutes…");
            return await InstallWhisperAsync(py, ct);
        }
        finally
        {
            _whisperInstall.Release();
        }
    }

    // the copy survives a restart of the website: the uploaded video waits in App_Data/jobs/import/<id>/ until the copy
    // is finished, and the result is kept in App_Data/jobs/import-results/<id>.json for a day. A copy that was cut off
    // (the website stopped / restarted, Visual Studio stopped debugging …) is started again by itself.
    private string ImportRoot => Path.Combine(_paths.WorkDir, "import");
    private string ResultRoot => Path.Combine(_paths.WorkDir, "import-results");
    private static bool IsId(string? id) => id is { Length: 12 } && id.All(char.IsAsciiHexDigitLower);
    private static readonly TimeSpan KeepLeftovers = TimeSpan.FromHours(24);

    public object? Get(string id)
    {
        foreach (var kv in _items.Where(kv => DateTime.UtcNow - kv.Value.CreatedUtc > Keep).ToList())
            _items.TryRemove(kv.Key, out _);
        if (!IsId(id)) return null;
        if (!_items.TryGetValue(id, out var e))
        {
            // finished before a restart?
            var saved = Path.Combine(ResultRoot, id + ".json");
            if (File.Exists(saved))
            {
                try
                {
                    var o = JsonNode.Parse(File.ReadAllText(saved))!.AsObject();
                    return new { state = (string?)o["state"] ?? "done", percent = 100, message = (string?)o["message"] ?? "Done", result = o["result"] };
                }
                catch (Exception ex) when (ex is IOException or System.Text.Json.JsonException or InvalidOperationException) { return null; }
            }
            // cut off by a restart: start it again
            if (!TryResume(id, out e)) return null;
        }
        lock (e!) return new { state = e.State, percent = e.Percent, message = e.Message, result = e.Result };
    }

    public IEnumerable<RunningTask> Running()
    {
        var list = new List<RunningTask>();
        foreach (var (id, e) in _items)
            lock (e)
                if (e.State is not ("done" or "error" or "cancelled"))
                    list.Add(new RunningTask("import", id, "🎬 Copy a video" + (e.Title.Length > 0 ? " – " + e.Title : ""), e.Percent, e.Message, "studio"));
        return list;
    }

    private bool TryResume(string id, out Entry? e)
    {
        e = null;
        var dir = Path.Combine(ImportRoot, id);
        var video = Directory.Exists(dir) ? Directory.GetFiles(dir, "video.*").FirstOrDefault() : null;
        if (video is null || _tools.Python is null || _tools.Ffmpeg is null) return false;
        var title = File.Exists(Path.Combine(dir, "title.txt")) ? File.ReadAllText(Path.Combine(dir, "title.txt")) : "Copied video";
        var fresh = new Entry { Message = "Starting again – the website was restarted while this video was being copied…", Title = title };
        if (!_items.TryAdd(id, fresh)) { _items.TryGetValue(id, out e); return e != null; }
        e = fresh;
        try { Directory.Delete(Path.Combine(dir, "out"), true); } catch (Exception ex) when (ex is IOException or UnauthorizedAccessException) { }
        _log.LogInformation("Copy a video {Id}: started again after a restart", id);
        _ = Task.Run(() => RunAsync(fresh, video, title, id));
        return true;
    }

    /// <summary>
    /// At start-up: copies cut off by the last stop are started again (newest first, one at a time), uploads older
    /// than a day and old results are removed.
    /// </summary>
    public void ResumeLeftovers()
    {
        try
        {
            if (Directory.Exists(ImportRoot))
                foreach (var d in new DirectoryInfo(ImportRoot).GetDirectories().OrderByDescending(d => d.CreationTimeUtc))
                {
                    if (DateTime.UtcNow - d.CreationTimeUtc > KeepLeftovers || !IsId(d.Name))
                    {
                        try { d.Delete(true); } catch (Exception ex) when (ex is IOException or UnauthorizedAccessException) { }
                        continue;
                    }
                    TryResume(d.Name, out _);
                }
            if (Directory.Exists(ResultRoot))
                foreach (var f in new DirectoryInfo(ResultRoot).GetFiles("*.json").Where(f => DateTime.UtcNow - f.LastWriteTimeUtc > KeepLeftovers))
                    try { f.Delete(); } catch (IOException) { }
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            _log.LogWarning(ex, "Could not look for interrupted video copies");
        }
    }

    private void SaveResult(string id, string state, string message, JsonObject? result)
    {
        try
        {
            Directory.CreateDirectory(ResultRoot);
            var o = new JsonObject { ["state"] = state, ["message"] = message, ["result"] = result?.DeepClone() };
            File.WriteAllText(Path.Combine(ResultRoot, id + ".json"), o.ToJsonString());
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            _log.LogWarning(ex, "Could not keep the result of a video copy");
        }
    }

    /// <summary>🛡 What a copied video gets new, so the copy is the user's own: the people's names, their looks
    /// (clothes, colours, hair - the body type stays) and the places of the scenes. Kept next to the upload, so a
    /// copy started again after a restart is made the same way.</summary>
    /// <remarks>2026-11-29, the user: a copy keeps everything of the video - its scenes, places, houses, voices and
    /// timing - and only the PEOPLE are the studio's own drawings. So the defaults: the names and the places stay, the
    /// looks are new, and <see cref="KeepSound"/> keeps the video's own voice for every line (cut out of its sound
    /// and used like a recording of yours; the lips move to it).</remarks>
    public sealed record CopyOptions(bool NewNames = false, bool NewLooks = true, bool NewScenes = false, string Language = "", bool KeepSound = true)
    {
        public static CopyOptions Read(string folder)
        {
            try
            {
                var o = JsonNode.Parse(File.ReadAllText(Path.Combine(folder, "copy-options.json")))!.AsObject();
                return new CopyOptions((bool?)o["newNames"] ?? true, (bool?)o["newLooks"] ?? true, (bool?)o["newScenes"] ?? true, (string?)o["language"] ?? "",
                    (bool?)o["keepSound"] ?? false);
            }
            catch (Exception ex) when (ex is IOException or System.Text.Json.JsonException or InvalidOperationException or NullReferenceException)
            {
                return new CopyOptions(false, false, false, "", false);     // an upload from before the options: as it was copied then
            }
        }
    }

    // names for the people of a copied video (the story's language decides the letters)
    private static readonly string[] NamesLatin = { "Gopal", "Mohan", "Shyam", "Hari", "Ravi", "Kishan", "Madhav", "Govind", "Ratan", "Tapan", "Nimai", "Kanai", "Balai", "Bishu", "Panchu", "Jadu" };
    private static readonly string[] NamesHindi = { "गोपाल", "मोहन", "श्याम", "हरि", "रवि", "किशन", "माधव", "गोविंद", "रतन", "दीपक", "सुरेश", "रमेश", "महेश", "दिनेश", "अनिल", "मनोज" };
    private static readonly string[] NamesBengali = { "গোপাল", "মোহন", "শ্যাম", "হরি", "রবি", "কানাই", "বলাই", "নিমাই", "রতন", "তপন", "বিশু", "পাঁচু", "যদু", "স্বপন", "সুরেশ", "রমেশ" };

    /// <summary>A new look from the studio for a copied person: the measured body type stays (a child stays a child),
    /// everything that could be recognised from the video - clothes, colours, hair, beard - is the studio's choice.</summary>
    private static void GiveNewLook(CharacterProfile c, int index)
    {
        string[] tops = { "#e6a23c", "#3b82c4", "#4f9d69", "#c0504d", "#8e6bbf", "#2a9d8f", "#d98a3d", "#5b7fa6" };
        string[] bottoms = { "#f4f1e8", "#3a4a5c", "#7a6a55", "#f4f1e8", "#4a5a3c" };
        string[] skins = { "#e8b78c", "#dba878", "#c98a55", "#f0c8a0" };
        string[] outfits = c.Base is "boy" ? new[] { "shorts", "uniform" } : new[] { "kurta", "dhoti", "shirt", "lungi" };
        c.Top = tops[index % tops.Length];
        c.Bottom = bottoms[(index * 3 + 1) % bottoms.Length];
        c.Accent = tops[(index + 3) % tops.Length];
        c.Skin = skins[index % skins.Length];
        c.Outfit = outfits[index % outfits.Length];
        c.Hair = c.Base == "oldman" ? "bald" : index % 3 == 2 ? "curly" : "short";
        c.HairColor = c.Base == "oldman" ? "#e6e3dc" : "#15100d";
        c.Extras = c.Base is "boy" ? new List<string>() : (index % 4) switch
        {
            0 => new List<string> { "mustache" }, 1 => new List<string> { "gamchha" }, 2 => new List<string> { "glasses" }, _ => new List<string> { "mustache", "turban" },
        };
        c.Description = "Designed by the studio for a part in a copied story – nothing of the look comes from the video";
    }

    /// <summary>Another place of the same kind for a copied scene (outdoors stays outdoors, a room stays indoors).</summary>
    private static string OtherPlace(string bg) => bg switch
    {
        "village" => "field", "field" => "forestvillage", "forestvillage" => "village", "forest" => "jungle", "jungle" => "forest",
        "river" => "beach", "beach" => "river", "sea" => "river", "mountain" => "forest", "sky" => "field", "road" => "village",
        "city" => "road", "station" => "city", "room" => "school", "school" => "room", "palace" => "temple", "temple" => "palace",
        "night" => "forestvillage", "haunted" => "abandoned", "abandoned" => "haunted",
        _ => bg,
    };

    /// <summary>Starts the import of a video saved at <paramref name="videoPath"/> (the file is deleted afterwards).</summary>
    public string Start(string videoPath, string title, CopyOptions? options = null)
    {
        options ??= new CopyOptions();
        try
        {
            File.WriteAllText(Path.Combine(Path.GetDirectoryName(Path.GetFullPath(videoPath))!, "copy-options.json"),
                new JsonObject { ["newNames"] = options.NewNames, ["newLooks"] = options.NewLooks, ["newScenes"] = options.NewScenes, ["language"] = options.Language, ["keepSound"] = options.KeepSound }.ToJsonString());
        }
        catch (IOException) { }
        if (_tools.Python is null) throw new ToolMissingException("Python");
        if (_tools.Ffmpeg is null) throw new ToolMissingException("ffmpeg");
        if (!File.Exists(VideoScript))
            throw new ArgumentException("PhotoAnalysis\\analyze_video.py is missing next to the website. Rebuild / republish.");
        // the upload folder's name is the id, so the copy can be found (and started again) after a restart
        var folder = Path.GetFileName(Path.GetDirectoryName(Path.GetFullPath(videoPath)) ?? "");
        var id = IsId(folder) ? folder : Guid.NewGuid().ToString("N")[..12];
        try { File.WriteAllText(Path.Combine(Path.GetDirectoryName(videoPath)!, "title.txt"), title ?? ""); }
        catch (IOException) { }
        var e = new Entry { Title = title ?? "" };
        _items[id] = e;
        _ = Task.Run(() => RunAsync(e, videoPath, title ?? "", id));
        return id;
    }

    private static void Set(Entry e, string state, int pct, string msg)
    {
        lock (e)
        {
            if (e.State == "cancelled") return;   // keeps showing "cancelled"
            e.State = state;
            e.Percent = Math.Clamp(pct, 0, 100);
            e.Message = msg;
        }
    }

    private async Task RunAsync(Entry e, string videoPath, string title, string id)
    {
        var work = Path.GetDirectoryName(videoPath)!;
        var ct = e.Cts.Token;
        var made = new JsonArray();
        bool entered = false;
        var copy = CopyOptions.Read(work);
        try
        {
            if (_gate.CurrentCount == 0)
                Set(e, "queued", 1, "Waiting – another video is being copied first. It starts by itself when that one is finished.");
            await _gate.WaitAsync(ct);
            entered = true;
            var py = _tools.Python!;
            var notes = new List<string>();
            // the one-time downloads (MediaPipe, Whisper) can be cancelled too: their "installed" markers are only
            // written after a complete, working install, so a cancelled download is simply done again next time
            notes.AddRange(await _photos.EnsureMediaPipeAsync(m => Set(e, "installing", 2, m), ct));
            if (!WhisperInstalled)
            {
                Set(e, "installing", 4, "Preparing speech-to-text – one-time download of Whisper (program ~100 MB + model ~500 MB on " +
                                        "the first video). This can take several minutes – ✕ Cancel stops it, it is tried again next time…");
                if (!await EnsureWhisperAsync(null, ct))
                    notes.Add("Speech-to-text (Whisper) could not be installed – the lines are left empty, write them yourself. " +
                              "Check the internet connection and try again later.");
            }
            ct.ThrowIfCancellationRequested();

            // 1. analyse the video
            Set(e, "analysing", 8, "Looking at the video: scenes, people, speech…");
            var outDir = Path.Combine(work, "out");
            Directory.CreateDirectory(WhisperModels);
            var env = new Dictionary<string, string>
            {
                ["PYTHONPATH"] = _paths.PyLibDir, ["PYTHONNOUSERSITE"] = "1", ["STUDIO_WHISPER_DIR"] = WhisperModels,
                ["HF_HOME"] = WhisperModels,
            };
            // 🗣 the language of the story (chosen on the page) is given to the speech-to-text: it then writes every line
            // in that language's own letters. Left to guess, it took the language from the first half minute - music, a
            // title - and wrote a whole Bengali story in Hindi or English letters.
            var pageLang = copy.Language.ToLowerInvariant() switch { var l when l.StartsWith("bn") => "bn", var l when l.StartsWith("hi") => "hi", var l when l.StartsWith("en") => "en", _ => "" };
            var pyArgs = new List<string> { "-s", VideoScript, videoPath, outDir, "--ffmpeg", _tools.Ffmpeg!, "--whisper-model", "large-v3" };   // (🗣 "small" missed many Bengali words; it falls back to medium / small by itself)
            // (as a preference, not an order: five stretches of the video vote on the language that is really spoken)
            if (pageLang.Length > 0) pyArgs.AddRange(new[] { "--prefer", pageLang });
            var r = await _run.RunAsync(py, pyArgs,
                work, line =>
                {
                    var m = Regex.Match(line ?? "", @"^VIDEO:\s*(\d+)\s*(.*)$");
                    if (m.Success) Set(e, "analysing", 8 + int.Parse(m.Groups[1].Value) * 72 / 100, m.Groups[2].Value);
                }, TimeSpan.FromMinutes(180), ct, env);   // (the bigger speech model needs longer on a 20-minute video)
            var jsonPath = Path.Combine(outDir, "video.json");
            if (!File.Exists(jsonPath))
                throw new InvalidOperationException("The video analysis did not finish: " + ToolRunner.LastLines(r.OutputTail, 4));
            var video = JsonNode.Parse(await File.ReadAllTextAsync(jsonPath)) as JsonObject
                        ?? throw new InvalidOperationException("The video analysis gave no result.");
            if (video["error"] is { } err) throw new ArgumentException(err.GetValue<string>());
            foreach (var n in video["notes"] as JsonArray ?? new JsonArray())
            {
                if (n is null) continue;
                var text = n.GetValue<string>();
                if (text.StartsWith("speech-to-text not installed", StringComparison.Ordinal))
                {
                    // the next copy installs it again (see WhisperInstalled)
                    try { File.Delete(WhisperMarker); } catch (IOException) { }
                    text = "The speech could not be turned into text this time (speech-to-text is missing or broken – it is " +
                           "installed again with the next copy). The scenes have no dialogue: write the lines yourself or copy the video again.";
                }
                notes.Add(text);
            }

            // 2. every person -> a full-body character in the library
            var people = (video["people"] as JsonArray ?? new JsonArray()).OfType<JsonObject>().ToList();
            var names = new Dictionary<string, string>();
            // characters are named after the video ("my story 1", "my story 2" …)
            var baseName = Regex.Replace(title ?? "", @"[^\p{L}\p{M}\p{N} ]+", " ").Trim();
            baseName = Regex.Replace(baseName, @"\s+", " ");
            if (baseName.Length == 0) baseName = "Person";
            if (baseName.Length > 28) baseName = baseName[..28].Trim();
            for (int i = 0; i < people.Count; i++)
            {
                ct.ThrowIfCancellationRequested();
                var p = people[i];
                var pid = p["id"]?.GetValue<string>() ?? "p" + (i + 1);
                Set(e, "characters", 80 + 18 * i / Math.Max(1, people.Count), $"Making character {i + 1} of {people.Count}…");
                var photo = Path.Combine(outDir, p["photo"]?.GetValue<string>() ?? "");
                if (!File.Exists(photo)) continue;
                JsonObject a;
                try
                {
                    a = await _photos.AnalyzeImageAsync(photo, Path.Combine(work, "people"), null,
                        p["fullBody"]?.GetValue<bool>() == true, ct);
                }
                catch (Exception ex) when (!ct.IsCancellationRequested)
                {
                    notes.Add($"Person {i + 1} could not be analysed ({ex.Message}).");
                    continue;
                }
                double secs = p["seconds"]?.GetValue<double>() ?? 0;
                // 🛡 the new video is made by the studio's own code only: the person is only MEASURED (body type, skin,
                // hair, clothes colours, beard …) and drawn anew by the cartoon renderer - the cut-out photo of the
                // person in the uploaded video is never used as the character's picture, and it is deleted at once
                // (before, the 2D renderer animated that cut-out, so the original people's pixels were in the cartoon)
                // 🛡 new names / new looks when asked (the boxes under "Copy a video")
                var vlang = (video["language"]?.GetValue<string>() ?? "").ToLowerInvariant();
                var pool = vlang == "bn" ? NamesBengali : vlang == "hi" ? NamesHindi : NamesLatin;
                var c = ToCharacter(a, UniqueName(copy.NewNames ? pool[i % pool.Length] : $"{baseName} {i + 1}"), secs);
                if (copy.NewLooks) GiveNewLook(c, i);
                DeletePhotoFiles(Str(a, "photo"));
                var saved = _store.Save(c);
                names[pid] = saved.Name;
                made.Add(new JsonObject
                {
                    ["name"] = saved.Name, ["id"] = saved.Id, ["fullBody"] = false, ["photoUrl"] = null, ["bodyUrl"] = null,
                    ["drawn"] = true, ["base"] = saved.Base, ["top"] = saved.Top, ["bottom"] = saved.Bottom, ["skin"] = saved.Skin,
                    ["seconds"] = Math.Round(secs, 1), ["limited"] = null,
                });
            }
            if (people.Count == 0) notes.Add("No people were found in the video (animals, birds and cartoon drawings are not recognised).");
            if (made.Count > 0)
                notes.Add($"{made.Count} character(s) were added to your library as " +
                          (copy.NewNames ? string.Join(", ", made.OfType<JsonObject>().Select(m => (string?)m["name"])) + " (new names)" : $"\"{baseName} 1…\"") +
                          ". Man / woman is not guessed: open each one on the Characters page to set the type, voice and name.");
            if (made.Count > 0 && copy.NewLooks)
                notes.Add("🛡 The characters got new clothes, colours and hair from the studio – only the body type (man, child, old …) follows the video.");
            if (copy.NewScenes)
                notes.Add("🛡 The places were changed to other places of the same kind (a village became fields, a room a school …). Pick another place on any scene card.");

            // 3. the script: same scenes, places, time of day, cast, lines and length
            var lang = (video["language"]?.GetValue<string>() ?? "").ToLowerInvariant();
            var language = lang switch { "bn" => "bn-IN", "hi" => "hi-IN", _ => "" };
            if (lang is not ("" or "bn" or "hi"))
                notes.Add($"The speech is in \"{lang}\". The voices only speak Hindi and Bengali – translate the lines or the voices will read them as they are.");
            var unclear = new JsonArray();
            // 3a. 🖼 the same places: the picture of every scene's place (the people painted out of it by the analysis)
            // becomes that scene's place, redrawn as a cartoon drawing - the houses, trees and rooms of the video
            if (!copy.NewScenes)
            {
                int plates = 0;
                foreach (var s in (video["scenes"] as JsonArray ?? new JsonArray()).OfType<JsonObject>())
                {
                    var plate = s["plate"]?.GetValue<string>();
                    if (string.IsNullOrEmpty(plate) || plate.Contains('/') || plate.Contains('\\')) continue;
                    if (LinePictures.AddScenePlate(Path.Combine(outDir, plate)) is { } plateId) { s["plateId"] = plateId; plates++; }
                }
                if (plates > 0)
                    notes.Add($"🖼 {plates} scene(s) keep their own place: a frame of each scene (the people taken out) is redrawn as a cartoon drawing and the studio's people act in front of it. Tick \"Places of the scenes\" to get the studio's own places instead.");
            }
            // 3b. 🔊 the same voices: every line's own stretch of the video's sound is kept like a recording of yours
            if (copy.KeepSound && _tools.Ffmpeg is { } ffmpegExe)
            {
                int kept = 0;
                Directory.CreateDirectory(_paths.RecordingsDir);
                foreach (var l in (video["scenes"] as JsonArray ?? new JsonArray()).OfType<JsonObject>()
                             .SelectMany(s => (s["lines"] as JsonArray ?? new JsonArray()).OfType<JsonObject>()))
                {
                    ct.ThrowIfCancellationRequested();
                    double a = l["start"]?.GetValue<double>() ?? 0, b = l["end"]?.GetValue<double>() ?? 0;
                    if (b - a < 0.25 || b - a > 90 || string.IsNullOrWhiteSpace(l["text"]?.GetValue<string>())) continue;
                    var recId = Guid.NewGuid().ToString("N")[..16];
                    var wav = Path.Combine(_paths.RecordingsDir, recId + ".wav");
                    // (a breath before and after the words; rumble out; the same format as a voice recorded on the page)
                    var cut = await _run.RunAsync(ffmpegExe, new[]
                    {
                        "-y", "-hide_banner", "-loglevel", "error", "-ss", Math.Max(0, a - 0.06).ToString("0.###", CultureInfo.InvariantCulture),
                        "-t", (b - a + 0.14).ToString("0.###", CultureInfo.InvariantCulture), "-i", videoPath, "-vn",
                        "-af", "highpass=f=80,afade=t=in:d=0.03,areverse,afade=t=in:d=0.05,areverse",
                        "-ac", "1", "-ar", "44100", "-c:a", "pcm_s16le", wav,
                    }, work, null, TimeSpan.FromMinutes(2), ct);
                    if (cut.ExitCode == 0 && File.Exists(wav) && new FileInfo(wav).Length > 4000) { l["rec"] = recId; kept++; }
                    else { try { File.Delete(wav); } catch (IOException) { } }
                }
                if (kept > 0)
                    notes.Add($"🔊 {kept} line(s) keep the voice of the video itself (with whatever music lies under it there); the drawn people move their lips to it. Untick \"Keep the voices of the video\" to have the studio's own voices speak the lines.");
            }
            var script = BuildScript(video, names, copy.NewScenes, unclear);
            int unheard = unclear.Count(u => (u?["text"]?.GetValue<string>() ?? "").Length == 0);
            if (unclear.Count > 0)
                notes.Add($"⚠ {unclear.Count} line(s) were not heard clearly" + (unheard > 0 ? $" ({unheard} of them could not be written at all)" : "") +
                          " – they are listed above the characters: read them, correct the words, and only then confirm. " +
                          "Nothing is guessed or put into another language.");
            // ✍ the lines are retold in our own words (rule-based, StoryRetell); the words as heard are kept so the
            // page can switch back
            var original = script;
            var retold = StoryRetell.RetellScript(script, lang is "hi" or "en" ? lang : "bn");
            script = retold.Script;
            if (retold.Lines > 0)
                notes.Add($"✍ {retold.Changed} of {retold.Lines} line(s) were retold in our own words (about " +
                          $"{retold.Share * 100:0} % of the words changed: words that mean the same, a few openers and tag questions). " +
                          "Read them and put more into your own words where you like – the story itself is still the original's.");
            int spoken = script.Split('\n').Count(l => l.Length > 0 && l[0] != '[' && l.Contains(": "));
            bool speechBroken = notes.Any(x => x.StartsWith("The speech could not", StringComparison.Ordinal) ||
                                               x.StartsWith("speech", StringComparison.Ordinal) || x.StartsWith("the sound could not", StringComparison.Ordinal));
            if (spoken == 0)
                notes.Add(speechBroken
                    ? "The dialogue could not be copied (see the note above), but the scenes and characters were – write what the characters say in the scenes below."
                    : "No speech was found in the video, so the scenes have no dialogue yet – write what the characters say in the scenes below.");

            ct.ThrowIfCancellationRequested();
            lock (e)
            {
                e.Result = new JsonObject
                {
                    ["title"] = title, ["language"] = language, ["script"] = script, ["originalScript"] = original,
                    ["retold"] = retold.Changed, ["retoldShare"] = Math.Round(retold.Share * 100), ["characters"] = made, ["unclear"] = unclear,
                    ["scenes"] = (video["scenes"] as JsonArray)?.Count ?? 0, ["lines"] = spoken,
                    ["duration"] = video["duration"]?.GetValue<double>() ?? 0,
                    ["notes"] = new JsonArray(notes.Select(n => (JsonNode?)JsonValue.Create(n)).ToArray()),
                };
                e.State = "done";
                e.Percent = 100;
                e.Message = "Done";
            }
            SaveResult(id, "done", "Done", e.Result);
        }
        catch (Exception) when (ct.IsCancellationRequested)
        {
            // cancelled: the characters made from this video are removed again, nothing is left behind
            foreach (var c in made.OfType<JsonObject>())
                try { _store.Delete(c["id"]!.GetValue<string>()); } catch (Exception ex) { _log.LogWarning(ex, "Could not remove a cancelled import character"); }
        }
        catch (Exception) when (Stopping)
        {
            _log.LogInformation("Copy a video {Id}: cut off by the website stopping - it starts again next time", id);
        }
        catch (Exception ex)
        {
            _log.LogWarning(ex, "Video import failed");
            Set(e, "error", 100, ex is ArgumentException or ToolMissingException ? ex.Message : "The video could not be analysed: " + ex.Message);
            SaveResult(id, "error", e.Message, null);
        }
        finally
        {
            if (entered) _gate.Release();
            try
            {
                if (!Stopping) Directory.Delete(work, true); // the uploaded video is not kept
            }
            catch (IOException)
            {
            }
            catch (UnauthorizedAccessException)
            {
            }
        }
    }

    /// <summary>
    /// Which limbs of a whole-body character could not be cut out (e.g. a drawn figure with the arms drawn against
    /// the body): "arms", "legs", "arms and legs" – or null when it can move everything.
    /// </summary>
    private string? MovementLimits(string photoId)
    {
        try
        {
            var bp = Path.Combine(_store.PhotoDir, photoId + ".bp.json");
            if (!File.Exists(bp)) return null;
            var root = JsonNode.Parse(File.ReadAllText(bp)) as JsonObject;
            if (root?["parts"] is not JsonObject parts) return null;
            bool arms = parts.ContainsKey("uarm_L") && parts.ContainsKey("uarm_R");
            // long clothes (saree, robe) never get separate legs – the dress sways instead, that is fine
            bool legs = parts.ContainsKey("leg_L") && parts.ContainsKey("leg_R") ||
                        root["long"] is JsonValue lv && lv.TryGetValue<bool>(out var isLong) && isLong;
            return (arms, legs) switch
            {
                (true, true) => null,
                (false, true) => "arms",
                (true, false) => "legs",
                _ => "arms and legs",
            };
        }
        catch (Exception ex) when (ex is IOException or System.Text.Json.JsonException or InvalidOperationException)
        {
            return null;
        }
    }

    private string UniqueName(string name)
    {
        if (_store.Find(name) is null) return name;
        for (int k = 2; ; k++)
            if (_store.Find($"{name} {(char)('a' + k - 1)}") is null) return $"{name} {(char)('a' + k - 1)}";
    }

    private static string? Str(JsonObject a, string key) => a[key] is JsonValue v && v.TryGetValue<string>(out var s) ? s : null;

    /// <summary>photo analysis result -> a character (full body when the photo shows the whole person)</summary>
    private static CharacterProfile ToCharacter(JsonObject a, string name, double seconds)
    {
        var age = Str(a, "age");
        var build = Str(a, "build");
        var b = age == "child" ? "boy" : age == "elder" ? "oldman" : build == "heavy" ? "fatman" : "man";
        var hair = Str(a, "hairLength") switch { "none" => "bald", "long" => "long", _ => "short" };
        var outfit = Str(a, "garment") switch
        {
            "long_one_piece" => "robe", "top_long_skirt" => "dhoti", "top_shorts" => "shorts", _ => "shirt",
        };
        var extras = new List<string>();
        if (a["beard"]?.GetValue<bool>() == true) extras.Add("beard");
        if (a["mustache"]?.GetValue<bool>() == true) extras.Add("mustache");
        bool body = a["bodyPhoto"]?.GetValue<bool>() == true;
        return new CharacterProfile
        {
            Name = name, Base = b, Voice = Catalog.VoiceForBase(b),
            Skin = Str(a, "skin") ?? "", HairColor = Str(a, "hairColor") ?? "", Top = Str(a, "top") ?? "",
            Bottom = Str(a, "bottom") ?? Str(a, "top") ?? "", Hair = hair, Outfit = outfit, Extras = extras,
            // no Photo / BodyPhoto: the character is drawn by the studio from these measurements only (🛡 own artwork)
            Proportion = "realistic", Photo = "", BodyPhoto = false,
            Description = $"Drawn by the studio after a person in an uploaded video ({seconds:0} s on screen) – " +
                          "only body type and colours were measured, no picture of the person is used",
        };
    }

    /// <summary>removes the cut-out photo files the analysis made of a person (they are never used for a character)</summary>
    private void DeletePhotoFiles(string? photoId)
    {
        if (string.IsNullOrEmpty(photoId) || photoId.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0 || photoId.Contains("..")) return;
        try
        {
            foreach (var f in Directory.GetFiles(_store.PhotoDir, photoId + ".*"))
                try { File.Delete(f); } catch (IOException) { }
        }
        catch (DirectoryNotFoundException)
        {
        }
    }

    private static readonly HashSet<string> Bgs = Catalog.Backgrounds.Select(x => x.Id).ToHashSet();

    /// <param name="unclear">filled with the lines the speech-to-text was not sure of: which scene, which line of
    /// that scene (-1 = nothing could be written, the line is not in the script), when in the video, the words</param>
    private static string BuildScript(JsonObject video, Dictionary<string, string> names, bool newPlaces = false, JsonArray? unclear = null)
    {
        var sb = new StringBuilder();
        var scenes = (video["scenes"] as JsonArray ?? new JsonArray()).OfType<JsonObject>().ToList();
        foreach (var s in scenes)
        {
            double a = s["start"]?.GetValue<double>() ?? 0, b = s["end"]?.GetValue<double>() ?? a;
            var bg = s["background"]?.GetValue<string>() ?? "village";
            if (!Bgs.Contains(bg)) bg = "village";
            if (newPlaces) bg = OtherPlace(bg);
            var time = s["time"]?.GetValue<string>() ?? "day";
            if (time is not ("day" or "evening" or "night")) time = "day";
            var cast = (s["cast"] as JsonArray ?? new JsonArray()).Select(x => x?.GetValue<string>() ?? "")
                .Where(names.ContainsKey).Select(x => names[x]).Distinct().Take(ScenePlanner.MaxCast).ToList();
            var dur = Math.Clamp(b - a, 1, 120);
            // 🗣 the WORDS say where a scene is before the colours do: the colours of a frame only tell village / forest /
            // room / night apart - never a palace, a temple, a haunted place, a school or a river bank. What the
            // narrator tells comes first ("রাজা দরবারে বসে আছেন" → the palace); a place the people name counts when
            // the colours only gave a plain village / room / sky / night.
            var sceneLines = (s["lines"] as JsonArray ?? new JsonArray()).OfType<JsonObject>().ToList();
            string LineText(JsonObject ln) => Regex.Replace(ln["text"]?.GetValue<string>() ?? "", @"\s+", " ").Trim();
            bool IsTold(JsonObject ln) => !names.ContainsKey(ln["speaker"]?.GetValue<string>() ?? "Narrator");
            var toldWords = string.Join(" ", sceneLines.Where(IsTold).Select(LineText)).Trim();
            var allWords = string.Join(" ", sceneLines.Select(LineText)).Trim();
            if (!newPlaces)
            {
                string? Named(string words)
                {
                    try { return words.Length == 0 ? null : StoryToScenes.PlaceFromWords(words); }
                    catch (Exception) { return null; }
                }
                var told = Named(toldWords);
                var said = told is null && bg is "village" or "room" or "sky" or "night" ? Named(allWords) : null;
                if ((told ?? said) is { } wordPlace && wordPlace != "night" && Bgs.Contains(wordPlace)) bg = wordPlace;
            }
            // 🖼 the scene's own place as a picture (see RunAsync 3a): it goes on the scene's first spoken line
            var plateTag = !newPlaces && s["plateId"]?.GetValue<string>() is { Length: > 0 } pid0 ? $" {{img:{pid0}}} {{cam:scene}}" : "";
            sb.Append($"[bg={bg}] [time={time}] [dur={dur.ToString("0.#", CultureInfo.InvariantCulture)}]");
            // ("auto" first: what the narrator tells somebody does is played while that line is told, and somebody the
            // words name joins the scene - with only the names, everybody stood still the whole scene)
            if (cast.Count > 0) sb.Append($" [cast=auto, {string.Join(", ", cast)}]");
            sb.Append('\n');
            int lines = 0;
            foreach (var l in sceneLines)
            {
                var text = Regex.Replace(l["text"]?.GetValue<string>() ?? "", @"\s+", " ").Trim();
                bool doubt = l["unclear"] is JsonValue uv && uv.TryGetValue<bool>(out var ub) && ub;
                if (doubt)
                    unclear?.Add(new JsonObject
                    {
                        ["scene"] = scenes.IndexOf(s), ["line"] = text.Length == 0 ? -1 : lines,
                        ["at"] = l["start"]?.GetValue<double>() ?? a, ["text"] = text,
                        ["speaker"] = names.TryGetValue(l["speaker"]?.GetValue<string>() ?? "", out var un) ? un : "Narrator",
                    });
                if (text.Length == 0) continue;
                var sp = l["speaker"]?.GetValue<string>() ?? "Narrator";
                var who = names.TryGetValue(sp, out var n) ? n : "Narrator";
                sb.Append(who).Append(": ").Append(text);
                // 🔊 the video's own voice for this line, 🖼 the scene's own place on its first line
                if (l["rec"]?.GetValue<string>() is { Length: > 0 } rec) sb.Append($" {{rec:{rec}}}");
                if (lines == 0) sb.Append(plateTag);
                sb.Append('\n');
                lines++;
            }
            sb.Append('\n');   // a scene without speech keeps its length through [dur=…]
        }
        return sb.ToString().TrimEnd() + "\n";
    }

    private async Task<bool> InstallWhisperAsync(string py, CancellationToken ct)
    {
        Directory.CreateDirectory(_paths.PyLibDir);
        var r = await _run.RunAsync(py, new[]
        {
            "-m", "pip", "install", "--disable-pip-version-check", "--no-warn-script-location", "--upgrade",
            "--target", _paths.PyLibDir, "faster-whisper", StudioPaths.ProtobufPin,
        }, null, null, TimeSpan.FromMinutes(30), ct, new Dictionary<string, string> { ["PYTHONNOUSERSITE"] = "1" });
        if (r.ExitCode != 0)
        {
            _log.LogWarning("pip install faster-whisper failed: {Out}", ToolRunner.LastLines(r.OutputTail, 8));
            return false;
        }
        var check = await _run.RunAsync(py, new[] { "-s", "-c", "import faster_whisper; print('ok')" }, null, null,
            TimeSpan.FromMinutes(2), ct,
            new Dictionary<string, string> { ["PYTHONPATH"] = _paths.PyLibDir, ["PYTHONNOUSERSITE"] = "1" });
        if (check.ExitCode != 0)
        {
            _log.LogWarning("faster-whisper installed but does not load: {Out}", ToolRunner.LastLines(check.OutputTail, 6));
            return false;
        }
        await File.WriteAllTextAsync(WhisperMarker, DateTime.UtcNow.ToString("o"), CancellationToken.None);
        return true;
    }
}
