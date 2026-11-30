using System.Text.Json;
using AnimatedVideoStudio.Models;

namespace AnimatedVideoStudio.Services;

/// <summary>The render settings of a finished video (so one scene can be drawn again exactly like the rest).</summary>
public sealed record RenderMeta(string Style, string Quality, string Aspect, int Fps, int Width, int Height, int TotalFrames,
    double TotalSeconds, int Eevee, int Cycles, bool Polish);

/// <summary>
/// Re-render one scene (Phase 8). Every finished video keeps a small "scene kit" next to it
/// (videos/{id}.render/: the timed story, the voices-only WAV, the lip-sync cues and the render settings – about
/// 5 MB per minute). A scene re-render loads the kit, changes the one scene, draws only that scene's frames
/// (+ 0.5 s on both sides for the dissolves) and puts them into a copy of the finished video, frame-exact.
/// The voices, lip-sync, music, sound effects and every other scene stay as they were.
/// </summary>
public static class SceneRerender
{
    public const string StoryFile = "story.json";
    public const string VoicesFile = "voices.wav";
    public const string CuesFile = "cues.json";
    public const string MetaFile = "render.json";

    /// <summary>Extra frames drawn on both sides of the scene: the 0.35 s dissolves into the neighbours.</summary>
    public const double Margin = 0.5;

    private static readonly JsonSerializerOptions Json = new() { WriteIndented = false };

    public static string KitDir(string outputDir, string jobId) => Path.Combine(outputDir, jobId + ".render");

    public static bool HasKit(string outputDir, string jobId)
    {
        var d = KitDir(outputDir, jobId);
        return File.Exists(Path.Combine(d, StoryFile)) && File.Exists(Path.Combine(d, MetaFile));
    }

    public static void SaveKit(string dir, StoryPlan story, RenderMeta meta, string? voicesWav, string? cuesPath)
    {
        Directory.CreateDirectory(dir);
        File.WriteAllText(Path.Combine(dir, StoryFile), JsonSerializer.Serialize(story, Json));
        File.WriteAllText(Path.Combine(dir, MetaFile), JsonSerializer.Serialize(meta, Json));
        if (voicesWav is not null && File.Exists(voicesWav) &&
            !Path.GetFullPath(voicesWav).Equals(Path.GetFullPath(Path.Combine(dir, VoicesFile)), StringComparison.OrdinalIgnoreCase))
            File.Copy(voicesWav, Path.Combine(dir, VoicesFile), true);
        if (cuesPath is not null && File.Exists(cuesPath) &&
            !Path.GetFullPath(cuesPath).Equals(Path.GetFullPath(Path.Combine(dir, CuesFile)), StringComparison.OrdinalIgnoreCase))
            File.Copy(cuesPath, Path.Combine(dir, CuesFile), true);
    }

    public static (StoryPlan Story, RenderMeta Meta, string? Voices, string? Cues) LoadKit(string dir)
    {
        var story = JsonSerializer.Deserialize<StoryPlan>(File.ReadAllText(Path.Combine(dir, StoryFile)), Json)
                    ?? throw new InvalidDataException("The scene kit of this video is damaged.");
        var meta = JsonSerializer.Deserialize<RenderMeta>(File.ReadAllText(Path.Combine(dir, MetaFile)), Json)
                   ?? throw new InvalidDataException("The scene kit of this video is damaged.");
        string? V(string f) => File.Exists(Path.Combine(dir, f)) ? Path.Combine(dir, f) : null;
        return (story, meta, V(VoicesFile), V(CuesFile));
    }

    /// <summary>The frames (1-based, inclusive) to draw again for a scene: the scene + the dissolves on both sides.</summary>
    public static (int First, int Last) FrameRange(Scene s, int fps, int totalFrames)
    {
        // frame f shows the moment (f - 1) / fps
        int first = (int)Math.Floor(Math.Max(0, s.Start - Margin) * fps) + 1;
        int last = (int)Math.Ceiling(Math.Min(s.End + Margin, (double)totalFrames / fps) * fps);
        first = Math.Clamp(first, 1, totalFrames);
        last = Math.Clamp(last, first, totalFrames);
        return (first, last);
    }

