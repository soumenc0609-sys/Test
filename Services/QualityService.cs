using System.Globalization;
using System.Text.Json;
using System.Text.RegularExpressions;
using AnimatedVideoStudio.Models;

namespace AnimatedVideoStudio.Services;

/// <summary>One quality check of a finished video.</summary>
public sealed record QcCheck(string Id, string Name, string Status, string Detail, IReadOnlyList<int> Scenes);

/// <summary>The quality report of a video (docs/ARCHITECTURE.md, Phase 8). Status: pass | warn | fail.</summary>
public sealed record QcReport(string JobId, string CreatedUtc, string Overall, IReadOnlyList<QcCheck> Checks,
    IReadOnlyDictionary<string, double?> Metrics);

/// <summary>Everything the checks need from the pipeline run.</summary>
public sealed record QcInput(VideoJob Job, StoryPlan Story, string Mp4, string FramesDir, int TotalFrames, int Fps,
    string? CuesPath, IReadOnlyList<(int SceneIdx, string AssetId, int Version)> Usage);

/// <summary>
/// Measures every finished video before it is handed over and writes a quality report (Animation_DB, qc_reports):
///  • frames      – every frame rendered; the MP4 has the expected number of frames (no drops)
///  • av-sync     – picture and sound end together (within ~1 frame)
///  • lipsync     – lips close on m/b/p near the sound dips, the mouth closes when a line ends, no mouth stuck open,
///                  no mouth movement outside spoken lines
///  • audio       – no clipping (true peak), loudness near the YouTube level (−14 LUFS)
///  • frozen      – no long stretch where the picture does not change at all (frozen characters / renderer stall)
///  • black       – no black frames apart from the fades at the start and the end
///  • assets      – every character / place / object came from the library (no stand-ins)
///  • identity    – every character used one single version in all its scenes
///  • acts        – a side action with its own times lies inside its line and its scene
///  • cast        – every character of a scene's cast comes into the scene before it ends
///  • mouth-end   – no open mouth more than 0.4 s after the last spoken line of the video
///  • format      – the file has the frame rate it was made with and the picture size that was asked for
/// Problems point at the scene(s) they are in.
/// </summary>
public sealed class QualityService
{
    private readonly ToolRunner _run;
    private readonly ToolLocator _tools;

    public QualityService(ToolRunner run, ToolLocator tools)
    {
        _run = run;
        _tools = tools;
    }

