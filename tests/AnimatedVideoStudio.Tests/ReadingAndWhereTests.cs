using AnimatedVideoStudio.Models;
using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>📖 2026-11-23, the user: "the words say reading - the character sits on a road and reads, and the books lie
/// on the road … it must observe every word and think where what is done". Reading is a movement of its own (a book
/// in the hands), done where one sits down with a book; and everyday work moves the story only away from a place
/// where it cannot be done.</summary>
public sealed class ReadingAndWhereTests
{
    private static readonly IReadOnlyList<CharacterProfile> Library = CharacterStore.Builtins;

    [Theory]
    [InlineData("রাজু বই পড়ছিল।")]
    [InlineData("সে পড়তে বসল।")]
    [InlineData("राजू किताब पढ़ रहा था।")]
    [InlineData("वह पढ़ने बैठ गया।")]
    [InlineData("Raju was reading a book.")]
    [InlineData("She sat studying.")]
    public void Reading_is_reading(string text) => Assert.Equal("read", KeywordDetector.Action(text));

    [Theory]
    [InlineData("বৃষ্টি পড়ছে।")]
    [InlineData("রাজু পড়ে গেল।")]
    [InlineData("I have read it.")]
    public void Falling_rain_is_no_reading(string text) => Assert.NotEqual("read", KeywordDetector.Action(text));

    [Fact]
    public void Read_is_a_known_action() => Assert.True(Catalog.Has(Catalog.Actions, "read"));

    [Theory]
    [InlineData("Raju walked along the road to the market. In the evening he was reading a book.", "reading a book")]
    [InlineData("রাজু রাস্তায় হাঁটছিল। সন্ধ্যায় সে বই পড়ছিল।", "বই পড়ছিল")]
    [InlineData("राजू सड़क पर चल रहा था। शाम को वह किताब पढ़ रहा था।", "किताब पढ़")]
    public void A_book_is_not_read_out_on_the_road(string story, string words)
    {
        var d = StoryToScenes.Draft(story, Library);
        var scene = d.Scenes.Single(s => s.Lines.Any(l => l.Text.Contains(words)));
        Assert.Equal("room", scene.Bg);
        Assert.Contains(scene.Cast, c => c.Action == "read");
        // the book is in the hands - not a pile of books on the ground
        Assert.DoesNotContain(scene.Props, p => p.Name == "books");
    }

    [Fact]
    public void Reading_stays_where_the_words_put_it()
    {
        var d = StoryToScenes.Draft("Raju walked along the road. He sat under a tree by the road, reading a book.", Library);
        var scene = d.Scenes.Single(s => s.Lines.Any(l => l.Text.Contains("reading a book")));
        Assert.NotEqual("room", scene.Bg);
        Assert.Contains(scene.Cast, c => c.Action == "read");
    }

    [Fact]
    public void A_meal_is_not_eaten_on_the_road_but_a_farmer_eats_in_his_field()
    {
        var road = StoryToScenes.Draft("Raju walked along the road. Then he ate his rice.", Library);
        Assert.Equal("room", road.Scenes.Single(s => s.Lines.Any(l => l.Text.Contains("ate his rice"))).Bg);
        var field = StoryToScenes.Draft("The farmer worked in the field. At noon he ate his rice.", Library);
        Assert.Equal("field", field.Scenes.Single(s => s.Lines.Any(l => l.Text.Contains("ate his rice"))).Bg);
    }
}
