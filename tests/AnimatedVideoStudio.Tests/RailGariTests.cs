using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>🚂 "rail gari" is a train - the word "gari" inside it is not also a motor car (2026-11-29).</summary>
public sealed class RailGariTests
{
    [Theory]
    [InlineData("রেল গাড়ি স্টেশনে এসে দাঁড়াল।")]
    [InlineData("রেলগাড়ি ছুটে চলল।")]
    [InlineData("रेल गाड़ी स्टेशन पर आकर रुकी।")]
    [InlineData("रेलगाड़ी चल पड़ी।")]
    [InlineData("The rail gari came into the station.")]
    [InlineData("The train came into the station.")]
    public void RailGariIsATrainNotACar(string text)
    {
        var props = KeywordDetector.Props(text, 9);
        Assert.Contains("train", props);
        Assert.DoesNotContain("car", props);
        Assert.DoesNotContain("cart", props);
    }

    [Fact]
    public void AMotorCarIsStillACar() => Assert.Contains("car", KeywordDetector.Props("The taxi stopped; its tyre had a puncture.", 9));
}
