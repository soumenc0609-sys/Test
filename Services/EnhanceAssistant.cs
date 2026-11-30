using System.Collections.Concurrent;
using System.Diagnostics;
using System.Globalization;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;
using AnimatedVideoStudio.Models;

namespace AnimatedVideoStudio.Services;

/// <summary>What the assistant would change for one finding (numbers only; merged into one ✨ Improve copy).</summary>
public sealed class AssistFix
{
    public List<SceneFix> SceneFixes { get; set; } = new();
    public List<double> DipAt { get; set; } = new();
    public double Sharpen { get; set; }
    public bool Vignette { get; set; }
    public bool VoiceClarity { get; set; }
    public double MusicGain { get; set; }
    public bool Loudness { get; set; }
}

/// <param name="Severity">problem = worth fixing, suggestion = could be better, info = good to know</param>
public sealed record AssistFinding(string Id, string Kind, string Severity, string Title, int[] Scenes, string Measured, string Why,
    string? FixHere, AssistFix? Fix, string ResolveTool, string ResolveHow, string? GuideId, double? PreviewAt);

public sealed record AssistScene(int Index, double Start, double End, string Place, string Time, int Cast,
    Dictionary<string, double> Picture, Dictionary<string, double>? Layers);

public sealed record AssistReport(string VideoId, DateTime CreatedUtc, double Seconds, int Width, int Height, string Style,
    List<AssistScene> Scenes, Dictionary<string, double?> Audio, List<AssistFinding> Findings, List<string> Notes);

/// <summary>
/// 🩺 The video enhancement assistant (rule-based, offline - ffmpeg, the 2D renderer and plain arithmetic; no AI):
/// inspects a finished video scene by scene - light, contrast, colour, sharpness, detail; for 2D videos the characters
/// against the background right around them (drawn again from the video's scene kit with separate layers: are they
/// visible, are they lit like the place); consistency of scenes at the same place and time; jumps between scenes;
/// loudness, peaks, music against the dialogue - and says what it found, why it matters, what the website can fix
/// (with a before / after picture) and which DaVinci Resolve tool does it by hand. Fixes are applied only when you
/// choose them, always as a new copy (✨ Improve); the original video is never changed.
/// </summary>
public sealed class EnhanceAssistant
{
    private readonly StudioPaths _paths;
    private readonly ToolLocator _tools;
    private readonly Renderer2DService _r2d;
    private readonly CharacterStore _characters;
    private readonly ResolveExportService _rx;
    private readonly EnhanceService _enhance;
    private readonly ILogger<EnhanceAssistant> _log;
    private readonly ConcurrentDictionary<string, Run> _runs = new();
    private readonly SemaphoreSlim _one = new(1, 1);
    private static readonly CultureInfo Ci = CultureInfo.InvariantCulture;
    private static readonly JsonSerializerOptions Json = new() { PropertyNamingPolicy = JsonNamingPolicy.CamelCase, WriteIndented = true };

    public sealed class Run
    {
        public string Status { get; set; } = "running";
        public string Message { get; set; } = "Starting…";
        public string? Error { get; set; }
    }

    public EnhanceAssistant(StudioPaths paths, ToolLocator tools, Renderer2DService r2d, CharacterStore characters, ResolveExportService rx,
        EnhanceService enhance, ILogger<EnhanceAssistant> log)
    {
        _paths = paths;
        _tools = tools;
        _r2d = r2d;
        _characters = characters;
        _rx = rx;
        _enhance = enhance;
        _log = log;
    }

    public string Dir(string id) => Path.Combine(_paths.OutputDir, id + ".assist");
    private string ReportFile(string id) => Path.Combine(Dir(id), "report.json");

    public AssistReport? Saved(string id)
    {
        try { return File.Exists(ReportFile(id)) ? JsonSerializer.Deserialize<AssistReport>(File.ReadAllText(ReportFile(id)), Json) : null; }
        catch (JsonException) { return null; }
    }

    public Run? Get(string id) => _runs.TryGetValue(id, out var r) ? r : null;

    public Run Start(VideoJob job)
    {
        if (_runs.TryGetValue(job.Id, out var existing) && existing.Status == "running") return existing;
        var run = new Run();
        _runs[job.Id] = run;
        _ = Task.Run(async () =>
        {
            try
            {
                if (!await _one.WaitAsync(0))
                {
                    run.Message = "Waiting for another check to finish…";
                    await _one.WaitAsync();
                }
                try { await AnalyzeAsync(job, run, CancellationToken.None); }
                finally { _one.Release(); }
                run.Status = "done";
                run.Message = "Done";
            }
            catch (Exception ex)
            {
                _log.LogWarning(ex, "Enhancement check of {Id} failed", job.Id);
                run.Status = "failed";
                run.Error = ex.Message;
            }
        });
        return run;
    }

    // ------------------------------------------------------------------ inspecting

    private sealed record SceneInfo(int Index, double Start, double End, string Place, string Time, int Cast, string? Image, List<(double S, double E)> Speech);

