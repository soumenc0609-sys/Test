using System.Collections.Concurrent;
using System.Globalization;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// 🎞 Reference frames: a video that is NOT the user's own (downloaded to look at) is used as a guide only.
///   • the video is cut into its shots (ffmpeg's scene-change measure - picture differences, no AI) and one frame of
///     every shot is shown; the user moves, adds or removes the cuts by hand;
///   • a frame can be given to a scene as its 📐 reference: the studio then draws its OWN scene in that frame's time
///     of day, light, colours and layout (LinePictures.ReadingOf / Renderer2D refImage).
/// Nothing of the video itself ever goes into a finished video: its frames are marked (LinePictures.IsReferenceFrame)
/// and the planner only ever uses a marked picture as a reference; its sound is never read at all.
/// Kept in App_Data/refvideo/&lt;id&gt;/ (video, meta.json, frames).
/// </summary>
public static class ReferenceFrames
{
    public const long MaxBytes = 2L << 30;      // 2 GB
    private const double MinShot = 1.0;         // cuts closer together than this are one shot

    public sealed class Meta
    {
        public string Id { get; set; } = "";
        public string Name { get; set; } = "";
        public string File { get; set; } = "";
        public double Duration { get; set; }
        /// <summary>detecting, ready, failed</summary>
        public string Status { get; set; } = "detecting";
        public int Progress { get; set; }
        public string? Error { get; set; }
        /// <summary>where a new shot starts (seconds), in order; the first shot starts at 0</summary>
        public List<double> Cuts { get; set; } = new();
    }

    private static string? _root;
    private static readonly ConcurrentDictionary<string, Meta> Live = new();
    private static readonly ConcurrentDictionary<string, CancellationTokenSource> Running = new();
    private static readonly Regex IdRx = new("^[a-f0-9]{12}$", RegexOptions.Compiled);
    private static readonly JsonSerializerOptions Json = new() { WriteIndented = true };
    private static readonly CultureInfo Inv = CultureInfo.InvariantCulture;

    private static string Dir(string id) => Path.Combine(_root!, id);
    private static string MetaFile(string id) => Path.Combine(Dir(id), "meta.json");

    private static Meta? Load(string id)
    {
        if (_root is null || !IdRx.IsMatch(id)) return null;
        if (Live.TryGetValue(id, out var live)) return live;
        try
        {
            if (!System.IO.File.Exists(MetaFile(id))) return null;
            var m = JsonSerializer.Deserialize<Meta>(System.IO.File.ReadAllText(MetaFile(id)));
            return m is null ? null : Live.GetOrAdd(id, m);
        }
        catch (Exception ex) when (ex is IOException or JsonException) { return null; }
    }

    private static void Save(Meta m)
    {
        try { System.IO.File.WriteAllText(MetaFile(m.Id), JsonSerializer.Serialize(m, Json)); }
        catch (IOException) { /* written again at the next change */ }
    }

    /// <summary>The shots of a video: from each cut to the next (the last one to the end).</summary>
    public static List<(double Start, double End)> Shots(IReadOnlyList<double> cuts, double duration)
    {
        var marks = new List<double> { 0 };
        foreach (var c in cuts.Where(c => c > 0 && c < duration).OrderBy(c => c))
            if (c - marks[^1] >= MinShot - 1e-6) marks.Add(Math.Round(c, 2));
        if (marks.Count > 1 && duration - marks[^1] < MinShot) marks.RemoveAt(marks.Count - 1);
        var shots = new List<(double, double)>();
        for (int i = 0; i < marks.Count; i++) shots.Add((marks[i], i + 1 < marks.Count ? marks[i + 1] : Math.Round(duration, 2)));
        return shots;
    }

    /// <summary>"pts_time:12.345" of the frames ffmpeg's scene filter lets through, and "Duration: 00:22:01.23".</summary>
    public static double? CutTime(string line) =>
        Regex.Match(line, @"pts_time:\s*([0-9]+(?:\.[0-9]+)?)") is { Success: true } m && line.Contains("showinfo", StringComparison.OrdinalIgnoreCase)
            ? double.Parse(m.Groups[1].Value, Inv) : null;

    public static double? DurationOf(string line) =>
        Regex.Match(line, @"Duration:\s*(\d+):(\d\d):(\d\d(?:\.\d+)?)") is { Success: true } m
            ? int.Parse(m.Groups[1].Value, Inv) * 3600 + int.Parse(m.Groups[2].Value, Inv) * 60 + double.Parse(m.Groups[3].Value, Inv) : null;

