using System.Text;
using System.Text.Json;
using AnimatedVideoStudio.Models;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// Quick pictures made with Blender (a few seconds each): a character's look, or one frame of a scene,
/// so you can check the story before making the whole video. Only one preview runs at a time.
/// </summary>
public sealed class PreviewService
{
    private readonly BlenderService _blender;
    private readonly CharacterStore _characters;
    private readonly StudioPaths _paths;
    private readonly SemaphoreSlim _gate = new(1, 1);

    public PreviewService(BlenderService blender, CharacterStore characters, StudioPaths paths)
    {
        _blender = blender;
        _characters = characters;
        _paths = paths;
    }

    /// <returns>URL of the PNG (cached: the same look is drawn only once).</returns>
    public async Task<string> CharacterAsync(CharacterProfile profile, string style, CancellationToken ct)
    {
        var c = CharacterStore.Sanitize(profile);
        if (!Catalog.Has(Catalog.Styles, style)) style = Renderer2DService.StyleId;
        var target = _characters.PreviewPath(c, style);
        if (File.Exists(target)) return CharacterStore.PreviewUrlFor(c, style);

        await _gate.WaitAsync(ct);
        try
        {
            if (File.Exists(target)) return CharacterStore.PreviewUrlFor(c, style);
            c.Id = "preview";
            var line = new Line { SpeakerId = null, Start = 0, End = 0.1 };
            var scene = new Scene
            {
                Background = "studio",
                Cast = { new CastMember { Id = c.Id, Action = "idle" } },
                Lines = { line },
                Start = 0,
                End = 1,
            };
            var story = new StoryPlan(new() { scene }, new() { [c.Id] = c }, new());
            var req = new VideoRequest { Aspect = "square", Style = style };
            await RenderAsync(story, req, 480, 480, 24, new[] { 12 }, "preview", target, ct);
            return CharacterStore.PreviewUrlFor(c, style);
        }
        finally
        {
            _gate.Release();
        }
    }

    /// <summary>One frame from the middle of a scene (timing is estimated from the text length – no voices needed).</summary>
    public async Task<string> SceneAsync(VideoRequest req, int sceneIndex, CancellationToken ct)
    {
        var story = ScenePlanner.Plan(req, _characters);
        if (story.Scenes.Count == 0) throw new ArgumentException("The script is empty.");
        sceneIndex = Math.Clamp(sceneIndex, 0, story.Scenes.Count - 1);

        // estimated timings: about 13 characters per second
        double t = 0.5;
        foreach (var s in story.Scenes)
        {
            s.SpeechStart = t;
            foreach (var l in s.Lines)
            {
                l.Start = t;
                t += Math.Clamp(l.Text.Length / 13.0, 0.8, 12);
                l.End = t;
                t += 0.3;
            }
            if (t - s.SpeechStart < s.MinDuration) t = s.SpeechStart + s.MinDuration;
            s.SpeechEnd = t;
            t += 0.3;
        }
        VideoPipeline.SetSceneTimes(story.Scenes, t + 0.5);

        // only render the chosen scene (faster): shift it to start at 0
        var sc = story.Scenes[sceneIndex];
        double shift = sc.Start;
        sc.Start -= shift;
        sc.End -= shift;
        sc.SpeechStart -= shift;
        sc.SpeechEnd -= shift;
        foreach (var l in sc.Lines)
        {
            l.Start -= shift;
            l.End -= shift;
        }
        var used = sc.Cast.Select(c => c.Id).ToHashSet();
        var one = new StoryPlan(new() { sc }, story.Characters.Where(kv => used.Contains(kv.Key)).ToDictionary(kv => kv.Key, kv => kv.Value), story.Notes);
        int fps = 24;
        int total = Math.Max(2, (int)Math.Ceiling(sc.End * fps));
        // a moment while the first line is spoken shows mouths and gestures best
        double at = sc.Lines.Count > 0 ? Math.Min(sc.End - 0.1, sc.Lines[0].Start + Math.Min(1.2, (sc.Lines[0].End - sc.Lines[0].Start) / 2)) : sc.End / 2;
        int frame = Math.Clamp((int)Math.Round(at * fps) + 1, 1, total);
        var (w, h, _, _, _) = Catalog.Render("draft", req.Aspect);

        await _gate.WaitAsync(ct);
        try
        {
            var name = $"scene-{DateTime.Now:HHmmss}-{Guid.NewGuid().ToString("N")[..6]}.png";
            var dir = Path.Combine(_characters.PreviewDir, "scenes");
            Directory.CreateDirectory(dir);
            // keep only the latest few scene pictures
            foreach (var old in new DirectoryInfo(dir).GetFiles("scene-*.png").OrderByDescending(f => f.CreationTimeUtc).Skip(20))
                try { old.Delete(); } catch (IOException) { }
            await RenderAsync(one, req, w, h, fps, new[] { frame }, "video", Path.Combine(dir, name), ct, total);
            return $"previews/scenes/{name}";
        }
        finally
        {
            _gate.Release();
        }
    }

    private async Task RenderAsync(StoryPlan story, VideoRequest req, int w, int h, int fps, int[] frames, string mode,
        string target, CancellationToken ct, int totalFrames = 24)
    {
        var work = Path.Combine(_paths.WorkDir, "preview-" + Guid.NewGuid().ToString("N")[..8]);
        Directory.CreateDirectory(work);
        try
        {
            var framesDir = Path.Combine(work, "frames");
            var plan = VideoPipeline.BlenderPlan(_characters, story, req, fps, w, h, totalFrames, 16, 12, null, null, framesDir, frames, mode);
            var planPath = Path.Combine(work, "plan.json");
            var planJson = JsonSerializer.Serialize(plan);
            // 🧍 the picture of a character shows the CHARACTER ALONE on a see-through sheet - no backdrop behind it (it
            // used to stand in front of a painted studio wall, so every character's picture came with a background).
            // The 2D renderer writes its character layer for that; the 3D types keep their studio backdrop.
            if (mode == "preview" && Renderer2DService.Is2D(req.Style))
            {
                var node = System.Text.Json.Nodes.JsonNode.Parse(planJson)!.AsObject();
                node["cutout"] = true;
                planJson = node.ToJsonString();
            }
            await File.WriteAllTextAsync(planPath, planJson, new UTF8Encoding(false), ct);
            var files = await _blender.RenderStillsAsync(planPath, framesDir, frames.Length, ct);
            File.Copy(files[0], target, true);
        }
        finally
        {
            try { Directory.Delete(work, true); } catch { /* ignore */ }
        }
    }
}
