using AnimatedVideoStudio.Models;
using Microsoft.Extensions.Options;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// The ways Blender can render, fastest first:
///  1. EEVEE on the graphics card through OpenGL (works when the website runs in your Windows session),
///  2. EEVEE on the graphics card through Vulkan – Vulkan also reaches the card when the website runs under IIS
///     (a Windows service has no OpenGL screen) and picks the strongest card, e.g. the Radeon RX 550,
///  3. Cycles on the processor – always works, about 5× slower.
/// A way that failed is skipped for the next 6 hours, so every video does not lose time trying it again.
/// </summary>
public static class RenderAttempts
{
    public sealed record Attempt(string Name, string Engine, string[] BlenderArgs);

    private static readonly Dictionary<string, DateTime> Failed = new();
    private static readonly object Lock = new();

    public static List<Attempt> For(string option)
    {
        var gl = new Attempt("EEVEE (graphics card)", "EEVEE", new[] { "--gpu-backend", "opengl" });
        var vk = new Attempt("EEVEE (graphics card, Vulkan)", "EEVEE", new[] { "--gpu-backend", "vulkan" });
        var cy = new Attempt("Cycles (processor)", "CYCLES", Array.Empty<string>());
        var all = option.Trim().ToLowerInvariant() switch
        {
            "eevee" => new List<Attempt> { gl, vk },
            "cycles" => new List<Attempt> { cy },
            _ => new List<Attempt> { gl, vk, cy },
        };
        lock (Lock)
        {
            var usable = all.Where(a => a.Engine == "CYCLES" || !Failed.TryGetValue(a.Name, out var t) || DateTime.UtcNow - t > TimeSpan.FromHours(6)).ToList();
            return usable.Count > 0 ? usable : all;
        }
    }

    public static void Report(Attempt a, bool ok)
    {
        lock (Lock)
        {
            if (ok) Failed.Remove(a.Name);
            else Failed[a.Name] = DateTime.UtcNow;
        }
    }

    /// <summary>every way failed: the problem was the scene, not the graphics card – try them all next time</summary>
    public static void Forget()
    {
        lock (Lock) Failed.Clear();
    }
}

/// <summary>
/// Several Blender processes draw one video together. Each builds the same animation and draws its own part of the
/// frames ("renderRange" in its copy of plan.json); the frames land in the same folder. One Blender process on a
/// small graphics card (Radeon RX 550) spends about 1.5 s of every frame preparing it on one processor core while
/// the card waits – a second process fills that gap: measured 2.8 → 1.85 s per Full HD realistic frame.
/// </summary>
public static class BlenderSplit
{
    /// <summary>How many processes to try, in order: e.g. [2, 1] (two at once; one if that fails) or [1].</summary>
    public static int[] Counts(RenderAttempts.Attempt at, string planPath, int frames, int configured)
    {
        if (configured == 1 || at.Engine != "EEVEE" || frames < 240) return new[] { 1 };
        string style;
        try
        {
            using var doc = System.Text.Json.JsonDocument.Parse(File.ReadAllText(planPath));
            var r = doc.RootElement;
            long px = (long)r.GetProperty("width").GetInt32() * r.GetProperty("height").GetInt32();
            bool stills = r.TryGetProperty("renderFrames", out var rf) && rf.ValueKind == System.Text.Json.JsonValueKind.Array;
            if (stills || px > 1920L * 1080) return new[] { 1 };   // 4K needs the whole card's memory
            style = r.TryGetProperty("style", out var st) ? (st.GetString() ?? "").ToLowerInvariant() : "";
        }
        catch
        {
            return new[] { 1 };
        }
        // measured on the RX 550 (4 GB) at Full HD: the flat cartoon types (TV cartoon, comic, storybook) use ≈ 0.8 GB
        // per process – 3 at once: 0.46 → 0.24 s per frame (a 4th adds little); the 3D movie / clay looks and realistic
        // people fill the card's memory with 2
        int auto = style is "toon" or "comic" or "storybook" ? 3 : 2;
        int n = Math.Clamp(configured > 1 ? configured : auto, 2, 4);
        return new[] { n, 1 };
    }

