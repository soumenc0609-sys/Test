using System.Text.Json;
using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>
/// 🤖 The optional AI in "🎨 Create an asset": what the AI answers is checked against the studio's own lists before
/// anything is drawn, and the AI is in use exactly while a key is saved (no key = the studio's own code only).
/// No test here talks to an AI service.
/// </summary>
[Collection("PictureAi")]
public class AiAssetTests
{
    private static PictureAi.AssetDesign? Parse(string json)
    {
        using var doc = JsonDocument.Parse(json);
        return PictureAi.ParseAsset(doc.RootElement);
    }

    [Fact]
    public void An_object_design_keeps_its_shapes_and_only_known_ids()
    {
        var d = Parse("""
            {"kind":"object","name":"Hand pump!","summary":"An iron village hand pump.","tags":["hand pump","नल","কল","x","bad,tag"],
             "thing":"NOT-A-THING","motion":"flicker",
             "drawings":[{"label":"tall iron pump","shapes":[{"t":"poly","pts":[[1,2],[3,4],[5,6]],"fill":"#445566"},{"t":"line","pts":[[1,1],[2,2]],"w":4,"color":"#000000"}]},
                         {"label":"empty","shapes":[]},
                         {"label":"second","shapes":[{"t":"ellipse","c":[5,5],"r":[2,2],"fill":"#ffffff"},{"t":"ellipse","c":[6,6],"r":[2,2],"fill":"#ffffff"}]}],
             "character":null}
            """);
        Assert.NotNull(d);
        Assert.Equal("object", d!.Kind);
        Assert.Equal("Hand pump", d.Name);                      // (signs taken out of the name)
        Assert.Null(d.Thing);                                   // not one of the studio's things
        Assert.Equal("flicker", d.Motion);
        Assert.Equal(new[] { "hand pump", "नल", "কল" }, d.Tags);   // too short / with a comma: left out
        Assert.Equal(2, d.Drawings.Count);                      // the design without shapes is dropped
        Assert.Null(d.Character);
        using var shapes = JsonDocument.Parse(d.Drawings[0].DrawingJson);
        Assert.Equal(2, shapes.RootElement.GetProperty("shapes").GetArrayLength());
    }

    [Fact]
    public void A_known_thing_and_motion_are_taken_over()
    {
        var d = Parse("""{"kind":"object","name":"Boat","thing":"boat","motion":"bob","drawings":[{"shapes":[{"t":"poly"},{"t":"poly"}]}]}""");
        Assert.Equal("boat", d!.Thing);
        Assert.Equal("bob", d.Motion);
        Assert.Null(Parse("""{"kind":"object","name":"Boat","motion":"teleport","drawings":[{"shapes":[{"t":"poly"},{"t":"poly"}]}]}""")!.Motion);
    }

    [Fact]
    public void A_character_is_built_only_from_the_studios_own_parts()
    {
        var d = Parse("""
            {"kind":"character","name":"Old Fisherman","summary":"An old fisherman with a net.","tags":["jele","জেলে"],"drawings":[],
             "character":{"base":"oldman","outfit":"lungi","hair":"mohawk","extras":["gamchha","jetpack","mustache"],"skin":"#8a5637","top":"red",
                          "bottom":"#3a4a5a","accent":"#ffffff","hairColor":"#e6e3dc","voice":"robot","mood":"serious","size":9}}
            """);
        Assert.NotNull(d);
        Assert.Equal("character", d!.Kind);
        var c = d.Character!;
        Assert.Equal("oldman", c.Base);
        Assert.Equal("lungi", c.Outfit);
        Assert.Equal("", c.Hair);                               // not a hair the studio has
        Assert.Equal(new[] { "gamchha", "mustache" }, c.Extras);
        Assert.Equal("#8a5637", c.Skin);
        Assert.Equal("", c.Top);                                // not a colour code
        Assert.Equal("oldman", c.Voice);                        // unknown voice: the one that fits the body
        Assert.Equal(1.5, c.Size);                              // kept inside what the studio can draw
        Assert.Empty(d.Drawings);
    }

    [Theory]
    [InlineData("""{"kind":"character","name":"Robot","character":{"base":"robot"}}""")]      // a body the studio does not have
    [InlineData("""{"kind":"object","name":"Thing","drawings":[]}""")]
    [InlineData("""{"kind":"object","name":"Thing","drawings":"none"}""")]
    [InlineData("""[1,2,3]""")]
    public void An_answer_that_cannot_be_used_gives_nothing(string json) => Assert.Null(Parse(json));

    [Fact]
    public void A_saved_key_switches_the_ai_on_and_taking_it_away_switches_it_off()
    {
        var dir = Path.Combine(Path.GetTempPath(), "avs-ai-" + Guid.NewGuid().ToString("N")[..8]);
        Directory.CreateDirectory(Path.Combine(dir, "App_Data"));
        string google = "", claude = "";
        try
        {
            PictureAi.Init(dir, () => google, () => claude);
            PictureAi.Set("off", false, false, null, null, true, nonAi: false);   // (the AI-on path: non-AI production mode off for this test)
            Assert.False(PictureAi.AssetsEnabled);              // no key: the studio's own code only

            claude = "sk-ant-test";
            PictureAi.KeyAdded("claude");
            Assert.Equal("claude", PictureAi.Provider);
            Assert.True(PictureAi.AssetsEnabled && PictureAi.StoryEnabled && PictureAi.Enabled);

            google = "g-test";
            PictureAi.KeyAdded("google");                       // the AI that already works keeps its place
            Assert.Equal("claude", PictureAi.Provider);

            claude = "";                                        // the key is taken away
            Assert.False(PictureAi.AssetsEnabled || PictureAi.StoryEnabled || PictureAi.Enabled);
            PictureAi.KeyAdded("google");                       // … and the other key takes over when it is saved
            Assert.Equal("google", PictureAi.Provider);
            Assert.True(PictureAi.AssetsEnabled);

            google = "";
            Assert.False(PictureAi.AssetsEnabled);
            Assert.Null(PictureAi.DesignAssetAsync("a boat", "").GetAwaiter().GetResult());   // nothing is sent anywhere
        }
        finally
        {
            PictureAi.Set("off", false, false, null, null, true, nonAi: true);
            try { Directory.Delete(dir, true); } catch (IOException) { }
        }
    }
}
