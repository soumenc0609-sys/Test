using System.Text;
using System.Text.Json;
using AnimatedVideoStudio.Models;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// 🔍 The AI look-over (2026-11-29, the user: "draw, then verify it with Google AI Studio or whatever AI I have added in
/// Settings, and if it suggests anything, make it better"). With an AI key saved (and non-AI mode off) every video is
/// looked at twice by that AI:
///
///   1. BEFORE the frames are drawn: one small picture of every scene is drawn (a second each), put on numbered sheets
///      of six, and shown to the AI together with the words of each scene. What it finds wrong in the studio's own
///      vocabulary - the place, the time of day, a thing the words name that is missing, a thing that should not be
///      there - is put right in the plan, and the video is then drawn from the corrected plan.
///   2. AFTER the frames are drawn: the same pictures from the finished frames are shown again; what the AI still
///      finds is written to the video's log (and to &lt;video id&gt;.aireview.json beside it), so it can be worked on.
///
/// Only choices the computer made itself are changed: a place, time or object you chose by hand, an attached picture
/// and the "Picture for this line" box always stay. Every answer is checked against the studio's own lists - the AI
/// cannot put anything into a video that the studio does not draw itself. One request per six scenes and pass.
/// </summary>
public static class AiReview
{
    /// <summary>What the AI said about one scene (already checked against the studio's lists).</summary>
    public sealed record Finding(int Scene, bool Ok, string Problem, string? Place, string? Time, List<string> Add, List<string> Remove, string Advice);

    public const int PerSheet = 6;
    /// <summary>At most this many scenes are shown (evenly spread over a longer video): 3 requests a pass.</summary>
    public const int MaxScenes = 18;

    /// <summary>An AI key is saved and the non-AI production mode is off.</summary>
    public static bool Enabled => PictureAi.Ready;

    /// <summary>The scenes that are shown: all of them, or <see cref="MaxScenes"/> spread evenly.</summary>
    public static List<int> Pick(int sceneCount)
    {
        if (sceneCount <= MaxScenes) return Enumerable.Range(0, sceneCount).ToList();
        return Enumerable.Range(0, MaxScenes).Select(k => (int)Math.Round(k * (sceneCount - 1) / (double)(MaxScenes - 1))).Distinct().ToList();
    }

    /// <summary>The moment of a scene that is shown: the middle of its first spoken line (people who talk face us),
    /// else the middle of the scene.</summary>
    public static double MomentOf(Scene s)
    {
        var l = s.Lines.FirstOrDefault(x => x.End > x.Start);
        return l is not null ? (l.Start + l.End) / 2 : (s.Start + s.End) / 2;
    }

    private static string Short(string text, int n) => text.Length <= n ? text : text[..n] + " …";

