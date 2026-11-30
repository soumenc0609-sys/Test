using System.Collections.Concurrent;
using System.Diagnostics;
using System.Globalization;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace AnimatedVideoStudio.Services;

/// <summary>A colour that covers <see cref="Share"/> of the picture.</summary>
public sealed record PaletteColor(string Hex, double Share);

/// <summary>
/// What a video looks and sounds like, measured (rule-based, offline - ffmpeg + plain arithmetic, no AI): how
/// often the shot changes, light / colour, how much moves, how much line detail, the main colours, loudness and
/// how much of the time something is heard.
/// </summary>
public sealed record VideoProfile(
    string Name, double Seconds, int Width, int Height,
    int Shots, double ShotsPerMinute, double AvgShotSeconds, double MedianShotSeconds,
    double Brightness, double Contrast, double Saturation, double Warmth, double Motion, double Detail,
    List<PaletteColor> Palette, double? LoudnessLufs, double SoundShare, int Samples, int Version);

/// <summary>One line of the comparison: your value, the reference's, how close, and what to do about it.</summary>
public sealed record CompareRow(string Key, string Label, string Unit, double Yours, double Reference, double Low, double High,
    string Verdict, string Tip);

public sealed record CompareReport(string VideoId, string ReferenceLabel, List<string> References, int Score,
    List<CompareRow> Rows, VideoProfile Yours, List<VideoProfile> ReferenceProfiles, string? SheetUrl, string? ClipUrl,
    DateTime CreatedUtc);

/// <summary>The measuring (pure functions on small RGB frames - tested without ffmpeg).</summary>
public static class StyleMeasure
{
    /// <summary>Frames are looked at this small (RGB) and this often: enough for light, colour, motion and cuts.</summary>
    public const int W = 160, H = 90, SampleFps = 5;

    /// <summary>bump when the measuring changes: cached reference profiles are measured again</summary>
    public const int Version = 1;

    private const int LumBins = 16, HueBins = 12;

    public sealed class Accumulator
    {
        private double _bright, _contrast, _sat, _warm, _motion, _detail;
        private int _n, _motionN;
        private byte[]? _prevLum;
        private double _prevMean = 255;
        private double[]? _h1, _h2;
        private readonly List<double> _cutTimes = new();
        private readonly Dictionary<int, long> _colors = new();
        private long _colorPixels;
        public int Samples => _n;
        public IReadOnlyList<double> Cuts => _cutTimes;

