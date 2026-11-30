using AnimatedVideoStudio.Models;
using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>
/// 👑 A ruler's home is the palace (2026-11-21, video 20261121-175158-4d8ade "মোটা রাজার কুকুর": the story names no
/// place, so the king stood on village ground). A king, queen, prince or princess whose story has not been placed by
/// its words plays inside the palace; a place the words name stays as told; other people keep the village.
/// </summary>
public sealed class RulerPlaceTests
{
    private static readonly IReadOnlyList<CharacterProfile> Library = CharacterStore.Builtins;

    private const string FatKing =
        "ইনি মোটা রাজা। মোটা রাজার একটা রোগা কুকুর আছে। মোটা রাজা আর রোগা কুকুর হাঁটতে বেরল। রোগা কুকুর একটা পাখি দেখল। " +
        "রোগা কুকুর পাখিটার পিছনে দৌড়াল। মোটা রাজা দৌড়াল রোগা কুকুরের পিছনে। তারা খুব দৌড়াল। তারা অনেক দিন ধরে দৌড়াল। " +
        "শেষে, মোটা রাজা রোগা কুকুরকে ধরল। দৌড়ে দৌড়ে মোটা রাজা এখন রোগা হয়ে গেছে।";

    [Theory]
    [InlineData(FatKing)]
    [InlineData("एक राजा था। उसके पास एक घोड़ा था। राजा बहुत खुश था।")]
    [InlineData("There was a queen. She had a parrot. The queen loved the parrot.")]
    [InlineData("এক রাজকুমারী ছিল। তার একটা বিড়াল ছিল।")]
    public void A_ruler_with_no_place_named_is_in_the_palace(string story)
    {
        var d = StoryToScenes.Draft(story, Library);
        Assert.NotEmpty(d.Scenes);
        Assert.All(d.Scenes, s => Assert.Equal("palace", s.Bg));
    }

    [Theory]
    [InlineData("The king went hunting in the forest. He saw a deer.", "forest")]
    [InlineData("রাজা নদীর ধারে বসে ছিলেন। তিনি মাছ দেখছিলেন।", "river")]
    public void A_place_the_words_name_stays_as_told(string story, string place)
    {
        var d = StoryToScenes.Draft(story, Library);
        Assert.Equal(place, d.Scenes[0].Bg);
    }

    [Theory]
    [InlineData("A farmer had a cow. The cow gave milk every day.")]
    [InlineData("এক চাষির একটা গরু ছিল। গরুটা রোজ দুধ দিত।")]
    public void People_who_are_no_rulers_keep_the_village(string story)
    {
        var d = StoryToScenes.Draft(story, Library);
        Assert.All(d.Scenes, s => Assert.NotEqual("palace", s.Bg));
    }
}
