using AnimatedVideoStudio.Models;
using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>🗣 Word by word: the voice says when it speaks each word (Renderer2D/edge_words.py), and what a word names
/// comes into the picture at that moment - not where the word happens to stand among the letters of the line.</summary>
public sealed class WordTimeTests
{
    // (as the voice service sent them for this sentence: a long pause after "খেলছিল")
    private const string Text = "একটা ছোট ছেলে মাঠে বল নিয়ে খেলছিল, তারপর সে নদীর ধারে গেল।";
    private const string Json = """
        [{"w": "একটা", "t": 0.186, "d": 0.136}, {"w": "ছোট", "t": 0.485, "d": 0.353}, {"w": "ছেলে", "t": 0.892, "d": 0.285},
         {"w": "মাঠে", "t": 1.232, "d": 0.367}, {"w": "বল", "t": 1.694, "d": 0.231}, {"w": "নিয়ে", "t": 1.939, "d": 0.19},
         {"w": "খেলছিল", "t": 2.197, "d": 0.516}, {"w": "তারপর", "t": 3.134, "d": 0.394}, {"w": "সে", "t": 3.583, "d": 0.19},
         {"w": "নদীর", "t": 3.827, "d": 0.367}, {"w": "ধারে", "t": 4.262, "d": 0.285}, {"w": "গেল", "t": 4.588, "d": 0.217}]
        """;

    private static Line Spoken(double start, double end)
    {
        var file = Path.Combine(Path.GetTempPath(), "avs-words-" + Guid.NewGuid().ToString("N") + ".json");
        File.WriteAllText(file, Json);
        try
        {
            var text = Text.Normalize();
            return new Line { Text = text, Start = start, End = end, Words = VideoPipeline.WordsOf(text, file, start, end) };
        }
        finally { File.Delete(file); }
    }

    [Fact]
    public void Every_word_gets_the_moment_the_voice_speaks_it()
    {
        var l = Spoken(10.0, 14.619);          // (the line as cut: first word at its start, last word ending at its end)
        Assert.Equal(12, l.Words.Count);
        Assert.Equal(10.0, l.Words[0].T, 2);
        // "নদীর" is spoken 3.64 s into the line (the voice's own clock, not its place among the letters)
        int river = l.Text.IndexOf("নদীর", StringComparison.Ordinal);
        Assert.Equal(13.641, l.TimeAt(river), 2);
        // inside a word and after the last one: between its neighbours, never past the end
        Assert.InRange(l.TimeAt(river + 2), 13.641, 14.1);
        Assert.InRange(l.TimeAt(l.Text.Length), 14.0, 14.619);
    }

    [Fact]
    public void Without_word_times_the_moment_is_estimated_from_the_place_in_the_line()
    {
        var l = new Line { Text = "abcdefghij", Start = 2, End = 4 };
        Assert.Equal(3.0, l.TimeAt(5), 3);
        Assert.Empty(VideoPipeline.WordsOf("abc", Path.Combine(Path.GetTempPath(), "no-such-file.json"), 0, 1));
    }

    [Fact]
    public void An_object_comes_into_the_picture_when_its_word_is_spoken()
    {
        var l = Spoken(3.0, 7.619);
        var s = new Scene { Background = "village", Start = 0, End = 12, AutoBg = true };
        s.Lines.Add(l);
        s.Props.Add(new PropRef { Name = "river" });
        var sets = VideoPipeline.SetTimes(s);
        Assert.Equal(2, sets.Count);
        Assert.Contains("river", sets[0].Hidden);
        Assert.DoesNotContain("river", sets[1].Hidden);
        // a little before the word (the picture leads the voice), by the voice's own clock: "নদীর" is said at 6.64 s
        Assert.InRange(sets[1].Start, 6.0, 6.64);
    }
}