    private async Task AnalyzeAsync(VideoJob job, Run run, CancellationToken ct)
    {
        var ffmpeg = _tools.Ffmpeg ?? throw new ToolMissingException("ffmpeg");
        var python = _tools.Python ?? throw new ToolMissingException("Python");
        var mp4 = Path.Combine(_paths.OutputDir, job.Id + ".mp4");
        if (!File.Exists(mp4)) throw new InvalidOperationException("The video file is gone.");
        var dir = Dir(job.Id);
        if (Directory.Exists(dir)) Directory.Delete(dir, true);
        Directory.CreateDirectory(dir);
        var work = Path.Combine(dir, "work");
        Directory.CreateDirectory(work);
        var notes = new List<string>();

        // the scenes (from the video's scene kit: place, time of day, lines), else the whole video as one
        run.Message = "Reading the scenes…";
        var (seconds, width, height) = await ProbeAsync(mp4, ct);
        var scenes = new List<SceneInfo>();
        StoryPlan? story = null;
        RenderMeta? meta = null;
        string? voicesWav = null, cues = null;
        double lead = 0;
        if (SceneRerender.HasKit(_paths.OutputDir, job.Id))
        {
            (story, meta, voicesWav, cues) = SceneRerender.LoadKit(SceneRerender.KitDir(_paths.OutputDir, job.Id));
            // (a video with a warning card before the story: its scenes start that much later in the published file)
            lead = VideoPipeline.StoryLead(_paths.OutputDir, job.Id);
            foreach (var s in story.Scenes)
                scenes.Add(new SceneInfo(s.Index, s.Start + lead, Math.Min(s.End + lead, seconds), s.BackgroundAsset is not null ? "your place" : s.Background, s.Time,
                    s.Cast.Count, s.BackgroundImage, s.Lines.Select(l => (l.Start + lead, l.End + lead)).ToList()));
        }
        else
        {
            scenes.Add(new SceneInfo(0, 0, seconds, "?", "day", 1, null, new()));
            notes.Add("This video has no scene kit (made before scenes were recorded): it is checked as one scene, without the characters-vs-background check.");
        }

        // 1. frames of the finished video: 3 per scene (away from the dissolves) + the ends of each scene
        run.Message = "Looking at the picture…";
        var frames = new List<(string Id, string File)>();
        foreach (var s in scenes)
        {
            double a = s.Start + Math.Min(0.45, (s.End - s.Start) / 4), b = s.End - Math.Min(0.45, (s.End - s.Start) / 4);
            int k = 0;
            foreach (var f in new[] { 0.2, 0.5, 0.8 })
                frames.Add(($"m{s.Index}_{k++}", await GrabAsync(ffmpeg, mp4, a + (b - a) * f, work, ct)));
            frames.Add(($"s{s.Index}", await GrabAsync(ffmpeg, mp4, a, work, ct)));
            frames.Add(($"e{s.Index}", await GrabAsync(ffmpeg, mp4, b, work, ct)));
        }

        // 2. characters against the place: the scene's middle drawn again with separate layers (2D types)
        var layerJobs = new List<object>();
        if (story is not null && meta is not null && Renderer2DService.Is2D(meta.Style))
        {
            run.Message = "Drawing the characters and the places separately…";
            try
            {
                var req = JsonSerializer.Deserialize<VideoRequest>(JsonSerializer.Serialize(job.Request))!;
                req.Layers = true;
                int lw = 640, lh = Math.Max(2, (int)Math.Round(640.0 * meta.Height / Math.Max(1, meta.Width) / 2) * 2);
                var sample = scenes.Where(s => s.Cast > 0).Select(s =>
                {
                    // the middle of the scene's first spoken line if there is one (people talking face the camera)
                    var t = s.Speech.Count > 0 ? (s.Speech[0].S + s.Speech[0].E) / 2 : (s.Start + s.End) / 2;
                    return (s.Index, Frame: Math.Clamp((int)Math.Round((t - lead) * meta.Fps) + 1, 1, meta.TotalFrames));
                }).ToList();
                if (sample.Count > 0)
                {
                    var framesDir = Path.Combine(work, "layers");
                    var plan = VideoPipeline.BlenderPlan(_characters, story, req, meta.Fps, lw, lh, meta.TotalFrames, meta.Eevee, meta.Cycles,
                        voicesWav, cues, framesDir, sample.Select(x => x.Frame).Distinct().ToArray(), "video", layers: true);
                    var planPath = Path.Combine(work, "layers-plan.json");
                    await File.WriteAllTextAsync(planPath, JsonSerializer.Serialize(plan), new UTF8Encoding(false), ct);
                    await _r2d.RenderStillsAsync(planPath, framesDir, sample.Select(x => x.Frame).Distinct().Count(), ct);
                    foreach (var (idx, fr) in sample)
                    {
                        var bg = Path.Combine(framesDir, $"bg_{fr:00000}.jpg");
                        var ch = Path.Combine(framesDir, $"ch_{fr:00000}.png");
                        if (File.Exists(bg) && File.Exists(ch)) layerJobs.Add(new { id = $"l{idx}", bg, ch });
                    }
                }
            }
            catch (Exception ex) when (ex is InvalidOperationException or IOException or ToolMissingException or JsonException)
            {
                notes.Add("The characters could not be drawn separately (" + ex.Message + ") – that check is left out.");
            }
        }
        else if (story is not null)
            notes.Add("The characters-vs-background check needs a 2D cartoon type – left out for this video.");

        // 3. the sound: loudness + true peak of the finished video, levels during the lines and between them
        run.Message = "Listening to the sound…";
        var wav = Path.Combine(work, "audio.wav");
        await Ff(ffmpeg, ct, "-i", mp4, "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", wav);
        var (lufs, peak) = await LoudnessAsync(ffmpeg, mp4, ct);

        // measure everything
        run.Message = "Measuring…";
        var jobsFile = Path.Combine(work, "jobs.json");
        await File.WriteAllTextAsync(jobsFile, JsonSerializer.Serialize(new
        {
            frames = frames.Select(f => new { id = f.Id, file = f.File }),
            layers = layerJobs,
            audio = new { wav = File.Exists(wav) ? wav : null, speech = scenes.SelectMany(s => s.Speech).Select(x => new[] { x.S, x.E }) },
            // the editing package's separate voice / music tracks: the music fix changes the music track, so its
            // amount is worked out from these
            stems = StemFiles(job.Id) is { } stf ? new { voices = stf.Voices, music = stf.Music } : null,
        }), new UTF8Encoding(false), ct);
        var script = Path.Combine(Path.GetDirectoryName(_paths.Renderer2DScript)!, "assist_measure.py");
        var stats = await PythonJsonAsync(python, script, jobsFile, ct);

        // the scene table
        var sceneStats = new List<AssistScene>();
        foreach (var s in scenes)
        {
            var pic = Average(stats, "frames", Enumerable.Range(0, 3).Select(k => $"m{s.Index}_{k}"));
            Dictionary<string, double>? lay = null;
            if (stats.TryGetProperty("layers", out var ls) && ls.TryGetProperty($"l{s.Index}", out var l) && !l.TryGetProperty("error", out _))
                lay = l.EnumerateObject().Where(p => p.Value.ValueKind == JsonValueKind.Number).ToDictionary(p => p.Name, p => p.Value.GetDouble());
            pic["startBrightness"] = Single(stats, $"s{s.Index}", "brightness");
            pic["endBrightness"] = Single(stats, $"e{s.Index}", "brightness");
            sceneStats.Add(new AssistScene(s.Index, Math.Round(s.Start, 2), Math.Round(s.End, 2), s.Place, s.Time, s.Cast, pic, lay));
        }
        var audio = new Dictionary<string, double?> { ["lufs"] = lufs, ["truePeak"] = peak };
        if (stats.TryGetProperty("audio", out var au))
            foreach (var p in au.EnumerateObject())
                audio[p.Name] = p.Value.ValueKind == JsonValueKind.Number ? p.Value.GetDouble() : null;

        bool hasMusic = !string.IsNullOrEmpty(job.Request.MusicPath) || File.Exists(Path.Combine(_rx.PackageDir(job.Id), "music.wav"));
        bool hasStems = Directory.Exists(Path.Combine(_rx.PackageDir(job.Id), "voices"));
        var findings = Rules(sceneStats, audio, height, hasMusic, hasStems, meta?.Style ?? job.Request.Style, layerJobs.Count > 0);
        var report = new AssistReport(job.Id, DateTime.UtcNow, Math.Round(seconds, 2), width, height, meta?.Style ?? job.Request.Style,
            sceneStats, audio, findings, notes);
        await File.WriteAllTextAsync(ReportFile(job.Id), JsonSerializer.Serialize(report, Json), new UTF8Encoding(false), ct);
        try { Directory.Delete(work, true); } catch (IOException) { }
    }

