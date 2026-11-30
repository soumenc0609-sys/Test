using AnimatedVideoStudio.Models;
using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>🚫 Non-AI production mode (the one gate in PictureAi) and 📑 the scene plan check and document
/// (Services/ScenePlanDocument.cs).</summary>
[Collection("PictureAi")]
public sealed class NonAiAndScenePlanTests
{
    [Fact]
    public void In_non_ai_mode_a_saved_key_and_every_tick_change_nothing()
    {
        var dir = Path.Combine(Path.GetTempPath(), "avs-nonai-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(Path.Combine(dir, "App_Data"));
        try
        {
            PictureAi.Init(dir, () => "google-key", () => "sk-ant-key");
            // nothing saved yet: the mode is ON by itself
            Assert.True(PictureAi.NonAi);
            PictureAi.Set("google", true, true, null, null, true);          // an AI chosen, its key there, every job ticked
            Assert.True(PictureAi.HasGoogleKey);
            Assert.False(PictureAi.Ready);
            Assert.False(PictureAi.Enabled);
            Assert.False(PictureAi.StoryEnabled);
            Assert.False(PictureAi.AssetsEnabled);
            // the story reading asks nobody and gives nothing
            Assert.Null(PictureAi.ReadStory(new[] { "A king sat on his throne." }, mayAsk: true));
            // a key saved later does not switch the mode off
            PictureAi.KeyAdded("claude");
            Assert.True(PictureAi.NonAi);
            Assert.False(PictureAi.Ready);
            // the choice is kept on the disk and read back
            PictureAi.Init(dir, () => "google-key", () => "sk-ant-key");
            Assert.True(PictureAi.NonAi);
            // switched off by the user: the old behaviour is back (a provider with its key is ready)
            PictureAi.Set("google", true, true, null, null, true, nonAi: false);
            Assert.False(PictureAi.NonAi);
            Assert.True(PictureAi.Ready);
            PictureAi.Init(dir, () => "google-key", () => "sk-ant-key");
            Assert.False(PictureAi.NonAi);
        }
        finally
        {
            PictureAi.Set("off", false, false, null, null, true, nonAi: true);
            try { Directory.Delete(dir, true); } catch (IOException) { }
        }
    }

    private static StoryPlan Story(params Scene[] scenes)
    {
        var chars = new Dictionary<string, CharacterProfile>
        {
            ["raju"] = new() { Id = "raju", Name = "Raju", Base = "boy" },
            ["maa"] = new() { Id = "maa", Name = "Maa", Base = "woman" },
        };
        for (int i = 0; i < scenes.Length; i++) scenes[i].Index = i;
        return new StoryPlan(scenes.ToList(), chars, new List<string>());
    }

    private static Line Says(string? who, string text, double a = 1, double b = 3) =>
        new() { SpeakerId = who, SpeakerName = who is null ? "Narrator" : who, Text = text, Start = a, End = b };

    [Fact]
    public void A_sound_plan_passes_the_check_untouched()
    {
        var s = new Scene { Background = "room", Time = "night", Cast = { new CastMember { Id = "raju", Action = "sleep" } }, Props = { new PropRef { Name = "bed" } },
            Lines = { Says(null, "Raju slept.") } };
        var story = Story(s);
        Assert.Empty(ScenePlanCheck.Check(story));
        Assert.Equal("room", s.Background);
        Assert.Single(s.Props);
    }

    [Fact]
    public void What_is_wrong_is_put_right_and_said_and_one_bad_scene_does_not_stop_the_others()
    {
        var bad = new Scene
        {
            Background = "moonbase", Time = "noon",
            Cast = { new CastMember { Id = "raju", Action = "teleport" }, new CastMember { Id = "raju" }, new CastMember { Id = "nobody" } },
            Props = { new PropRef { Name = "spaceship" }, new PropRef { Name = "tree" }, new PropRef { Name = "My cart", Image = "Z:\\gone\\cart.png" } },
            Lines = { Says("maa", "Come here."), Says(null, "   "), Says("raju", "Yes.") },
        };
        bad.Lines[2].Shot = "birdseye";
        bad.Lines[2].Acts.Add(new LineAct { Id = "nobody", Action = "wave" });
        var empty = new Scene { Background = "village", Lines = { Says(null, "") } };
        var good = new Scene { Background = "field", Cast = { new CastMember { Id = "maa" } }, Lines = { Says("maa", "Raju!") } };
        var story = Story(bad, empty, good);

        var issues = ScenePlanCheck.Check(story, fileExists: _ => false);

        // put right
        Assert.Equal("village", bad.Background);
        Assert.Equal("day", bad.Time);
        Assert.Equal(new[] { "raju" }, bad.Cast.Select(c => c.Id));
        Assert.Equal("idle", bad.Cast[0].Action);
        Assert.Equal(new[] { "tree" }, bad.Props.Select(p => p.Name));
        Assert.Equal(2, bad.Lines.Count);                               // the line with no words is gone
        Assert.Null(bad.Lines[0].SpeakerId);                            // Maa is not in the picture: a voice only
        Assert.Equal("", bad.Lines[1].Shot);
        Assert.Empty(bad.Lines[1].Acts);
        // … and said, each with its scene
        foreach (var code in new[] { "missing-place", "time", "action", "cast-twice", "missing-character", "missing-object", "empty-line", "speaker", "shot" })
            Assert.Contains(issues, i => i.Scene == 1 && i.Code == code && i.Repaired);
        Assert.Equal(2, issues.Count(i => i.Code == "missing-object"));
        // the scene with nothing in it is taken out with the reason; the good one is still there
        Assert.Contains(issues, i => i.Scene == 2 && i.Code == "empty-scene" && i.Severity == "error" && !i.Repaired);
        Assert.Equal(new[] { bad, good }, story.Scenes);
        Assert.DoesNotContain(issues, i => i.Scene == 3);
    }

    [Fact]
    public void The_auditor_takes_out_what_cannot_be_and_says_why()
    {
        var room = new Scene { Background = "room", Time = "night", Cast = { new CastMember { Id = "raju", Action = "fly" } },
            Props = { new PropRef { Name = "tree" }, new PropRef { Name = "clouds" }, new PropRef { Name = "bed" }, new PropRef { Name = "sun" } },
            Lines = { Says(null, "Raju slept.") } };
        var field = new Scene { Background = "field", Time = "day", Props = { new PropRef { Name = "boat" }, new PropRef { Name = "moon" } }, Lines = { Says(null, "A boat.") } };
        var river = new Scene { Background = "river", Time = "day", Props = { new PropRef { Name = "boat" }, new PropRef { Name = "pond" } }, Lines = { Says(null, "A boat.") } };
        var issues = ScenePlanCheck.Check(Story(room, field, river));

        Assert.Equal(new[] { "bed" }, room.Props.Select(p => p.Name));                 // no tree, clouds or sun in a room at night
        Assert.Equal("idle", room.Cast[0].Action);                                       // a boy does not fly
        Assert.Equal(new[] { "river", "boat" }, field.Props.Select(p => p.Name));       // a boat gets water under it; no moon by day
        Assert.Equal(new[] { "boat" }, river.Props.Select(p => p.Name));                // at the river already: no pond beside it
        Assert.Equal(3, issues.Count(i => i.Scene == 1 && i.Code == "sense-object"));
        Assert.Contains(issues, i => i.Scene == 1 && i.Code == "sense-action");
        Assert.Contains(issues, i => i.Scene == 2 && i.Code == "sense-water");
        Assert.All(issues, i => Assert.True(i.Repaired));
    }

    [Fact]
    public void An_object_comes_into_the_picture_when_its_word_is_spoken_without_any_reference_picture()
    {
        // no internet reference picture was found for this scene (s.Shots is empty): the words themselves time it
        var s = new Scene { Background = "village", Start = 0, End = 20 };
        s.Lines.Add(new Line { Text = "Raju walked through the village.", Start = 0.5, End = 6.0 });
        s.Lines.Add(new Line { Text = "At last he came to an old well and sat down.", Start = 6.4, End = 14.0 });
        s.Props.Add(new PropRef { Name = "well" });
        s.Props.Add(new PropRef { Name = "bed" });                  // named by no line (put there by what is done): there from the start
        var sets = VideoPipeline.SetTimes(s);
        Assert.Equal(2, sets.Count);
        Assert.Equal(new[] { "well" }, sets[0].Hidden);              // not there while the first line is told
        Assert.Empty(sets[1].Hidden);
        Assert.InRange(sets[1].Start, 6.4, 11.5);                    // in before "well" is said in the second line
        // "dwell" does not bring a well
        s.Lines[1].Text = "They dwell here and sat down.";
        Assert.Empty(VideoPipeline.SetTimes(s));
    }

    [Fact]
    public void A_rhyme_is_recognised_and_gets_its_own_tune_and_prose_does_not()
    {
        Scene Verse(params string[] lines)
        {
            var s = new Scene { Background = "village", Start = 0, End = 30 };
            foreach (var l in lines) s.Lines.Add(Says(null, l));
            return s;
        }
        var english = Verse("Twinkle, twinkle, little star,", "How I wonder what you are.", "Up above the world so high,", "Like a diamond in the sky.");
        var bengali = Verse("আয় আয় চাঁদ মামা", "টিপ দিয়ে যা", "চাঁদের কপালে চাঁদ", "টিপ দিয়ে যা");
        var prose = Verse("Raju was a small boy of the village.", "Every afternoon he played with his ball in the field behind the school.",
            "When the sun went down he was very tired.", "He walked home, went inside and fell asleep.");
        Assert.True(SoundDirector.IsRhyme(english));
        Assert.True(SoundDirector.IsRhyme(bengali));
        Assert.False(SoundDirector.IsRhyme(prose));

        var story = Story(english, prose);
        Assert.Equal(new[] { 1 }, SoundDirector.MarkRhymes(story, "auto"));
        Assert.Equal("rhyme", VideoPipeline.SceneMood(english, "bangla2d", "sad"));       // its own tune, whatever the video's mood
        Assert.NotEqual("rhyme", VideoPipeline.SceneMood(prose, "bangla2d", "auto"));
        Assert.Empty(SoundDirector.MarkRhymes(story, "off"));                             // switched off by hand
        Assert.Equal(new[] { 1, 2 }, SoundDirector.MarkRhymes(story, "on"));               // the whole video is a rhyme
        SoundDirector.MarkRhymes(story, "off");
    }

    [Fact]
    public void Every_kind_of_sound_can_be_made_and_belongs_to_a_kind_the_user_can_tick_off()
    {
        foreach (var kind in new[] { "snore", "heartbeat", "eerie", "step", "hit", "clap" })
        {
            var snd = SfxService.Make(kind, 24000, 5);
            Assert.True(snd.Length > 1000, kind);
            Assert.True(snd.Max(Math.Abs) is > 0.01f and <= 1.0f, kind + " level " + snd.Max(Math.Abs));
        }
        Assert.Equal("sleep", SfxService.KindGroup("snore"));
        Assert.Equal("scary", SfxService.KindGroup("heartbeat"));
        Assert.Equal("scary", SfxService.KindGroup("eerie"));
        Assert.Equal("fight", SfxService.KindGroup("hit"));
        Assert.Equal("steps", SfxService.KindGroup("run_step_in"));
        Assert.Null(SfxService.KindGroup("murmur"));                                       // not one of the ticks: always kept
        Assert.All(new[] { "steps", "moves", "fight", "scary", "sleep" }, g => Assert.Contains(g, SfxService.Groups));
    }

    [Fact]
    public void A_story_with_no_scene_left_is_not_started()
    {
        var story = Story(new Scene { Lines = { Says(null, "") } });
        var ex = Assert.Throws<InvalidOperationException>(() => ScenePlanCheck.Check(story));
        Assert.Contains("Scene 1", ex.Message);
    }

    [Fact]
    public void The_plan_is_written_as_a_versioned_document_and_read_back()
    {
        var s = new Scene
        {
            Background = "room", Time = "night", Start = 0.5, End = 6.0, AutoBg = true,
            Cast = { new CastMember { Id = "raju", Action = "sleep" }, new CastMember { Id = "maa" } },
            Props = { new PropRef { Name = "bed" } },
            Lines = { Says(null, "In the morning his mother called him", 0.5, 2.5), Says("maa", "Raju, wake up!", 2.8, 4.4) },
        };
        s.Stand["maa"] = 40;
        s.Lines[1].Tone = "shout";
        s.Lines[1].Shot = "close";
        var story = Story(s);
        var issues = ScenePlanCheck.Check(story);
        var req = new VideoRequest { Title = "Test", Language = "en-IN", Style = "bangla2d", TtsEngine = "studio" };

        var json = ScenePlanDocument.From("20261120-000000-abcdef", req, story, 24, 1920, 1080, issues).ToJson();
        var doc = ScenePlanDocument.Read(json);

        Assert.Equal(1, doc.SchemaVersion);
        Assert.Equal("valid", doc.Validation);
        Assert.Equal(PictureAi.NonAi, doc.NonAi);
        Assert.Equal(new[] { "raju", "maa" }, doc.Characters.Select(c => c.CharacterId));
        var scene = Assert.Single(doc.Scenes);
        Assert.Equal("scene_001", scene.SceneId);
        Assert.Equal(("room", "night", true), (scene.Environment.LocationId, scene.Environment.TimeOfDay, scene.Environment.ChosenByRules));
        Assert.Equal("bed", Assert.Single(scene.Environment.Objects).Name);
        Assert.Equal("sleep", scene.Characters[0].Action);
        Assert.Equal(40, scene.Characters[1].Position);
        Assert.Null(scene.Characters[0].Position);
        Assert.Equal(new[] { "narration", "dialogue" }, scene.Timeline.Select(l => l.Kind));
        Assert.Equal(("Raju, wake up!", "shout", "close", 2.8, 4.4),
            (scene.Timeline[1].Text, scene.Timeline[1].Emotion, scene.Timeline[1].Camera.ShotType, scene.Timeline[1].Start, scene.Timeline[1].End));
        Assert.Equal("auto", scene.Timeline[0].Camera.ShotType);
        // a version this build does not know is refused, not misread
        Assert.Throws<InvalidDataException>(() => ScenePlanDocument.Read(json.Replace("\"schemaVersion\": 1", "\"schemaVersion\": 99")));
    }
}