    public async Task<QcReport> RunAsync(QcInput q, CancellationToken ct)
    {
        var checks = new List<QcCheck>();
        var m = new Dictionary<string, double?>();
        var scenes = q.Story.Scenes;
        List<int> ScenesAt(double t0, double t1) =>
            scenes.Where(s => s.End > t0 && s.Start < t1).Select(s => s.Index + 1).ToList();

        // ---- frames rendered + frames in the MP4
        int onDisk = Directory.Exists(q.FramesDir) ? Directory.EnumerateFiles(q.FramesDir, "frame_*.png").Count() : -1;
        var probe = await ProbeAsync(q.Mp4, ct);
        m["frames_expected"] = q.TotalFrames;
        m["frames_rendered"] = onDisk >= 0 ? onDisk : null;
        m["frames_in_video"] = probe.VideoFrames;
        if (onDisk >= 0 && onDisk < q.TotalFrames)
            checks.Add(new("frames", "Frames rendered", "fail", $"{q.TotalFrames - onDisk} of {q.TotalFrames} frames are missing (render error).",
                Array.Empty<int>()));
        else if (probe.VideoFrames is { } vf && Math.Abs(vf - q.TotalFrames) > 2)
            checks.Add(new("frames", "Frames rendered", "warn", $"The video has {vf} frames, {q.TotalFrames} were planned (dropped or extra frames).",
                Array.Empty<int>()));
        else
            checks.Add(new("frames", "Frames rendered", "pass", $"All {q.TotalFrames} frames rendered and in the video.", Array.Empty<int>()));

        // ---- picture and sound end together
        m["video_seconds"] = probe.VideoSeconds;
        m["audio_seconds"] = probe.AudioSeconds;
        if (probe.VideoSeconds is { } vs && probe.AudioSeconds is { } au)
        {
            double diff = Math.Abs(vs - au), frame = 1.0 / Math.Max(1, q.Fps);
            m["av_offset_ms"] = Math.Round(diff * 1000, 1);
            checks.Add(diff <= frame * 1.5
                ? new("av-sync", "Picture / sound sync", "pass", $"Picture and sound end within {diff * 1000:0} ms.", Array.Empty<int>())
                : new("av-sync", "Picture / sound sync", diff <= 0.5 ? "warn" : "fail",
                    $"Picture {vs:0.00} s, sound {au:0.00} s – {diff * 1000:0} ms apart.", Array.Empty<int>()));
        }
        else
        {
            checks.Add(new("av-sync", "Picture / sound sync", "warn", "Could not read the video's streams.", Array.Empty<int>()));
        }

        // ---- lip-sync
        checks.Add(LipSync(q, m, ScenesAt));

        // ---- audio level, frozen and black stretches (one ffmpeg pass, ~1 s per minute of video)
        var a = await AnalyzeAsync(q.Mp4, ct);
        m["loudness_lufs"] = a.Lufs;
        m["true_peak_dbfs"] = a.Peak;
        if (a.Peak is { } pk)
        {
            var status = pk > -0.1 ? "fail" : pk > -1.0 ? "warn" : "pass";
            var loud = a.Lufs is { } l ? $", loudness {l:0.0} LUFS (YouTube: −14)" : "";
            var loudWarn = a.Lufs is { } l2 && (l2 < -20 || l2 > -10);
            checks.Add(new("audio", "Sound level", status == "pass" && loudWarn ? "warn" : status,
                (status == "fail" ? "The sound clips (distorts): " : status == "warn" ? "The sound is close to clipping: " : "No clipping: ") +
                $"peak {pk:0.0} dB{loud}." + (loudWarn ? " Loudness is far from the usual level." : ""), Array.Empty<int>()));
        }
        else
        {
            checks.Add(new("audio", "Sound level", "warn", "Could not measure the sound.", Array.Empty<int>()));
        }

        double dur = probe.VideoSeconds ?? (double)q.TotalFrames / Math.Max(1, q.Fps);
        var frozen = a.Freezes.Select(f => double.IsNaN(f.Duration) ? f with { Duration = Math.Max(0, dur - f.Start) } : f)
            .Where(f => f.Duration >= 3.0).ToList();
        m["frozen_seconds"] = Math.Round(frozen.Sum(f => f.Duration), 2);
        checks.Add(frozen.Count == 0
            ? new("frozen", "Frozen picture", "pass", "Something moves all the time (no frozen stretch of 3 s or more).", Array.Empty<int>())
            : new("frozen", "Frozen picture", frozen.Any(f => f.Duration >= 6) ? "fail" : "warn",
                "The picture does not change for " + string.Join(", ", frozen.Select(f => $"{f.Duration:0.0} s at {f.Start:0.0} s")) +
                " – characters frozen or the renderer stalled.", frozen.SelectMany(f => ScenesAt(f.Start, f.Start + f.Duration)).Distinct().ToList()));

        // black: ignore the fade-in (first 0.6 s) and fade-out (last 0.8 s)
        var black = a.Blacks.Where(b => b.Start > 0.6 && b.Start + b.Duration < dur - 0.8).ToList();
        checks.Add(black.Count == 0
            ? new("black", "Black frames", "pass", "No black frames (apart from the fades).", Array.Empty<int>())
            : new("black", "Black frames", "fail", "Black picture " + string.Join(", ", black.Select(b => $"{b.Duration:0.0} s at {b.Start:0.0} s")) + ".",
                black.SelectMany(b => ScenesAt(b.Start, b.Start + b.Duration)).Distinct().ToList()));

        // ---- assets: stand-ins for things the library does not have
        var standIns = q.Story.Notes.Where(n => n.Contains("not in the character library", StringComparison.OrdinalIgnoreCase)).ToList();
        var libAssets = q.Usage.Select(u => u.AssetId).Distinct().Count();
        checks.Add(standIns.Count == 0
            ? new("assets", "Assets from the library", "pass", $"All {libAssets} characters / places / objects came from the library.", Array.Empty<int>())
            : new("assets", "Assets from the library", "warn",
                $"{standIns.Count} character(s) are not in the library and were drawn with a default look: " +
                string.Join("; ", standIns.Select(n => n.Split('"').ElementAtOrDefault(1) ?? n)) + ". Create them on the Characters page.",
                Array.Empty<int>()));

        // ---- identity: one version per character in every scene
        var mixed = q.Usage.Where(u => u.AssetId.StartsWith("char:", StringComparison.Ordinal))
            .GroupBy(u => u.AssetId).Where(g => g.Select(u => u.Version).Distinct().Count() > 1).ToList();
        var nChars = q.Usage.Where(u => u.AssetId.StartsWith("char:", StringComparison.Ordinal)).Select(u => u.AssetId).Distinct().Count();
        checks.Add(mixed.Count == 0
            ? new("identity", "Character identity", "pass",
                nChars == 0 ? "No characters in this video." : $"Each of the {nChars} character(s) used one single version in all its scenes.",
                Array.Empty<int>())
            : new("identity", "Character identity", "fail",
                "Different versions of the same character: " + string.Join(", ", mixed.Select(g => g.Key[5..])),
                mixed.SelectMany(g => g.Select(u => u.SceneIdx + 1)).Distinct().ToList()));

        // ---- extra checks, decided from the plan and the file itself (none of them looks at how much the picture moves,
        //      so a scene that stands still on purpose is never flagged by them)
        checks.Add(ActTimes(q));
        checks.Add(CastAppears(q));
        if (MouthAfterEnd(q, m, ScenesAt) is { } tail) checks.Add(tail);
        checks.Add(await FormatAsync(q, m, ct));

        var overall = checks.Any(c => c.Status == "fail") ? "fail" : checks.Any(c => c.Status == "warn") ? "warn" : "pass";
        return new QcReport(q.Job.Id, DateTime.UtcNow.ToString("o", CultureInfo.InvariantCulture), overall, checks, m);
    }

