using AnimatedVideoStudio.Models;
using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>
/// 🧭 The story is understood as a whole first (Services/StoryMind.cs): the same word is not the same picture in every
/// story - which ghost a story's ghost is depends on what kind of story it is and how the story speaks of it.
/// </summary>
public class StoryMindTests
{
    private const string Horror =
        "গভীর রাতে শ্মশানের ধারে একটা লাশ পড়ে ছিল। চারদিকে রক্ত। হঠাৎ একটা ভূত বেরিয়ে এল। রামু আতঙ্কে চিৎকার করে উঠল। ভয়ংকর সেই দৃশ্য।";
    private const string Shadow =
        "রাতে রামু বাড়ি ফিরছিল। হঠাৎ দেখল গাছের নিচে একটা কালো ছায়ামূর্তি দাঁড়িয়ে। ভূত নাকি? ছায়াটা ধীরে ধীরে এগিয়ে এল।";
    private const string English =
        "Once upon a time an old sorcerer lived in a village. He had bound a ghost by a mantra. Every night the ghost carried him on its shoulders, and it obeyed his every command.";

    private static List<CharacterProfile> Ghosts() => CharacterStore.Builtins
        .Append(new CharacterProfile { Id = "tame", Name = "Old ghost", Base = "oldman", Extras = new() { "float", "wraith" }, Description = "👕 a thin pale spirit" })
        .Append(new CharacterProfile { Id = "shade", Name = "Shadow ghost", Base = "tallman", Extras = new() { "float", "shadow" }, Description = "👕 a dark shape" })
        .Append(new CharacterProfile { Id = "white", Name = "White ghost", Base = "woman", Extras = new() { "float", "veiled" }, Description = "👕 a white figure" })
        .ToList();

    [Fact]
    public void The_sorcerers_tale_is_ghost_lore_and_its_ghost_is_a_tame_one()
    {
        var mind = StoryMind.Of(StoryReviewTests.Lakshmi);
        Assert.Equal("ghostlore", mind.Kind);
        Assert.Equal("tame", StoryMind.GhostOf(StoryReviewTests.Lakshmi, mind).Kind);
    }

    [Fact]
    public void A_story_of_blood_and_screams_is_horror_and_its_ghost_frightens()
    {
        var mind = StoryMind.Of(Horror);
        Assert.Equal("horror", mind.Kind);
        Assert.Equal("skull", StoryMind.GhostOf(Horror, mind).Kind);
    }

    [Fact]
    public void A_dark_shape_is_a_shadow()
    {
        Assert.Equal("shadow", StoryMind.GhostOf(Shadow, StoryMind.Of(Shadow)).Kind);
    }

    [Fact]
    public void The_same_word_brings_a_different_ghost_in_a_different_story()
    {
        var library = Ghosts();
        string GhostOf(string story, string sentence) =>
            StoryToScenes.PeopleIn(StoryToScenes.ReadCast(story, library), sentence, told: true).First(p => p.Role == "ghost").Name;
        Assert.Equal("Old ghost", GhostOf(StoryReviewTests.Lakshmi, "সেই চরে লক্ষ্মী রোজ রাত্রিবেলা ভূতের কাঁধে চেপে জপ করতে যেতেন।"));
        Assert.Equal("Bhoot", GhostOf(Horror, "হঠাৎ একটা ভূত বেরিয়ে এল।"));
        Assert.Equal("Shadow ghost", GhostOf(Shadow, "ভূত নাকি?"));
        Assert.Equal("Old ghost", GhostOf(English, "Every night the ghost carried him on its shoulders."));
    }

    [Fact]
    public void Without_ghosts_of_other_kinds_in_the_library_the_usual_ghost_is_used()
    {
        var cast = StoryToScenes.ReadCast(StoryReviewTests.Lakshmi, CharacterStore.Builtins);
        Assert.Contains(StoryToScenes.PeopleIn(cast, "ভূতও মাথা নোয়ায়!", told: true), p => p.Role == "ghost");
    }

    [Theory]
    [InlineData("Once upon a time a poor farmer lived in a village with his wife.", "folk")]
    [InlineData("The king called his minister to the court. The queen sat on the throne beside the king.", "royal")]
    [InlineData("Gopal tricked the foolish merchant and everybody laughed. It was a very funny trick.", "comic")]
    public void The_kind_of_story_is_read_from_all_its_words(string story, string kind) =>
        Assert.Equal(kind, StoryMind.Of(story).Kind);
}