    private (List<string> Voices, string Music)? StemFiles(string jobId)
    {
        var pkg = _rx.PackageDir(jobId);
        var music = Path.Combine(pkg, "music.wav");
        var vdir = Path.Combine(pkg, "voices");
        if (!File.Exists(music) || !Directory.Exists(vdir)) return null;
        var voices = Directory.GetFiles(vdir, "*.wav").OrderBy(f => f, StringComparer.Ordinal).ToList();
        return voices.Count > 0 ? (voices, music) : null;
    }

    private static Dictionary<string, double> Average(JsonElement stats, string group, IEnumerable<string> ids)
    {
        var sums = new Dictionary<string, (double Sum, int N)>();
        if (!stats.TryGetProperty(group, out var g)) return new();
        foreach (var id in ids)
            if (g.TryGetProperty(id, out var e) && !e.TryGetProperty("error", out _))
                foreach (var p in e.EnumerateObject().Where(p => p.Value.ValueKind == JsonValueKind.Number))
                {
                    var (s, n) = sums.GetValueOrDefault(p.Name);
                    sums[p.Name] = (s + p.Value.GetDouble(), n + 1);
                }
        return sums.ToDictionary(kv => kv.Key, kv => Math.Round(kv.Value.Sum / kv.Value.N, 4));
    }

    private static double Single(JsonElement stats, string id, string key) =>
        stats.TryGetProperty("frames", out var g) && g.TryGetProperty(id, out var e) && e.TryGetProperty(key, out var v) && v.ValueKind == JsonValueKind.Number
            ? v.GetDouble() : double.NaN;

    // ------------------------------------------------------------------ the rules

    /// <summary>how bright a scene should at least be, by time of day (night scenes are dark on purpose)</summary>
    public static double MinBrightness(string time) => time switch { "night" => 0.11, "spooky" => 0.09, "evening" => 0.22, _ => 0.30 };

