using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>🚲🚗 Going by cycle / by car is riding / driving (2026-11-22), and "सोना" as gold is no sleep.</summary>
public sealed class RideDriveWordsTests
{
    [Theory]
    [InlineData("সে সাইকেলে চড়ে বাজারে গেল।")]
    [InlineData("রাজু সাইকেল চালিয়ে স্কুলে যায়।")]
    [InlineData("राम साइकिल चलाकर स्कूल गया।")]
    [InlineData("वह साइकिल से बाज़ार गया।")]
    [InlineData("He went to the market by cycle.")]
    [InlineData("She rode her bicycle to school.")]
    public void Going_by_cycle_is_riding(string text) => Assert.Equal("ride", KeywordDetector.Action(text));

    [Theory]
    [InlineData("বাবা গাড়ি চালিয়ে শহরে গেলেন।")]
    [InlineData("তারা গাড়িতে করে কলকাতা গেল।")]
    [InlineData("वह कार से दिल्ली गया।")]
    [InlineData("पापा गाड़ी चलाकर घर आए।")]
    [InlineData("She drove to the city.")]
    public void Going_by_car_is_driving(string text) => Assert.Equal("drive", KeywordDetector.Action(text));

    [Theory]
    [InlineData("रानी के पास सोने का हार था।")]
    [InlineData("उसने सोना-चाँदी बेच दिया।")]
    public void Gold_is_no_sleep(string text) => Assert.NotEqual("sleep", KeywordDetector.Action(text));

    [Theory]
    [InlineData("राजा सो गया।")]
    [InlineData("बच्चा सोने चला गया।")]
    public void Sleeping_is_still_sleep(string text) => Assert.Equal("sleep", KeywordDetector.Action(text));

    [Fact]
    public void Ride_and_drive_are_known_actions()
    {
        Assert.True(Catalog.Has(Catalog.Actions, "ride"));
        Assert.True(Catalog.Has(Catalog.Actions, "drive"));
    }
}

/// <summary>🚶 Sideways only when the words say so (2026-11-22): crossing / passing by is "cross".</summary>
public sealed class CrossWordsTests
{
    [Theory]
    [InlineData("রাজু রাস্তা পার হয়ে স্কুলে গেল।")]
    [InlineData("একটা লোক পাশ দিয়ে চলে গেল।")]
    [InlineData("वह सड़क पार करके चला गया।")]
    [InlineData("एक आदमी पास से गुज़र गया।")]
    [InlineData("A man walked past the shop.")]
    public void Crossing_is_sideways(string text) => Assert.Equal("cross", KeywordDetector.Action(text));

    [Fact]
    public void Cross_is_a_known_action() => Assert.True(Catalog.Has(Catalog.Actions, "cross"));
}
