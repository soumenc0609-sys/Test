using System.Collections.Concurrent;
using System.Text.Json;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// "🎤 Tell the story": a recording from the browser's microphone (or an uploaded voice recording) becomes text –
/// offline on this PC with Whisper (the same speech-to-text as "Copy a video"; Hindi, Bengali and more).
/// The recording is deleted afterwards.
/// </summary>
public sealed class DictationService
{
    public const long MaxBytes = 200L * 1024 * 1024;
    private readonly ToolRunner _run;
    private readonly ToolLocator _tools;
    private readonly StudioPaths _paths;
    private readonly VideoImportService _import;
    private readonly ILogger<DictationService> _log;
    private readonly SemaphoreSlim _gate = new(1, 1);
    private readonly ConcurrentDictionary<string, Entry> _items = new();

    public DictationService(ToolRunner run, ToolLocator tools, StudioPaths paths, VideoImportService import,
        ILogger<DictationService> log)
    {
        _run = run;
        _tools = tools;
        _paths = paths;
        _import = import;
        _log = log;
    }

    private sealed class Entry
    {
        public string State = "queued", Message = "Waiting…";
        public int Percent;
        public string? Text, Language;
        public List<object>? Segments;
        public readonly CancellationTokenSource Cts = new();
        public DateTime CreatedUtc = DateTime.UtcNow;
    }

    private string Script => Path.Combine(Path.GetDirectoryName(_paths.PhotoScript)!, "transcribe_audio.py");

    public object? Get(string id)
    {
        foreach (var kv in _items.Where(kv => DateTime.UtcNow - kv.Value.CreatedUtc > TimeSpan.FromHours(2)).ToList())
            _items.TryRemove(kv.Key, out _);
        if (!_items.TryGetValue(id, out var e)) return null;
        lock (e) return new { state = e.State, percent = e.Percent, message = e.Message, text = e.Text, language = e.Language, segments = e.Segments };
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

    /// <param name="language">hi-IN / bn-IN / bn-BD (the story language) or "auto"</param>
    public string Start(string audioPath, string language)
    {
        if (_tools.Python is null) throw new ToolMissingException("Python");
        if (_tools.Ffmpeg is null) throw new ToolMissingException("ffmpeg");
        if (!File.Exists(Script)) throw new ArgumentException("PhotoAnalysis\\transcribe_audio.py is missing next to the website. Rebuild / republish.");
        var id = Guid.NewGuid().ToString("N")[..12];
        var e = new Entry();
        _items[id] = e;
        var lang = language.StartsWith("hi", StringComparison.OrdinalIgnoreCase) ? "hi"
            : language.StartsWith("bn", StringComparison.OrdinalIgnoreCase) ? "bn" : "auto";
        _ = Task.Run(() => RunAsync(e, audioPath, lang));
        return id;
    }

    private async Task RunAsync(Entry e, string audioPath, string lang)
    {
        var ct = e.Cts.Token;
        var dir = Path.GetDirectoryName(audioPath)!;
        bool entered = false;
        try
        {
            Set(e, "preparing", 3, "Getting speech-to-text ready…");
            if (!await _import.EnsureWhisperAsync(m => Set(e, "installing", 5, m), ct))
                throw new InvalidOperationException("Speech-to-text (Whisper) could not be installed – check the internet connection and try again.");
            await _gate.WaitAsync(ct);   // one at a time (Whisper uses all processor cores)
            entered = true;
            Set(e, "running", 8, "Reading your recording…");
            var wav = Path.Combine(dir, "speech16k.wav");
            var r = await _run.RunAsync(_tools.Ffmpeg!, new[]
            {
                "-y", "-hide_banner", "-loglevel", "error", "-i", audioPath, "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", wav,
            }, dir, null, TimeSpan.FromMinutes(10), ct);
            if (r.ExitCode != 0 || !File.Exists(wav))
                throw new InvalidOperationException("The recording could not be read: " + ToolRunner.LastLines(r.OutputTail, 2));
            var outJson = Path.Combine(dir, "text.json");
            var env = new Dictionary<string, string>
            {
                ["PYTHONPATH"] = _paths.PyLibDir, ["PYTHONNOUSERSITE"] = "1", ["STUDIO_WHISPER_DIR"] = _import.WhisperModels,
                ["HF_HOME"] = _import.WhisperModels,
            };
            r = await _run.RunAsync(_tools.Python!, new[] { "-s", Script, wav, outJson, "--language", lang, "--model", "medium" }, dir, line =>
            {
                if (!line.StartsWith("DICTATE:", StringComparison.Ordinal)) return;
                var rest = line[8..].Trim();
                var sp = rest.IndexOf(' ');
                if (sp > 0 && int.TryParse(rest[..sp], out var pct)) Set(e, "running", 8 + pct * 90 / 100, rest[(sp + 1)..]);
            }, TimeSpan.FromMinutes(60), ct, env);
            if (!File.Exists(outJson))
                throw new InvalidOperationException("Speech-to-text did not finish: " + ToolRunner.LastLines(r.OutputTail, 3));
            using var doc = JsonDocument.Parse(await File.ReadAllTextAsync(outJson, ct));
            var root = doc.RootElement;
            if (root.TryGetProperty("error", out var err)) throw new InvalidOperationException(err.GetString());
            var segs = root.TryGetProperty("segments", out var sg)
                ? sg.EnumerateArray().Select(s => (object)new
                {
                    start = s.GetProperty("start").GetDouble(), end = s.GetProperty("end").GetDouble(), text = s.GetProperty("text").GetString(),
                }).ToList()
                : new List<object>();
            lock (e)
            {
                e.Text = root.TryGetProperty("text", out var t) ? t.GetString() : "";
                e.Language = root.TryGetProperty("language", out var l) ? l.GetString() : "";
                e.Segments = segs;
                e.State = "done";
                e.Percent = 100;
                e.Message = string.IsNullOrWhiteSpace(e.Text) ? "No speech was heard in the recording." : "Done";
            }
        }
        catch (Exception) when (ct.IsCancellationRequested)
        {
        }
        catch (Exception ex)
        {
            _log.LogWarning(ex, "Dictation failed");
            Set(e, "error", 100, ex is ToolMissingException ? "Missing: " + ex.Message : ex.Message);
        }
        finally
        {
            if (entered) _gate.Release();
            try { Directory.Delete(dir, true); } catch (Exception) { /* the recording is temporary */ }
        }
    }
}