    /// <summary>
    /// Runs <paramref name="n"/> Blender processes on parts of the plan (n = 1: the plan as it is). When one fails,
    /// the others are stopped. <paramref name="onLine"/> gets (process number, line).
    /// </summary>
    public static async Task<ToolResult> RunAsync(ToolRunner run, string exe, Func<string, List<string>> argsFor, string planPath,
        int n, int frames, Action<int, string> onLine, TimeSpan timeout, CancellationToken ct,
        IReadOnlyDictionary<string, string>? env = null)
    {
        var dir = Path.GetDirectoryName(planPath);
        if (n <= 1) return await run.RunAsync(exe, argsFor(planPath), dir, l => onLine(0, l), timeout, ct, env);

        var node = System.Text.Json.Nodes.JsonNode.Parse(await File.ReadAllTextAsync(planPath, ct))!.AsObject();
        var parts = new List<string>();
        for (int k = 0; k < n; k++)
        {
            int a = 1 + frames * k / n, b = frames * (k + 1) / n;
            node["renderRange"] = new System.Text.Json.Nodes.JsonArray(a, b);
            var p = Path.Combine(dir!, $"plan_part{k + 1}.json");
            await File.WriteAllTextAsync(p, node.ToJsonString(), ct);
            parts.Add(p);
        }
        using var stopAll = CancellationTokenSource.CreateLinkedTokenSource(ct);
        var tasks = parts.Select((p, k) => Task.Run(async () =>
        {
            var r = await run.RunAsync(exe, argsFor(p), dir, l => onLine(k, l), timeout, stopAll.Token, env);
            if (r.ExitCode != 0) stopAll.Cancel();   // the others cannot finish the video alone
            return r;
        })).ToList();
        try
        {
            await Task.WhenAll(tasks);
        }
        catch (OperationCanceledException) when (!ct.IsCancellationRequested)
        {
            // stopped because another process failed: reported below
        }
        catch (TimeoutException)
        {
            stopAll.Cancel();
            throw;
        }
        finally
        {
            foreach (var p in parts) try { File.Delete(p); } catch { /* kept for a look when it fails */ }
        }
        ct.ThrowIfCancellationRequested();
        var done = tasks.Where(t => t.IsCompletedSuccessfully).Select(t => t.Result).ToList();
        var bad = done.FirstOrDefault(r => r.ExitCode != 0);
        if (bad is null && done.Count == n) return new ToolResult(0, done[0].OutputTail);
        return new ToolResult(bad?.ExitCode ?? -1, bad?.OutputTail ?? "a Blender process was stopped");
    }
}

/// <summary>Runs Blender in the background (no window) to build the cartoon and render PNG frames.</summary>
public sealed class BlenderService
{
    private readonly StudioOptions _o;
    private readonly ToolRunner _run;
    private readonly StudioPaths _paths;
    private readonly ToolLocator _tools;
    private readonly Renderer2DService _r2d;
    private readonly RealisticService _real;

    public BlenderService(IOptions<StudioOptions> o, ToolRunner run, StudioPaths paths, ToolLocator tools, Renderer2DService r2d,
        RealisticService real)
    {
        _o = o.Value;
        _run = run;
        _paths = paths;
        _tools = tools;
        _r2d = r2d;
        _real = real;
    }

