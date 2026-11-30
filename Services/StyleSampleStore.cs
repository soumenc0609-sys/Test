using System.Text.Json;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// The sample shown on each "Type of cartoon" card: the built-in picture, or your own sample video
/// (uploaded, converted by ffmpeg to a small looping MP4 that plays in every browser). Delete removes the
/// sample completely (video file erased, built-in picture hidden); "Add sample video" puts a new one there.
/// </summary>
public sealed class StyleSampleStore
{
    public const long MaxBytes = 500L * 1024 * 1024;
    private readonly string _dir;
    private readonly string _hiddenFile;
    private readonly ToolRunner _run;
    private readonly ToolLocator _tools;
    private readonly object _lock = new();

    private readonly StudioPaths? _paths;
    private static string? _sharedDir;

    public StyleSampleStore(IWebHostEnvironment env, ToolRunner run, ToolLocator tools, StudioPaths? paths = null)
    {
        _dir = Path.Combine(env.ContentRootPath, "App_Data", "stylesamples");
        Directory.CreateDirectory(_dir);
        _sharedDir = _dir;
        _paths = paths;
        _hiddenFile = Path.Combine(_dir, "hidden.json");
        _run = run;
        _tools = tools;
    }

    public string Dir => _dir;

    /// <summary>🎞 What the sample video of a type looks like (brightness, contrast, strength of colour, warmth, share
    /// of outline - measured by Renderer2D/style_match.py, no AI); the 2D renderer draws every video of that type
    /// towards it. Null = the type has no sample video (or it is not measured yet).</summary>
    public static System.Text.Json.Nodes.JsonNode? LookOf(string? style)
    {
        if (_sharedDir is null || string.IsNullOrEmpty(style) || !Valid(style)) return null;
        try
        {
            var f = Path.Combine(_sharedDir, style + ".look.json");
            if (!File.Exists(f) || !File.Exists(Path.Combine(_sharedDir, style + ".mp4"))) return null;
            var o = System.Text.Json.Nodes.JsonNode.Parse(File.ReadAllText(f));
            return o is System.Text.Json.Nodes.JsonObject j && j["luma"] is not null ? o : null;
        }
        catch (Exception ex) when (ex is IOException or JsonException) { return null; }
    }

    /// <summary>
    /// 🎞 "Make it like the sample video on the card I chose." Only the 2D drawing engine can follow a sample video
    /// (its colours, light and line weight); the 3D types build their own 3D people whatever the sample shows. So a
    /// type that is not a 2D type but carries YOUR sample video is drawn by the 2D engine, in the 2D look nearest to
    /// that sample: a dark sample (a night story) → the Bengali 2D story look, a bright one → the bright folk-tale
    /// look. Returns that 2D type's id, or null when the type is drawn as it is (a 2D type, no sample video of your
    /// own, or the switch is off: ⚙ Settings → "Draw like the sample video of the type I choose").
    /// </summary>
    public static string? DrawnAs(string? style)
    {
        if (!FollowSample || Renderer2DService.Is2D(style) || _sharedDir is null || string.IsNullOrEmpty(style) || !Valid(style)) return null;
        if (!File.Exists(Path.Combine(_sharedDir, style + ".mp4"))) return null;
        double luma = 60;
        try { if (LookOf(style)?["luma"] is { } l) luma = l.GetValue<double>(); }
        catch (Exception) { /* not measured yet: the story look */ }
        return luma >= 90 ? Renderer2DService.FolktaleId : Renderer2DService.StyleId;
    }

    public static bool FollowSample
    {
        get
        {
            try { return _sharedDir is null || !File.Exists(Path.Combine(_sharedDir, "follow.json")) || !File.ReadAllText(Path.Combine(_sharedDir, "follow.json")).Contains("false"); }
            catch (IOException) { return true; }
        }
        set
        {
            try { if (_sharedDir is not null) File.WriteAllText(Path.Combine(_sharedDir, "follow.json"), value ? "{\"on\":true}" : "{\"on\":false}"); }
            catch (IOException) { /* stays as it was */ }
        }
    }

    /// <summary>Measures the sample video of a type (a few seconds); a failure only means the type keeps its own look.</summary>
    public async Task MeasureAsync(string style, CancellationToken ct, string? source = null)
    {
        // (the whole uploaded video when it is still there - the kept sample is only its first 20 seconds)
        var video = source is not null && File.Exists(source) ? source : Path.Combine(_dir, style + ".mp4");
        if (_paths is null || _tools.Python is null || _tools.Ffmpeg is null || !File.Exists(video)) return;
        var script = Path.Combine(Path.GetDirectoryName(_paths.Renderer2DScript)!, "style_match.py");
        if (!File.Exists(script)) return;
        var env = new Dictionary<string, string> { ["PYTHONPATH"] = _paths.PyLibDir, ["PYTHONNOUSERSITE"] = "1", ["PYTHONIOENCODING"] = "utf-8" };
        try
        {
            await _run.RunAsync(_tools.Python, new[] { "-s", script, video, Path.Combine(_dir, style + ".look.json"), "--ffmpeg", _tools.Ffmpeg },
                _dir, null, TimeSpan.FromMinutes(4), ct, env);
        }
        catch (Exception ex) when (ex is not OperationCanceledException) { }
    }

