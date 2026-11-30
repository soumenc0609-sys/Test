using AnimatedVideoStudio.Models;
using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>🗣 Every word counts (2026-11-21): objects named in plurals and by their parts, a bicycle, and the everyday
/// movements that used to bring nothing (eating, cooking, hugging, crying out, nodding, entering).</summary>
public sealed class StoryWordsTests
{
    private static string N(string s) => s.Normalize(System.Text.NormalizationForm.FormC);

    [Theory]
    [InlineData("He will change the tyres of the cars.", "car")]
    [InlineData("আমি গাড়ির টায়ার বদলাব।", "car")]
    [InlineData("रामू सड़क पर टायर बदल रहा था।", "car")]
    [InlineData("রামু সাইকেলে চড়ে স্কুলে গেল।", "bicycle")]
    [InlineData("वह साइकिल से बाजार गया।", "bicycle")]
    [InlineData("The boys rode their bikes to the river.", "bicycle")]
    [InlineData("Two boats were tied at the ghat.", "boat")]
    public void The_thing_the_words_name_is_drawn(string text, string prop) =>
        Assert.Contains(prop, KeywordDetector.Props(N(text), 9));

    [Theory]
    [InlineData("সে ভাত খাচ্ছিল।", "eat")]       // (since 2026-11-29: eating is its own movement - the eater sits AND eats)
    [InlineData("वह खाना खा रहा था।", "eat")]       // (since 2026-11-29: eating is its own movement - the eater sits AND eats)
    [InlineData("His wife Meena was cooking rice.", "cook")]       // (since 2026-11-29 cooking is its own movement: the ladle in the pot)
    [InlineData("মা রান্না করছিল।", "cook")]
    [InlineData("Ramu was eating his rice.", "eat")]
    [InlineData("রামু ভাত খাচ্ছিল।", "eat")]
    [InlineData("रामू पानी पी रहा था।", "drink")]
    [InlineData("Somebody knocked at the door.", "knock")]
    [InlineData("বাবা ছেলেকে জড়িয়ে ধরল।", "pat")]
    [InlineData("माँ ने बेटे को गले लगाया।", "pat")]
    [InlineData("রামু আতঙ্কে চিৎকার করে উঠল।", "scared")]
    [InlineData("সে পালিয়ে গেল।", "run")]
    [InlineData("वह भाग गया।", "run")]
    [InlineData("সে মাথা নেড়ে সায় দিল।", "nod")]
    [InlineData("সে রাজবাড়ির ভেতরে ঢুকল।", "enter")]
    [InlineData("সে দরজা খুলল।", "push")]
    [InlineData("ওই দেখো, নদীর ওপারে আলো!", "point")]
    [InlineData("वह झुककर प्रणाम करने लगा।", "bow")]
    [InlineData("The old man sits by the well.", "sit")]
    public void The_movement_the_words_tell_is_played(string text, string action) =>
        Assert.Equal(action, KeywordDetector.Action(N(text)));

    [Theory]
    [InlineData("মা আমাদের গরম দুধ খেতে দেন।")]          // "gives us to drink" - nobody sits down to eat
    [InlineData("He said this to his friend.")]            // "his" is not "hi" + s (no wave)
    public void Words_that_only_look_alike_bring_nothing(string text) =>
        Assert.Null(KeywordDetector.Action(N(text)));

    [Fact]
    public void The_bicycle_and_the_bus_stop_are_objects()
    {
        Assert.True(Catalog.Has(Catalog.Props, "bicycle"));
        Assert.True(Catalog.Has(Catalog.Props, "busstop"));
    }

    [Theory]
    [InlineData("He waited at the bus stop.")]
    [InlineData("সে বাসস্ট্যান্ডে দাঁড়িয়ে রইল।")]
    [InlineData("वह बस अड्डे पर खड़ा था।")]
    public void The_bus_stop_is_drawn(string text) => Assert.Contains("busstop", KeywordDetector.Props(N(text), 9));

    private static readonly IReadOnlyList<CharacterProfile> Library = CharacterStore.Builtins;

    [Theory]
    [InlineData("Ramu played in the field all morning. In the afternoon he went to bed.", "went to bed")]
    [InlineData("রামু সারা সকাল মাঠে খেলল। দুপুরে সে ঘুমোতে গেল।", "ঘুমোতে গেল")]
    public void Going_to_bed_is_in_the_bed_at_home_by_day_too(string story, string words)
    {
        var d = StoryToScenes.Draft(N(story), Library);
        var bed = d.Scenes.Single(s => s.Lines.Any(l => l.Text.Normalize().Contains(N(words))));
        Assert.Equal("room", bed.Bg);
        Assert.Contains(bed.Props, p => p.Name == "bed");
        Assert.Contains(bed.Cast, c => c.Action == "sleep");                 // (whatever name the reader gives him)
    }
}