    /// <summary>
    /// Findings from the measurements. Every rule says what it measured; thresholds are deliberately mild (a night
    /// scene is dark on purpose, a close-up differs from a wide shot) so the list stays short and worth reading.
    /// </summary>
    public static List<AssistFinding> Rules(List<AssistScene> scenes, Dictionary<string, double?> audio, int height, bool hasMusic,
        bool hasStems, string style, bool layersChecked)
    {
        var list = new List<AssistFinding>();
        string N(IEnumerable<int> idx) => string.Join(", ", idx.Select(i => i + 1));
        double P(AssistScene s, string k) => s.Picture.TryGetValue(k, out var v) ? v : double.NaN;
        double Mid(AssistScene s) => Math.Round((s.Start + s.End) / 2, 2);
        int id = 0;
        string Next(string kind) => $"{kind}-{++id}";

        // ---- too dark (by time of day)
        foreach (var s in scenes)
        {
            double b = P(s, "brightness"), min = MinBrightness(s.Time);
            if (double.IsNaN(b) || b >= min) continue;
            double add = Math.Round(Math.Clamp((min + 0.04 - b) * 0.8, 0.03, 0.15), 3);
            list.Add(new(Next("dark"), "dark", "problem", $"Scene {s.Index + 1} looks too dark", new[] { s.Index },
                $"brightness {b:0.00} (a {s.Time} scene should be about {min:0.00} or more)",
                "Viewers on phones see a dark picture as a black screen; even night scenes need readable faces and outlines.",
                $"Lift this scene's brightness by {add:0.00} and its mid-tones a little (gamma 1.1) – only this scene.",
                new AssistFix { SceneFixes = { new SceneFix { Start = s.Start, End = s.End, Brightness = add, Gamma = 1.1 } } },
                "Color page › Primaries: Gain / Gamma wheels (brightness rings), Shadows slider",
                "Raise the Gamma ring until faces read clearly, then Gain until the brightest parts sit near the top of the Waveform – keep the night colour.",
                "color-wheels", Mid(s)));
        }

        // ---- washed out / flat
        foreach (var s in scenes)
        {
            double c = P(s, "contrast"), b = P(s, "brightness");
            if (double.IsNaN(c) || c >= 0.085 || b < MinBrightness(s.Time)) continue;
            list.Add(new(Next("flat"), "flat", "problem", $"Scene {s.Index + 1} looks flat (little contrast)", new[] { s.Index },
                $"contrast {c:0.000} (lively pictures are about 0.12 or more)",
                "A flat picture looks foggy and cheap; a little contrast separates the characters from the place.",
                "Add contrast 1.12 to this scene only.",
                new AssistFix { SceneFixes = { new SceneFix { Start = s.Start, End = s.End, Contrast = 1.12 } } },
                "Color page › Primaries: Contrast (with Pivot), or a gentle S-curve in Curves › Custom",
                "Contrast 1.05–1.15 around Pivot 0.435; check that blacks don't go below 0 on the Waveform.",
                "color-contrast", Mid(s)));
        }
        foreach (var s in scenes)
        {
            double b = P(s, "brightness");
            if (double.IsNaN(b) || b <= 0.78) continue;
            list.Add(new(Next("bright"), "bright", "problem", $"Scene {s.Index + 1} is very bright", new[] { s.Index },
                $"brightness {b:0.00}", "Bright areas lose their detail (white sky, white clothes).",
                "Bring the brightness down a little (−0.04) and add contrast 1.06.",
                new AssistFix { SceneFixes = { new SceneFix { Start = s.Start, End = s.End, Brightness = -0.04, Contrast = 1.06 } } },
                "Color page › Primaries: Highlights slider, Gain ring",
                "Pull Highlights down until the sky shows detail again; Gain ring slightly down.", "color-contrast", Mid(s)));
        }

        // ---- the characters against the place (2D, drawn again with layers)
        foreach (var s in scenes.Where(s => s.Layers is not null && s.Layers.GetValueOrDefault("coverage") > 0.003))
        {
            var l = s.Layers!;
            double cb = l.GetValueOrDefault("charBrightness", double.NaN), rb = l.GetValueOrDefault("ringBrightness", double.NaN);
            double con = l.GetValueOrDefault("contrast", double.NaN);
            if (!double.IsNaN(cb) && cb < 0.2)
                list.Add(new(Next("chardark"), "characters-dark", "problem", $"The characters are hard to see in scene {s.Index + 1}", new[] { s.Index },
                    $"characters' brightness {cb:0.00} (readable faces need about 0.25+)",
                    "The story is told by the faces – if they are dark, the feelings are lost.",
                    "Lift the mid-tones of this scene (gamma 1.18) – brightens faces more than the black night sky.",
                    new AssistFix { SceneFixes = { new SceneFix { Start = s.Start, End = s.End, Gamma = 1.18, Brightness = 0.02 } } },
                    "Color page › a node with a soft circle Power Window on the face (tracked), Gamma / Gain up inside; or the characters layer (V2) Gain up",
                    "With 🎬 separate layers: select the characters clip (V2) on the Color page and raise Gamma – the place stays as it is.",
                    "color-windows", Mid(s)));
            else if (!double.IsNaN(con) && con < 0.06)
                list.Add(new(Next("blend"), "characters-blend", "suggestion", $"The characters blend into the place in scene {s.Index + 1}", new[] { s.Index },
                    $"characters {cb:0.00} vs the place around them {rb:0.00} (difference {con:0.00}; 0.08+ stands out)",
                    "When characters and background have the same brightness the eye doesn't find the speaker at once.",
                    "A soft vignette pulls the eye to the middle; more contrast helps a little.",
                    new AssistFix { Vignette = true, SceneFixes = { new SceneFix { Start = s.Start, End = s.End, Contrast = 1.08 } } },
                    "Color page: darken the background (V1 layer, or a Power Window outside the characters) by 10–15 %",
                    "With 🎬 separate layers: V1 (background) Gain −10 %, maybe a light blur (Blur palette) for depth.",
                    "color-windows", Mid(s)));
            // lit differently: characters much brighter than the dark place around them at night. (Not their colour:
            // a blue shirt makes the characters "cool" whatever the light - colours of clothes would fool the check.)
            bool night = s.Time is "night" or "spooky";
            if (night && !double.IsNaN(cb) && !double.IsNaN(rb) && cb - rb > 0.30)
                list.Add(new(Next("light"), "lighting-mismatch", "suggestion", $"The characters look lit differently from the place in scene {s.Index + 1}", new[] { s.Index },
                    $"characters' brightness {cb:0.00} vs the dark place around them {rb:0.00}",
                    "Bright characters on a dark night background look pasted on.",
                    null, null,
                    "Color page: grade the characters layer (V2) towards the place – cooler / darker at night",
                    "Make the video with 🎬 separate layers, then on the Color page select V2: Temp a little towards the place's colour, Gain −5–10 % at night.",
                    "color-wheels", Mid(s)));
        }

        // ---- the same place and time should look the same
        foreach (var g in scenes.GroupBy(s => (s.Place, s.Time)).Where(g => g.Count() >= 2 && g.Key.Place != "?"))
        {
            var bs = g.Select(s => (S: s, B: P(s, "brightness"), W: P(s, "warmth"))).Where(x => !double.IsNaN(x.B)).ToList();
            if (bs.Count < 2) continue;
            double bMed = bs.Select(x => x.B).OrderBy(x => x).ElementAt(bs.Count / 2), wMed = bs.Select(x => x.W).OrderBy(x => x).ElementAt(bs.Count / 2);
            double bRange = bs.Max(x => x.B) - bs.Min(x => x.B), wRange = bs.Max(x => x.W) - bs.Min(x => x.W);
            if (bRange <= 0.10 && wRange <= 0.06) continue;
            var fix = new AssistFix();
            foreach (var x in bs.Where(x => Math.Abs(x.B - bMed) > 0.04 || Math.Abs(x.W - wMed) > 0.03))
                fix.SceneFixes.Add(new SceneFix
                {
                    Start = x.S.Start, End = x.S.End, Brightness = Math.Round(Math.Clamp((bMed - x.B) * 0.8, -0.12, 0.12), 3),
                    Warmth = (int)Math.Round(Math.Clamp((wMed - x.W) * 300, -35, 35)),
                });
            if (fix.SceneFixes.Count == 0) continue;
            list.Add(new(Next("match"), "inconsistent", "suggestion", $"Scenes at the same place look different ({g.Key.Place}, {g.Key.Time})",
                g.Select(s => s.Index).ToArray(), $"brightness differs by {bRange:0.00}, warmth by {wRange:0.00} between scenes {N(g.Select(s => s.Index))}",
                "The same place at the same time should look the same – otherwise it feels like another place. (Close-ups and wide shots can differ a little on purpose.)",
                $"Bring {fix.SceneFixes.Count} scene(s) towards the group's middle brightness and warmth.", fix,
                "Color page: grade one scene, Grab Still, apply it to the others; or Shot Match to This Clip",
                "On the per-scene timeline each scene is its own clip: grade one, right-click › Grab Still, then apply the still to the other scenes of that place.",
                "color-match", Mid(g.First())));
        }

        // ---- a hard jump between very different scenes
        for (int i = 0; i + 1 < scenes.Count; i++)
        {
            double e = P(scenes[i], "endBrightness"), s2 = P(scenes[i + 1], "startBrightness");
            if (double.IsNaN(e) || double.IsNaN(s2) || Math.Abs(e - s2) < 0.25) continue;
            double at = Math.Round(scenes[i + 1].Start, 2);
            list.Add(new(Next("jump"), "abrupt-transition", "suggestion", $"A hard jump from scene {i + 1} to {i + 2}", new[] { i, i + 1 },
                $"brightness {e:0.00} → {s2:0.00}", "Going straight from a dark scene to a bright one (or back) dazzles; a short dip to black feels like time passing.",
                "A short dip to black (0.4 s out, 0.4 s in) at the change.", new AssistFix { DipAt = { at } },
                "Edit page › Effects › Video Transitions › Dip to Color Dissolve (black), 1 s", "Drag Dip to Color Dissolve onto the cut, 0.75–1 s.",
                "edit-transitions", Math.Max(0, at - 0.2)));   // (the preview half-way into the dip)
        }

        // ---- soft picture (cartoons have flat areas, so only clearly soft ones)
        var soft = scenes.Where(s => P(s, "sharpness") < 0.012 && P(s, "detail") < 0.03).Select(s => s.Index).ToList();
        if (soft.Count > 0)
            list.Add(new(Next("soft"), "soft", "suggestion", $"The picture looks a little soft (scene {N(soft)})", soft.ToArray(),
                $"sharpness {soft.Average(i => P(scenes[i], "sharpness")):0.000}",
                "A little sharpening makes outlines crisp – it can't add detail that isn't there.",
                "Gentle sharpening (0.6) on the whole video.", new AssistFix { Sharpen = 0.6 },
                "Color page › Blur palette › Sharpen (radius 0.45–0.48)", "A small amount only – cartoon outlines get halos if overdone.",
                "color-nr-sharp", Mid(scenes[soft[0]])));
        if (height > 0 && height < 720)
            list.Add(new(Next("res"), "resolution", "info", $"The video was made in {height}p", Array.Empty<int>(), $"{height} lines",
                "Small videos look soft on big screens; making it again in HD / Full HD gives real detail (sharpening or upscaling can't).",
                null, null, "Deliver page: keep the timeline's resolution – don't upscale and call it HD", "Make the video again with quality HD or Full HD.",
                "dl-basics", null));

        // ---- atmosphere / depth suggestions
        var spooky = scenes.Where(s => s.Time == "spooky" || s.Place is "haunted" or "abandoned").ToList();
        var nightOut = scenes.Where(s => s.Time == "night" && s.Place is not ("room" or "hut" or "palace" or "school" or "temple_in") && !spooky.Contains(s)).ToList();
        if (spooky.Count > 0)
            list.Add(new(Next("atmo"), "atmosphere", "suggestion", $"Scene {N(spooky.Select(s => s.Index))} could feel spookier", spooky.Select(s => s.Index).ToArray(),
                "a haunted / spooky place", "A cold, muted look and moving fog make a ghost scene feel eerie.",
                "The Haunted atmosphere colour preset on these scenes only.",
                new AssistFix { SceneFixes = spooky.Select(s => new SceneFix { Start = s.Start, End = s.End, Lut = "AVS - Haunted atmosphere" }).ToList() },
                "Fusion page: fog (FastNoise, moving, low on the ground) – see the fog recipe; Color page: the Haunted atmosphere LUT",
                "Build the fog recipe once, save it as a macro, drop it on the haunted scenes on the Edit page.", "rec-fog", Mid(spooky[0])));
        if (nightOut.Count > 0)
            list.Add(new(Next("night"), "atmosphere", "suggestion", $"Night scene(s) {N(nightOut.Select(s => s.Index))}: a moonlit look", nightOut.Select(s => s.Index).ToArray(),
                "night outdoors", "A cool moonlit grade with readable faces sells the night.",
                "The Moonlight colour preset on these scenes only.",
                new AssistFix { SceneFixes = nightOut.Select(s => new SceneFix { Start = s.Start, End = s.End, Lut = "AVS - Moonlight" }).ToList() },
                "Color page: the Moonlight LUT; a soft Power Window around the light source with the outside darker",
                "Night lighting recipe: cool the picture, then a soft circle window around the lit area, outside Gain −20 %.", "rec-night", Mid(nightOut[0])));
        var flatBg = scenes.Where(s => s.Cast > 0 && s.Time is "day" or "evening" && P(s, "detail") < 0.025 && P(s, "contrast") < 0.11).ToList();
        if (flatBg.Count > 0)
            list.Add(new(Next("depth"), "depth", "suggestion", $"Scene {N(flatBg.Select(s => s.Index))} could use more depth", flatBg.Select(s => s.Index).ToArray(),
                $"little background detail ({flatBg.Average(s => P(s, "detail")):0.000})",
                "A plain background with nothing in front or behind looks flat; light and shadow give depth.",
                "A soft vignette (darker corners) on the whole video.", new AssistFix { Vignette = true },
                "Color page: Power Window vignette; with layers a light blur on V1 (background); Fusion: shadows / light rays",
                "Or in the website: add objects to the scene ([props=tree:back, cart:left]).", "rec-night", Mid(flatBg[0])));

        // ---- sound
        double? lufs = audio.GetValueOrDefault("lufs"), peak = audio.GetValueOrDefault("truePeak");
        if (lufs is { } L && (L > -11 || L < -18))
            list.Add(new(Next("loud"), "loudness", "problem", L > -11 ? "The sound is too loud" : "The sound is too quiet", Array.Empty<int>(),
                $"{L:0.0} LUFS (YouTube plays at −14)", L > -11 ? "YouTube turns it down and loud parts may distort." : "It sounds weak next to other videos.",
                "Set the loudness to YouTube's −14 LUFS.", new AssistFix { Loudness = true },
                "Fairlight page › Meters › Loudness; main bus limiter at −1 dBTP", "Play the whole video, read Integrated, adjust the main fader to −14 LUFS.",
                "fl-loudness", null));
        else if (peak is { } pk && pk > -0.5)
            list.Add(new(Next("peak"), "peak", "problem", "The sound reaches the very top (may crackle)", Array.Empty<int>(), $"true peak {pk:0.0} dBTP",
                "Peaks at 0 dB distort on some players.", "Even out the loudness with a −1.5 dBTP ceiling (YouTube setting).", new AssistFix { Loudness = true },
                "Fairlight › main bus › Limiter, ceiling −1 dBTP", "", "fl-dynamics", null));
        double? speech = audio.GetValueOrDefault("speechDb"), gap = audio.GetValueOrDefault("gapLoudDb");
        if (hasMusic && speech is { } sp && gap is { } gp && gp > sp - 6)
        {
            // as much lower as needed for the music to sit ~12 dB under the voices (3 … 18 dB) - worked out on the
            // separate tracks when there are (the copy changes the music track itself), else on the finished mix
            double? sv = audio.GetValueOrDefault("stemVoiceDb"), sm = audio.GetValueOrDefault("stemMusicDb");
            double cut = sv is { } v && sm is { } m2 ? Math.Round(Math.Clamp(v - 12 - m2, -18, 0)) : Math.Round(Math.Clamp(sp - 12 - gp, -18, -3));
            list.Add(new(Next("music"), "music-covers-dialogue", "problem",
                gp > sp ? "The music is louder than the voices" : "The music is about as loud as the voices", Array.Empty<int>(),
                $"voices {sp:0} dB, music between the lines {gp:0} dB (should be 10–15 dB lower)",
                "When the music is near the voices' level, words get lost – especially on phone speakers.",
                hasStems && cut < 0 ? $"Music {-cut:0} dB lower (it still ducks under the voices) and clearer voices."
                : hasStems ? "Clearer voices (the music track itself is already ~12 dB under the voices; the ducking does the rest)."
                         : "Clearer voices (the music can only be lowered with the editing package).",
                new AssistFix { MusicGain = hasStems ? cut : 0, VoiceClarity = true },
                "Fairlight page: music track fader down; side-chain ducking from the dialogue", "Music bed 15–20 dB under the voices; compressor on the music listening to the dialogue bus.",
                "fl-ducking", null));
        }
        return list;
    }