        public void Add(ReadOnlySpan<byte> rgb, double t)
        {
            int n = W * H;
            var lum = new byte[n];
            var hist = new double[LumBins + HueBins + 1];
            double sum = 0, sum2 = 0, sat = 0, warm = 0;
            for (int i = 0; i < n; i++)
            {
                int r = rgb[i * 3], g = rgb[i * 3 + 1], b = rgb[i * 3 + 2];
                int l = (299 * r + 587 * g + 114 * b) / 1000;
                lum[i] = (byte)l;
                sum += l;
                sum2 += l * l;
                int mx = Math.Max(r, Math.Max(g, b)), mn = Math.Min(r, Math.Min(g, b));
                double s = mx == 0 ? 0 : (mx - mn) / (double)mx;
                sat += s;
                warm += r - b;
                hist[l * LumBins / 256] += 1;
                if (s > 0.2 && mx > 40) hist[LumBins + Hue(r, g, b, mx, mn) * HueBins / 360] += 1;
                else hist[LumBins + HueBins] += 1;
                if ((i & 1) == 0)
                {
                    // main colours: 4 levels per channel step of 64 -> 4*4*4... finer: 8 levels (32 apart)
                    int key = (r >> 5) << 6 | (g >> 5) << 3 | (b >> 5);
                    _colors[key] = _colors.GetValueOrDefault(key) + 1;
                    _colorPixels++;
                }
            }
            double mean = sum / n;
            _bright += mean / 255.0;
            _contrast += Math.Sqrt(Math.Max(0, sum2 / n - mean * mean)) / 255.0;
            _sat += sat / n;
            _warm += warm / n / 255.0;
            // line detail: share of pixels on an edge (a jump in light to the right or below)
            int edges = 0;
            for (int y = 0; y < H - 1; y++)
                for (int x = 0; x < W - 1; x++)
                {
                    int i = y * W + x;
                    if (Math.Abs(lum[i] - lum[i + 1]) + Math.Abs(lum[i] - lum[i + W]) > 48) edges++;
                }
            _detail += edges / (double)((W - 1) * (H - 1));
            for (int k = 0; k < hist.Length; k++) hist[k] /= n * 2.0;     // two histograms in one vector: each sums to 0.5

            // a cut: the make-up of the picture (light + colours) changes at once; a dissolve over two samples is
            // caught by comparing with the frame before the last one too
            bool cut = false;
            bool dark = mean < 10 || _prevMean < 10;      // a fade from / to black is not a cut (night shots are ~40+)
            _prevMean = mean;
            if (_h1 is not null && !dark)
            {
                double d1 = Dist(hist, _h1), d2 = _h2 is null ? 0 : Dist(hist, _h2);
                double since = _cutTimes.Count > 0 ? t - _cutTimes[^1] : t;
                // (not in the first second: the fade in from black)
                if (t >= 1.0 && since >= 0.6 && (d1 > CutThreshold || d2 > CutThreshold * 1.25))
                {
                    _cutTimes.Add(t);
                    cut = true;
                }
            }
            // movement inside a shot: how much the light changes from one sample to the next
            if (_prevLum is not null && !cut)
            {
                long diff = 0;
                for (int i = 0; i < n; i++) diff += Math.Abs(lum[i] - _prevLum[i]);
                _motion += diff / (double)n / 255.0;
                _motionN++;
            }
            _prevLum = lum;
            _h2 = _h1;
            _h1 = hist;
            _n++;
        }

        public VideoProfile Result(string name, double seconds, int width, int height, double? lufs, double soundShare)
        {
            int n = Math.Max(1, _n);
            var shotLens = new List<double>();
            double prev = 0;
            // a change in the last second is the fade out, not a cut
            foreach (var c in _cutTimes.Where(c => c < seconds - 1.0).Append(seconds))
            {
                if (c - prev > 0.01) shotLens.Add(c - prev);
                prev = c;
            }
            shotLens.Sort();
            int shots = Math.Max(1, shotLens.Count);
            double median = shotLens.Count > 0 ? shotLens[shotLens.Count / 2] : seconds;
            return new VideoProfile(name, Math.Round(seconds, 1), width, height, shots,
                Math.Round(shots / Math.Max(1e-6, seconds / 60.0), 1), Math.Round(seconds / shots, 2), Math.Round(median, 2),
                R3(_bright / n), R3(_contrast / n), R3(_sat / n), R3(_warm / n),
                R3(_motionN > 0 ? _motion / _motionN : 0), R3(_detail / n),
                Palette(), lufs is { } l ? Math.Round(l, 1) : null, R3(soundShare), _n, Version);
        }

        private List<PaletteColor> Palette()
        {
            // the most common colour boxes, skipping ones next to an already chosen colour (no 5 shades of one green)
            var picked = new List<(int Key, long Count)>();
            foreach (var kv in _colors.OrderByDescending(kv => kv.Value))
            {
                if (picked.Count >= 6) break;
                if (picked.Any(p => Near(p.Key, kv.Key))) continue;
                picked.Add((kv.Key, kv.Value));
            }
            return picked.Select(p =>
            {
                int r = ((p.Key >> 6) & 7) * 32 + 16, g = ((p.Key >> 3) & 7) * 32 + 16, b = (p.Key & 7) * 32 + 16;
                return new PaletteColor($"#{r:x2}{g:x2}{b:x2}", R3(p.Count / (double)Math.Max(1, _colorPixels)));
            }).ToList();
        }

        private static bool Near(int a, int b) =>
            Math.Abs(((a >> 6) & 7) - ((b >> 6) & 7)) + Math.Abs(((a >> 3) & 7) - ((b >> 3) & 7)) + Math.Abs((a & 7) - (b & 7)) <= 1;
    }