    /// <returns>The render engine that worked.</returns>
    /// <param name="keepExisting">2D only: keep the frames already in <paramref name="framesDir"/> (continuing after a
    /// restart: the plan lists only the missing frames in "renderFrames")</param>
    public async Task<string> RenderAsync(string planPath, string framesDir, int totalFrames, VideoJob job,
        int progressFrom, int progressTo, CancellationToken ct, bool keepExisting = false)
    {
        // "Bengali 2D story cartoon" style: drawn cut-out characters (Python + Pillow, no Blender)
        if (Renderer2DService.PlanIs2D(planPath))
            return await _r2d.RenderAsync(planPath, framesDir, totalFrames, job, progressFrom, progressTo, ct, keepExisting);
        // "Realistic people": MPFB humans in Blender
        if (RealisticService.PlanIsRealistic(planPath))
            return await _real.RenderAsync(planPath, framesDir, totalFrames, job, progressFrom, progressTo, ct);

        if (!File.Exists(_paths.BlenderScript))
            throw new FileNotFoundException("Blender script not found: " + _paths.BlenderScript);
        var blender = _tools.Blender ?? throw new ToolMissingException("Blender");

        // graphics card first (fast), the processor when the card cannot be used (see RenderAttempts)
        foreach (var at in RenderAttempts.For(_o.RenderEngine))
        {
            bool drewSomething = false;
            // two Blender processes at once on the graphics card (one if that does not work), then the next way
            foreach (int n in BlenderSplit.Counts(at, planPath, totalFrames, _o.BlenderProcesses))
            {
                if (Directory.Exists(framesDir)) Directory.Delete(framesDir, true);
                Directory.CreateDirectory(framesDir);

                int saved = 0;
                string engine = at.Name + (n > 1 ? $", {n} at once" : "");
                List<string> ArgsFor(string plan)
                {
                    var args = new List<string> { "-b", "--factory-startup" };
                    args.AddRange(at.BlenderArgs);
                    args.AddRange(new[] { "--python-exit-code", "1", "-P", _paths.BlenderScript, "--", plan, at.Engine });
                    return args;
                }
                var watch = System.Diagnostics.Stopwatch.StartNew();

                job.Update(progressFrom, $"Animating with Blender ({engine})", $"0 / {totalFrames} frames");
                ToolResult r;
                try
                {
                    r = await BlenderSplit.RunAsync(_run, blender, ArgsFor, planPath, n, totalFrames, (k, line) =>
                    {
                        if (line.Contains("Saved:", StringComparison.Ordinal))
                        {
                            int s = Interlocked.Increment(ref saved);
                            int p = progressFrom + (progressTo - progressFrom) * Math.Min(s, totalFrames) / Math.Max(1, totalFrames);
                            job.Update(p, $"Animating with Blender ({engine})", $"{s} / {totalFrames} frames");
                        }
                        else if (k == 0 && line.StartsWith("CARTOON:", StringComparison.Ordinal))
                        {
                            job.AddLog(line[8..].Trim());
                        }
                    }, TimeSpan.FromMinutes(_o.BlenderTimeoutMinutes), ct);
                }
                catch (TimeoutException ex)
                {
                    job.AddLog(ex.Message);
                    break;
                }

                int count = Directory.GetFiles(framesDir, "frame_*.png").Length;
                if (r.ExitCode == 0 && count >= totalFrames)
                {
                    RenderAttempts.Report(at, true);
                    job.AddLog($"Rendered {count} frames with {engine} in {watch.Elapsed:m\\:ss} " +
                               $"({watch.Elapsed.TotalSeconds / Math.Max(1, count):0.00} s per frame).");
                    return engine;
                }
                job.AddLog($"{engine} render did not finish (exit code {r.ExitCode}, {count}/{totalFrames} frames): "
                           + ToolRunner.LastLines(r.OutputTail, 5) + (n > 1 ? " – trying again with one Blender process." : ""));
                if (count > 0) drewSomething = true;
            }
            // a way that drew frames works on this PC (it stopped for another reason): it is not skipped for the next
            // 6 hours - that sent every following video to the processor, about 5× slower
            if (!drewSomething) RenderAttempts.Report(at, false);
        }

        RenderAttempts.Forget();
        throw new InvalidOperationException(
            "Blender could not render the video. Open the job log for details (and check the status bar at the top of the page).");
    }

    /// <summary>Renders the frames listed in the plan's "renderFrames" (previews). Returns the PNG files.</summary>
    public async Task<List<string>> RenderStillsAsync(string planPath, string framesDir, int expected, CancellationToken ct)
    {
        if (Renderer2DService.PlanIs2D(planPath))
            return await _r2d.RenderStillsAsync(planPath, framesDir, expected, ct);
        if (RealisticService.PlanIsRealistic(planPath))
            return await _real.RenderStillsAsync(planPath, framesDir, expected, ct);

        if (!File.Exists(_paths.BlenderScript))
            throw new FileNotFoundException("Blender script not found: " + _paths.BlenderScript);
        var blender = _tools.Blender ?? throw new ToolMissingException("Blender");
        string error = "";
        foreach (var at in RenderAttempts.For(_o.RenderEngine))
        {
            if (Directory.Exists(framesDir)) Directory.Delete(framesDir, true);
            Directory.CreateDirectory(framesDir);
            var args = new List<string> { "-b", "--factory-startup" };
            args.AddRange(at.BlenderArgs);
            args.AddRange(new[] { "--python-exit-code", "1", "-P", _paths.BlenderScript, "--", planPath, at.Engine });
            var r = await _run.RunAsync(blender, args, Path.GetDirectoryName(planPath), null, TimeSpan.FromMinutes(5), ct);
            var files = Directory.GetFiles(framesDir, "frame_*.png").OrderBy(f => f, StringComparer.Ordinal).ToList();
            bool ok = r.ExitCode == 0 && files.Count >= expected;
            RenderAttempts.Report(at, ok);
            if (ok) return files;
            error = ToolRunner.LastLines(r.OutputTail, 4);
        }
        RenderAttempts.Forget();
        throw new InvalidOperationException("Blender could not draw the preview: " + error);
    }
}
