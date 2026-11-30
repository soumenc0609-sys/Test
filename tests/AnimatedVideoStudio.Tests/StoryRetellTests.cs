using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>✍ "Retell in our own words" for the lines of a copied video (rule-based, offline).</summary>
public sealed class StoryRetellTests
{
    [Theory]
    [InlineData("হঠাৎ জঙ্গলে একটা ভূত দেখা গেল। সবাই খুব ভয় পেল।", "bn")]
    [InlineData("अचानक जंगल में एक भूत दिखा। सब बहुत डर गए।", "hi")]
    [InlineData("Suddenly a ghost appeared in the forest. Everyone was very scared.", "en")]
    public void A_line_is_said_in_other_words(string line, string lang)
    {
        var r = StoryRetell.Retell(line, lang);
        Assert.True(r.Changed, r.Text);
        Assert.NotEqual(line, r.Text);
        Assert.True(r.WordShare >= 0.25, $"{r.WordShare:0.00}: {r.Text}");     // a good part of the words differ
        Assert.Equal(r.Text, StoryRetell.Retell(line, lang).Text);              // the same every time
    }

    [Fact]
    public void The_script_keeps_its_tags_names_and_blank_lines()
    {
        const string script = "[bg=village] [time=night] [cast=Raju, Tuni]\nRaju: হঠাৎ জঙ্গলে একটা ভূত দেখা গেল।\nTuni: খুব ভয় লাগছে।\n\n" +
                              "[bg=river]\nNarrator: অনেক দিন পর তারা আবার নদীর ধারে এল।\n";
        var (outScript, changed, lines, share) = StoryRetell.RetellScript(script, "bn");
        var o = outScript.Split('\n');
        Assert.Equal("[bg=village] [time=night] [cast=Raju, Tuni]", o[0]);
        Assert.StartsWith("Raju: ", o[1]);
        Assert.StartsWith("Tuni: ", o[2]);
        Assert.Equal("", o[3]);
        Assert.Equal("[bg=river]", o[4]);
        Assert.StartsWith("Narrator: ", o[5]);
        Assert.Equal(3, lines);
        Assert.True(changed >= 2, outScript);
        Assert.True(share > 0.2, $"{share:0.00}");
    }

    [Fact]
    public void Words_inside_other_words_are_not_touched()
    {
        // "only" is a word to swap, "lonely" must stay as it is
        var r = StoryRetell.Retell("The lonely boy walked home only at night.", "en");
        Assert.Contains("lonely", r.Text);
        Assert.Contains("just", r.Text);
    }
}
