using System.Collections.Concurrent;
using System.Globalization;
using System.Text;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;
using AnimatedVideoStudio.Models;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// 📝 Video → script: an uploaded video's speech as text, by speaker and by scene (PhotoAnalysis/video_script.py).
/// The words come from the offline speech-to-text the website already has for "Copy a video" (Whisper, on this PC);
/// who speaks is worked out from the voices themselves (pitch and tone colour, plain signal processing); scenes
/// follow the picture cuts and are never longer than 30 s. The result is edited on the page, exported as .txt or
/// sent to the scene cards. The uploaded video is deleted when the text is ready.
/// A task is found again after a refresh of the page; cut off by a restart of the website it starts again.
/// </summary>
public sealed class VideoScriptService
{
    public const int MaxSceneSeconds = 30;

    private readonly ToolRunner _run;
    private readonly ToolLocator _tools;
    private readonly StudioPaths _paths;
    private readonly VideoImportService _import;
    private readonly ILogger<VideoScriptService> _log;
    private readonly IHostApplicationLifetime? _life;
    private readonly ConcurrentDictionary<string, Entry> _items = new();
    private readonly SemaphoreSlim _gate = new(1, 1);

    public VideoScriptService(ToolRunner run, ToolLocator tools, StudioPaths paths, VideoImportService import,
        ILogger<VideoScriptService> log, IHostApplicationLifetime? life = null)
    {
        _run = run;
        _tools = tools;
        _paths = paths;
        _import = import;
        _log = log;
        _life = life;
    }

    private sealed class Entry
    {
        public string State = "queued", Message = "Waiting…", Title = "", Language = "auto";
        public int Percent;
        public JsonObject? Result;
        public readonly CancellationTokenSource Cts = new();
    }

    public string Root => Path.Combine(_paths.WorkDir, "video-script");
    private string ResultRoot => Path.Combine(_paths.WorkDir, "video-script-results");
    private string Script => Path.Combine(Path.GetDirectoryName(_paths.PhotoScript)!, "video_script.py");
    private bool Stopping => _life?.ApplicationStopping.IsCancellationRequested == true;
    private static bool IsId(string? id) => id is { Length: 12 } && id.All(char.IsAsciiHexDigitLower);

    public string NewUploadFolder()
    {
        var dir = Path.Combine(Root, Guid.NewGuid().ToString("N")[..12]);
        Directory.CreateDirectory(dir);
        return dir;
    }

    /// <summary>Starts the work on a video saved in a folder made by <see cref="NewUploadFolder"/>.</summary>
    public string Start(string videoPath, string title, string language)
    {
        if (_tools.Python is null) throw new ToolMissingException("Python");
        if (_tools.Ffmpeg is null) throw new ToolMissingException("ffmpeg");
        if (!File.Exists(Script)) throw new ArgumentException("PhotoAnalysis\\video_script.py is missing next to the website. Rebuild / republish.");
        var dir = Path.GetDirectoryName(Path.GetFullPath(videoPath))!;
        var id = Path.GetFileName(dir);
        language = language is "hi" or "bn" or "en" ? language : "auto";
        try { File.WriteAllText(Path.Combine(dir, "request.json"), new JsonObject { ["title"] = title, ["language"] = language }.ToJsonString()); }
        catch (IOException) { }
        var e = new Entry { Title = title, Language = language };
        _items[id] = e;
        _ = Task.Run(() => RunAsync(e, videoPath, id));
        return id;
    }

    public object? Get(string id)
    {
        if (!IsId(id)) return null;
        if (!_items.TryGetValue(id, out var e))
        {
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
            // cut off by a restart of the website: the uploaded video is still there - start again
            var dir = Path.Combine(Root, id);
            var video = Directory.Exists(dir) ? Directory.GetFiles(dir, "video.*").FirstOrDefault() : null;
            if (video is null || _tools.Python is null || _tools.Ffmpeg is null) return null;
            string title = "Video", language = "auto";
            try
            {
                var rq = JsonNode.Parse(File.ReadAllText(Path.Combine(dir, "request.json")))!.AsObject();
                title = (string?)rq["title"] ?? title;
                language = (string?)rq["language"] ?? language;
            }
            catch (Exception ex) when (ex is IOException or System.Text.Json.JsonException or InvalidOperationException) { }
            var fresh = new Entry { Title = title, Language = language, Message = "Starting again – the website was restarted…" };
            if (_items.TryAdd(id, fresh)) _ = Task.Run(() => RunAsync(fresh, video, id));
            _items.TryGetValue(id, out e);
            if (e is null) return null;
        }
        lock (e) return new { state = e.State, percent = e.Percent, message = e.Message, result = e.Result };
    }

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

    public IEnumerable<RunningTask> Running()
    {
        var list = new List<RunningTask>();
        foreach (var (id, e) in _items)
            lock (e)
                if (e.State is not ("done" or "error" or "cancelled"))
                    list.Add(new RunningTask("script", id, "📝 Video → script" + (e.Title.Length > 0 ? " – " + e.Title : ""), e.Percent, e.Message, "transcript"));
        return list;
    }