    /// <summary>A one-line summary for the job log.</summary>
    public static string Summary(QcReport r)
    {
        int pass = r.Checks.Count(c => c.Status == "pass"), warn = r.Checks.Count(c => c.Status == "warn"),
            fail = r.Checks.Count(c => c.Status == "fail");
        var icon = r.Overall == "pass" ? "✅" : r.Overall == "warn" ? "⚠" : "❌";
        var bad = r.Checks.Where(c => c.Status != "pass").Select(c => c.Name + (c.Scenes.Count > 0 ? $" (scene {string.Join(", ", c.Scenes)})" : ""));
        return $"{icon} Quality check: {pass} passed, {warn} warning(s), {fail} problem(s)" +
               (warn + fail > 0 ? " – " + string.Join("; ", bad) : "") + ".";
    }

    // ------------------------------------------------------------------ lip-sync checks
    private static QcCheck LipSync(QcInput q, Dictionary<string, double?> m, Func<double, double, List<int>> scenesAt)
    {
        if (q.CuesPath is null || !File.Exists(q.CuesPath))
            return new("lipsync", "Lip-sync", "warn", "No lip-sync analysis was available – the mouths moved with the voice loudness only.",
                Array.Empty<int>());
        try
        {
            using var doc = JsonDocument.Parse(File.ReadAllText(q.CuesPath));
            var cues = doc.RootElement.GetProperty("mouthCues").EnumerateArray()
                .Select(c => (Start: c.GetProperty("start").GetDouble(), End: c.GetProperty("end").GetDouble(), V: c.GetProperty("value").GetString() ?? "X"))
                .ToList();
            var lines = q.Story.Scenes.SelectMany(s => s.Lines).Where(l => l.End > l.Start).Select(l => (l.Start, l.End)).ToList();
            bool InLine(double t) => lines.Any(l => t >= l.Start - 0.05 && t <= l.End + 0.05);
            var problems = new List<string>();
            var where = new List<int>();

            // mouth moving where nobody speaks
            var stray = cues.Where(c => c.V != "X" && !InLine((c.Start + c.End) / 2)).ToList();
            m["mouth_moves_outside_speech"] = stray.Count;
            if (stray.Count > 0)
            {
                problems.Add($"{stray.Count} mouth movement(s) outside the spoken lines");
                foreach (var c in stray) where.AddRange(scenesAt(c.Start, c.End));
            }
            // a mouth held open for a long time (stuck)
            var stuck = cues.Where(c => c.V is not ("X" or "A") && c.End - c.Start > 1.2).ToList();
            m["mouth_stuck_open"] = stuck.Count;
            if (stuck.Count > 0)
            {
                problems.Add($"{stuck.Count} mouth shape(s) held open over 1.2 s");
                foreach (var c in stuck) where.AddRange(scenesAt(c.Start, c.End));
            }
            double speech = lines.Sum(l => l.End - l.Start);
            int moving = cues.Count(c => c.V != "X" && InLine((c.Start + c.End) / 2));
            m["mouth_shapes_per_speech_second"] = speech > 0 ? Math.Round(moving / speech, 2) : null;
            if (speech > 2 && moving / speech < 2.0) problems.Add($"few mouth changes ({moving / speech:0.0} per second of speech)");

            string method = "Rhubarb (from the sound)";
            if (doc.RootElement.TryGetProperty("report", out var rep) && rep.TryGetProperty("summary", out var s))
            {
                method = "text + voice timing";
                if (s.TryGetProperty("mbp_offset_ms", out var o) && o.ValueKind == JsonValueKind.Number)
                {
                    m["mbp_offset_ms"] = o.GetDouble();
                    if (o.GetDouble() > 80) problems.Add($"lips close {o.GetDouble():0} ms away from the m/b/p sounds");
                }
                if (s.TryGetProperty("mouth_open_after_speech_s", out var late) && late.ValueKind == JsonValueKind.Number)
                {
                    m["mouth_open_after_line_s"] = late.GetDouble();
                    if (late.GetDouble() > 0.08) problems.Add($"a mouth stays open {late.GetDouble():0.00} s after its line");
                }
            }
            var detail = $"Lip-sync from {method}: {moving} mouth shapes in {speech:0.0} s of speech" +
                         (m.TryGetValue("mbp_offset_ms", out var mbp) && mbp is not null ? $", m/b/p within {mbp:0} ms of the sound" : "") + ".";
            return problems.Count == 0
                ? new("lipsync", "Lip-sync", "pass", detail + " Mouths rest outside the spoken lines.", Array.Empty<int>())
                : new("lipsync", "Lip-sync", "warn", detail + " " + string.Join("; ", problems) + ".", where.Distinct().OrderBy(x => x).ToList());
        }
        catch (Exception ex)
        {
            return new("lipsync", "Lip-sync", "warn", "The lip-sync data could not be read: " + ex.Message, Array.Empty<int>());
        }
    }

