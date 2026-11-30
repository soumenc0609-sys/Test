using AnimatedVideoStudio.Models;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// Moments inside a spoken line that the picture should show (word lists, no AI):
///  ✨ a cut-away - the line speaks of the stars / the moon where they cannot be seen (in a palace hall, in a room,
///     by day): the night sky fills the screen for those words ("आसमान में कितने तारे हैं?");
///  🎁 a hand-over - "यह लो इनाम", "take this", "এই নাও": the speaker holds a purse out to the one spoken to, who
///     has it afterwards.
/// Both go into plan.json on the line ("insert": {kind, at}, "give": {to, at}); "at" = where in the line the words
/// stand (0 … 1 of its length), so the picture comes with the words. The 2D renderer draws them.
/// </summary>
public static class StoryMoments
{
    private static readonly (string Kind, string[] Words)[] SkyWords =
    {
        ("stars", new[] { "stars", "star", "तारे", "तारों", "तारा", "सितारे", "सितारों", "তারার আলো", "তারাগুলো", "তারাভরা", "আকাশের তারা", "নক্ষত্র" }),
        ("moon", new[] { "moon", "चाँद", "चांद", "चंद्रमा", "চাঁদ", "চাঁদের" }),
    };

    private static readonly string[] GiveWords =
    {
        "take this", "take it", "here is your", "here's your", "this is for you", "accept this",
        "यह लो", "ये लो", "यह लीजिए", "ये लीजिए", "लो इनाम", "यह रहा", "ये रहा", "स्वीकार करो",
        "এই নাও", "এই নিন", "এই নে", "এটা নাও", "এটা নিন", "ধরো",
    };

    private static readonly HashSet<string> Indoors = new(StringComparer.OrdinalIgnoreCase) { "room", "school", "palace", "temple", "eatinghouse", "boatcabin" };

    private static int At(string text, string phrase)
    {
        int i = text.IndexOf(phrase, StringComparison.OrdinalIgnoreCase);
        if (i < 0) return -1;
        // whole words only for Latin letters ("star" is not in "start")
        if (phrase.All(c => c < 128))
        {
            bool before = i == 0 || !char.IsLetter(text[i - 1]);
            int end = i + phrase.Length;
            bool after = end >= text.Length || !char.IsLetter(text[end]);
            if (!before || !after) return -1;
        }
        return i;
    }

    private static double Share(string text, int index) => Math.Clamp(index / (double)Math.Max(1, text.Length), 0.0, 0.92);

    /// <summary>The cut-away of a line, or null.</summary>
    public static object? Insert(Line l, Scene s)
    {
        var text = l.Text ?? "";
        bool skyThere = !Indoors.Contains(s.Background ?? "") && (s.Time is "night" or "spooky");
        if (skyThere || text.Length < 6) return null;       // the scene shows the night sky anyway
        foreach (var (kind, words) in SkyWords)
        {
            int at = words.Select(w => At(text, w)).Where(i => i >= 0).DefaultIfEmpty(-1).Min();
            if (at < 0) continue;
            // the picture comes a little before the word: from "आसमान में …" on when the sky is named first
            int sky = new[] { "sky", "आसमान", "आकाश", "আকাশ", "আকাশে" }.Select(w => At(text, w)).Where(i => i >= 0 && i < at).DefaultIfEmpty(at).Min();
            return new { kind, at = Share(text, sky) };
        }
        return null;
    }

    /// <summary>The hand-over of a line (a character speaks it and somebody else is in the scene), or null.</summary>
    public static object? Give(Line l, Scene s, StoryPlan story)
    {
        if (l.SpeakerId is null || s.Cast.Count < 2) return null;
        var text = l.Text ?? "";
        int at = GiveWords.Select(w => At(text, w)).Where(i => i >= 0).DefaultIfEmpty(-1).Min();
        if (at < 0) return null;
        // to the one the line names ("भोलू, … यह लो इनाम"), else the renderer takes the nearest person
        string? to = null;
        foreach (var c in s.Cast.Where(c => c.Id != l.SpeakerId))
        {
            if (!story.Characters.TryGetValue(c.Id, out var ch) || Catalog.IsAnimal(ch.Base)) continue;
            var first = ch.Name.Split(' ')[0];
            if (first.Length >= 2 && (text.Contains(first, StringComparison.OrdinalIgnoreCase)
                                      || TextWords(text).Any(w => StoryToScenes.SameName(w, first))))
            {
                to = c.Id;
                break;
            }
        }
        return new { to, at = Share(text, at) };
    }

    private static IEnumerable<string> TextWords(string text) =>
        System.Text.RegularExpressions.Regex.Matches(text, @"[\p{L}\p{M}]{2,}").Select(m => m.Value);
}