    /// <summary>how different two picture make-ups must be (0..1) to count as a cut</summary>
    public const double CutThreshold = 0.33;

    private static double Dist(double[] a, double[] b)
    {
        double d = 0;
        for (int i = 0; i < a.Length; i++) d += Math.Abs(a[i] - b[i]);
        return d;     // 0 = the same, 1 = nothing in common
    }

    private static int Hue(int r, int g, int b, int mx, int mn)
    {
        double c = mx - mn;
        double h = mx == r ? (g - b) / c % 6 : mx == g ? (b - r) / c + 2 : (r - g) / c + 4;
        int deg = (int)(h * 60);
        if (deg < 0) deg += 360;
        return Math.Min(359, deg);
    }

    private static double R3(double v) => Math.Round(v, 3);

    // ------------------------------------------------------------------ comparing

    private sealed record Metric(string Key, string Label, string Unit, Func<VideoProfile, double?> Get, double Tolerance, bool Relative,
        string More, string Less);

    /// <summary>the measures compared, how far apart counts as "close", and what to change in the studio</summary>
    private static readonly Metric[] Metrics =
    {
        new("cuts", "Shot changes per minute", "/min", p => p.ShotsPerMinute, 0.3, true,
            "Your camera changes shot more often than the reference: fewer, longer lines per scene, or join short scenes.",
            "Your camera holds each shot longer than the reference: split long lines into several, give each speaker their own line, or use more (shorter) scenes – every line gets its own shot."),
        new("shot", "Median shot length", "s", p => p.MedianShotSeconds, 0.3, true,
            "Your shots last longer than the reference's: split long dialogue lines; scenes with more people get more cuts.",
            "Your shots are shorter than the reference's: longer lines or fewer speakers per scene."),
        new("bright", "Brightness", "%", p => p.Brightness * 100, 8, false,
            "Your picture is brighter than the reference: more evening / night scenes ([time=night]) or switch off the ✨ finishing touch.",
            "Your picture is darker than the reference: more day scenes, or the brighter folk-tale type."),
        new("contrast", "Contrast", "%", p => p.Contrast * 100, 4, false,
            "Your picture has more contrast than the reference: softer, flatter light (day scenes, plain backgrounds).",
            "Your picture is flatter than the reference: keep the ✨ finishing touch on (it adds contrast), or use Cinema quality."),
        new("sat", "Colour strength", "%", p => p.Saturation * 100, 7, false,
            "Your colours are stronger than the reference: the story (night village) type, softer clothes colours.",
            "Your colours are weaker than the reference: the bright folk-tale or comic type, stronger clothes colours, ✨ finishing touch on."),
        new("warm", "Warmth (red over blue)", "", p => p.Warmth * 100, 4, false,
            "Your picture is warmer than the reference: more night / blue-hour scenes.",
            "Your picture is cooler than the reference: more day / evening scenes, lamps and fires in the night scenes."),
        new("motion", "Movement on screen", "%", p => p.Motion * 100, 0.35, true,
            "More moves in your video than in the reference: calmer actions (idle, talk) in some scenes.",
            "Less moves in your video than in the reference: give the characters actions (walk, run, wave, point, laugh …) on the scene cards and in [cast=…]."),
        new("detail", "Line detail", "%", p => p.Detail * 100, 0.35, true,
            "Your picture has more lines / detail than the reference: plainer backgrounds or fewer objects.",
            "Your picture has less detail than the reference: add objects to the scenes (tree, cart, lamp, pots …) or richer places."),
        new("loud", "Loudness", "LUFS", p => p.LoudnessLufs, 3, false,
            "Your video is louder than the reference.",
            "Your video is quieter than the reference: keep the ✨ finishing touch on (YouTube loudness, -14 LUFS)."),
        new("sound", "Time with sound", "%", p => p.SoundShare * 100, 10, false,
            "Your video has fewer pauses than the reference.",
            "Your video has more silence than the reference: background music (section 2, Music) or a shorter video length."),
    };

    /// <summary>the loudness YouTube plays videos at (louder ones are turned down)</summary>
    public const double YouTubeLufs = -14;