    // ------------------------------------------------------------------ extra checks (plan data, cues, picture format)
    /// <summary>🎬 A side action ({do:…}) with its own stretch of time (LineAct.Start / End) must lie inside its line and
    /// its scene. An action without times belongs to the whole line and is only checked through its line.</summary>
    private static QcCheck ActTimes(QcInput q)
    {
        const double tol = 0.05;
        int n = 0;
        var bad = new List<string>();
        var where = new List<int>();
        foreach (var s in q.Story.Scenes)
        {
            bool sceneTimed = s.End > s.Start;
            foreach (var l in s.Lines.Where(x => x.End > x.Start))
            {
                foreach (var a in l.Acts)
                {
                    n++;
                    double t0 = a.Start ?? l.Start, t1 = a.End ?? l.End;
                    string? why = null;
                    if (t1 <= t0) why = "ends before it starts";
                    else if (t0 < l.Start - tol || t1 > l.End + tol) why = $"is outside its line ({l.Start:0.00}–{l.End:0.00} s)";
                    else if (sceneTimed && (t0 < s.Start - tol || t1 > s.End + tol)) why = $"is outside its scene ({s.Start:0.00}–{s.End:0.00} s)";
                    if (why is null) continue;
                    bad.Add($"\"{a.Id}\" {a.Action} at {t0:0.00}–{t1:0.00} s {why}");
                    where.Add(s.Index + 1);
                }
            }
        }
        return bad.Count == 0
            ? new("acts", "Side actions in time", "pass",
                n == 0 ? "No side actions in this video." : $"All {n} side action(s) lie inside their line and scene.", Array.Empty<int>())
            : new("acts", "Side actions in time", "warn",
                $"{bad.Count} of {n} side action(s) are timed wrongly: " + string.Join("; ", bad.Take(6)) + (bad.Count > 6 ? "; …" : "") + ".",
                where.Distinct().OrderBy(x => x).ToList());
    }

