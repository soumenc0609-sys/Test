using System.Text.Json;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// ✏ "Draw our own version" for the asset library: a photo (or a 3D model) is only the guide - the studio draws a new
/// picture of the thing in its own cartoon style (Renderer2D/redraw_asset.py: the thing cut out, simplified into a
/// few parts, every part traced as a smooth vector shape and painted in the studio's palette with cel shadows,
/// lights and ink lines). No pixel of the uploaded file is copied into the result. A 3D model (.glb / .gltf / .obj /
/// .fbx / .stl / .ply) is first pictured by Blender (BlenderScripts/render_model.py, a three-quarter view) and then
/// drawn the same way. Offline: OpenCV + the small free "object" cut-out model (GrabCut without it); no AI service.
/// </summary>
public sealed class AssetRedrawService
{
    public static readonly string[] ModelExtensions = { ".glb", ".gltf", ".obj", ".fbx", ".stl", ".ply" };
    public static readonly string[] PictureExtensions = { ".png", ".jpg", ".jpeg", ".webp" };

    private readonly StudioPaths _paths;
    private readonly ToolLocator _tools;
    private readonly ToolRunner _run;

    public AssetRedrawService(StudioPaths paths, ToolLocator tools, ToolRunner run)
    {
        _paths = paths;
        _tools = tools;
        _run = run;
    }

    public sealed record Result(string Png, string How, int Colours, int Shapes, bool FromModel);

    private string Script => Path.Combine(Path.GetDirectoryName(_paths.Renderer2DScript)!, "redraw_asset.py");
    private string ModelScript => Path.Combine(Path.GetDirectoryName(_paths.RealisticScript)!, "render_model.py");

    /// <summary>Draws the studio's own picture of <paramref name="file"/> into <paramref name="workDir"/>.
    /// <paramref name="kind"/>: "object" (cut out, see-through background) or "place" (a painted background).
    /// Throws ArgumentException with a message for the user.</summary>
    public async Task<Result> RedrawAsync(string file, string originalName, string kind, string workDir, CancellationToken ct, int seed = 7)
    {
        var ext = Path.GetExtension(originalName).ToLowerInvariant();
        bool model = ModelExtensions.Contains(ext);
        if (model && kind != "object") throw new ArgumentException("A 3D model can be drawn as an object, not as a place.");
        if (!model && !PictureExtensions.Contains(ext))
            throw new ArgumentException("Use a photo (.png, .jpg, .webp) or a 3D model (.glb, .gltf, .obj, .fbx, .stl, .ply).");
        var python = _tools.Python ?? throw new ToolMissingException("Python");
        if (!File.Exists(Script)) throw new FileNotFoundException("redraw_asset.py is missing next to the website: " + Script);
        Directory.CreateDirectory(workDir);
        var src = Path.Combine(workDir, "source" + ext);
        File.Copy(file, src, true);

        if (model)
        {
            // Blender pictures the model first (a three-quarter view, see-through background)
            var blender = _tools.Blender ?? throw new ToolMissingException("Blender");
            var pic = Path.Combine(workDir, "model.png");
            var mr = await _run.RunAsync(blender, new[] { "-b", "--factory-startup", "-P", ModelScript, "--", src, pic }, workDir, null,
                TimeSpan.FromMinutes(4), ct);
            if (!File.Exists(pic))
            {
                var why = mr.OutputTail.Split('\n').Select(l => l.Trim()).LastOrDefault(l => l.StartsWith("MODEL-ERROR", StringComparison.Ordinal));
                throw new ArgumentException(why is not null ? why[12..].Trim() : "Blender could not open this 3D file.");
            }
            src = pic;
        }

        var outPng = Path.Combine(workDir, "drawn.png");
        var env = new Dictionary<string, string> { ["PYTHONPATH"] = _paths.PyLibDir, ["PYTHONNOUSERSITE"] = "1" };
        var args = new List<string> { "-s", Script, src, outPng, "--kind", kind };
        Directory.CreateDirectory(_paths.MattingModels);
        args.AddRange(new[] { "--models", _paths.MattingModels });
        // (another seed = the same picture drawn by another hand: other colour choices and shapes - 🎨 Create an asset shows a few)
        if (seed != 7) args.AddRange(new[] { "--seed", seed.ToString(System.Globalization.CultureInfo.InvariantCulture) });
        var r = await _run.RunAsync(python, args, workDir, null, TimeSpan.FromMinutes(5), ct, env);
        var json = r.OutputTail.Split('\n').Select(l => l.Trim()).LastOrDefault(l => l.StartsWith("{\"ok\"", StringComparison.Ordinal));
        if (r.ExitCode != 0 || json is null || !File.Exists(outPng))
        {
            var err = r.OutputTail.Split('\n').Select(l => l.Trim()).LastOrDefault(l => l.StartsWith("REDRAW-ERROR", StringComparison.Ordinal));
            throw new ArgumentException(err is not null ? err[13..].Trim()
                : "The picture could not be drawn: " + ToolRunner.LastLines(r.OutputTail, 2));
        }
        using var doc = JsonDocument.Parse(json);
        var root = doc.RootElement;
        return new Result(outPng, root.TryGetProperty("cutout", out var h) ? h.GetString() ?? "" : "",
            root.TryGetProperty("colours", out var c) ? c.GetInt32() : 0, root.TryGetProperty("shapes", out var s) ? s.GetInt32() : 0, model);
    }
}