    /// <summary>Your video against the reference(s): a row per measure (reference = the average of the references,
    /// with their range) and a 0-100 score (100 = every measure close).</summary>
    public static (List<CompareRow> Rows, int Score) Compare(VideoProfile yours, IReadOnlyList<VideoProfile> refs)
    {
        var rows = new List<CompareRow>();
        double score = 0;
        int counted = 0;
        foreach (var m in Metrics)
        {
            var y = m.Get(yours);
            var rv = refs.Select(m.Get).Where(v => v is not null).Select(v => v!.Value).ToList();
            if (y is null || rv.Count == 0) continue;
            double r = rv.Average(), lo = rv.Min(), hi = rv.Max();
            double tol = m.Relative ? Math.Max(Math.Abs(r) * m.Tolerance, 1e-6) : m.Tolerance;
            // inside the references' own range, or within the tolerance of their average: close
            double off = y.Value < lo - 1e-9 ? lo - y.Value : y.Value > hi + 1e-9 ? y.Value - hi : 0;
            double dist = Math.Min(Math.Abs(y.Value - r), off);
            string verdict = dist <= tol ? "close" : y.Value > r ? "more" : "less";
            string tip = verdict == "close" ? "Close to the reference." : verdict == "more" ? m.More : m.Less;
            if (m.Key == "loud" && verdict == "less" && Math.Abs(y.Value - YouTubeLufs) <= 1.5)
            {
                // the reference is louder than YouTube's level - YouTube turns it down to -14 anyway: nothing to fix
                verdict = "fine";
                tip = $"Your video is at YouTube's loudness ({YouTubeLufs} LUFS). The reference is louder, but YouTube turns louder videos " +
                      "down to this level, so they sound the same there.";
                dist = 0;
            }
            rows.Add(new CompareRow(m.Key, m.Label, m.Unit, Math.Round(y.Value, 2), Math.Round(r, 2), Math.Round(lo, 2), Math.Round(hi, 2),
                verdict, tip));
            // full marks within the tolerance, nothing from two tolerances further on
            score += Math.Clamp(1 - Math.Max(0, dist - tol) / (tol * 2), 0, 1);
            counted++;
        }
        return (rows, counted == 0 ? 0 : (int)Math.Round(100 * score / counted));
    }

    // ------------------------------------------------------------------ sound

    /// <summary>integrated loudness from ffmpeg's ebur128 summary ("I:  -16.3 LUFS")</summary>
    public static double? ParseLoudness(string log)
    {
        var all = Regex.Matches(log, @"I:\s+(-?\d+(?:\.\d+)?) LUFS");
        return all.Count == 0 ? null : double.Parse(all[^1].Groups[1].Value, CultureInfo.InvariantCulture);
    }

    /// <summary>share of the time that is not silent, from silencedetect's "silence_duration: 1.23" lines</summary>
    public static double SoundShare(string log, double seconds)
    {
        double silent = Regex.Matches(log, @"silence_duration:\s*(\d+(?:\.\d+)?)")
            .Sum(m => double.Parse(m.Groups[1].Value, CultureInfo.InvariantCulture));
        // silence still running at the end has no duration line
        var starts = Regex.Matches(log, @"silence_start:\s*(-?\d+(?:\.\d+)?)");
        var ends = Regex.Matches(log, @"silence_end:");
        if (starts.Count > ends.Count)
            silent += Math.Max(0, seconds - double.Parse(starts[^1].Groups[1].Value, CultureInfo.InvariantCulture));
        return seconds <= 0 ? 0 : Math.Clamp(1 - silent / seconds, 0, 1);
    }
}

/// <summary>
/// Phase 9: compares a finished video with the reference videos (reference*.mp4 next to the website, or any MP4 in
/// App_Data/references): the measures above, a picture sheet (frames of the reference above yours) and a short
/// side-by-side clip. The references are only measured and shown to you - nothing of them goes into a video.
/// Reference profiles are measured once and cached; the work runs in the background (a long reference takes a minute).
/// </summary>
public sealed class CompareService
{
    private readonly StudioPaths _paths;
    private readonly ToolLocator _tools;
    private readonly ILogger<CompareService> _log;
    private readonly string _contentRoot;
    private readonly ConcurrentDictionary<string, CompareRun> _runs = new();
    private readonly SemaphoreSlim _one = new(1, 1);