    /// <summary>The question for one sheet: picture k on the sheet is scene <paramref name="scenes"/>[k-1].</summary>
    public static string Question(StoryPlan story, IReadOnlyList<int> scenes, bool afterDrawing)
    {
        string List(IEnumerable<Opt> o) => string.Join(", ", o.Select(x => x.Id));
        var sb = new StringBuilder();
        sb.Append("You are the checker of a 2D cartoon that a program draws from a story. The story is set in India, in a village or ")
          .Append("small town around 1960 (no modern things unless the words name them). The attached image is a sheet of ")
          .Append(scenes.Count).Append(" numbered pictures, one from each scene listed below, in that order. ")
          .Append(afterDrawing ? "These are frames of the finished video. " : "These are test pictures drawn before the video is made. ")
          .Append("For every picture check two things.\n")
          .Append("A. Does it show what the WORDS of its scene say: the right kind of place, the right time of day, the people the words ")
          .Append("are about, the things the words name?\n")
          .Append("B. Is the DRAWING right: people the right size against doors, houses and trees (a grown-up is no taller than a house ")
          .Append("door); arms, elbows, hands and palms as on a real person; nothing floating in the air, cut off, see-through, or lying ")
          .Append("over something it should be behind; nobody standing in water or inside an object unless the words say so?\n\n")
          .Append("Answer with JSON only, exactly this shape:\n")
          .Append("{\"scenes\":[{\"n\":<picture number>,\"ok\":<true when nothing needs changing>,\"problem\":\"<what is wrong, one short plain ")
          .Append("sentence; empty when ok>\",\"place\":\"<only when the place drawn does not fit the words: the id of the place that fits; ")
          .Append("else empty>\",\"time\":\"<only when the time of day drawn does not fit the words: the id that fits; else empty>\",")
          .Append("\"add\":[<ids of things the words name that are missing in the picture, at most 2>],\"remove\":[<ids of things in the ")
          .Append("picture that do not belong to these words>],\"advice\":\"<for B: what in the drawing itself should be drawn better, one ")
          .Append("short plain sentence; empty when the drawing is right>\"}]}\n")
          .Append("Give one entry for every picture. Be strict but fair: say ok when the picture fits. A king or queen belongs in the ")
          .Append("palace unless the words name another place.\n")
          .Append("place ids: ").Append(List(Catalog.Backgrounds)).Append(".\n")
          .Append("time ids: ").Append(List(Catalog.Times)).Append(".\n")
          .Append("thing ids: ").Append(List(Catalog.Props)).Append(".\n\nTHE SCENES:\n");
        for (int k = 0; k < scenes.Count; k++)
        {
            var s = story.Scenes[scenes[k]];
            var people = s.Cast.Select(c => story.Characters.TryGetValue(c.Id, out var p) ? $"{p.Name} ({c.Action})" : c.Id);
            sb.Append("Picture ").Append(k + 1).Append(": drawn place = ").Append(s.BackgroundImage is not null || s.BackgroundAsset is not null ? "the user's own picture" : s.Background)
              .Append(s.AutoBg ? " (chosen by the program)" : " (chosen by the user - do not change)")
              .Append("; drawn time = ").Append(s.Time).Append(s.AutoTime ? " (program)" : " (user - do not change)")
              .Append("; things drawn = ").Append(s.Props.Count > 0 ? string.Join(", ", s.Props.Select(p => p.Name == "image" ? p.Label ?? "the user's object" : p.Name)) : "none")
              .Append("; people = ").Append(s.Cast.Count > 0 ? string.Join(", ", people) : "nobody")
              .Append(".\n  Words: ").Append(Short(s.Text.Replace("\n", " "), 420)).Append('\n');
        }
        return sb.ToString();
    }

    /// <summary>Reads the AI's answer for one sheet; everything is checked against the studio's own lists. The scene
    /// numbers of the result are the story's (0-based).</summary>
    public static List<Finding> Parse(string json, IReadOnlyList<int> scenes)
    {
        var found = new List<Finding>();
        try
        {
            // (models answer in more than one shape: {"scenes":[…]}, a bare list […], one object per picture
            // {…},{…} - whose brackets the caller has cut off - or a single object for a single picture)
            JsonDocument doc;
            try { doc = JsonDocument.Parse(json); }
            catch (JsonException) { doc = JsonDocument.Parse("[" + json + "]"); }
            using var _ = doc;
            var root = doc.RootElement;
            JsonElement arr;
            if (root.ValueKind == JsonValueKind.Array) arr = root;
            else if (root.ValueKind == JsonValueKind.Object && root.EnumerateObject().FirstOrDefault(p => p.Value.ValueKind == JsonValueKind.Array) is { } list
                     && list.Value.ValueKind == JsonValueKind.Array && !root.TryGetProperty("n", out JsonElement _))
                arr = list.Value;
            else if (root.ValueKind == JsonValueKind.Object)
            {
                using var one = JsonDocument.Parse("[" + root.GetRawText() + "]");
                return Parse(one.RootElement.GetRawText(), scenes);
            }
            else return found;
            string Str(JsonElement e, string name) =>
                e.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.String ? (v.GetString() ?? "").Trim() : "";
            List<string> Ids(JsonElement e, string name) =>
                e.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.Array
                    ? v.EnumerateArray().Where(x => x.ValueKind == JsonValueKind.String).Select(x => (x.GetString() ?? "").Trim().ToLowerInvariant())
                        .Where(id => Catalog.Has(Catalog.Props, id)).Distinct().Take(4).ToList()
                    : new List<string>();
            foreach (var e in arr.EnumerateArray())
            {
                if (e.ValueKind != JsonValueKind.Object) continue;
                // (the picture's number: "n", or what a model calls it instead; a number or a text like "Picture 2")
                int n = 0;
                foreach (var key in new[] { "n", "picture", "number", "scene", "id" })
                    if (e.TryGetProperty(key, out var nv))
                    {
                        if (nv.ValueKind == JsonValueKind.Number && nv.TryGetInt32(out int num)) n = num;
                        else if (nv.ValueKind == JsonValueKind.String &&
                                 int.TryParse(new string((nv.GetString() ?? "").Where(char.IsDigit).ToArray()), out int num2)) n = num2;
                        if (n > 0) break;
                    }
                if (n < 1 || n > scenes.Count || found.Any(f => f.Scene == scenes[n - 1])) continue;
                var place = Str(e, "place").ToLowerInvariant();
                var time = Str(e, "time").ToLowerInvariant();
                bool ok = e.TryGetProperty("ok", out var okv) &&
                          (okv.ValueKind == JsonValueKind.True || (okv.ValueKind == JsonValueKind.String && okv.GetString()?.Trim().ToLowerInvariant() is "true" or "yes"));
                found.Add(new Finding(scenes[n - 1], ok, Short(Str(e, "problem"), 240),
                    Catalog.Has(Catalog.Backgrounds, place) ? place : null, Catalog.Has(Catalog.Times, time) ? time : null,
                    Ids(e, "add").Take(2).ToList(), Ids(e, "remove"), Short(Str(e, "advice"), 240)));
            }
        }
        catch (JsonException) { /* an answer that cannot be read changes nothing */ }
        return found;
    }

