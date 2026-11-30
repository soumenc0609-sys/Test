using System.Text.Json;
using System.Text.Json.Nodes;
using AnimatedVideoStudio.Models;

namespace AnimatedVideoStudio.Services;

/// <summary>One mouth shape set by hand: when it starts (seconds from the start of the video) and which shape.</summary>
public sealed record MouthCue(double Start, string Value);

/// <summary>
/// 👄 Mouth timing by hand (🎞 Scenes → 👄 Mouth timing on a finished video). The studio times every mouth shape from
/// the words and the voice by itself; where that is not right - a Bengali word it split wrongly, a mouth that opens
/// late - the user can listen to the scene, see the mouth shapes on a time line under the voice's loudness, drag them,
/// change them, add and remove them, and have only that scene drawn again. Nothing here guesses: it shows what the
/// video has (the scene kit's cue file and voices) and puts back what the user set.
/// Shapes are the ones every renderer of the studio draws (Rhubarb's letters): X rest, A closed (m b p), B teeth
/// together, C open, D wide open, E rounded, F pursed (oo / w), G teeth on lip (f v), H tongue up (l).
/// </summary>
public static class MouthEdit
{
    public static readonly (string Id, string Label)[] Shapes =
    {
        ("X", "Rest (closed, silent)"), ("A", "Closed lips – m, b, p"), ("B", "Teeth together – k, s, t, ee"), ("C", "Open – e, a (short)"),
        ("D", "Wide open – aa"), ("E", "Rounded – o"), ("F", "Pursed – oo, w"), ("G", "Teeth on lip – f, v"), ("H", "Tongue up – l"),
    };

    public const int MaxCues = 6000;

    public static bool IsShape(string? v) => v is not null && Shapes.Any(s => s.Id == v);

    /// <summary>The mouth shapes of a cue file, in time order.</summary>
    public static List<MouthCue> Read(string cueFile)
    {
        var list = new List<MouthCue>();
        using var doc = JsonDocument.Parse(File.ReadAllText(cueFile));
        if (doc.RootElement.TryGetProperty("mouthCues", out var arr) && arr.ValueKind == JsonValueKind.Array)
            foreach (var c in arr.EnumerateArray())
                if (c.TryGetProperty("start", out var s) && s.TryGetDouble(out var at))
                    list.Add(new MouthCue(at, c.TryGetProperty("value", out var v) && IsShape(v.GetString()) ? v.GetString()! : "X"));
        return list.OrderBy(c => c.Start).ToList();
    }

    /// <summary>
    /// Checks what the page sent for a scene: known shapes only, every one inside the scene, in time order, no two at
    /// the same moment, the same shape twice in a row counted once. Throws ArgumentException with a message for the user.
    /// </summary>
    public static List<MouthCue> Clean(IEnumerable<MouthCue>? cues, double from, double to)
    {
        var list = new List<MouthCue>();
        foreach (var c in cues ?? Enumerable.Empty<MouthCue>())
        {
            if (!IsShape(c.Value)) throw new ArgumentException($"“{c.Value}” is not a mouth shape (X, A, B, C, D, E, F, G, H).");
            if (!double.IsFinite(c.Start)) throw new ArgumentException("A mouth shape has no time.");
            if (c.Start < from - 0.001 || c.Start > to + 0.001) continue;            // outside this scene: not this scene's to set
            list.Add(new MouthCue(Math.Round(Math.Clamp(c.Start, from, to), 3), c.Value));
            if (list.Count > MaxCues) throw new ArgumentException("Too many mouth shapes for one scene.");
        }
        list = list.OrderBy(c => c.Start).ToList();
        var outList = new List<MouthCue>();
        foreach (var c in list)
        {
            if (outList.Count > 0 && c.Start - outList[^1].Start < 0.0005) { outList[^1] = c; continue; }   // same moment: the later one counts
            if (outList.Count > 0 && outList[^1].Value == c.Value) continue;
            outList.Add(c);
        }
        return outList;
    }

    /// <summary>
    /// Writes a copy of the cue file in which the mouth shapes between <paramref name="from"/> and <paramref name="to"/>
    /// are the given ones; everything before and after stays as it was. The mouth is at rest when the span begins unless
    /// the given shapes say otherwise, and at rest when it ends. Returns how many shapes the span has now.
    /// </summary>
    public static int Replace(string cueFile, double from, double to, IReadOnlyList<MouthCue> cues, string outFile)
    {
        var root = JsonNode.Parse(File.ReadAllText(cueFile))!.AsObject();
        var all = Read(cueFile);
        var inside = Clean(cues, from, to);
        var merged = all.Where(c => c.Start < from - 0.0005).ToList();
        if (inside.Count == 0 || inside[0].Start > from + 0.0005) merged.Add(new MouthCue(Math.Round(from, 3), "X"));
        merged.AddRange(inside);
        if (merged[^1].Value != "X") merged.Add(new MouthCue(Math.Round(to, 3), "X"));
        merged.AddRange(all.Where(c => c.Start > to + 0.0005));
        var arr = new JsonArray();
        for (int i = 0; i < merged.Count; i++)
        {
            if (i > 0 && merged[i].Value == merged[i - 1].Value) continue;
            int next = i + 1;
            while (next < merged.Count && merged[next].Value == merged[i].Value) next++;
            double end = next < merged.Count ? merged[next].Start : merged[i].Start + 0.05;
            arr.Add(new JsonObject { ["start"] = Math.Round(merged[i].Start, 3), ["end"] = Math.Round(end, 3), ["value"] = merged[i].Value });
        }
        root["mouthCues"] = arr;
        root["editedByHand"] = true;
        File.WriteAllText(outFile, root.ToJsonString());
        return inside.Count;
    }

