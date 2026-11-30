using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>🏠 The new buildings are in the object list and the story's words bring the right one.</summary>
public sealed class BuildingWordsTests
{
    [Theory]
    [InlineData("সন্ধ্যায় তারা জমিদার বাড়িতে পৌঁছল।", "zamindarbari")]
    [InlineData("They walked up to the zamindar's house.", "zamindarbari")]
    [InlineData("गाँव के बाहर एक पुरानी हवेली थी।", "zamindarbari")]
    [InlineData("রাতে ওই ভূতের বাড়ির সামনে কেউ যায় না।", "bhuterbari")]
    [InlineData("Nobody goes near the haunted house at night.", "bhuterbari")]
    [InlineData("वह भूतिया हवेली सौ साल पुरानी है।", "bhuterbari")]
    public void The_words_bring_the_building(string text, string prop) =>
        Assert.Contains(prop, KeywordDetector.Props(text, 9));

    [Theory]
    [InlineData("রাতে ওই ভূতের বাড়ির সামনে কেউ যায় না।")]
    [InlineData("वह भूतिया हवेली सौ साल पुरानी है।")]
    public void A_haunted_house_is_not_also_the_zamindar_house(string text) =>
        Assert.DoesNotContain("zamindarbari", KeywordDetector.Props(text, 9));

    [Theory]
    [InlineData("zamindarbari")]
    [InlineData("bhuterbari")]
    public void The_buildings_are_objects(string prop) => Assert.True(Catalog.Has(Catalog.Props, prop));
}
