using AnimatedVideoStudio.Models;
using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>🐦 2026-11-30, the user's own story "টুনটুনি আর বোকা বিড়াল": the video left out Tuni and her chicks and put
/// a man into it ("tailor bird" in the picture box was read as three tailors; the cat who thinks himself a king
/// and is called "মহারাজ" brought the library's king; Tuni was the library's girl of that name). An animal that has
/// a name is that animal, its young are small ones of it, and nobody is in the story whom it does not tell of.</summary>
public sealed class NamedAnimalStoryTests
{
    private static readonly IReadOnlyList<CharacterProfile> Library = CharacterStore.Builtins;

    private const string Story =
        "এই দেখো, ছোট্ট একটা বেগুন গাছে থাকে বুদ্ধিমতী টুনি পাখি আর তার তিনটে গোলুমোলু ছানা! ওরে বাবা, ও তো পেটুক গুল্টু বিড়াল!\n\n" +
        "বাগানের পাশেই থাকত গুল্টু বিড়াল। গুল্টু ছিল ভীষণ পেটুক, আর নিজেকে ভাবত বনের সবচেয়ে বড় রাজা। গুল্টুর দুই কান খাড়া হয়ে গেল। " +
        "জিভ দিয়ে ঠোঁট চেটে সে বলল, বাহ! কচি ছানার গন্ধ পাচ্ছি! আজ দারুণ ভোজ হবে!\n\n" +
        "হাঁটতে হাঁটতে গুল্টু এল বেগুন গাছের নিচে। অমনি টুনি ডানা ঝাপটে বাইরে এল। গুল্টু বুক ফুলিয়ে বলল, এই পুঁচকে পাখি! তোর ছানাগুলোকে দে তো, আমার খুব খিদে পেয়েছে। " +
        "শুনেই টুনি বুঝল, আজ ভারী বিপদ! টুনির বুক কাঁপল। মিষ্টি হেসে মাথা নুইয়ে বলল, ওমা! আপনি এসেছেন মহারাজ? কী সৌভাগ্য আমার!";

    [Fact]
    public void The_story_has_a_bird_a_cat_and_three_chicks_and_nobody_else()
    {
        var d = StoryToScenes.Draft(Story, Library);
        Assert.Equal("sparrow", d.Found.Single(f => f.Name == "টুনি").Base);
        Assert.Equal("cat", d.Found.Single(f => f.Name == "গুল্টু").Base);
        Assert.Equal(3, d.Found.Count(f => f.Name.StartsWith("ছানা") && f.Base == "sparrow"));
        // no girl called Tuni, no king, no nameless second cat or bird, no child who "tells" the story
        Assert.All(d.Found, f => Assert.True(Catalog.IsAnimal(f.Base), $"{f.Name} is drawn as {f.Base}"));
        Assert.Equal(5, d.Found.Count);
    }

    [Fact]
    public void What_is_said_after_the_word_of_saying_is_spoken_by_the_one_who_says_it()
    {
        var d = StoryToScenes.Draft(Story, Library);
        var lines = d.Scenes.SelectMany(s => s.Lines).ToList();
        Assert.Equal("গুল্টু", lines.Single(l => l.Text.Contains("কচি ছানার গন্ধ")).Speaker);
        Assert.Equal("গুল্টু", lines.Single(l => l.Text.Contains("তোর ছানাগুলোকে")).Speaker);
        Assert.Equal("টুনি", lines.Single(l => l.Text.Contains("আপনি এসেছেন মহারাজ")).Speaker);
    }

    [Theory]
    [InlineData("three small tailor bird living inside the nest")]
    [InlineData("a tailorbird on a branch")]
    public void A_tailor_bird_is_a_bird_not_a_tailor(string words)
    {
        var cast = StoryToScenes.ReadCast(words, Library);
        var people = StoryToScenes.PeopleIn(cast, words);
        Assert.NotEmpty(people);
        Assert.All(people, p => Assert.True(Catalog.IsAnimal(p.Base), $"{p.Name} is drawn as {p.Base}"));
    }
}