    public sealed class CompareRun
    {
        public string Status { get; set; } = "running";     // running | done | failed
        public string Message { get; set; } = "Waiting…";
        public CompareReport? Report { get; set; }
        public string? Error { get; set; }
    }

    /// <summary>which references show each cartoon type (docs/ARCHITECTURE.md §4)</summary>
    public static readonly Dictionary<string, string[]> StyleReferences = new(StringComparer.OrdinalIgnoreCase)
    {
        ["bangla2d"] = new[] { "reference", "reference1" },
        ["folktale2d"] = new[] { "reference3", "reference5" },
        ["comic2d"] = new[] { "reference4", "reference6" },
    };

    public CompareService(StudioPaths paths, ToolLocator tools, IWebHostEnvironment env, ILogger<CompareService> log)
    {
        _paths = paths;
        _tools = tools;
        _log = log;
        _contentRoot = env.ContentRootPath;
    }

    private string CacheDir => Path.Combine(Path.GetDirectoryName(_paths.OutputDir)!, "compare");
    public string RefDir => Path.Combine(Path.GetDirectoryName(_paths.OutputDir)!, "references");
    public static string OutDir(string outputDir, string id) => Path.Combine(outputDir, id + ".compare");

    /// <summary>name (file name without .mp4) → path</summary>
    public Dictionary<string, string> References()
    {
        var map = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        foreach (var dir in new[] { _contentRoot, RefDir })
        {
            if (!Directory.Exists(dir)) continue;
            foreach (var f in Directory.GetFiles(dir, dir == _contentRoot ? "reference*.mp4" : "*.mp4"))
                map.TryAdd(Path.GetFileNameWithoutExtension(f), f);
        }
        return map;
    }

    public object ListReferences() => References().OrderBy(kv => kv.Key, StringComparer.OrdinalIgnoreCase).Select(kv => new
    {
        name = kv.Key,
        sizeMb = Math.Round(new FileInfo(kv.Value).Length / 1048576.0, 1),
        measured = File.Exists(CachePath(kv.Value)),
        styles = StyleReferences.Where(s => s.Value.Contains(kv.Key, StringComparer.OrdinalIgnoreCase)).Select(s => s.Key).ToArray(),
    }).ToList();

    private string CachePath(string file)
    {
        var fi = new FileInfo(file);
        return Path.Combine(CacheDir, $"{Path.GetFileNameWithoutExtension(file)}.{fi.Length}-{fi.LastWriteTimeUtc.Ticks}.v{StyleMeasure.Version}.json");
    }

    public CompareRun? Get(string id, string reference) => _runs.TryGetValue(Key(id, reference), out var r) ? r : null;

    private static string Key(string id, string reference) => id + "|" + reference.ToLowerInvariant();

    /// <summary>the saved report of an earlier comparison (survives a restart)</summary>
    public CompareReport? Saved(string id, string reference)
    {
        var f = Path.Combine(OutDir(_paths.OutputDir, id), Safe(reference) + ".json");
        if (!File.Exists(f)) return null;
        try { return JsonSerializer.Deserialize<CompareReport>(File.ReadAllText(f), JsonOpts); }
        catch (JsonException) { return null; }
    }

    private static readonly JsonSerializerOptions JsonOpts = new() { PropertyNamingPolicy = JsonNamingPolicy.CamelCase, WriteIndented = true };

    private static string Safe(string s) => Regex.Replace(s, "[^A-Za-z0-9_-]", "_");

