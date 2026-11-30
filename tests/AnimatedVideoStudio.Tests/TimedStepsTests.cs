using AnimatedVideoStudio.Models;
using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>
/// ⏱ Several timed movements of one person on one line (2026-11-29): "Ramu opened the door, looked around and ran
/// away." is three movements, each played while its own part of the line is spoken - and 🪑 the posture a person
/// keeps from one scene to the next in the same place.
/// </summary>
public sealed class TimedStepsTests
{
    private static readonly IReadOnlyList<CharacterProfile> Library = CharacterStore.Builtins;

    private static List<(string Name, string Action, int At)> Steps(string line) =>
        StoryToScenes.LineActionSteps(StoryToScenes.ReadCast(line, Library), new[] { (line, true) })[0];

    private static List<(string Name, string Action)> Old(string line) =>
        StoryToScenes.LineActions(StoryToScenes.ReadCast(line, Library), new[] { (line, true) })[0];

    private static int At(string text, string word) => text.IndexOf(word, StringComparison.Ordinal);

    private sealed class Env : Microsoft.AspNetCore.Hosting.IWebHostEnvironment
    {
        public Env(string root)
        {
            ContentRootPath = WebRootPath = root;
            ContentRootFileProvider = WebRootFileProvider = new Microsoft.Extensions.FileProviders.NullFileProvider();
        }

        public string ApplicationName { get; set; } = "tests";
        public Microsoft.Extensions.FileProviders.IFileProvider ContentRootFileProvider { get; set; }
        public string ContentRootPath { get; set; }
        public string EnvironmentName { get; set; } = "Development";
        public string WebRootPath { get; set; }
        public Microsoft.Extensions.FileProviders.IFileProvider WebRootFileProvider { get; set; }
    }

    private static StoryPlan PlanOf(string script)
    {
        var dir = Path.Combine(Path.GetTempPath(), "avs-steps-" + Guid.NewGuid().ToString("N"));
        try
        {
            var opts = Microsoft.Extensions.Options.Options.Create(new StudioOptions
                { WorkFolder = Path.Combine(dir, "work"), OutputFolder = Path.Combine(dir, "videos") });
            var store = new CharacterStore(new StudioPaths(opts, new Env(dir)),
                Microsoft.Extensions.Logging.Abstractions.NullLogger<CharacterStore>.Instance);
            return ScenePlanner.Plan(new VideoRequest { Script = script }, store);
        }
        finally
        {
            try { Directory.Delete(dir, true); } catch { /* best effort */ }
        }
    }

    // ------------------------------------------------------------------ the reading: which steps a line gives
    [Fact]
    public void AnEnglishSentenceGivesItsMovementsInOrder()
    {
        const string line = "Ramu opened the door, looked around and ran away.";
        Assert.Equal(new[] { ("Ramu", "push", 0), ("Ramu", "search", At(line, "looked")), ("Ramu", "run", At(line, "ran")) }, Steps(line));
        // a part that tells of no movement the studio knows adds nothing
        const string plain = "Ramu opened the door, looked outside and ran away.";
        Assert.Equal(new[] { ("Ramu", "push", 0), ("Ramu", "run", At(plain, "ran")) }, Steps(plain));
    }

    [Fact]
    public void TwoSentencesOfOneLineGiveTwoSteps()
    {
        const string line = "Ramu sat down. Then he stood up and walked home.";
        Assert.Equal(new[] { ("Ramu", "sit", 0), ("Ramu", "walk", At(line, "Then")) }, Steps(line));
    }

    [Fact]
    public void BengaliSequences()
    {
        const string line = "রামু দরজা খুলল, চারদিকে তাকাল আর দৌড়ে পালাল।";
        Assert.Equal(new[] { ("রামু", "push", 0), ("রামু", "search", At(line, "চারদিকে")), ("রামু", "run", At(line, "দৌড়ে")) }, Steps(line));
        const string two = "রামু বসল। তারপর সে হেঁটে বাড়ি ফিরছিল।";
        Assert.Equal(new[] { ("রামু", "sit", 0), ("রামু", "walk", At(two, "তারপর")) }, Steps(two));
    }

    [Fact]
    public void HindiSequences()
    {
        const string line = "रामू बैठा, फिर उठा और घर की ओर दौड़ा।";
        Assert.Equal(new[] { ("रामू", "sit", 0), ("रामू", "run", At(line, "घर")) }, Steps(line));
        const string door = "रामू ने दरवाज़ा खोला और भाग गया।";
        Assert.Equal(new[] { ("रामू", "push", 0), ("रामू", "run", At(door, "भाग")) }, Steps(door));
    }

    [Fact]
    public void APartTheWordsDenyGivesNoMovement()
    {
        Assert.Equal(new[] { ("Ramu", "sit", 0) }, Steps("Ramu sat down and did not run away."));
        Assert.Equal(new[] { ("রামু", "run", 0) }, Steps("রামু বসল না, দৌড়ে পালাল।"));
    }