    /// <summary>👣 Everybody of a scene's cast must come into it: the line that brings a character in (AppearLine) must
    /// exist, and its moment must lie before the scene ends.</summary>
    private static QcCheck CastAppears(QcInput q)
    {
        int n = 0;
        var bad = new List<string>();
        var where = new List<int>();
        foreach (var s in q.Story.Scenes)
        {
            foreach (var c in s.Cast)
            {
                n++;
                if (c.AppearLine < 0) continue;                      // there from the first frame
                string? why = null;
                if (c.AppearLine >= s.Lines.Count)
                {
                    why = $"comes in at line {c.AppearLine + 1}, the scene has {s.Lines.Count}";
                }
                else if (s.End > s.Start && s.Lines[c.AppearLine] is { } l && l.End > l.Start)
                {
                    double t = l.TimeAtPart(c.AppearFrom);
                    if (t >= s.End - 0.05) why = $"would come in at {t:0.00} s, the scene ends at {s.End:0.00} s";
                }
                if (why is null) continue;
                bad.Add($"\"{c.Id}\" in scene {s.Index + 1} {why}");
                where.Add(s.Index + 1);
            }
        }
        return bad.Count == 0
            ? new("cast", "Cast appears", "pass",
                n == 0 ? "No characters in this video." : "Every character of every scene comes into its scene.", Array.Empty<int>())
            : new("cast", "Cast appears", "warn",
                $"{bad.Count} character(s) never come into their scene: " + string.Join("; ", bad.Take(6)) + (bad.Count > 6 ? "; …" : "") + ".",
                where.Distinct().OrderBy(x => x).ToList());
    }

    /// <summary>👄 After the last spoken line of the video every mouth must rest: an open mouth shape more than 0.4 s
    /// after it is a problem. Null when there is no lip-sync data (the lip-sync check already says so).</summary>
    private static QcCheck? MouthAfterEnd(QcInput q, Dictionary<string, double?> m, Func<double, double, List<int>> scenesAt)
    {
        if (q.CuesPath is null || !File.Exists(q.CuesPath)) return null;
        var lines = q.Story.Scenes.SelectMany(s => s.Lines).Where(l => l.End > l.Start).ToList();
        if (lines.Count == 0) return null;
        try
        {
            using var doc = JsonDocument.Parse(File.ReadAllText(q.CuesPath));
            double last = lines.Max(l => l.End);
            var late = doc.RootElement.GetProperty("mouthCues").EnumerateArray()
                .Select(c => (Start: c.GetProperty("start").GetDouble(), End: c.GetProperty("end").GetDouble(), V: c.GetProperty("value").GetString() ?? "X"))
                .Where(c => c.V is not ("X" or "A") && c.End > c.Start && c.End > last + 0.4)
                .ToList();
            double until = late.Count == 0 ? 0 : late.Max(c => c.End) - last;
            m["mouth_open_after_last_line_s"] = Math.Round(until, 2);
            return late.Count == 0
                ? new("mouth-end", "Mouth after the last line", "pass", $"The mouths rest after the last line ends ({last:0.00} s).", Array.Empty<int>())
                : new("mouth-end", "Mouth after the last line", "warn",
                    $"A mouth is still open {until:0.00} s after the last line ended ({last:0.00} s) – {late.Count} open mouth shape(s).",
                    late.SelectMany(c => scenesAt(Math.Max(c.Start, last), c.End)).Distinct().OrderBy(x => x).ToList());
        }
        catch (Exception ex) when (ex is JsonException or KeyNotFoundException or InvalidOperationException or IOException)
        {
            return null;                                            // unreadable cues: reported by the lip-sync check
        }
    }

