using AnimatedVideoStudio.Models;
using Microsoft.Extensions.Options;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// Runs the 2D story-cartoon renderer (Renderer2D/render2d.py, Python + Pillow) – the "Bengali 2D story
/// cartoon" style. It reads the same plan.json as the Blender script and writes the same frame_00001.png files,
/// so the rest of the pipeline (voices, lip-sync, music, ffmpeg, previews) is shared.
/// No Blender and no graphics card needed, so it also works under IIS.
/// </summary>
public sealed class Renderer2DService
{
    public const string StyleId = "bangla2d";

    private readonly StudioOptions _o;
    private readonly ToolRunner _run;
    private readonly StudioPaths _paths;
    private readonly ToolLocator _tools;
    private bool _pillowChecked;

    public Renderer2DService(IOptions<StudioOptions> o, ToolRunner run, StudioPaths paths, ToolLocator tools)
    {
        _o = o.Value;
        _run = run;
        _paths = paths;
        _tools = tools;
    }

    /// <summary>The bright folk-tale look of the same 2D renderer (vivid sky, lush fields).</summary>
    public const string FolktaleId = "folktale2d";

    /// <summary>The comic caricature look of the same 2D renderer (big heads and noses, thick ink lines).</summary>
    public const string ComicId = "comic2d";

    public static bool Is2D(string? style) => string.Equals(style, StyleId, StringComparison.OrdinalIgnoreCase)
                                              || string.Equals(style, FolktaleId, StringComparison.OrdinalIgnoreCase)
                                              || string.Equals(style, ComicId, StringComparison.OrdinalIgnoreCase);

    /// <summary>True when plan.json asks for the 2D style.</summary>
    public static bool PlanIs2D(string planPath)
    {
        try
        {
            using var doc = System.Text.Json.JsonDocument.Parse(File.ReadAllText(planPath));
            return doc.RootElement.TryGetProperty("style", out var s) && Is2D(s.GetString());
        }
        catch
        {
            return false;
        }
    }

    private string Python => _tools.Python ?? throw new ToolMissingException("Python");

    /// <summary>Makes sure Pillow (the only library the 2D renderer needs) is installed; installs it with pip if not.</summary>
    public async Task EnsurePillowAsync(Action<string>? log, CancellationToken ct)
    {
        if (_pillowChecked) return;
        if (!File.Exists(_paths.Renderer2DScript))
            throw new FileNotFoundException("2D renderer not found: " + _paths.Renderer2DScript +
                                            ". The Renderer2D folder must be next to the website. Rebuild / republish.");
        var py = Python;
        var r = await _run.RunAsync(py, new[] { "-c", "import PIL; print(PIL.__version__)" }, null, null, TimeSpan.FromSeconds(60), ct);
        if (r.ExitCode != 0)
        {
            log?.Invoke("Installing Pillow for the 2D cartoon renderer (one time)...");
            var pip = await _run.RunAsync(py, new[] { "-m", "pip", "install", "--disable-pip-version-check", "--no-warn-script-location", "pillow" },
                null, null, TimeSpan.FromMinutes(10), ct);
            if (pip.ExitCode != 0)
            {
                // under IIS the app pool usually may not write into Program Files: install for the user instead
                pip = await _run.RunAsync(py, new[] { "-m", "pip", "install", "--user", "--disable-pip-version-check", "pillow" },
                    null, null, TimeSpan.FromMinutes(10), ct);
            }
            if (pip.ExitCode != 0)
                throw new InvalidOperationException(
                    "The 2D cartoon style needs the Python library Pillow. Run in a terminal:  py -m pip install pillow  " +
                    "(or run install-tools.ps1). Details: " + ToolRunner.LastLines(pip.OutputTail, 3));
        }
        _pillowChecked = true;
    }

    public async Task<bool> PillowInstalledAsync()
    {
        var py = _tools.Python;
        if (py is null) return false;
        try
        {
            var r = await _run.RunAsync(py, new[] { "-c", "import PIL" }, null, null, TimeSpan.FromSeconds(30), CancellationToken.None);
            return r.ExitCode == 0;
        }
        catch
        {
            return false;
        }
    }

    /// <summary>
    /// The same string hashing in every run (and every worker): a frame drawn again later (re-render one scene)
    /// is identical to the one drawn the first time.
    /// </summary>
    private IReadOnlyDictionary<string, string> SameFrames
    {
        get
        {
            var env = new Dictionary<string, string> { ["PYTHONHASHSEED"] = "0" };
            // 🌊 moving water: the renderer lets Blender make the wave movement once (Renderer2D/water.py); without
            // Blender the painted water simply stays still
            var blender = _tools.Blender;
            if (!string.IsNullOrEmpty(blender)) env["AVS_BLENDER"] = blender;
            return env;
        }
    }

    private int Workers => Math.Clamp(Environment.ProcessorCount - 1, 1, 16);

    public async Task<string> RenderAsync(string planPath, string framesDir, int totalFrames, VideoJob job,
        int progressFrom, int progressTo, CancellationToken ct, bool keepExisting = false)
    {
        await EnsurePillowAsync(job.AddLog, ct);
        if (!keepExisting && Directory.Exists(framesDir)) Directory.Delete(framesDir, true);
        Directory.CreateDirectory(framesDir);

        int saved = 0;
        const string step = "Drawing the 2D cartoon";
        job.Update(progressFrom, step, $"0 / {totalFrames} frames");
        var r = await _run.RunAsync(Python, new[] { "-u", _paths.Renderer2DScript, planPath, Workers.ToString() },
            Path.GetDirectoryName(planPath), line =>
            {
                if (line.StartsWith("Saved:", StringComparison.Ordinal))
                {
                    int n = Interlocked.Increment(ref saved);
                    if (n % 4 == 0 || n == totalFrames)
                    {
                        int p = progressFrom + (progressTo - progressFrom) * Math.Min(n, totalFrames) / Math.Max(1, totalFrames);
                        job.Update(p, step, $"{n} / {totalFrames} frames");
                    }
                }
                else if (line.StartsWith("CARTOON:", StringComparison.Ordinal))
                {
                    job.AddLog(line[8..].Trim());
                }
            }, TimeSpan.FromMinutes(_o.BlenderTimeoutMinutes), ct, SameFrames);

        int count = Directory.GetFiles(framesDir, "frame_*.png").Length;
        if (r.ExitCode == 0 && count >= totalFrames) return "2D";
        throw new InvalidOperationException(
            $"The 2D renderer stopped (exit code {r.ExitCode}, {count}/{totalFrames} frames): " + ToolRunner.LastLines(r.OutputTail, 6));
    }

    public async Task<List<string>> RenderStillsAsync(string planPath, string framesDir, int expected, CancellationToken ct)
    {
        await EnsurePillowAsync(null, ct);
        if (Directory.Exists(framesDir)) Directory.Delete(framesDir, true);
        Directory.CreateDirectory(framesDir);
        var r = await _run.RunAsync(Python, new[] { "-u", _paths.Renderer2DScript, planPath, "1" },
            Path.GetDirectoryName(planPath), null, TimeSpan.FromMinutes(5), ct, SameFrames);
        var files = Directory.GetFiles(framesDir, "frame_*.png").OrderBy(f => f, StringComparer.Ordinal).ToList();
        if (r.ExitCode == 0 && files.Count >= expected) return files;
        throw new InvalidOperationException("The 2D renderer could not draw the preview: " + ToolRunner.LastLines(r.OutputTail, 4));
    }
}
