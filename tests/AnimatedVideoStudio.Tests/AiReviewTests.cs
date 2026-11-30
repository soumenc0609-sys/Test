using AnimatedVideoStudio.Models;
using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>🔍 The AI look-over: its answer is checked against the studio's lists, and only what the computer chose
/// itself is changed in the plan.</summary>
public sealed class AiReviewTests
{
    private static StoryPlan Plan()
    {
        var a = new Scene { Index = 0, Background = "field", Time = "day", AutoBg = true, AutoTime = true, Start = 0, End = 5 };
        a.Lines.Add(new Line { Text = "The king sat in his court at night.", Start = 1, End = 3 });
        a.Props.Add(new PropRef { Name = "tree" });
        a.AutoProps.Add("tree");
        a.Props.Add(new PropRef { Name = "well" });                      // (chosen by hand: not in AutoProps)
        var b = new Scene { Index = 1, Background = "village", Time = "day", AutoBg = false, AutoTime = false, Start = 5, End = 9 };
        b.Lines.Add(new Line { Text = "She read a book.", Start = 6, End = 8 });
        return new StoryPlan(new List<Scene> { a, b }, new Dictionary<string, CharacterProfile>(), new List<string>());
    }

    [Fact]
    public void AnswerIsCheckedAgainstTheStudiosLists()
    {
        const string answer = "{\"scenes\":[{\"n\":1,\"ok\":false,\"problem\":\"A court, but a field is drawn\",\"place\":\"palace\",\"time\":\"night\"," +
                              "\"add\":[\"throne\",\"spaceship\"],\"remove\":[\"tree\",\"well\"],\"advice\":\"the hand is too big\"}," +
                              "{\"n\":2,\"ok\":true,\"problem\":\"\",\"place\":\"moon base\",\"time\":\"\",\"add\":[],\"remove\":[],\"advice\":\"\"}," +
                              "{\"n\":9,\"ok\":true}]}";
        var f = AiReview.Parse(answer, new[] { 0, 1 });
        Assert.Equal(2, f.Count);
        Assert.Equal("palace", f[0].Place);
        Assert.Equal("night", f[0].Time);
        Assert.Equal(new[] { "throne" }, f[0].Add);                      // (a thing the studio cannot draw is left out)
        Assert.Null(f[1].Place);                                          // (a place the studio does not have)
        Assert.True(f[1].Ok);
        Assert.Empty(AiReview.Parse("not json", new[] { 0 }));
        // (Google's small model answers with one object per picture and no {"scenes":[…]} round them - seen 2026-11-29)
        var bare = AiReview.Parse("{\"n\":1,\"ok\":true,\"place\":\"\"}, {\"n\":\"Picture 2\",\"ok\":false,\"problem\":\"dark\",\"time\":\"night\"}", new[] { 0, 1 });
        Assert.Equal(2, bare.Count);
        Assert.True(bare[0].Ok);
        Assert.Equal("night", bare[1].Time);
    }

    [Fact]
    public void OnlyTheComputersOwnChoicesAreChanged()
    {
        var story = Plan();
        var findings = new List<AiReview.Finding>
        {
            new(0, false, "court", "palace", "night", new() { "throne" }, new() { "tree", "well" }, ""),
            new(1, false, "should be a room", "room", "night", new() { "books" }, new(), "book too low"),
        };
        var changed = AiReview.Apply(story, findings);
        var a = story.Scenes[0];
        Assert.Equal("palace", a.Background);
        Assert.Equal("night", a.Time);
        Assert.Contains(a.Props, p => p.Name == "throne");
        Assert.DoesNotContain(a.Props, p => p.Name == "tree");            // (put in by the computer: may go)
        Assert.Contains(a.Props, p => p.Name == "well");                  // (chosen by hand: stays)
        var b = story.Scenes[1];
        Assert.Equal("village", b.Background);                            // (chosen by hand: stays)
        Assert.Equal("day", b.Time);
        Assert.Contains(b.Props, p => p.Name == "books");                 // (a missing thing may be added)
        Assert.Equal(5, changed.Count);
        Assert.Single(AiReview.Notes(story, findings), n => n.Contains("book too low"));
    }

    [Fact]
    public void LongVideosAreSampledAndTheQuestionNamesEveryScene()
    {
        Assert.Equal(new[] { 0, 1, 2 }, AiReview.Pick(3));
        var pick = AiReview.Pick(60);
        Assert.Equal(AiReview.MaxScenes, pick.Count);
        Assert.Equal(0, pick[0]);
        Assert.Equal(59, pick[^1]);
        var q = AiReview.Question(Plan(), new[] { 0, 1 }, afterDrawing: false);
        Assert.Contains("Picture 1:", q);
        Assert.Contains("Picture 2:", q);
        Assert.Contains("chosen by the user - do not change", q);
        Assert.Contains("palace", q);
        Assert.Equal(2.0, AiReview.MomentOf(Plan().Scenes[0]));
    }
}
