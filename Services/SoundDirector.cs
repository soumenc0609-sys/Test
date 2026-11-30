using System.Text.RegularExpressions;
using AnimatedVideoStudio.Models;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// 🎶 RHYMES get a tune of their own (rules, no AI).
///
/// A rhyme - a nursery verse, a ছড়া, a बाल कविता - is not told like a story: it is said in time, line answering
/// line. Under a story the studio plays quiet mood music; under a rhyme that sounds flat. So a scene whose lines rhyme
/// is recognised and gets the rhyme tune instead (Renderer2D/score.py, mood "rhyme": a skipping melody with a clear
/// beat, composed by the studio like all its music - no recordings).
///
/// A scene is a rhyme when it is made of short lines whose last words end alike in pairs - each line with the next
/// one or the next but one ("… ঘোড়া / … জোড়া", "… star / … are"). The "🎶 Rhymes" choice on the Make-a-video page says
/// how it is used: Auto (found by these rules), On (the whole video is a rhyme), Off (never).
/// </summary>
public static class SoundDirector
{
    private static readonly Regex WordRx = new(@"[\p{L}\p{M}]+", RegexOptions.Compiled);

    /// <summary>The verse lines of a scene: its sentences, and the parts of a sentence divided by commas or line breaks.</summary>
    public static List<string> VerseLines(Scene s) =>
        s.Lines.SelectMany(l => Regex.Split(l.Text ?? "", @"[।॥.!?;,\n—–]+")).Select(x => x.Trim()).Where(x => WordRx.IsMatch(x)).ToList();

    /// <summary>How a line ends, for rhyming: the last letters of its last word ("ঘোড়া" and "জোড়া" → "ড়া"; "star", "are" → "ar"…).</summary>
    public static string Ending(string line)
    {
        var words = WordRx.Matches(line);
        if (words.Count == 0) return "";
        var w = words[^1].Value.Normalize(System.Text.NormalizationForm.FormC).ToLowerInvariant();
        if (w.All(c => c < 128))
        {
            // English: from the last vowel sound on ("star" → "ar", "light" → "ight", "are" → "are" → "ar")
            w = w.TrimEnd('e').Length >= 2 ? w.TrimEnd('e') : w;
            int v = w.LastIndexOfAny("aiouy".ToCharArray());
            while (v > 0 && "aeiouy".Contains(w[v - 1])) v--;
            return v >= 0 ? w[v..] : w[^Math.Min(2, w.Length)..];
        }
        // Bengali / Hindi: the last consonant with what follows it
        int i = w.Length - 1;
        while (i > 0 && System.Globalization.CharUnicodeInfo.GetUnicodeCategory(w[i]) is System.Globalization.UnicodeCategory.NonSpacingMark
               or System.Globalization.UnicodeCategory.SpacingCombiningMark) i--;
        return w[i..];
    }

    /// <summary>Is this scene a rhyme? At least four short lines, and at least half of them end like the line after
    /// them or the one after that.</summary>
    public static bool IsRhyme(Scene s)
    {
        var lines = VerseLines(s);
        if (lines.Count < 4) return false;
        if (lines.Average(l => WordRx.Matches(l).Count) > 8.5) return false;          // long sentences are prose
        var ends = lines.Select(Ending).ToList();
        var rhymed = new bool[lines.Count];
        for (int i = 0; i < ends.Count; i++)
            foreach (int j in new[] { i + 1, i + 2 })
                if (j < ends.Count && ends[i].Length >= 2 && ends[i] == ends[j])
                    rhymed[i] = rhymed[j] = true;
        return rhymed.Count(x => x) * 2 >= lines.Count;
    }

    /// <summary>Marks the rhyme scenes of a story by the user's choice ("auto" | "on" | "off"); returns their numbers (1-based).</summary>
    public static List<int> MarkRhymes(StoryPlan story, string? choice)
    {
        var found = new List<int>();
        foreach (var s in story.Scenes)
        {
            s.Rhyme = choice == "on" || (choice != "off" && IsRhyme(s));
            if (s.Rhyme) found.Add(s.Index + 1);
        }
        return found;
    }
}
