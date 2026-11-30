using AnimatedVideoStudio.Models;
using Microsoft.Extensions.Options;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// "Realistic people" video type: real-looking 3D humans made with MPFB (MakeHuman for Blender), with a
/// real walking gait, breathing, gestures, blinking and viseme lip-sync, lit by real-world HDRI light.
/// Runs BlenderScripts/make_realistic.py on the same plan.json as the other types and writes the same
/// frame_00001.png files, so voices, lip-sync timing, music, subtitles and ffmpeg are shared.
/// MPFB and the asset packs are found through BLENDER_USER_EXTENSIONS (see ToolLocator.ExtensionsDir).
/// </summary>
public sealed class RealisticService
{
    public const string StyleId = "realistic";

    private readonly StudioOptions _o;
    private readonly ToolRunner _run;
    private readonly StudioPaths _paths;
    private readonly ToolLocator _tools;

    public RealisticService(IOptions<StudioOptions> o, ToolRunner run, StudioPaths paths, ToolLocator tools)
    {
        _o = o.Value;
        _run = run;
        _paths = paths;
        _tools = tools;
    }

    public static bool Is(string? style) => string.Equals(style, StyleId, StringComparison.OrdinalIgnoreCase);

    /// <summary>True when plan.json asks for realistic people.</summary>
    public static bool PlanIsRealistic(string planPath)
    {
        try
        {
            using var doc = System.Text.Json.JsonDocument.Parse(File.ReadAllText(planPath));
            return doc.RootElement.TryGetProperty("style", out var s) && Is(s.GetString());
        }
        catch
        {
            return false;
        }
    }

    // MPFB (and its logs / caches) are found in this folder, for the desktop user and the IIS app pool alike
    private Dictionary<string, string> Env => new() { ["BLENDER_USER_EXTENSIONS"] = _tools.ExtensionsDir };

    private (string Blender, string Script) Check()
    {
        if (!File.Exists(_paths.RealisticScript))
            throw new FileNotFoundException("Realistic renderer not found: " + _paths.RealisticScript +
                                            ". BlenderScripts\\make_realistic.py must be next to the website. Rebuild / republish.");
        var blender = _tools.Blender ?? throw new ToolMissingException("Blender");
        if (!_tools.MpfbInstalled) throw new ToolMissingException("MPFB (realistic people)");
        var packs = _tools.MissingHumanPacks();
        if (packs.Count > 0) throw new ToolMissingException("Human asset packs (" + string.Join(", ", packs) + ")");
        return (blender, _paths.RealisticScript);
    }

    private static List<string> Args(RenderAttempts.Attempt at, string script, string planPath)
    {
        var a = new List<string> { "-b", "--factory-startup" };
        a.AddRange(at.BlenderArgs);
        a.AddRange(new[] { "--python-exit-code", "1", "-P", script, "--", planPath, at.Engine });
        return a;
    }