    /// <summary>starts (or returns the running) comparison of video <paramref name="id"/> with
    /// <paramref name="reference"/>: a reference name or "style:bangla2d" (the references of a cartoon type)</summary>
    public CompareRun Start(string id, string mp4, string reference)
    {
        var key = Key(id, reference);
        if (_runs.TryGetValue(key, out var existing) && existing.Status == "running") return existing;
        var names = ResolveReferences(reference);
        var run = new CompareRun();
        _runs[key] = run;
        _ = Task.Run(async () =>
        {
            try
            {
                run.Message = "Starting…";
                if (!await _one.WaitAsync(0))
                {
                    run.Message = "Waiting for another comparison to finish…";
                    await _one.WaitAsync();
                }
                try { run.Report = await RunAsync(id, mp4, reference, names, run); }
                finally { _one.Release(); }
                run.Status = "done";
                run.Message = "Done";
            }
            catch (Exception ex)
            {
                _log.LogWarning(ex, "Comparison of {Id} with {Ref} failed", id, reference);
                run.Status = "failed";
                run.Error = ex.Message;
            }
        });
        return run;
    }

    public List<(string Name, string Path)> ResolveReferences(string reference)
    {
        var all = References();
        IEnumerable<string> wanted = reference.StartsWith("style:", StringComparison.OrdinalIgnoreCase)
            && StyleReferences.TryGetValue(reference[6..], out var group) ? group : new[] { reference };
        var list = wanted.Where(all.ContainsKey).Select(n => (n, all[n])).ToList();
        if (list.Count == 0)
            throw new ArgumentException(reference.StartsWith("style:", StringComparison.OrdinalIgnoreCase)
                ? "The reference videos of this cartoon type are not there (reference*.mp4 next to the website)."
                : "No such reference video.");
        return list;
    }

    private async Task<CompareReport> RunAsync(string id, string mp4, string reference, List<(string Name, string Path)> refs, CompareRun run)
    {
        var refProfiles = new List<VideoProfile>();
        foreach (var (name, path) in refs)
        {
            var cache = CachePath(path);
            VideoProfile? p = null;
            if (File.Exists(cache))
                try { p = JsonSerializer.Deserialize<VideoProfile>(File.ReadAllText(cache), JsonOpts); } catch (JsonException) { }
            if (p is null)
            {
                run.Message = $"Measuring the reference {name} (once – about a minute for a long video)…";
                p = await MeasureAsync(path, name, CancellationToken.None);
                Directory.CreateDirectory(CacheDir);
                await File.WriteAllTextAsync(cache, JsonSerializer.Serialize(p, JsonOpts));
            }
            refProfiles.Add(p);
        }
        run.Message = "Measuring your video…";
        var outDir = OutDir(_paths.OutputDir, id);
        Directory.CreateDirectory(outDir);
        var mineCache = Path.Combine(outDir, $"profile.v{StyleMeasure.Version}.json");
        VideoProfile? yours = null;
        if (File.Exists(mineCache))
            try { yours = JsonSerializer.Deserialize<VideoProfile>(File.ReadAllText(mineCache), JsonOpts); } catch (JsonException) { }
        if (yours is null)
        {
            yours = await MeasureAsync(mp4, "yours", CancellationToken.None);
            await File.WriteAllTextAsync(mineCache, JsonSerializer.Serialize(yours, JsonOpts));
        }
        var (rows, score) = StyleMeasure.Compare(yours, refProfiles);

        run.Message = "Making the picture sheet and the side-by-side clip…";
        string safe = Safe(reference);
        string? sheet = null, clip = null;
        try
        {
            var sheetFile = Path.Combine(outDir, safe + ".jpg");
            await SheetAsync(refs[0].Path, refProfiles[0].Seconds, mp4, yours.Seconds, sheetFile);
            sheet = $"videos/{id}.compare/{safe}.jpg?v={DateTime.UtcNow.Ticks}";
        }
        catch (Exception ex) when (ex is InvalidOperationException or IOException) { _log.LogWarning(ex, "Picture sheet failed"); }
        try
        {
            var clipFile = Path.Combine(outDir, safe + ".mp4");
            await ClipAsync(refs[0].Path, refProfiles[0].Seconds, mp4, yours.Seconds, clipFile);
            clip = $"videos/{id}.compare/{safe}.mp4?v={DateTime.UtcNow.Ticks}";
        }
        catch (Exception ex) when (ex is InvalidOperationException or IOException) { _log.LogWarning(ex, "Side-by-side clip failed"); }

        var label = reference.StartsWith("style:", StringComparison.OrdinalIgnoreCase)
            ? $"the {reference[6..]} references ({string.Join(", ", refs.Select(r => r.Name))})" : reference;
        var report = new CompareReport(id, label, refs.Select(r => r.Name).ToList(), score, rows, yours, refProfiles, sheet, clip, DateTime.UtcNow);
        await File.WriteAllTextAsync(Path.Combine(outDir, safe + ".json"), JsonSerializer.Serialize(report, JsonOpts));
        return report;
    }