    // ------------------------------------------------------------------ preview + apply

    /// <summary>the options for a set of findings (one new copy: picture fixes per scene, sound fixes once)</summary>
    public static EnhanceOptions Merge(IEnumerable<AssistFinding> chosen)
    {
        var o = new EnhanceOptions { Quality = "best", SceneFixes = new(), DipAt = new() };
        var titles = new List<string>();
        foreach (var f in chosen)
        {
            if (f.Fix is null) continue;
            titles.Add(f.Title);
            o.SceneFixes!.AddRange(f.Fix.SceneFixes);
            o.DipAt!.AddRange(f.Fix.DipAt);
            o.Sharpen = Math.Max(o.Sharpen, f.Fix.Sharpen);
            o.Vignette |= f.Fix.Vignette;
            o.VoiceClarity |= f.Fix.VoiceClarity;
            o.MusicGain = Math.Min(o.MusicGain, f.Fix.MusicGain);
        }
        o.DipAt = o.DipAt!.Distinct().OrderBy(x => x).ToList();
        o.Loudness = "youtube";
        var note = "🩺 " + string.Join("; ", titles);
        o.Note = note.Length > 60 ? note[..57] + "…" : note;
        return o;
    }

    /// <summary>a before | after picture of a finding's fix at its moment (cached)</summary>
    public async Task<string> PreviewAsync(string jobId, AssistFinding f, CancellationToken ct)
    {
        if (f.Fix is null || f.PreviewAt is null) throw new ArgumentException("This finding has nothing to show.");
        var outFile = Path.Combine(Dir(jobId), $"preview-{f.Id}.jpg");
        if (File.Exists(outFile)) return outFile;
        var ffmpeg = _tools.Ffmpeg ?? throw new ToolMissingException("ffmpeg");
        var work = Path.Combine(Dir(jobId), "pv-" + Guid.NewGuid().ToString("N")[..6]);
        Directory.CreateDirectory(work);
        try
        {
            ColorPresets.WriteAll(_enhance.LutDir);         // (the preset LUTs a fix may use)
            var o = Merge(new[] { f });
            var parts = EnhanceService.SceneFilters(o, (i, lut) =>
            {
                var name = $"scene{i}.cube";
                File.Copy(Path.Combine(_enhance.LutDir, lut + ".cube"), Path.Combine(work, name), true);
                return name;
            });
            if (o.Sharpen > 0) parts.Add($"unsharp=5:5:{o.Sharpen.ToString("0.##", Ci)}:5:5:0");
            if (o.Vignette) parts.Add("vignette=PI/5");
            if (parts.Count == 0) parts.Add("null");
            double t = f.PreviewAt.Value;
            // -copyts: the frame keeps its time in the video, so each correction's time span still applies
            await FfIn(ffmpeg, ct, work, "-ss", t.ToString("0.###", Ci), "-copyts", "-i", Path.Combine(_paths.OutputDir, jobId + ".mp4"),
                "-frames:v", "1", "-filter_complex",
                $"[0:v]scale=640:-2,split[a][b];[b]{string.Join(",", parts)}[bb];[a][bb]hstack=inputs=2", "-q:v", "3", outFile);
            return outFile;
        }
        finally
        {
            try { Directory.Delete(work, true); } catch (IOException) { }
        }
    }

    /// <summary>makes the improved copy with the chosen findings' fixes (✨ Improve's copy list; the original stays)</summary>
    public string Apply(VideoJob job, IEnumerable<AssistFinding> chosen)
    {
        ColorPresets.WriteAll(_enhance.LutDir);
        var o = Merge(chosen);
        if (o.SceneFixes!.Count == 0 && o.DipAt!.Count == 0 && o.Sharpen == 0 && !o.Vignette && !o.VoiceClarity && o.MusicGain == 0
            && !chosen.Any(f => f.Fix?.Loudness == true))
            throw new ArgumentException("None of the chosen findings has a fix the website can make – use the DaVinci Resolve steps.");
        return _enhance.Start(job.Id, job.DurationSeconds, o);
    }

    // ------------------------------------------------------------------ ffmpeg / python helpers

    private async Task<(double Seconds, int W, int H)> ProbeAsync(string file, CancellationToken ct)
    {
        var ffprobe = Path.Combine(Path.GetDirectoryName(_tools.Ffmpeg!)!, "ffprobe.exe");
        var psi = new ProcessStartInfo(ffprobe) { RedirectStandardOutput = true, RedirectStandardError = true, UseShellExecute = false };
        foreach (var a in new[] { "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:format=duration", "-of", "json", file })
            psi.ArgumentList.Add(a);
        using var p = Process.Start(psi)!;
        var json = await p.StandardOutput.ReadToEndAsync(ct);
        await p.WaitForExitAsync(ct);
        using var doc = JsonDocument.Parse(json);
        var st = doc.RootElement.GetProperty("streams")[0];
        return (double.Parse(doc.RootElement.GetProperty("format").GetProperty("duration").GetString()!, Ci),
            st.GetProperty("width").GetInt32(), st.GetProperty("height").GetInt32());
    }

    private static async Task<string> GrabAsync(string ffmpeg, string mp4, double t, string work, CancellationToken ct)
    {
        var f = Path.Combine(work, $"f_{t.ToString("0.000", Ci).Replace('.', '_')}.png");
        await Ff(ffmpeg, ct, "-ss", t.ToString("0.###", Ci), "-i", mp4, "-frames:v", "1", "-vf", "scale=640:-2", f);
        return f;
    }

    private static Task Ff(string ffmpeg, CancellationToken ct, params string[] args) => FfIn(ffmpeg, ct, null, args);

    private static async Task FfIn(string ffmpeg, CancellationToken ct, string? cwd, params string[] args)
    {
        var psi = new ProcessStartInfo(ffmpeg) { RedirectStandardOutput = true, RedirectStandardError = true, UseShellExecute = false };
        if (cwd is not null) psi.WorkingDirectory = cwd;
        foreach (var a in new[] { "-y", "-hide_banner", "-loglevel", "error" }.Concat(args)) psi.ArgumentList.Add(a);
        using var p = Process.Start(psi)!;
        var o = p.StandardOutput.ReadToEndAsync(ct);
        var e = await p.StandardError.ReadToEndAsync(ct);
        await p.WaitForExitAsync(ct);
        await o;
        if (p.ExitCode != 0) throw new InvalidOperationException("ffmpeg: " + e.Trim().Split('\n').LastOrDefault());
    }

    private static async Task<(double? Lufs, double? Peak)> LoudnessAsync(string ffmpeg, string mp4, CancellationToken ct)
    {
        var psi = new ProcessStartInfo(ffmpeg) { RedirectStandardOutput = true, RedirectStandardError = true, UseShellExecute = false };
        foreach (var a in new[] { "-hide_banner", "-nostats", "-i", mp4, "-vn", "-af", "ebur128=peak=true", "-f", "null", "-" })
            psi.ArgumentList.Add(a);
        using var p = Process.Start(psi)!;
        var o = p.StandardOutput.ReadToEndAsync(ct);
        var log = await p.StandardError.ReadToEndAsync(ct);
        await p.WaitForExitAsync(ct);
        await o;
        var lufs = StyleMeasure.ParseLoudness(log);
        var pk = Regex.Matches(log, @"Peak:\s+(-?\d+(?:\.\d+)?) dBFS");
        return (lufs, pk.Count > 0 ? double.Parse(pk[^1].Groups[1].Value, Ci) : null);
    }

    private static async Task<JsonElement> PythonJsonAsync(string python, string script, string jobsFile, CancellationToken ct)
    {
        var psi = new ProcessStartInfo(python) { RedirectStandardOutput = true, RedirectStandardError = true, UseShellExecute = false };
        foreach (var a in new[] { "-X", "utf8", script, jobsFile }) psi.ArgumentList.Add(a);
        using var p = Process.Start(psi)!;
        var e = p.StandardError.ReadToEndAsync(ct);
        var o = await p.StandardOutput.ReadToEndAsync(ct);
        await p.WaitForExitAsync(ct);
        await e;
        if (p.ExitCode != 0) throw new InvalidOperationException("The measuring failed: " + e.Result.Trim().Split('\n').LastOrDefault());
        using var doc = JsonDocument.Parse(o.Trim().Split('\n').Last());
        return doc.RootElement.Clone();
    }
}
