using System.Text.Json;
using AnimatedVideoStudio.Models;
using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>The reference upgrade of 2026-11-29 (ProjectUpgrade/REFERENCE_AUDIT_1_VS_2.md): the frame rate of a
/// request, word times of a line the voice reads from another spelling, and side actions timed to their sentence.</summary>
public sealed class ReferenceUpgradeTests
{
    [Theory]
    [InlineData(null, "bangla2d", 30)]          // nothing sent: the type's own rate (was 24)
    [InlineData("", "bangla2d", 30)]
    [InlineData("auto", "bangla2d", 30)]
    [InlineData("0", "bangla2d", 30)]
    [InlineData("17", "bangla2d", 30)]          // a rate the studio does not have
    [InlineData("24", "bangla2d", 24)]          // chosen by hand: kept
    [InlineData("25", "bangla2d", 25)]
    [InlineData("30", "folktale2d", 30)]
    [InlineData("auto", "folktale2d", 25)]
    [InlineData(null, "comic2d", 25)]
    [InlineData(null, "toon", 24)]
    public void FrameRateOfARequest(string? asked, string style, int fps) => Assert.Equal(fps, Catalog.ResolveFps(asked, style));

    private static string WordsFile(params (string W, double T, double D)[] words)
    {
        var f = Path.Combine(Path.GetTempPath(), "avs_words_" + Guid.NewGuid().ToString("N")[..8] + ".json");
        File.WriteAllText(f, JsonSerializer.Serialize(words.Select(x => new { w = x.W, t = x.T, d = x.D })));
        return f;
    }

    [Fact]
    public void WordsSpokenAsWrittenKeepTheirPlaces()
    {
        var f = WordsFile(("রামু", 0.0, 0.4), ("দরজা", 0.5, 0.4), ("খুলল", 1.0, 0.5));
        try
        {
            var w = VideoPipeline.WordsOf("রামু দরজা খুলল।", f, 10, 11.5);
            Assert.Equal(new[] { 0, 5, 10 }, w.Select(x => x.At));
            Assert.Equal(10, w[0].T);
            Assert.True(w[1].T > 10.4 && w[1].T < 10.6);
        }
        finally { File.Delete(f); }
    }

    [Fact]
    public void WordsSpokenFromAnotherSpellingStillGetATime()
    {
        // the text says "অম্মা … উতসবে", the voice was given "আম্মা … উৎসবে" (say it as): two words are not found as written
        const string text = "অম্মা আমাদের উতসবে নিয়ে গেলেন।";
        var f = WordsFile(("আম্মা", 0.0, 0.4), ("আমাদের", 0.5, 0.4), ("উৎসবে", 1.0, 0.5), ("নিয়ে", 1.6, 0.3), ("গেলেন", 2.0, 0.5));
        try
        {
            var w = VideoPipeline.WordsOf(text, f, 0, 2.5);
            Assert.Equal(5, w.Count);                                      // (before: 3 - the two re-spelled words were dropped)
            Assert.Equal(0, w[0].At);                                      // "অম্মা" takes the time of "আম্মা"
            Assert.Equal(text.IndexOf("উতসবে", StringComparison.Ordinal), w[2].At);
            Assert.True(w[2].T > 0.9 && w[2].T < 1.1);
            Assert.True(w.Zip(w.Skip(1)).All(p => p.First.At < p.Second.At && p.First.T <= p.Second.T));
        }
        finally { File.Delete(f); }
    }

    [Fact]
    public void PunctuationAndJoinedWordsDoNotShiftTheOthers()
    {
        var f = WordsFile(("Ramu", 0.0, 0.3), ("ran", 0.4, 0.3), ("away", 0.8, 0.3));
        try
        {
            var w = VideoPipeline.WordsOf("\"Ramu\" — ran, away!", f, 0, 1.1);
            Assert.Equal(new[] { 1, 9, 14 }, w.Select(x => x.At));
        }
        finally { File.Delete(f); }
        Assert.Empty(VideoPipeline.WordsOf("x", Path.Combine(Path.GetTempPath(), "no-such-file.json"), 0, 1));
    }