    private string Ffmpeg => _tools.Ffmpeg ?? throw new ToolMissingException("ffmpeg");
    private string Ffprobe => Path.Combine(Path.GetDirectoryName(Ffmpeg)!, "ffprobe.exe");

    /// <summary>measures a video: picture (small frames, 5 a second, streamed from ffmpeg) and sound (loudness,
    /// silences) in two ffmpeg runs</summary>
    public async Task<VideoProfile> MeasureAsync(string file, string name, CancellationToken ct)
    {
        var (seconds, w, h) = await ProbeAsync(file, ct);
        var acc = new StyleMeasure.Accumulator();
        int frameBytes = StyleMeasure.W * StyleMeasure.H * 3;
        var psi = new ProcessStartInfo(Ffmpeg) { RedirectStandardOutput = true, RedirectStandardError = true, UseShellExecute = false };
        foreach (var a in new[] { "-hide_banner", "-loglevel", "error", "-i", file, "-an", "-vf",
                     $"fps={StyleMeasure.SampleFps},scale={StyleMeasure.W}:{StyleMeasure.H}:flags=area,format=rgb24",
                     "-f", "rawvideo", "-" })
            psi.ArgumentList.Add(a);
        using (var p = Process.Start(psi)!)
        {
            var err = p.StandardError.ReadToEndAsync(ct);
            var buf = new byte[frameBytes];
            var s = p.StandardOutput.BaseStream;
            int idx = 0;
            while (true)
            {
                int got = 0;
                while (got < frameBytes)
                {
                    int r = await s.ReadAsync(buf.AsMemory(got, frameBytes - got), ct);
                    if (r == 0) break;
                    got += r;
                }
                if (got < frameBytes) break;
                acc.Add(buf, idx / (double)StyleMeasure.SampleFps);
                idx++;
            }
            await p.WaitForExitAsync(ct);
            await err;
            if (acc.Samples == 0) throw new InvalidOperationException("The video could not be read: " + Path.GetFileName(file));
        }
        // sound: loudness (EBU R128) and the silences
        double? lufs = null;
        double share = 0;
        var sp = new ProcessStartInfo(Ffmpeg) { RedirectStandardError = true, RedirectStandardOutput = true, UseShellExecute = false };
        foreach (var a in new[] { "-hide_banner", "-nostats", "-i", file, "-vn", "-af", "silencedetect=n=-40dB:d=0.5,ebur128", "-f", "null", "-" })
            sp.ArgumentList.Add(a);
        using (var p = Process.Start(sp)!)
        {
            var outTask = p.StandardOutput.ReadToEndAsync(ct);
            var log = await p.StandardError.ReadToEndAsync(ct);
            await p.WaitForExitAsync(ct);
            await outTask;
            if (log.Contains("silencedetect", StringComparison.Ordinal) || log.Contains("LUFS", StringComparison.Ordinal))
            {
                lufs = StyleMeasure.ParseLoudness(log);
                share = StyleMeasure.SoundShare(log, seconds);
            }
        }
        return acc.Result(name, seconds, w, h, lufs, share);
    }