    private static void Set(Entry e, string state, int pct, string msg)
    {
        lock (e)
        {
            if (e.State == "cancelled") return;
            e.State = state;
            e.Percent = Math.Clamp(pct, 0, 100);
            e.Message = msg;
        }
    }

    private async Task RunAsync(Entry e, string videoPath, string id)
    {
        var work = Path.GetDirectoryName(videoPath)!;
        var ct = e.Cts.Token;
        bool entered = false;
        try
        {
            if (_gate.CurrentCount == 0) Set(e, "queued", 1, "Waiting – another video is being read first.");
            await _gate.WaitAsync(ct);
            entered = true;
            Set(e, "installing", 2, "Preparing speech-to-text…");
            if (!await _import.EnsureWhisperAsync(m => Set(e, "installing", 3, m), ct))
                throw new ArgumentException("Speech-to-text (Whisper) could not be installed. Check the internet connection and try again.");
            Directory.CreateDirectory(_import.WhisperModels);
            var outJson = Path.Combine(work, "script.json");
            var env = new Dictionary<string, string>
            {
                ["PYTHONPATH"] = _paths.PyLibDir, ["PYTHONNOUSERSITE"] = "1", ["PYTHONIOENCODING"] = "utf-8",
                ["STUDIO_WHISPER_DIR"] = _import.WhisperModels, ["HF_HOME"] = _import.WhisperModels,
            };
            var r = await _run.RunAsync(_tools.Python!, new[]
            {
                "-s", Script, videoPath, outJson, "--ffmpeg", _tools.Ffmpeg!, "--model", "small",
                "--max-scene", MaxSceneSeconds.ToString(CultureInfo.InvariantCulture), "--language", e.Language,
            }, work, line =>
            {
                var m = Regex.Match(line ?? "", @"^SCRIPT:\s*(\d+)\s*(.*)$");
                if (m.Success && !m.Groups[2].Value.StartsWith("ERROR", StringComparison.Ordinal))
                    Set(e, "working", 4 + int.Parse(m.Groups[1].Value, CultureInfo.InvariantCulture) * 94 / 100, m.Groups[2].Value);
            }, TimeSpan.FromMinutes(180), ct, env);
            if (!File.Exists(outJson))
                throw new InvalidOperationException("The video could not be read: " + ToolRunner.LastLines(r.OutputTail, 3));
            var res = JsonNode.Parse(await File.ReadAllTextAsync(outJson, ct)) as JsonObject
                      ?? throw new InvalidOperationException("The video gave no result.");
            if (res["error"] is { } err) throw new ArgumentException(err.GetValue<string>());

            // the place and the time of day each scene's words name (the same word lists as ✨ Auto) - a suggestion
            foreach (var s in (res["scenes"] as JsonArray ?? new JsonArray()).OfType<JsonObject>())
            {
                var text = string.Join(" ", (s["lines"] as JsonArray ?? new JsonArray()).OfType<JsonObject>().Select(l => (string?)l["text"] ?? ""));
                var bg = StoryToScenes.PlaceFromWords(text);
                s["bg"] = bg is not null && bg != "night" && Catalog.Has(Catalog.Backgrounds, bg) ? bg : "";
                s["time"] = StoryToScenes.TimeFromWords(text, bg ?? "") ?? "";
            }
            res["title"] = e.Title;
            res["maxScene"] = MaxSceneSeconds;
            ct.ThrowIfCancellationRequested();
            lock (e)
            {
                e.Result = res;
                e.State = "done";
                e.Percent = 100;
                e.Message = "Done";
            }
            Save(id, "done", "Done", res);
        }
        catch (Exception) when (ct.IsCancellationRequested)
        {
            // cancelled: nothing is kept
        }
        catch (Exception) when (Stopping)
        {
            _log.LogInformation("Video → script {Id}: cut off by the website stopping - it starts again next time", id);
            return;                                  // (the upload stays, so it can start again)
        }
        catch (Exception ex)
        {
            _log.LogWarning(ex, "Video → script failed");
            Set(e, "error", 100, ex is ArgumentException or ToolMissingException ? ex.Message : "The video could not be read: " + ex.Message);
            Save(id, "error", e.Message, null);
        }
        finally
        {
            if (entered) _gate.Release();
        }
        try { Directory.Delete(work, true); }        // the uploaded video is not kept
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException) { }
    }

    private void Save(string id, string state, string message, JsonObject? result)
    {
        try
        {
            Directory.CreateDirectory(ResultRoot);
            foreach (var f in new DirectoryInfo(ResultRoot).GetFiles("*.json").Where(f => DateTime.UtcNow - f.LastWriteTimeUtc > TimeSpan.FromDays(7)))
                try { f.Delete(); } catch (IOException) { }
            File.WriteAllText(Path.Combine(ResultRoot, id + ".json"),
                new JsonObject { ["state"] = state, ["message"] = message, ["result"] = result?.DeepClone() }.ToJsonString(), new UTF8Encoding(false));
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            _log.LogWarning(ex, "Could not keep the result of Video → script");
        }
    }
}
