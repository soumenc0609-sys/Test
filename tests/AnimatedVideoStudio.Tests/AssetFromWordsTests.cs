using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>🎨 Create an asset from words, without AI: the template, who a description is about, and the character
/// the studio puts together from it.</summary>
public class AssetFromWordsTests
{
    [Fact]
    public void The_template_gives_the_kind_the_name_and_the_words_without_the_labels()
    {
        var t = AssetMaker.ReadTemplate(
            "Type: character\nName: Kamala\nWho it is: a young woman of the village\nAge and body: \nHair: long braid\n" +
            "Clothes and colours: red saree\nWears / carries: bindi, earrings\nMood: \nWhat it does: stands still");
        Assert.Equal("character", t.Kind);
        Assert.Equal("Kamala", t.Name);
        Assert.Equal("stands still", t.Does);
        Assert.Equal("a young woman of the village. long braid. red saree. bindi, earrings.", t.Text);
        Assert.DoesNotContain("Hair", t.Text);            // a label is not a word about the thing
    }

    [Theory]
    [InlineData("Type: place\nWhat it is: a river bank", "place")]
    [InlineData("Type: Background\nWhat it is: a river bank", "place")]
    [InlineData("type = object\nWhat it is: a boat", "object")]
    [InlineData("Type: place / character / object\nWhat it is: a boat", "auto")]      // the line left as the template gives it
    [InlineData("an old wooden boat with a small cabin", "auto")]
    public void The_type_line_says_what_it_is(string text, string kind) => Assert.Equal(kind, AssetMaker.ReadTemplate(text).Kind);

    [Fact]
    public void Words_without_labels_come_back_as_they_are()
    {
        var t = AssetMaker.ReadTemplate("A village at dusk: two huts, a canal.\nGolden light.");
        Assert.Equal("auto", t.Kind);
        Assert.Equal("A village at dusk: two huts, a canal. Golden light.", t.Text);
    }

    [Theory]
    [InlineData("An old fisherman with a white moustache", "fisherman", "man")]
    [InlineData("a tall priest in a white dhoti beside a temple", "priest", "man")]
    [InlineData("একজন বুড়ো চাষি", "oldman", "oldman")]
    [InlineData("an old woman carrying firewood", "oldwoman", "oldwoman")]
    [InlineData("a young woman of the village", "youngwoman", "woman")]
    [InlineData("a brown cow with long horns", "cow", "cow")]
    public void The_first_person_or_animal_named_is_who_it_is(string text, string key, string body)
    {
        var r = StoryToScenes.RoleInWords(text);
        Assert.NotNull(r);
        Assert.Equal(key, r!.Value.Key);
        Assert.Equal(body, r.Value.Base);
    }

    [Fact]
    public void A_description_of_a_thing_names_nobody() =>
        Assert.Null(StoryToScenes.RoleInWords("a red flag on a bamboo pole, waving in the wind"));

    [Fact]
    public void A_character_is_put_together_from_the_description()
    {
        var c = ScenePlanner.DesignFromWords("An old fisherman, dark skin, white moustache, blue lungi, a gamchha on his shoulder, serious face",
            out var who, out var taken);
        Assert.NotNull(c);
        Assert.Equal("Fisherman", who);
        Assert.Equal("oldman", c!.Base);                    // "old"
        Assert.Equal("lungi", c.Outfit);
        Assert.Equal("#8a5637", c.Skin);                    // dark skin
        Assert.Equal("#2e86de", c.Bottom);                  // the lungi is blue …
        Assert.NotEqual("#2e86de", c.Top);                  // … the vest is not
        Assert.Contains("gamchha", c.Extras);
        Assert.Contains("mustache", c.Extras);
        Assert.Equal("serious", c.Mood);
        Assert.Equal("realistic", c.Proportion);
        Assert.Contains("old", taken);
    }

    [Fact]
    public void A_woman_gets_what_the_words_give_her()
    {
        var c = ScenePlanner.DesignFromWords("a young woman of the village. kind, smiling. long braid. fair skin. red saree. bindi, earrings, a clay pot in her hand.",
            out var who, out _);
        Assert.NotNull(c);
        Assert.Equal("woman", c!.Base);
        Assert.Equal("saree", c.Outfit);
        Assert.Equal("braid", c.Hair);
        Assert.Equal("#f0c8a0", c.Skin);
        Assert.Equal("#c0392b", c.Top);
        Assert.Contains("earrings", c.Extras);
        Assert.Contains("handi", c.Extras);
        Assert.Equal("happy", c.Mood);
    }

    [Theory]
    [InlineData("a village woman, 30 years old, carrying a basket", "woman")]            // a stated age decides
    [InlineData("a farmer, 70 years old", "oldman")]
    [InlineData("a farmer in an old torn dhoti with old teeth", "man")]                   // old things do not make an old man
    [InlineData("an elderly farmer", "oldman")]
    public void Old_means_an_old_person_not_an_old_thing(string text, string body) =>
        Assert.Equal(body, ScenePlanner.DesignFromWords(text, out _, out _)!.Base);

    [Fact]
    public void A_described_ghost_is_a_new_human_spirit_not_only_the_designs_already_there()
    {
        const string text = "A terrifying male ghost from Bengali folklore. He should look like a real human ghost. Appears 40-45 years old. " +
                            "Tall, extremely thin body. Long, messy black hair. Pale greyish-white skin. Old, dirty, torn white dhoti. Smiling frighteningly.";
        var g = ScenePlanner.HumanGhostFromWords(text, out var taken, 0);
        Assert.Equal("tallman", g.Base);                    // a human body, tall and thin - and not an old man
        Assert.Contains("float", g.Extras);                 // … that is a spirit
        Assert.Equal("dhoti", g.Outfit);
        Assert.Equal("long", g.Hair);
        Assert.Equal("#93a8a0", g.Skin);                    // drained grey-green skin (darker than the clothes: pale skin in white read as a sheet)
        Assert.Equal("angry", g.Mood);                      // never the kind face "smiling" would give
        Assert.Contains("floats", taken);
        var ragged = ScenePlanner.HumanGhostFromWords(text, out _, 1);
        Assert.Equal("rags", ragged.Outfit);
        Assert.NotEqual(g.Skin, ragged.Skin);
        Assert.Equal("woman", ScenePlanner.HumanGhostFromWords("the ghost of a woman in a white saree, her hair open", out _, 0).Base);
    }

    [Fact]
    public void Other_looks_change_only_what_the_words_left_open()
    {
        const string text = "An old fisherman, dark skin, white moustache, blue lungi";
        var c = ScenePlanner.DesignFromWords(text, out _, out var taken)!;
        var looks = ScenePlanner.OtherLooks(c, taken, text);
        Assert.NotEmpty(looks);
        Assert.All(looks, l =>
        {
            Assert.Equal(c.Base, l.Look.Base);              // old was said
            Assert.Equal(c.Skin, l.Look.Skin);              // the skin was said
            Assert.Equal(c.Bottom, l.Look.Bottom);          // the blue lungi was said
            Assert.Contains("mustache", l.Look.Extras);     // the moustache was said
        });
        // nothing said about the look: more is free to change
        var plain = ScenePlanner.DesignFromWords("a farmer", out _, out var none)!;
        Assert.Equal(2, ScenePlanner.OtherLooks(plain, none, "a farmer").Count);
    }

    [Fact]
    public void Words_that_name_nobody_give_no_character() =>
        Assert.Null(ScenePlanner.DesignFromWords("a red flag on a bamboo pole", out _, out _));
}