    /// <summary>📐 The file has the frame rate the video was made with and the picture size that was asked for
    /// (quality + aspect of the request).</summary>
    private async Task<QcCheck> FormatAsync(QcInput q, Dictionary<string, double?> m, CancellationToken ct)
    {
        const string name = "Frame rate and size";
        var ffmpeg = _tools.Ffmpeg;
        var ffprobe = ffmpeg is null ? null : Path.Combine(Path.GetDirectoryName(ffmpeg)!, "ffprobe.exe");
        if (ffprobe is null || !File.Exists(ffprobe))
            return new("format", name, "warn", "Could not read the video's frame rate and size.", Array.Empty<int>());
        var sb = new System.Text.StringBuilder();
        var r = await _run.RunAsync(ffprobe, new[] { "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,avg_frame_rate", "-of", "json", q.Mp4 },
            null, l => sb.AppendLine(l), TimeSpan.FromMinutes(2), ct);
        int w = 0, h = 0;
        double fps = 0;
        try
        {
            if (r.ExitCode == 0)
            {
                using var doc = JsonDocument.Parse(sb.ToString());
                foreach (var s in doc.RootElement.GetProperty("streams").EnumerateArray())
                {
                    if (s.TryGetProperty("width", out var ww) && ww.ValueKind == JsonValueKind.Number) w = ww.GetInt32();
                    if (s.TryGetProperty("height", out var hh) && hh.ValueKind == JsonValueKind.Number) h = hh.GetInt32();
                    var parts = (s.TryGetProperty("avg_frame_rate", out var fr) ? fr.GetString() ?? "" : "").Split('/');
                    if (parts.Length == 2 && double.TryParse(parts[0], NumberStyles.Float, CultureInfo.InvariantCulture, out var num)
                        && double.TryParse(parts[1], NumberStyles.Float, CultureInfo.InvariantCulture, out var den) && den > 0)
                        fps = num / den;
                }
            }
        }
        catch (Exception ex) when (ex is JsonException or KeyNotFoundException or InvalidOperationException)
        {
            w = h = 0;
        }
        if (w <= 0 || h <= 0 || fps <= 0)
            return new("format", name, "warn", "Could not read the video's frame rate and size.", Array.Empty<int>());
        m["video_width"] = w;
        m["video_height"] = h;
        m["video_fps"] = Math.Round(fps, 3);
        var want = Catalog.Render(q.Job.Request.Quality, q.Job.Request.Aspect);
        var problems = new List<string>();
        if (Math.Abs(fps - q.Fps) > 0.05) problems.Add($"{fps:0.##} frames per second instead of {q.Fps}");
        if (w != want.W || h != want.H)
            problems.Add($"{w}×{h} instead of {want.W}×{want.H} ({q.Job.Request.Quality}, {q.Job.Request.Aspect})");
        return problems.Count == 0
            ? new("format", name, "pass", $"{w}×{h} at {fps:0.##} frames per second, as asked for.", Array.Empty<int>())
            : new("format", name, "warn", "The video is " + string.Join(" and ", problems) + ".", Array.Empty<int>());
    }

    // ------------------------------------------------------------------ ffprobe / ffmpeg measurements
    private sealed record Probe(double? VideoSeconds, double? AudioSeconds, int? VideoFrames);