    public async Task<string> RenderAsync(string planPath, string framesDir, int totalFrames, VideoJob job,
        int progressFrom, int progressTo, CancellationToken ct)
    {
        var (blender, script) = Check();
        // Frames the graphics card already drew are kept when a try stops half-way (a second Blender process that ran
        // out of card memory, a driver hiccup): the next try draws only the missing ones. Before, every try started
        // again from frame 1 - and after one hiccup the whole video was drawn on the processor (about 5× slower).
        bool keep = false;
        foreach (var at in RenderAttempts.For(_o.RenderEngine))
        {
            bool drewSomething = false;
            // two Blender processes at once on the graphics card (one if that does not work), then the next way
            foreach (int n in BlenderSplit.Counts(at, planPath, totalFrames, _o.BlenderProcesses))
            {
                // (the processor's renderer gives a slightly different picture: it never continues the card's frames)
                bool resume = keep && at.Engine == "EEVEE" && Directory.Exists(framesDir);
                if (!resume)
                {
                    if (Directory.Exists(framesDir)) Directory.Delete(framesDir, true);
                    Directory.CreateDirectory(framesDir);
                }
                int already = resume ? DropBrokenFrames(framesDir) : 0;
                SetKeepFrames(planPath, resume);
                if (resume) job.AddLog($"Continuing: {already} of {totalFrames} frames are already drawn – only the rest is drawn now.");
                int saved = already;
                string engine = at.Name + (n > 1 ? $", {n} at once" : "");
                string step = $"Rendering realistic people ({engine})";
                var watch = System.Diagnostics.Stopwatch.StartNew();
                job.Update(progressFrom, step, $"0 / {totalFrames} frames");
                ToolResult r;
                try
                {
                    r = await BlenderSplit.RunAsync(_run, blender, p => Args(at, script, p), planPath, n, totalFrames, (k, line) =>
                    {
                        if (line.Contains("Saved:", StringComparison.Ordinal))
                        {
                            int s = Interlocked.Increment(ref saved);
                            int p = progressFrom + (progressTo - progressFrom) * Math.Min(s, totalFrames) / Math.Max(1, totalFrames);
                            job.Update(p, step, $"{s} / {totalFrames} frames");
                        }
                        else if (k == 0 && line.StartsWith("REALISTIC:", StringComparison.Ordinal))
                        {
                            job.AddLog(line[10..].Trim());
                        }
                    }, TimeSpan.FromMinutes(_o.BlenderTimeoutMinutes), ct, Env);
                }
                catch (TimeoutException ex)
                {
                    job.AddLog(ex.Message + " Use a lower quality or shorter scenes, or raise BlenderTimeoutMinutes in appsettings.json.");
                    break;
                }

                int count = Directory.GetFiles(framesDir, "frame_*.png").Length;
                if (r.ExitCode == 0 && count >= totalFrames)
                {
                    RenderAttempts.Report(at, true);
                    SetKeepFrames(planPath, false);
                    job.AddLog($"Rendered {count - already} frames with {engine} in {watch.Elapsed:m\\:ss} " +
                               $"({watch.Elapsed.TotalSeconds / Math.Max(1, count - already):0.00} s per frame).");
                    return "Realistic " + engine;
                }
                job.AddLog($"{engine} render did not finish (exit code {r.ExitCode}, {count}/{totalFrames} frames): "
                           + ToolRunner.LastLines(r.OutputTail, 6) + (n > 1 ? " – trying again with one Blender process." : ""));
                if (count > already) drewSomething = true;
                keep = at.Engine == "EEVEE" && count > 0;
            }
            // a way that drew frames works on this PC (it stopped for another reason): it is tried first again for the
            // next video instead of being skipped for 6 hours
            if (!drewSomething) RenderAttempts.Report(at, false);
        }
        SetKeepFrames(planPath, false);
        RenderAttempts.Forget();
        throw new InvalidOperationException(
            "Blender could not render the realistic people. Open the job log for details (and check the status bar).");
    }

    /// <summary>"keepFrames" in plan.json: Blender skips the frames that are already in the frames folder.</summary>
    private static void SetKeepFrames(string planPath, bool on)
    {
        try
        {
            var node = System.Text.Json.Nodes.JsonNode.Parse(File.ReadAllText(planPath))!.AsObject();
            bool was = node.TryGetPropertyValue("keepFrames", out var v) && v is not null && v.GetValue<bool>();
            if (was == on) return;
            node["keepFrames"] = on;
            File.WriteAllText(planPath, node.ToJsonString());
        }
        catch (Exception)
        {
            // an unreadable plan fails in Blender with its own message
        }
    }

    private static readonly byte[] PngEnd = { 0x49, 0x45, 0x4E, 0x44, 0xAE, 0x42, 0x60, 0x82 };

    /// <summary>Deletes frames a stopped Blender left half-written (a PNG must end with its IEND block); returns how
    /// many whole frames remain.</summary>
    private static int DropBrokenFrames(string framesDir)
    {
        int good = 0;
        foreach (var f in Directory.GetFiles(framesDir, "frame_*.png"))
        {
            bool ok = false;
            try
            {
                using var fs = File.OpenRead(f);
                if (fs.Length > 200)
                {
                    var tail = new byte[8];
                    fs.Seek(-8, SeekOrigin.End);
                    ok = fs.Read(tail, 0, 8) == 8 && tail.AsSpan().SequenceEqual(PngEnd);
                }
            }
            catch (IOException) { }
            if (ok) good++;
            else try { File.Delete(f); } catch (IOException) { }
        }
        return good;
    }

    public async Task<List<string>> RenderStillsAsync(string planPath, string framesDir, int expected, CancellationToken ct)
    {
        var (blender, script) = Check();
        string error = "";
        foreach (var at in RenderAttempts.For(_o.RenderEngine))
        {
            if (Directory.Exists(framesDir)) Directory.Delete(framesDir, true);
            Directory.CreateDirectory(framesDir);
            var r = await _run.RunAsync(blender, Args(at, script, planPath),
                Path.GetDirectoryName(planPath), null, TimeSpan.FromMinutes(15), ct, Env);
            var files = Directory.GetFiles(framesDir, "frame_*.png").OrderBy(f => f, StringComparer.Ordinal).ToList();
            bool ok = r.ExitCode == 0 && files.Count >= expected;
            RenderAttempts.Report(at, ok);
            if (ok) return files;
            error = ToolRunner.LastLines(r.OutputTail, 5);
        }
        RenderAttempts.Forget();
        throw new InvalidOperationException("Blender could not draw the realistic preview: " + error);
    }
}
