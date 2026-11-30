using AnimatedVideoStudio.Models;
using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>📝 The sounds of a line written in words: which sound from which word to which word.</summary>
public sealed class SoundPlanTests
{
    private static Line L(string text, string plan) => new() { Text = text, Start = 10, End = 20, SoundPlan = plan };

    [Fact]
    public void ASoundRunsBetweenTheTwoQuotedWordsAndTheRestGetsAnother()
    {
        const string text = "Ramu walked to the river and then he laughed loudly at the fish";
        var ev = SfxService.PlanEvents(L(text, "walking from \"Ramu\" to \"river\"; rest laughing"));
        var steps = ev.Where(e => e.Kind == "step").ToList();
        var laughs = ev.Where(e => e.Kind == "laugh").ToList();
        Assert.NotEmpty(steps);
        Assert.NotEmpty(laughs);
        double riverEnd = 10 + 10.0 * (text.IndexOf("river") + 5) / text.Length;
        Assert.All(steps, e => Assert.InRange(e.T, 10.0, riverEnd + 0.01));
        Assert.All(laughs, e => Assert.InRange(e.T, riverEnd - 0.01, 20.0));
    }

    [Fact]
    public void AOneShotSoundComesAtItsWord()
    {
        const string text = "সে লাফ দিল আর হাসল";
        var ev = SfxService.PlanEvents(L(text, "jump after “দিল”"));
        Assert.Single(ev);
        Assert.Equal("boing", ev[0].Kind);
        double at = 10 + 10.0 * (text.IndexOf("দিল") + 3) / text.Length;
        Assert.InRange(ev[0].T, at - 0.01, at + 0.2);
    }

    [Fact]
    public void WordsWithoutQuotesAndOtherLanguagesAreRead()
    {
        Assert.Contains(SfxService.PlanEvents(L("Ramu ran home very fast", "running from Ramu to home")), e => e.Kind == "run_step");
        Assert.Contains(SfxService.PlanEvents(L("সে ঘুমিয়ে পড়ল", "ঘুমের শব্দ")), e => e.Kind == "snore");
        Assert.Contains(SfxService.PlanEvents(L("वह हँसने लगा", "हँसी")), e => e.Kind == "laugh");
    }

    [Fact]
    public void TheVoicesOwnWordTimesAreUsed()
    {
        var l = L("one two three four", "clap after \"two\"");
        l.Words = new List<WordTime> { new(0, 10), new(4, 12), new(8, 17), new(14, 19) };
        var ev = SfxService.PlanEvents(l);
        Assert.Single(ev);
        Assert.InRange(ev[0].T, 12.0, 17.0);          // after "two" is spoken, before "three"
    }

    [Fact]
    public void WhatCannotBeReadIsReportedAndNothingIsInvented()
    {
        var bad = new List<string>();
        var ev = SfxService.PlanEvents(L("Ramu ran home", "spaceship noise; walking from \"moon\" to \"sun\""), bad);
        Assert.DoesNotContain(ev, e => e.Kind == "spaceship");
        Assert.Contains(bad, b => b.Contains("spaceship"));
        Assert.Empty(SfxService.PlanEvents(L("Ramu ran home", "")));
        var (text, plan) = Storyboard.TakeSoundPlan("Hello there {sfx:walking from \"Hello\" to \"there\"}");
        Assert.Equal("Hello there", text);
        Assert.StartsWith("walking", plan);
    }
}
