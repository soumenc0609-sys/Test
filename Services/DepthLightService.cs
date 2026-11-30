using System.Collections.Concurrent;
using System.Globalization;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using AnimatedVideoStudio.Models;
using Microsoft.Extensions.Options;

namespace AnimatedVideoStudio.Services;

/// <summary>Settings of the 🎥 Blender depth &amp; light stage (all optional).</summary>
public sealed class DepthOptions
{
    /// <summary>auto (a different slow move per scene), push, drift, rise, none</summary>
    public string Move { get; set; } = "auto";
    /// <summary>0..1: how far the camera moves (= how much parallax)</summary>
    public double Strength { get; set; } = 0.5;
    /// <summary>0..1: haze in the air (far things fade into it, lights glow in it)</summary>
    public double Haze { get; set; } = 0.5;
    /// <summary>0..1: depth of field (focus on the characters)</summary>
    public double Dof { get; set; } = 0.4;
    /// <summary>0..1: how much the 3D lights shade the drawing</summary>
    public double Light { get; set; } = 0.5;
    /// <summary>the painted lamps and fires light the characters</summary>
    public bool Lamps { get; set; } = true;

    public DepthOptions Clamped() => new()
    {
        Move = Move is "push" or "drift" or "rise" or "none" ? Move : "auto",
        Strength = Math.Clamp(Strength, 0, 1), Haze = Math.Clamp(Haze, 0, 1), Dof = Math.Clamp(Dof, 0, 1),
        Light = Math.Clamp(Light, 0, 1), Lamps = Lamps,
    };
}

/// <summary>
/// 🎥 Depth &amp; light with Blender, for the 2D story cartoon. The 2D renderer keeps drawing the characters and places;
/// it draws the video once more with the place and the characters on separate layers plus each frame's depth facts
/// (floor line, feet, painted lamps); Blender (BlenderScripts/depth_light.py) turns every frame into a small 2.5D set –
/// the place bent into depth, the characters on their own card where they stand, a slow camera move per scene (real
/// parallax), the time of day's light, the painted lamps as real lights, haze in the air and a gentle depth of field –
/// and renders it. The result is a new copy (videos/&lt;id&gt;.vN.mp4, listed with the ✨ improved copies) with the
/// finished video's own sound; the original stays as it is.
/// </summary>
public sealed class DepthLightService
{
    private readonly StudioPaths _paths;
    private readonly ToolLocator _tools;
    private readonly ToolRunner _run;
    private readonly JobStore _jobs;
    private readonly CharacterStore _characters;
    private readonly Renderer2DService _r2d;
    private readonly StudioOptions _o;
    private readonly ILogger<DepthLightService> _log;
    private readonly ConcurrentDictionary<string, Item> _items = new();
    private readonly SemaphoreSlim _gate = new(1, 1);

    public DepthLightService(StudioPaths paths, ToolLocator tools, ToolRunner run, JobStore jobs, CharacterStore characters,
        Renderer2DService r2d, IOptions<StudioOptions> o, ILogger<DepthLightService> log)
    {
        _paths = paths;
        _tools = tools;
        _run = run;
        _jobs = jobs;
        _characters = characters;
        _r2d = r2d;
        _o = o.Value;
        _log = log;
    }

    public string Script
    {
        get
        {
            var p = Path.Combine(AppContext.BaseDirectory, "BlenderScripts", "depth_light.py");
            return File.Exists(p) ? p : Path.Combine(Path.GetDirectoryName(_paths.BlenderScript)!, "depth_light.py");
        }
    }

    private sealed class Item
    {
        public string JobId = "";
        public string State = "queued";
        public int Percent;
        public string Message = "Waiting…";
        public string? Url;
        public double? SecondsLeft;
        public readonly CancellationTokenSource Cts = new();
    }

    /// <summary>why this video cannot get depth &amp; light (null = it can)</summary>
    public string? CannotBecause(string jobId)
    {
        if (!_jobs.TryGet(jobId, out var job)) return "No such video.";
        if (job.Status != JobStatus.Completed) return "The video is not finished yet.";
        if (!SceneRerender.HasKit(_paths.OutputDir, jobId)) return "This video was made before scene kits were kept – make it again first.";
        if (!Renderer2DService.Is2D(job.Request.Style)) return "Depth & light works on the 2D cartoon types (the 3D types are already 3D).";
        if (_tools.Blender is null) return "Blender is not installed (the website installs it with the other tools).";
        return null;
    }

    public string Start(string jobId, DepthOptions? options)
    {
        var why = CannotBecause(jobId);
        if (why is not null) throw new ArgumentException(why);
        var id = Guid.NewGuid().ToString("N")[..12];
        var it = new Item { JobId = jobId };
        _items[id] = it;
        _ = Task.Run(() => RunAsync(it, jobId, (options ?? new DepthOptions()).Clamped()));
        return id;
    }