    [Fact]
    public void ASideActionStartsWithItsSentence()
    {
        const string text = "It was a quiet evening. Then Ramu ran to the river.";
        int at = text.IndexOf("Then", StringComparison.Ordinal);
        var line = new Line { Text = text, Start = 10, End = 16 };
        line.Acts.Add(new LineAct { Id = "ramu", Action = "run", At = at });
        line.Acts.Add(new LineAct { Id = "dog", Action = "sit" });                       // legacy: no sentence known
        line.Acts.Add(new LineAct { Id = "maa", Action = "walk", At = 0 });              // the line's first sentence
        VideoPipeline.TimeActs(line);
        Assert.NotNull(line.Acts[0].Start);
        Assert.InRange(line.Acts[0].Start!.Value, 12.0, 13.5);                           // about 45 % into the line, a breath early
        Assert.Equal(16, line.Acts[0].End);
        Assert.Null(line.Acts[1].Start);                                                 // the whole line, as before
        Assert.Null(line.Acts[2].Start);

        // with the voice's own word times the sentence's first word decides
        line.Words = new List<WordTime> { new(0, 10), new(at, 14.0), new(at + 5, 14.4) };
        VideoPipeline.TimeActs(line);
        Assert.Equal(13.88, line.Acts[0].Start!.Value, 2);

        // too little left of the line: the movement keeps the whole line
        line.Words = new List<WordTime> { new(0, 10), new(at, 15.7) };
        VideoPipeline.TimeActs(line);
        Assert.Null(line.Acts[0].Start);
    }

    [Fact]
    public void TheSentenceThatTellsOfAMovementIsFound()
    {
        const string text = "The night was dark. Ramu ran home.";
        Assert.Equal(text.IndexOf("Ramu", StringComparison.Ordinal), StoryToScenes.ActionSentenceAt(text, a => a == "run"));
        Assert.Equal(-1, StoryToScenes.ActionSentenceAt(text, a => a == "dance"));
        Assert.Equal(-1, StoryToScenes.ActionSentenceAt("", a => true));
    }

    [Fact]
    public void TimedActsReachTheRendererAndTheSceneDocument()
    {
        var s = new Scene { Index = 0, Background = "village", Time = "night", Start = 0, End = 6 };
        var line = new Line { Text = "It was late. Ramu ran home.", Start = 0, End = 6 };
        line.Acts.Add(new LineAct { Id = "ramu", Action = "run", At = 13, Start = 2.5, End = 6 });
        line.Acts.Add(new LineAct { Id = "dog", Action = "sit" });
        s.Lines.Add(line);
        s.Cast.Add(new CastMember { Id = "ramu" });
        var json = JsonSerializer.Serialize(new { acts = line.Acts.Select(a => new { id = a.Id, action = a.Action, start = a.Start, end = a.End }) });
        using var doc = JsonDocument.Parse(json);
        var acts = doc.RootElement.GetProperty("acts");
        Assert.Equal(2.5, acts[0].GetProperty("start").GetDouble());
        Assert.Equal(JsonValueKind.Null, acts[1].GetProperty("start").ValueKind);        // legacy: the renderer takes the whole line
        var act = new ScenePlanDocument.PlanAct { CharacterId = "dog", Action = "sit" };
        Assert.DoesNotContain("Start", JsonSerializer.Serialize(act));                   // an untimed act is written as before (schema v1)
        Assert.Contains("\"Start\":2.5", JsonSerializer.Serialize(new ScenePlanDocument.PlanAct { CharacterId = "ramu", Action = "run", Start = 2.5, End = 6 }));
        Assert.Equal("sit", JsonSerializer.Deserialize<ScenePlanDocument.PlanAct>("{\"CharacterId\":\"dog\",\"Action\":\"sit\"}")!.Action);
    }
}