    private static void Detect(Meta m, string ffmpeg, ToolRunner run)
    {
        var cts = new CancellationTokenSource();
        if (!Running.TryAdd(m.Id, cts)) return;
        m.Status = "detecting";
        m.Progress = 0;
        m.Error = null;
        _ = Task.Run(async () =>
        {
            try
            {
                var cuts = new List<double>();
                var r = await run.RunAsync(ffmpeg, new[]
                {
                    "-hide_banner", "-nostats", "-loglevel", "info", "-i", Path.Combine(Dir(m.Id), m.File), "-an",
                    // (a small picture is enough to see a cut, and many times faster)
                    // (0.20: measured on flat 2D cartoons - 0.30 missed most of the cuts between two framings of the
                    // same place, and everything from 0.08 to 0.20 gave the same cuts)
                    "-vf", "scale=320:-2,select='gt(scene,0.20)',showinfo", "-f", "null", "-",
                }, Dir(m.Id), line =>
                {
                    if (m.Duration <= 0 && DurationOf(line) is { } d) m.Duration = d;
                    if (CutTime(line) is not { } t) return;
                    cuts.Add(t);
                    if (m.Duration > 0) m.Progress = (int)Math.Clamp(t / m.Duration * 100, 0, 99);
                }, TimeSpan.FromHours(2), cts.Token);
                if (m.Duration <= 0) throw new InvalidOperationException("The video could not be read: " + ToolRunner.LastLines(r.OutputTail, 2));
                m.Cuts = Shots(cuts, m.Duration).Skip(1).Select(s => s.Start).ToList();
                m.Status = "ready";
                m.Progress = 100;
            }
            catch (OperationCanceledException) { m.Status = "failed"; m.Error = "Stopped."; }
            catch (Exception ex) { m.Status = "failed"; m.Error = ex.Message; }
            finally
            {
                Running.TryRemove(m.Id, out _);
                Save(m);
            }
        });
    }

    private static async Task<string?> FrameAsync(Meta m, double t, int width, string ffmpeg, ToolRunner run, CancellationToken ct)
    {
        t = Math.Clamp(t, 0, Math.Max(0, m.Duration - 0.05));
        var dir = Path.Combine(Dir(m.Id), "frames");
        Directory.CreateDirectory(dir);
        var file = Path.Combine(dir, $"f{(long)Math.Round(t * 100):000000}_{width}.jpg");
        if (System.IO.File.Exists(file) && new FileInfo(file).Length > 500) return file;
        var r = await run.RunAsync(ffmpeg, new[]
        {
            "-y", "-hide_banner", "-loglevel", "error", "-ss", t.ToString("0.###", Inv), "-i", Path.Combine(Dir(m.Id), m.File),
            "-frames:v", "1", "-an", "-vf", $"scale={width}:-2", "-q:v", "3", file,
        }, Dir(m.Id), null, TimeSpan.FromMinutes(1), ct);
        return r.ExitCode == 0 && System.IO.File.Exists(file) ? file : null;
    }

    private static object View(Meta m) => new
    {
        id = m.Id, name = m.Name, duration = Math.Round(m.Duration, 2), status = m.Status, progress = m.Progress, error = m.Error,
        // the frame shown for a shot: a little after its cut (the first frames of a shot are often a fade)
        shots = m.Status == "ready"
            ? Shots(m.Cuts, m.Duration).Select(s => new { start = s.Start, end = s.End, at = Math.Round(s.Start + Math.Min(1.0, (s.End - s.Start) / 2), 2) })
            : null,
    };