    /// <summary>How loud the voices are between two moments: one value 0 … 1 every <paramref name="step"/> seconds
    /// (the picture behind the time line - where the loudness dips the mouth closes).</summary>
    public static double[] Envelope(string wav, double from, double to, double step = 0.01)
    {
        var pcm = WavUtil.Read(wav);
        if (pcm.Bits != 16 || pcm.Channels < 1) return Array.Empty<double>();
        int n = Math.Clamp((int)Math.Ceiling((to - from) / step), 0, 200_000);
        var env = new double[n];
        int frame = 2 * pcm.Channels;
        long total = pcm.Data.Length / frame;
        for (int i = 0; i < n; i++)
        {
            long a = (long)((from + i * step) * pcm.SampleRate), b = (long)((from + (i + 1) * step) * pcm.SampleRate);
            a = Math.Clamp(a, 0, total);
            b = Math.Clamp(b, a, total);
            int peak = 0;
            for (long k = a; k < b; k += 2)        // (every second sample is plenty for a picture)
            {
                int v = Math.Abs((int)BitConverter.ToInt16(pcm.Data, (int)(k * frame)));
                if (v > peak) peak = v;
            }
            env[i] = peak / 32768.0;
        }
        double top = env.Length > 0 ? env.Max() : 0;
        if (top > 0.001) for (int i = 0; i < n; i++) env[i] = Math.Round(env[i] / top, 3);
        return env;
    }

    public static void Map(WebApplication app)
    {
        // what the editor shows for one scene: its lines, its mouth shapes, the loudness of the voices
        app.MapGet("/api/jobs/{id}/scenes/{n:int}/mouth", (string id, int n, JobStore store, StudioPaths p) =>
        {
            if (!store.TryGet(id, out var job)) return Results.NotFound(new { error = "No such video." });
            if (job.Status != JobStatus.Completed || !SceneRerender.HasKit(p.OutputDir, id) || !File.Exists(Path.Combine(p.OutputDir, id + ".mp4")))
                return Results.BadRequest(new { error = "The mouth timing can be changed on a finished video that was made by this studio (not on an older one made before single scenes could be re-rendered)." });
            var (story, meta, voices, cues) = SceneRerender.LoadKit(SceneRerender.KitDir(p.OutputDir, id));
            if (n < 1 || n > story.Scenes.Count) return Results.BadRequest(new { error = $"This video has {story.Scenes.Count} scene(s)." });
            if (cues is null) return Results.BadRequest(new { error = "This video has no mouth-shape file (its mouths move with the loudness of the voice) – make the video again to get mouth shapes that can be set by hand." });
            if (voices is null) return Results.BadRequest(new { error = "The voices of this video were not kept – its mouth timing cannot be edited." });
            var s = story.Scenes[n - 1];
            double from = s.Start, to = s.End;
            try
            {
                var all = Read(cues);
                var inside = all.Where(c => c.Start >= from - 0.0005 && c.Start <= to + 0.0005).ToList();
                // (the shape the mouth is in when the scene begins)
                var before = all.LastOrDefault(c => c.Start < from - 0.0005);
                if ((inside.Count == 0 || inside[0].Start > from + 0.0005) && before is not null)
                    inside.Insert(0, new MouthCue(Math.Round(from, 3), before.Value));
                return Results.Ok(new
                {
                    scene = n, start = Math.Round(from, 3), end = Math.Round(to, 3), fps = meta.Fps,
                    audio = $"api/jobs/{Uri.EscapeDataString(id)}/voices.wav",
                    shapes = Shapes.Select(x => new { id = x.Id, label = x.Label }),
                    lines = s.Lines.Where(l => l.End > l.Start).Select(l => new
                    {
                        speaker = l.SpeakerName, text = l.Text, start = Math.Round(l.Start, 3), end = Math.Round(l.End, 3),
                        onScreen = l.SpeakerId is not null,
                    }),
                    cues = inside.Select(c => new { start = Math.Round(c.Start, 3), value = c.Value }),
                    step = 0.01, loudness = Envelope(voices, from, to),
                });
            }
            catch (Exception ex) when (ex is IOException or JsonException or InvalidDataException)
            {
                return Results.BadRequest(new { error = "The mouth shapes of this video could not be read: " + ex.Message });
            }
        });

        // the voices alone (no music, no sound effects): what the editor plays
        app.MapGet("/api/jobs/{id}/voices.wav", (string id, JobStore store, StudioPaths p) =>
        {
            if (!store.TryGet(id, out _)) return Results.NotFound();
            var f = Path.Combine(SceneRerender.KitDir(p.OutputDir, id), SceneRerender.VoicesFile);
            return File.Exists(f) ? Results.File(f, "audio/wav", enableRangeProcessing: true) : Results.NotFound();
        });
    }
}