    private async Task<(double Seconds, int W, int H)> ProbeAsync(string file, CancellationToken ct)
    {
        var psi = new ProcessStartInfo(Ffprobe) { RedirectStandardOutput = true, RedirectStandardError = true, UseShellExecute = false };
        foreach (var a in new[] { "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:format=duration", "-of", "json", file })
            psi.ArgumentList.Add(a);
        using var p = Process.Start(psi)!;
        var json = await p.StandardOutput.ReadToEndAsync(ct);
        await p.WaitForExitAsync(ct);
        using var doc = JsonDocument.Parse(json);
        var st = doc.RootElement.GetProperty("streams")[0];
        double d = double.Parse(doc.RootElement.GetProperty("format").GetProperty("duration").GetString()!, CultureInfo.InvariantCulture);
        return (d, st.GetProperty("width").GetInt32(), st.GetProperty("height").GetInt32());
    }

    private async Task RunFfmpegAsync(IEnumerable<string> args)
    {
        var psi = new ProcessStartInfo(Ffmpeg) { RedirectStandardOutput = true, RedirectStandardError = true, UseShellExecute = false };
        foreach (var a in args) psi.ArgumentList.Add(a);
        using var p = Process.Start(psi)!;
        var o = p.StandardOutput.ReadToEndAsync();
        var e = await p.StandardError.ReadToEndAsync();
        await p.WaitForExitAsync();
        await o;
        if (p.ExitCode != 0) throw new InvalidOperationException("ffmpeg: " + e.Trim().Split('\n').LastOrDefault());
    }

    /// <summary>a box of 16:9 that any video fits into (portrait videos get bars at the sides)</summary>
    private static string Fit(int w, int h) =>
        $"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=0x101010,setsar=1";

    public const int SheetCols = 6;

    /// <summary>frames of the reference (top row) and of your video (bottom row), evenly over each video</summary>
    public async Task SheetAsync(string refMp4, double refSeconds, string mp4, double seconds, string outJpg)
    {
        var args = new List<string> { "-y", "-hide_banner", "-loglevel", "error" };
        foreach (var (file, dur) in new[] { (refMp4, refSeconds), (mp4, seconds) })
            for (int i = 0; i < SheetCols; i++)
            {
                double t = dur * (0.06 + 0.88 * (i + 0.5) / SheetCols);
                args.AddRange(new[] { "-ss", t.ToString("0.00", CultureInfo.InvariantCulture), "-i", file });
            }
        var f = new System.Text.StringBuilder();
        for (int i = 0; i < SheetCols * 2; i++) f.Append($"[{i}:v]trim=end_frame=1,{Fit(320, 180)}[f{i}];");
        for (int row = 0; row < 2; row++)
        {
            for (int i = 0; i < SheetCols; i++) f.Append($"[f{row * SheetCols + i}]");
            f.Append($"hstack=inputs={SheetCols}[r{row}];");
        }
        f.Append("[r0][r1]vstack=inputs=2[out]");
        args.AddRange(new[] { "-filter_complex", f.ToString(), "-map", "[out]", "-frames:v", "1", "-q:v", "3", outJpg });
        await RunFfmpegAsync(args);
    }

    public const double ClipSeconds = 20;

    /// <summary>20 s side by side (reference left, yours right), both from their middle; the sound is yours</summary>
    public async Task ClipAsync(string refMp4, double refSeconds, string mp4, double seconds, string outMp4)
    {
        double len = Math.Min(ClipSeconds, Math.Max(2, seconds));
        double ys = Math.Max(0, seconds / 2 - len / 2), rs = Math.Max(0, refSeconds / 2 - len / 2);
        string I(double v) => v.ToString("0.00", CultureInfo.InvariantCulture);
        var args = new List<string>
        {
            "-y", "-hide_banner", "-loglevel", "error",
            "-ss", I(rs), "-t", I(len), "-i", refMp4,
            "-ss", I(ys), "-t", I(len), "-i", mp4,
            "-filter_complex",
            $"[0:v]fps=25,{Fit(640, 360)}[a];[1:v]fps=25,{Fit(640, 360)}[b];[a][b]hstack=inputs=2,format=yuv420p[v]",
            "-map", "[v]", "-map", "1:a:0?", "-c:v", "libx264", "-preset", "veryfast", "-crf", "24", "-c:a", "aac", "-b:a", "128k",
            "-shortest", "-movflags", "+faststart", outMp4,
        };
        await RunFfmpegAsync(args);
    }
}