    private async Task<Probe> ProbeAsync(string mp4, CancellationToken ct)
    {
        var ffmpeg = _tools.Ffmpeg;
        var ffprobe = ffmpeg is null ? null : Path.Combine(Path.GetDirectoryName(ffmpeg)!, "ffprobe.exe");
        if (ffprobe is null || !File.Exists(ffprobe)) return new Probe(null, null, null);
        var sb = new System.Text.StringBuilder();
        var r = await _run.RunAsync(ffprobe, new[] { "-v", "error", "-show_entries", "stream=codec_type,duration,nb_frames", "-of", "json", mp4 },
            null, l => sb.AppendLine(l), TimeSpan.FromMinutes(2), ct);
        if (r.ExitCode != 0) return new Probe(null, null, null);
        try
        {
            using var doc = JsonDocument.Parse(sb.ToString());
            double? vs = null, au = null;
            int? vf = null;
            foreach (var s in doc.RootElement.GetProperty("streams").EnumerateArray())
            {
                double? d = s.TryGetProperty("duration", out var dd) && double.TryParse(dd.GetString(), NumberStyles.Float, CultureInfo.InvariantCulture, out var x) ? x : null;
                if (s.GetProperty("codec_type").GetString() == "video")
                {
                    vs = d;
                    if (s.TryGetProperty("nb_frames", out var nf) && int.TryParse(nf.GetString(), out var n)) vf = n;
                }
                else if (s.GetProperty("codec_type").GetString() == "audio")
                {
                    au = d;
                }
            }
            return new Probe(vs, au, vf);
        }
        catch (JsonException)
        {
            return new Probe(null, null, null);
        }
    }

    private sealed record Span(double Start, double Duration);
    private sealed record Analysis(double? Lufs, double? Peak, List<Span> Freezes, List<Span> Blacks);

    private static readonly Regex FreezeStart = new(@"freeze_start:\s*([\d.]+)", RegexOptions.Compiled);
    private static readonly Regex FreezeDur = new(@"freeze_duration:\s*([\d.]+)", RegexOptions.Compiled);
    private static readonly Regex Black = new(@"black_start:\s*([\d.]+)\s+black_end:\s*([\d.]+)", RegexOptions.Compiled);
    private static readonly Regex Lufs = new(@"^\s*I:\s*(-?[\d.]+)\s*LUFS", RegexOptions.Compiled);
    private static readonly Regex PeakRx = new(@"^\s*Peak:\s*(-?[\d.]+|-inf)\s*dBFS", RegexOptions.Compiled);

    private async Task<Analysis> AnalyzeAsync(string mp4, CancellationToken ct)
    {
        var res = new Analysis(null, null, new List<Span>(), new List<Span>());
        var ffmpeg = _tools.Ffmpeg;
        if (ffmpeg is null) return res;
        double? lufs = null, peak = null, fs = null;
        var lines = new List<string>();
        var r = await _run.RunAsync(ffmpeg, new[]
        {
            "-hide_banner", "-nostats", "-i", mp4, "-vf", "freezedetect=n=-60dB:d=2,blackdetect=d=0.3:pix_th=0.10",
            "-af", "ebur128=peak=true", "-f", "null", "-",
        }, null, l => { lock (lines) lines.Add(l); }, TimeSpan.FromMinutes(30), ct);
        if (r.ExitCode != 0) return res;
        foreach (var l in lines)
        {
            if (FreezeStart.Match(l) is { Success: true } a) fs = D(a.Groups[1].Value);
            else if (FreezeDur.Match(l) is { Success: true } b && fs is not null) { res.Freezes.Add(new Span(fs.Value, D(b.Groups[1].Value))); fs = null; }
            else if (Black.Match(l) is { Success: true } c) res.Blacks.Add(new Span(D(c.Groups[1].Value), D(c.Groups[2].Value) - D(c.Groups[1].Value)));
            else if (Lufs.Match(l) is { Success: true } d) lufs = D(d.Groups[1].Value);
            else if (PeakRx.Match(l) is { Success: true } e) peak = e.Groups[1].Value == "-inf" ? -120 : D(e.Groups[1].Value);
        }
        // a freeze that lasts until the end of the video has a start but no duration line (NaN = until the end)
        if (fs is not null) res.Freezes.Add(new Span(fs.Value, double.NaN));
        return res with { Lufs = lufs, Peak = peak };
    }

    private static double D(string s) => double.Parse(s, NumberStyles.Float, CultureInfo.InvariantCulture);
}