    [Fact]
    public void WhatIsSaidInQuotesIsNotDone()
    {
        const string line = "Ramu sat down and said \"I will run home\", then laughed.";
        Assert.Equal(new[] { ("Ramu", "sit", 0), ("Ramu", "laugh", At(line, "laughed")) }, Steps(line));
    }

    [Fact]
    public void WhenItIsNotCertainWhoActsNothingIsAdded()
    {
        // "she": Ramu sat - but who ran is not certain from the words the studio reads (two are named)
        Assert.Equal(new[] { ("Ramu", "sit", 0) }, Steps("Ramu sat beside Sita, and she ran away."));
        // … named, it is certain
        const string named = "Ramu sat beside Sita and Sita ran away.";
        Assert.Equal(new[] { ("Ramu", "sit", 0), ("Sita", "run", At(named, "Sita ran")) }, Steps(named));
    }

    [Fact]
    public void TheOldReadingIsUnchanged()
    {
        // one movement per person and line, read from the whole sentence - as before
        Assert.Equal(new[] { ("Ramu", "run") }, Old("Ramu opened the door, looked around and ran away."));
        Assert.Equal(new[] { ("Ramu", "sit") }, Old("Ramu sat down. Then he stood up and walked home."));
        Assert.Equal(new[] { ("Ramu", "sit") }, Old("Ramu sat down."));
        // a line with one movement gives one step, at its sentence
        Assert.Equal(new[] { ("Ramu", "sit", 0) }, Steps("Ramu sat down."));
        const string later = "It was a quiet evening. Then Ramu ran to the river.";
        Assert.Equal(new[] { ("Ramu", "run", At(later, "Then")) }, Steps(later));
        // a line somebody speaks tells of nothing
        Assert.Empty(StoryToScenes.LineActionSteps(StoryToScenes.ReadCast("Ramu sat down, then ran away.", Library), new[] { ("Ramu sat down, then ran away.", false) })[0]);
    }

    // ------------------------------------------------------------------ the planner
    [Fact]
    public void ThePlannerGivesOnePersonSeveralActsOnALine()
    {
        const string line = "Ramu opened the door, looked around and ran away.";
        var p = PlanOf("Narrator: " + line);
        var s = p.Scenes[0];
        var ramu = s.Cast.Single(c => p.Characters[c.Id].Name == "Ramu");
        Assert.Equal("idle", ramu.Action);                                  // (not running all through the scene)
        Assert.Equal(new[] { ("push", 0), ("search", At(line, "looked")), ("run", At(line, "ran")) },
            s.Lines[0].Acts.Where(a => a.Id == ramu.Id).Select(a => (a.Action, a.At)));

        // a movement chosen by hand for the scene stays: nothing is added on the line
        var hand = PlanOf("[cast=auto, Ramu:sit]\nNarrator: " + line);
        Assert.Equal("sit", hand.Scenes[0].Cast.Single(c => hand.Characters[c.Id].Name == "Ramu").Action);
        Assert.Empty(hand.Scenes[0].Lines[0].Acts);

        // one movement told: as before - it is the scene's, no act
        var one = PlanOf("Narrator: Ramu sat down under the tree.");
        Assert.Equal("sit", one.Scenes[0].Cast.Single().Action);
        Assert.Empty(one.Scenes[0].Lines[0].Acts);
    }

    // ------------------------------------------------------------------ the timing
    private static Line ThreeSteps(double start, double end)
    {
        const string text = "Ramu opened the door, looked around and ran away.";
        var line = new Line { Text = text, Start = start, End = end };
        line.Acts.Add(new LineAct { Id = "ramu", Action = "push", At = 0 });
        line.Acts.Add(new LineAct { Id = "ramu", Action = "search", At = At(text, "looked") });
        line.Acts.Add(new LineAct { Id = "ramu", Action = "run", At = At(text, "ran") });
        return line;
    }

    [Fact]
    public void ThreeStepsShareTheLineByThePlaceOfTheirWords()
    {
        var line = ThreeSteps(10, 16);
        VideoPipeline.TimeActs(line);
        Assert.Equal(3, line.Acts.Count);
        Assert.Equal(10, line.Acts[0].Start);                               // the first one starts with the line
        Assert.Equal(12.574, line.Acts[1].Start!.Value, 3);                 // 22 of 49 letters into 6 s, a breath early
        Assert.Equal(14.778, line.Acts[2].Start!.Value, 3);
        Assert.Equal(line.Acts[1].Start, line.Acts[0].End);                 // each ends where the next begins
        Assert.Equal(line.Acts[2].Start, line.Acts[1].End);
        Assert.Equal(16, line.Acts[2].End);                                 // the last one at the line's end
    }

    [Fact]
    public void ThreeStepsFollowTheVoicesOwnWordTimes()
    {
        var line = ThreeSteps(10, 16);
        line.Words = new List<WordTime> { new(0, 10), new(line.Acts[1].At, 13.0), new(line.Acts[2].At, 15.0) };
        VideoPipeline.TimeActs(line);
        Assert.Equal(new double?[] { 10, 12.88, 14.88 }, line.Acts.Select(a => a.Start));
        Assert.Equal(new double?[] { 12.88, 14.88, 16 }, line.Acts.Select(a => a.End));
    }