    public static void Map(WebApplication app, string contentRoot)
    {
        _root = Path.Combine(contentRoot, "App_Data", "refvideo");

        app.MapGet("/api/refvideo", () =>
        {
            var list = new List<object>();
            if (Directory.Exists(_root))
                foreach (var d in Directory.GetDirectories(_root).OrderByDescending(Directory.GetCreationTimeUtc))
                    if (Load(Path.GetFileName(d)) is { } m)
                        list.Add(new { id = m.Id, name = m.Name, duration = Math.Round(m.Duration, 1), status = m.Status, shots = m.Status == "ready" ? Shots(m.Cuts, m.Duration).Count : 0 });
            return Results.Ok(list);
        });

        app.MapPost("/api/refvideo", async (HttpContext http, ToolLocator tools, ToolRunner run) =>
        {
            var size = http.Features.Get<Microsoft.AspNetCore.Http.Features.IHttpMaxRequestBodySizeFeature>();
            if (size is { IsReadOnly: false }) size.MaxRequestBodySize = MaxBytes;
            if (!http.Request.HasFormContentType) return Results.BadRequest(new { error = "Expected form data." });
            if (tools.Ffmpeg is not { } ffmpeg) return Results.BadRequest(new { error = "ffmpeg is not installed yet (see the status bar)." });
            IFormCollection form;
            try
            {
                form = await http.Request.ReadFormAsync(new Microsoft.AspNetCore.Http.Features.FormOptions { MultipartBodyLengthLimit = MaxBytes }, http.RequestAborted);
            }
            catch (Exception) when (http.RequestAborted.IsCancellationRequested) { return Results.Empty; }
            catch (Exception ex) when (ex is InvalidDataException or BadHttpRequestException)
            {
                return Results.BadRequest(new { error = "The video is too big (2 GB at most)." });
            }
            var file = form.Files["video"];
            if (file is null || file.Length == 0) return Results.BadRequest(new { error = "No video received." });
            var ext = Path.GetExtension(file.FileName).ToLowerInvariant();
            if (ext is not (".mp4" or ".mov" or ".mkv" or ".avi" or ".webm" or ".m4v" or ".3gp" or ".wmv" or ".flv" or ".mpg" or ".mpeg"))
                return Results.BadRequest(new { error = "This is not a video file (use MP4, MOV, MKV, AVI, WEBM…)." });
            var id = Guid.NewGuid().ToString("N")[..12];
            Directory.CreateDirectory(Dir(id));
            try
            {
                await using var fs = System.IO.File.Create(Path.Combine(Dir(id), "video" + ext));
                await file.CopyToAsync(fs, http.RequestAborted);
            }
            catch (Exception) when (http.RequestAborted.IsCancellationRequested)
            {
                try { Directory.Delete(Dir(id), true); } catch (IOException) { }
                return Results.Empty;
            }
            var name = Path.GetFileNameWithoutExtension(file.FileName);
            var m = new Meta { Id = id, Name = name.Length > 60 ? name[..60] : name, File = "video" + ext };
            Live[id] = m;
            Save(m);
            Detect(m, ffmpeg, run);
            return Results.Ok(View(m));
        });

        app.MapGet("/api/refvideo/{id}", (string id, ToolLocator tools, ToolRunner run) =>
        {
            if (Load(id) is not { } m) return Results.NotFound();
            // (the website was restarted while the cuts were being looked for: start again)
            if (m.Status == "detecting" && !Running.ContainsKey(id) && tools.Ffmpeg is { } ffmpeg) Detect(m, ffmpeg, run);
            return Results.Ok(View(m));
        });

        // one frame of the video, small (the strip) or large (to look at)
        app.MapGet("/api/refvideo/{id}/frame", async (string id, double t, int? w, ToolLocator tools, ToolRunner run, CancellationToken ct) =>
        {
            if (Load(id) is not { } m || tools.Ffmpeg is not { } ffmpeg) return Results.NotFound();
            var file = await FrameAsync(m, t, w is >= 600 ? 1280 : 320, ffmpeg, run, ct);
            return file is null ? Results.NotFound() : Results.File(file, "image/jpeg");
        });

        // the cuts as the user set them by hand
        app.MapPost("/api/refvideo/{id}/cuts", (string id, List<double> cuts) =>
        {
            if (Load(id) is not { } m || m.Status != "ready") return Results.NotFound();
            m.Cuts = Shots(cuts ?? new(), m.Duration).Skip(1).Select(s => s.Start).ToList();
            Save(m);
            return Results.Ok(View(m));
        });

        // 📐 this frame becomes a reference picture (marked: it can only ever be a reference, never shown)
        app.MapPost("/api/refvideo/{id}/use", async (string id, double t, ToolLocator tools, ToolRunner run, CancellationToken ct) =>
        {
            if (Load(id) is not { } m || tools.Ffmpeg is not { } ffmpeg) return Results.NotFound();
            var file = await FrameAsync(m, t, 1280, ffmpeg, run, ct);
            if (file is null) return Results.BadRequest(new { error = "That frame could not be read." });
            var pic = LinePictures.AddReferenceFrame(file);
            return pic is null ? Results.BadRequest(new { error = "The picture folder is not ready." }) : Results.Ok(new { id = pic });
        });

        app.MapDelete("/api/refvideo/{id}", (string id) =>
        {
            if (Load(id) is null) return Results.NotFound();
            if (Running.TryRemove(id, out var cts)) cts.Cancel();
            Live.TryRemove(id, out _);
            try { Directory.Delete(Dir(id), true); } catch (Exception ex) when (ex is IOException or UnauthorizedAccessException) { return Results.BadRequest(new { error = "The video is still in use – try again in a moment." }); }
            return Results.Ok(new { deleted = true });
        });
    }
}
