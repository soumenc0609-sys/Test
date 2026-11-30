using AnimatedVideoStudio.Models;
using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>A sound chosen on a line is played right after that line; music chosen on a scene is that scene's music.</summary>
public sealed class LineSoundTests
{
    [Fact]
    public void TheLinesSoundTagIsReadAndTakenOutOfTheWords()
    {
        var (text, snd) = Storyboard.TakeSound("Come here! {snd:clap}");
        Assert.Equal("Come here!", text);
        Assert.Equal("clap", snd);
        Assert.Equal("", Storyboard.TakeSound("Hello {snd:spaceship}").Sound);      // a sound the studio does not have
        Assert.Equal("Hello", Storyboard.TakeSound("Hello {snd:spaceship}").Text);
        Assert.Equal("", Storyboard.TakeSound("Hello").Sound);
    }

    [Fact]
    public void TheSoundComesRightAfterItsLine()
    {
        var s = new Scene { Start = 0, End = 10 };
        s.Lines.Add(new Line { Text = "a", Start = 1, End = 3, SoundAfter = "clap" });
        s.Lines.Add(new Line { Text = "b", Start = 4, End = 6 });
        s.Lines.Add(new Line { Text = "c", Start = 7, End = 9, SoundAfter = "fright" });
        var ev = SfxService.LineEvents(new[] { s });
        Assert.Equal(2, ev.Count);
        Assert.Equal("clap", ev[0].Kind);
        Assert.InRange(ev[0].T, 3.0, 3.2);
        Assert.Equal("take", ev[1].Kind);
        Assert.NotEmpty(SfxService.Make("clap", 22050));
    }

    [Fact]
    public void AWalkingSoundPlaysAllThroughItsLine()
    {
        var s = new Scene { Start = 0, End = 10 };
        s.Lines.Add(new Line { Text = "a", Start = 1, End = 4, SoundAfter = "walk" });
        s.Lines.Add(new Line { Text = "b", Start = 5, End = 9, SoundAfter = "sleep" });
        var ev = SfxService.LineEvents(new[] { s });
        var steps = ev.Where(e => e.Kind == "step").ToList();
        Assert.InRange(steps.Count, 4, 7);                               // a step about every half second for 3 s
        Assert.All(steps, e => Assert.InRange(e.T, 1.0, 4.0));
        Assert.InRange(ev.Count(e => e.Kind == "snore"), 1, 2);
        Assert.Equal(0, SfxService.LineSound("walk")!.Value.Seconds);    // no extra pause after the line
        Assert.True(SfxService.LineSound("jump")!.Value.Seconds > 0);
        Assert.NotNull(SfxService.LineSound("steps"));                   // an id of the first version is still read
        Assert.NotEmpty(SfxService.Make("laugh", 22050));
        Assert.NotEmpty(SfxService.Make("sob", 22050));
    }

    [Fact]
    public void TheScenesOwnMusicComesBeforeTheChoiceForTheWholeVideo()
    {
        var s = new Scene { Background = "village", Time = "day", Start = 0, End = 4, Score = "sad" };
        Assert.Equal("sad", VideoPipeline.SceneMood(s, "bangla2d", "playful"));
        s.Score = "";
        Assert.Equal("playful", VideoPipeline.SceneMood(s, "bangla2d", "playful"));
        var two = new[] { new Scene { Start = 0, End = 30, Score = "royal" }, new Scene { Start = 30, End = 33, Score = "tense" } };
        Assert.Equal(new[] { "royal", "tense" }, VideoPipeline.SteadyMoods(two, "bangla2d", "auto"));   // a short scene keeps its chosen music
    }
}