    [Fact]
    public void AStepThatWouldBeTooShortIsDropped()
    {
        // "looked around" would last 0.2 s: it is dropped, the running starts in its place
        var line = ThreeSteps(10, 16);
        line.Words = new List<WordTime> { new(0, 10), new(line.Acts[1].At, 15.0), new(line.Acts[2].At, 15.2) };
        VideoPipeline.TimeActs(line);
        Assert.Equal(new[] { "push", "run" }, line.Acts.Select(a => a.Action));
        Assert.Equal(new double?[] { 10, 14.88 }, line.Acts.Select(a => a.Start));
        Assert.Equal(new double?[] { 14.88, 16 }, line.Acts.Select(a => a.End));

        // the last one with less than 0.5 s left of the line: the one before it lasts to the end
        line = ThreeSteps(10, 16);
        line.Words = new List<WordTime> { new(0, 10), new(line.Acts[1].At, 13.0), new(line.Acts[2].At, 15.9) };
        VideoPipeline.TimeActs(line);
        Assert.Equal(new[] { "push", "search" }, line.Acts.Select(a => a.Action));
        Assert.Equal(16, line.Acts[1].End);

        // a line too short for two movements: the first one, for the whole line (no times, as a single act)
        line = ThreeSteps(10, 10.8);
        VideoPipeline.TimeActs(line);
        Assert.Equal("push", Assert.Single(line.Acts).Action);
        Assert.Null(line.Acts[0].Start);
        Assert.Null(line.Acts[0].End);
    }

    [Fact]
    public void ASingleActAndOtherPeopleAreTimedAsBefore()
    {
        var line = ThreeSteps(10, 16);
        line.Acts.Add(new LineAct { Id = "dog", Action = "sit" });                       // legacy: no place known
        line.Acts.Add(new LineAct { Id = "maa", Action = "walk", At = 0 });              // the line's first part, her only act
        line.Acts.Add(new LineAct { Id = "sita", Action = "laugh", At = line.Acts[2].At });
        VideoPipeline.TimeActs(line);
        Assert.Equal(6, line.Acts.Count);
        Assert.Null(line.Acts[3].Start);
        Assert.Null(line.Acts[3].End);
        Assert.Null(line.Acts[4].Start);
        Assert.Equal(14.778, line.Acts[5].Start!.Value, 3);                              // from her sentence to the line's end
        Assert.Equal(16, line.Acts[5].End);
        Assert.Equal(10, line.Acts[0].Start);                                            // the sequence beside them is untouched
    }

    // ------------------------------------------------------------------ 🪑 the posture kept across scenes
    private static string ActionOfRamu(StoryPlan p, int scene) => p.Scenes[scene].Cast.Single(c => p.Characters[c.Id].Name == "Ramu").Action;

    [Fact]
    public void SomebodyWhoSatStaysSittingInTheNextSceneOfTheSamePlace()
    {
        var p = PlanOf("Narrator: Ramu sat down under the tree.\n\nNarrator: Ramu was very tired.\n\nNarrator: Ramu was quiet.");
        Assert.Equal(p.Scenes[0].Background, p.Scenes[1].Background);
        Assert.Equal(new[] { "sit", "sit", "sit" }, Enumerable.Range(0, 3).Select(i => ActionOfRamu(p, i)));
        Assert.Contains(p.Notes, n => n.StartsWith("🪑 Scene 2") && n.Contains("Ramu (sitting)"));
    }

    [Fact]
    public void ThePostureIsNotKeptInAnotherPlace()
    {
        var p = PlanOf("Narrator: Ramu sat down under the tree.\n\n[bg=river]\nNarrator: Ramu was very tired.");
        Assert.NotEqual(p.Scenes[0].Background, p.Scenes[1].Background);
        Assert.Equal("idle", ActionOfRamu(p, 1));
        Assert.DoesNotContain(p.Notes, n => n.StartsWith("🪑"));
    }

    [Fact]
    public void ThePostureIsNotKeptWhenAMovementWasChosenOrTold()
    {
        // chosen by hand on the scene card: he stands
        var hand = PlanOf("Narrator: Ramu sat down under the tree.\n\n[cast=auto, Ramu:stand]\nNarrator: Ramu was very tired.");
        Assert.Equal("idle", ActionOfRamu(hand, 1));
        // the words of the next scene tell of a movement of his own
        var told = PlanOf("Narrator: Ramu sat down under the tree.\n\nNarrator: Ramu walked home.");
        Assert.Equal("walk", ActionOfRamu(told, 1));
        // … and somebody who stood in the scene before keeps standing
        var stood = PlanOf("Narrator: Ramu looked at the sky.\n\nNarrator: Ramu was very tired.");
        Assert.Equal("idle", ActionOfRamu(stood, 1));
    }
}