    /// <summary>Puts the findings into the plan - only where the computer chose (a place / time / object set by hand,
    /// an attached picture and the picture box stay). Returns what was changed, one line each, for the log.</summary>
    public static List<string> Apply(StoryPlan story, IEnumerable<Finding> findings)
    {
        var changed = new List<string>();
        foreach (var f in findings)
        {
            if (f.Scene < 0 || f.Scene >= story.Scenes.Count) continue;
            var s = story.Scenes[f.Scene];
            bool ownPicture = s.BackgroundImage is not null || s.BackgroundAsset is not null || !string.IsNullOrWhiteSpace(s.Picture);
            string why = f.Problem.Length > 0 ? " – " + f.Problem : "";
            if (f.Place is not null && f.Place != s.Background && s.AutoBg && !ownPicture)
            {
                changed.Add($"Scene {s.Index + 1}: place {s.Background} → {f.Place}{why}");
                s.Background = f.Place;
            }
            if (f.Time is not null && f.Time != s.Time && s.AutoTime && !ownPicture)
            {
                changed.Add($"Scene {s.Index + 1}: time of day {s.Time} → {f.Time}{why}");
                s.Time = f.Time;
            }
            foreach (var id in f.Remove)
            {
                // (only things the computer put in itself; what the user chose stays)
                if (!s.AutoProps.Contains(id)) continue;
                int n = s.Props.RemoveAll(p => p.Name == id && p.Image is null);
                if (n == 0) continue;
                s.AutoProps.Remove(id);
                changed.Add($"Scene {s.Index + 1}: {id} taken out{why}");
            }
            foreach (var id in f.Add)
            {
                if (s.Props.Count >= 6 || s.Props.Any(p => p.Name == id)) continue;
                s.Props.Add(new PropRef { Name = id });
                s.AutoProps.Add(id);
                changed.Add($"Scene {s.Index + 1}: {id} put in{why}");
            }
        }
        return changed;
    }

    /// <summary>The lines for the log: what the AI finds wrong in the drawing itself (nothing the plan can change).</summary>
    public static List<string> Notes(StoryPlan story, IEnumerable<Finding> findings) =>
        findings.Where(f => f.Scene >= 0 && f.Scene < story.Scenes.Count && (f.Advice.Length > 0 || (!f.Ok && f.Problem.Length > 0)))
            .Select(f => $"Scene {story.Scenes[f.Scene].Index + 1} ({story.Scenes[f.Scene].Start:0.0} s): " +
                         string.Join(" ", new[] { f.Problem, f.Advice }.Where(x => x.Length > 0).Distinct())).ToList();
}