    public object? Get(string id)
    {
        if (!_items.TryGetValue(id, out var it)) return null;
        lock (it) return new { state = it.State, percent = it.Percent, message = it.Message, url = it.Url, jobId = it.JobId, secondsLeft = it.SecondsLeft };
    }

    public bool Cancel(string id)
    {
        if (!_items.TryGetValue(id, out var it) || it.State is "done" or "error" or "cancelled") return false;
        lock (it) { it.State = "cancelled"; it.Message = "Stopped."; }
        it.Cts.Cancel();
        return true;
    }

    private static void Set(Item it, string state, int pct, string msg, double? left = null)
    {
        lock (it)
        {
            if (it.State == "cancelled") return;
            it.State = state;
            it.Percent = Math.Clamp(pct, 0, 100);
            it.Message = msg;
            it.SecondsLeft = left;
        }
    }

    private async Task RunAsync(Item it, string jobId, DepthOptions o)
    {
        var ct = it.Cts.Token;
        var work = Path.Combine(_paths.WorkDir, "depth-" + Guid.NewGuid().ToString("N")[..8]);
        bool entered = false;
        string? outFile = null;
        try
        {
            Set(it, "queued", 0, "Waiting for the renderer…");
            await _gate.WaitAsync(ct);
            entered = true;
            Directory.CreateDirectory(work);
            _jobs.TryGet(jobId, out var job);
            var (story, meta, voices, cues) = SceneRerender.LoadKit(SceneRerender.KitDir(_paths.OutputDir, jobId));

            // 1. the 2D renderer draws the place and the characters separately, with the depth facts of every frame
            var req = JsonSerializer.Deserialize<VideoRequest>(JsonSerializer.Serialize(job.Request))!;
            req.Layers = true;
            var framesDir = Path.Combine(work, "layers");
            var plan = JsonSerializer.SerializeToNode(VideoPipeline.BlenderPlan(_characters, story, req, meta.Fps, meta.Width, meta.Height,
                meta.TotalFrames, meta.Eevee, meta.Cycles, voices, cues, framesDir, null, "video", layers: true))!.AsObject();
            plan["depth"] = true;
            var planPath = Path.Combine(work, "plan.json");
            await File.WriteAllTextAsync(planPath, plan.ToJsonString(), new UTF8Encoding(false), ct);
            var drawJob = new VideoJob { Id = jobId + "-depth", Title = job.Title, Request = req };
            Set(it, "running", 1, "Drawing the place and the characters separately…");
            using (var tick = new Timer(_ => Set(it, "running", Math.Min(30, drawJob.Progress * 30 / 100), "Drawing the place and the characters separately… " + drawJob.Detail), null, 1000, 1000))
                await _r2d.RenderAsync(planPath, framesDir, meta.TotalFrames, drawJob, 0, 100, ct);

            // 2. Blender: the 2.5D set, light and camera, frame by frame
            var outDir = Path.Combine(work, "out");
            var scenes = new JsonArray(story.Scenes.Select(s => (JsonNode)new JsonObject { ["start"] = s.Start, ["end"] = s.End, ["time"] = s.Time }).ToArray());
            var jobJson = new JsonObject
            {
                ["framesDir"] = framesDir, ["outDir"] = outDir, ["width"] = meta.Width, ["height"] = meta.Height, ["fps"] = meta.Fps,
                ["from"] = 1, ["to"] = meta.TotalFrames, ["totalFrames"] = meta.TotalFrames, ["scenes"] = scenes,
                ["options"] = JsonSerializer.SerializeToNode(new { move = o.Move, strength = o.Strength, haze = o.Haze, dof = o.Dof, light = o.Light, lamps = o.Lamps }),
            };
            var jobPath = Path.Combine(work, "depth.json");
            await File.WriteAllTextAsync(jobPath, jobJson.ToJsonString(), new UTF8Encoding(false), ct);
            await BlenderAsync(it, jobPath, outDir, meta.TotalFrames, ct);

            // 3. the frames + the finished video's own sound → a new copy
            Set(it, "running", 96, "Joining the frames and the sound…");
            int n = EnhanceService.NextCopyNumber(_paths.OutputDir, jobId);
            outFile = Path.Combine(_paths.OutputDir, $"{jobId}.v{n}.mp4");
            var args = new List<string>
            {
                "-y", "-hide_banner", "-loglevel", "error", "-framerate", meta.Fps.ToString(CultureInfo.InvariantCulture),
                "-i", Path.Combine(outDir, "frame_%05d.png"), // (the sound of the story itself: a warning card before it would move the sound off the frames)
                "-i", VideoPipeline.StoryMp4(_paths.OutputDir, jobId),
                "-map", "0:v", "-map", "1:a?",
            };
            if (meta.Polish) args.AddRange(["-vf", VideoPipeline.PolishGrade(meta.Quality)]);
            args.AddRange(["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "copy", "-shortest", "-movflags", "+faststart", outFile]);
            var r = await _run.RunAsync(_tools.Ffmpeg ?? throw new ToolMissingException("ffmpeg"), args, work, null, TimeSpan.FromHours(2), ct);
            if (r.ExitCode != 0 || !File.Exists(outFile)) throw new InvalidOperationException("ffmpeg could not join the frames: " + ToolRunner.LastLines(r.OutputTail, 3));
            var summary = $"🎥 Depth & light (Blender): camera {(o.Move == "auto" ? "moves per scene" : o.Move)}, parallax {o.Strength:0.##}, haze {o.Haze:0.##}, " +
                          $"depth of field {o.Dof:0.##}, light {o.Light:0.##}{(o.Lamps ? ", lamps light the characters" : "")}";
            await File.WriteAllTextAsync(Path.ChangeExtension(outFile, ".json"),
                JsonSerializer.Serialize(new { note = "🎥 Depth & light (Blender)", summary, settings = o, created = DateTime.UtcNow }), new UTF8Encoding(false), ct);
            job.AddLog(summary + $" → copy {n}.");
            lock (it)
            {
                it.State = "done";
                it.Percent = 100;
                it.Message = "Ready – listed with the improved copies.";
                it.Url = $"videos/{Path.GetFileName(outFile)}";
                it.SecondsLeft = 0;
            }
        }
        catch (Exception) when (ct.IsCancellationRequested)
        {
            try { if (outFile != null && File.Exists(outFile)) File.Delete(outFile); } catch (IOException) { }
        }
        catch (Exception ex)
        {
            _log.LogWarning(ex, "Depth & light failed for {Job}", jobId);
            try { if (outFile != null && File.Exists(outFile)) File.Delete(outFile); } catch (IOException) { }
            Set(it, "error", 100, ex.Message.Length > 500 ? ex.Message[..500] : ex.Message);
        }
        finally
        {
            if (entered) _gate.Release();
            try { if (Directory.Exists(work)) Directory.Delete(work, true); } catch (Exception) { /* temp */ }
        }
    }

    /// <summary>graphics card (OpenGL, then Vulkan), then the processor (Cycles) – like the other Blender renders</summary>
    private async Task BlenderAsync(Item it, string jobPath, string outDir, int total, CancellationToken ct)
    {
        var blender = _tools.Blender ?? throw new ToolMissingException("Blender");
        string last = "";
        foreach (var at in RenderAttempts.For(_o.RenderEngine))
        {
            if (Directory.Exists(outDir)) Directory.Delete(outDir, true);
            int saved = 0;
            var watch = System.Diagnostics.Stopwatch.StartNew();
            var args = new List<string> { "-b", "--factory-startup" };
            args.AddRange(at.BlenderArgs);
            args.AddRange(["--python-exit-code", "1", "-P", Script, "--", jobPath, at.Engine]);
            Set(it, "running", 31, $"Blender ({at.Name}): building the scene…");
            ToolResult r;
            try
            {
                r = await _run.RunAsync(blender, args, Path.GetDirectoryName(jobPath), line =>
                {
                    if (!line.Contains("Saved:", StringComparison.Ordinal)) return;
                    saved++;
                    double per = watch.Elapsed.TotalSeconds / Math.Max(1, saved);
                    Set(it, "running", 31 + 64 * Math.Min(saved, total) / Math.Max(1, total), $"Blender ({at.Name}): {saved} / {total} frames",
                        Math.Round(per * (total - saved)));
                }, TimeSpan.FromMinutes(_o.BlenderTimeoutMinutes), ct);
            }
            catch (TimeoutException ex)
            {
                last = ex.Message;
                continue;
            }
            int count = Directory.Exists(outDir) ? Directory.GetFiles(outDir, "frame_*.png").Length : 0;
            if (r.ExitCode == 0 && count >= total)
            {
                RenderAttempts.Report(at, true);
                return;
            }
            RenderAttempts.Report(at, false);
            last = $"{at.Name}: exit code {r.ExitCode}, {count}/{total} frames – " + ToolRunner.LastLines(r.OutputTail, 4);
            _log.LogWarning("Depth & light render attempt failed: {Why}", last);
        }
        throw new InvalidOperationException("Blender could not render the depth & light frames. " + last);
    }
}