    /// <summary>
    /// Applies the changes to the scene. Returns what changed (for the log); throws ArgumentException for a
    /// background / time / movement / object the studio does not have, or a character who is not in the scene.
    /// </summary>
    public static List<string> Apply(StoryPlan story, SceneChange c)
    {
        if (c.Scene < 0 || c.Scene >= story.Scenes.Count)
            throw new ArgumentException($"This video has {story.Scenes.Count} scene(s) – there is no scene {c.Scene + 1}.");
        var s = story.Scenes[c.Scene];
        var changed = new List<string>();

        if (!string.IsNullOrWhiteSpace(c.Background))
        {
            var bg = c.Background.Trim().ToLowerInvariant();
            if (!Catalog.Has(Catalog.Backgrounds, bg)) throw new ArgumentException($"Unknown place \"{c.Background}\".");
            if (bg == "image" && s.Background != "image")
                throw new ArgumentException("An uploaded picture can only be chosen when the video is made – pick one of the places.");
            if (bg != s.Background) changed.Add($"place {s.Background} → {bg}");
            s.Background = bg;
        }
        if (!string.IsNullOrWhiteSpace(c.Time))
        {
            var t = c.Time.Trim().ToLowerInvariant();
            if (!Catalog.Has(Catalog.Times, t)) throw new ArgumentException($"Unknown time of day \"{c.Time}\".");
            if (t != s.Time) changed.Add($"time {s.Time} → {t}");
            s.Time = t;
        }
        foreach (var (id, action) in c.Actions ?? new())
        {
            var member = s.Cast.FirstOrDefault(m => string.Equals(m.Id, id, StringComparison.OrdinalIgnoreCase))
                         ?? throw new ArgumentException($"\"{id}\" is not in scene {c.Scene + 1}.");
            if (string.IsNullOrWhiteSpace(action)) continue;
            var a = action.Trim().ToLowerInvariant();
            if (!Catalog.Has(Catalog.Actions, a)) throw new ArgumentException($"Unknown movement \"{action}\".");
            var name = story.Characters.TryGetValue(member.Id, out var p) ? p.Name : member.Id;
            if (a != member.Action) changed.Add($"{name}: {member.Action} → {a}");
            member.Action = a;
        }
        if (c.Props is not null)
        {
            var text = c.Props.Trim();
            var props = new List<PropRef>();
            if (text is not ("" or "-"))
                foreach (var part in text.Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries))
                    props.Add(ScenePlanner.ParseProp(part) ?? throw new ArgumentException($"Unknown object \"{part}\"."));
            if (PropsText(props) != PropsText(s.Props)) changed.Add($"objects {PropsText(s.Props, "none")} → {PropsText(props, "none")}");
            s.Props = props;
        }
        return changed;
    }

    /// <summary>The objects in the script's [props=…] form: "tree*2:left, well".</summary>
    public static string PropsText(IEnumerable<PropRef> props, string empty = "") =>
        string.Join(", ", props.Select(p => p.Name + (p.Count > 1 ? $"*{p.Count}" : "") + (p.Pos is "auto" or "" ? "" : ":" + p.Pos))) is { Length: > 0 } x
            ? x : empty;

    /// <summary>
    /// ffmpeg arguments that put the new frames into a copy of the finished video, frame-exact: the original before
    /// and after the range, the new frames (with the same finishing touch) in between, the sound copied untouched.
    /// </summary>
    public static List<string> SpliceArgs(string originalMp4, string framesDir, int first, int last, int totalFrames, int fps,
        string? grade, string outMp4)
    {
        var f = new System.Text.StringBuilder();
        var parts = new List<string>();
        bool before = first > 1, after = last < totalFrames;
        int copies = (before ? 1 : 0) + (after ? 1 : 0);
        if (copies == 2) f.Append("[0:v]split=2[o1][o2];");
        string src1 = copies == 2 ? "[o1]" : "[0:v]", src2 = copies == 2 ? "[o2]" : "[0:v]";
        const string norm = "format=yuv420p,setsar=1,setpts=PTS-STARTPTS";
        if (before)
        {
            f.Append($"{src1}trim=end_frame={first - 1},{norm}[a];");      // original frames 1 … first-1
            parts.Add("[a]");
        }
        f.Append($"[1:v]{(string.IsNullOrEmpty(grade) ? "" : grade + ",")}{norm}[b];");
        parts.Add("[b]");
        if (after)
        {
            f.Append($"{(before ? src2 : src1)}trim=start_frame={last},{norm}[c];");   // original frames last+1 … end
            parts.Add("[c]");
        }
        f.Append($"{string.Concat(parts)}concat=n={parts.Count}:v=1:a=0,setpts=N/({fps}*TB)[v]");
        return new List<string>
        {
            "-y", "-hide_banner", "-loglevel", "error", "-nostats", "-progress", "pipe:1",
            "-i", originalMp4,
            "-framerate", fps.ToString(System.Globalization.CultureInfo.InvariantCulture), "-start_number", first.ToString(System.Globalization.CultureInfo.InvariantCulture),
            "-i", Path.Combine(framesDir, "frame_%05d.png"),
            "-filter_complex", f.ToString(),
            "-map", "[v]", "-map", "0:a?", "-r", fps.ToString(System.Globalization.CultureInfo.InvariantCulture),
            "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
            "-c:a", "copy", "-movflags", "+faststart", outMp4,
        };
    }
}