    /// <summary>Sample videos from before this was added: measured once when the website starts.</summary>
    public async Task MeasureMissingAsync()
    {
        foreach (var s in Catalog.Styles)
            if (File.Exists(Path.Combine(_dir, s.Id + ".mp4")) && !File.Exists(Path.Combine(_dir, s.Id + ".look.json")))
                await MeasureAsync(s.Id, CancellationToken.None);
    }

    private static bool Valid(string style) => Catalog.Styles.Any(s => s.Id == style);

    private HashSet<string> Hidden()
    {
        try
        {
            return File.Exists(_hiddenFile)
                ? JsonSerializer.Deserialize<HashSet<string>>(File.ReadAllText(_hiddenFile)) ?? new()
                : new();
        }
        catch (JsonException)
        {
            return new();
        }
    }

    private void SaveHidden(HashSet<string> h) => File.WriteAllText(_hiddenFile, JsonSerializer.Serialize(h));

    /// <summary>per type: {video: url or null, picture: bool (built-in picture shown)}</summary>
    public object All()
    {
        lock (_lock)
        {
            var hidden = Hidden();
            return Catalog.Styles.ToDictionary(s => s.Id, s =>
            {
                var v = Path.Combine(_dir, s.Id + ".mp4");
                return (object)new
                {
                    video = File.Exists(v) ? $"stylesamples/{s.Id}.mp4?v={File.GetLastWriteTimeUtc(v).Ticks}" : null,
                    picture = !hidden.Contains(s.Id),
                    // 🎞 this card's videos are drawn by the 2D engine like its sample video (the name of that 2D look)
                    drawnAs = DrawnAs(s.Id) is { } d ? Catalog.Styles.First(x => x.Id == d).Label.Split(" – ")[0] : null,
                };
            });
        }
    }

    public async Task SaveVideoAsync(string style, string uploaded, CancellationToken ct)
    {
        if (!Valid(style)) throw new ArgumentException("Unknown cartoon type.");
        var ffmpeg = _tools.Ffmpeg ?? throw new ToolMissingException("ffmpeg");
        var tmp = Path.Combine(_dir, style + ".new.mp4");
        // 20 s max, 480 px high, no sound, small file that starts playing at once
        ToolResult r;
        try
        {
            r = await _run.RunAsync(ffmpeg, new[]
            {
                "-y", "-hide_banner", "-loglevel", "error", "-i", uploaded, "-t", "20", "-an",
                "-vf", "scale=-2:'min(480,ih)',scale=trunc(iw/2)*2:trunc(ih/2)*2,fps=24,format=yuv420p",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-movflags", "+faststart", tmp,
            }, _dir, null, TimeSpan.FromMinutes(10), ct);
        }
        catch (OperationCanceledException)
        {
            try { File.Delete(tmp); } catch (IOException) { }   // cancelled: the half-made file goes, the old sample stays
            throw;
        }
        if (r.ExitCode != 0 || !File.Exists(tmp))
        {
            try { File.Delete(tmp); } catch (IOException) { }   // our own half-written file
            throw new ArgumentException("This video could not be read: " + ToolRunner.LastLines(r.OutputTail, 2));
        }
        lock (_lock)
        {
            var dest = Path.Combine(_dir, style + ".mp4");
            File.Move(tmp, dest, true);   // the new sample replaces the old one
            var h = Hidden();
            if (h.Remove(style)) SaveHidden(h);
            try { File.Delete(Path.Combine(_dir, style + ".look.json")); } catch (IOException) { }   // (of the old sample)
        }
        await MeasureAsync(style, ct, uploaded);       // 🎞 the videos of this type are drawn towards the new sample
    }

    /// <summary>
    /// Deletes the sample of a type completely: your sample video file is erased and the built-in picture is
    /// hidden too, so the card is empty until you add a new sample video.
    /// </summary>
    public void Delete(string style)
    {
        if (!Valid(style)) throw new ArgumentException("Unknown cartoon type.");
        lock (_lock)
        {
            var v = Path.Combine(_dir, style + ".mp4");
            if (File.Exists(v)) File.Delete(v);
            try { File.Delete(Path.Combine(_dir, style + ".look.json")); } catch (IOException) { }
            // copies kept by older versions of the website
            var bin = Path.Combine(_dir, "deleted");
            if (Directory.Exists(bin))
                foreach (var old in Directory.GetFiles(bin, style + "-*.mp4"))
                    try { File.Delete(old); } catch (IOException) { }
            var h = Hidden();
            h.Add(style);
            SaveHidden(h);
        }
    }

    public void Restore(string style)
    {
        if (!Valid(style)) throw new ArgumentException("Unknown cartoon type.");
        lock (_lock)
        {
            var h = Hidden();
            if (h.Remove(style)) SaveHidden(h);
        }
    }
}
