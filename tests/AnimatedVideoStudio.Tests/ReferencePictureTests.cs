using AnimatedVideoStudio.Models;
using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>🌐 Reference pictures from the internet for every sentence (Services/ReferenceFinder.cs).</summary>
public sealed class ReferencePictureTests
{
    [Theory]
    [InlineData("মাঝখানে শুকনো, পরিত্যক্ত খাল।", "canal")]
    [InlineData("লক্ষ্মী আচার্ষি একটি পুরোনো বটগাছের নিচে বসে জপ করছেন।", "banyan")]
    [InlineData("দুই পাশে দুটি ছোট বাংলা গ্রাম দেখা যাবে।", "village")]
    [InlineData("An old bullock cart stood by the village well.", "well")]
    public void A_sentence_gives_search_words_for_what_it_names(string sentence, string expected)
    {
        var phrases = ReferenceFinder.Phrases(sentence);
        Assert.Contains(phrases, p => p.Contains(expected, StringComparison.OrdinalIgnoreCase));
    }

    [Fact]
    public void A_sentence_that_names_nothing_gives_no_search()
    {
        Assert.Empty(ReferenceFinder.Phrases("তাঁর হুকুম অমান্য করার ক্ষমতা কারও নেই!"));
        Assert.Empty(ReferenceFinder.Phrases(""));
    }

    [Fact]
    public void Small_things_stay_the_studios_own_drawings()
    {
        // a palanquin is drawn by the studio in front of the picture (people sit in it): it is not searched for …
        Assert.DoesNotContain(ReferenceFinder.Phrases("দূরে একটি পালকি ধীরে ধীরে এগিয়ে আসছে।"), p => p.Contains("palanquin"));
        Assert.False(ReferenceFinder.IsScenery("palanquin"));
        // … a banyan tree or a canal is part of the place the picture shows
        Assert.True(ReferenceFinder.IsScenery("banyan"));
        Assert.True(ReferenceFinder.IsScenery("canal"));
    }

    [Fact]
    public void The_word_that_names_a_thing_is_found_in_its_line()
    {
        // "… In the middle, the dead canal": the canal is named near the end of the line, not at its start
        const string line = "হরিহরডাঙার চর। একদিকে নাডুগ্রাম, অন্যদিকে ভ্যালাইগাছি। মাঝখানে বাবুর মায়ের মরা খাল।";
        var canal = ReferenceFinder.Located(line).Single(x => x.Phrase.Contains("canal"));
        Assert.Equal(line.IndexOf("খাল", StringComparison.Ordinal), canal.At);
        var english = ReferenceFinder.Located("He walked for a long time and at last reached the old banyan tree.");
        Assert.InRange(english.Single(x => x.Phrase.Contains("banyan")).At, 40, 60);
    }

    [Fact]
    public void A_picture_comes_when_its_word_is_spoken()
    {
        var a = Path.GetTempFileName();
        var b = Path.GetTempFileName();
        var c = Path.GetTempFileName();
        try
        {
            var s = new Scene { Start = 10, End = 24, SpeechStart = 10.3, SpeechEnd = 23.7 };
            s.Lines.Add(new Line { Start = 10.3, End = 14.3 });
            s.Lines.Add(new Line { Start = 14.6, End = 23.7 });
            // the second line names a canal half-way through (at 19.15 s) …
            s.Shots.Add(new RefShot { Line = 1, From = 0.5, File = a });
            // … and the picture box asks for a village that nobody speaks of
            s.Shots.Add(new RefShot { Line = -1, File = b });
            s.Shots.Add(new RefShot { Line = 1, From = 0.52, File = c });       // 0.2 s later: would only flash by
            s.Shots.Add(new RefShot { Line = 0, From = 0.5, File = a + "x" });  // a file that is not there
            var t = VideoPipeline.ShotTimes(s);
            Assert.Equal(2, t.Count);
            // the scene opens with the picture-box picture (the word-picture comes late) …
            Assert.Equal((10.0, b), (t[0].Start, t[0].File));
            // … and the canal comes just before its word, not seconds after it
            Assert.Equal(a, t[1].File);
            Assert.InRange(t[1].Start, 19.15 - VideoPipeline.ShotLead - 0.01, 19.15);
            Assert.Equal(t[0].End, t[1].Start);
            Assert.Equal(24, t[1].End);

            // a word in the first moments of the scene: its picture is there from the first frame
            s.Shots.Clear();
            s.Shots.Add(new RefShot { Line = 0, From = 0.2, File = a });
            s.Shots.Add(new RefShot { Line = -1, File = b });
            t = VideoPipeline.ShotTimes(s);
            Assert.Equal((10.0, a), (t[0].Start, t[0].File));
            Assert.Equal(b, t[1].File);                    // the picture-box one fills the time after it
            Assert.True(t[1].Start >= 13.0);
        }
        finally { File.Delete(a); File.Delete(b); File.Delete(c); }
    }

    [Fact]
    public void The_studios_own_drawing_brings_things_in_when_their_word_is_spoken()
    {
        // a village scene with a canal and a palanquin; the canal is named half-way through the second line
        var s = new Scene { Background = "village", Start = 10, End = 24, AutoBg = true, Picture = "- a village" };
        s.Lines.Add(new Line { Start = 10.3, End = 14.3 });
        s.Lines.Add(new Line { Start = 14.6, End = 23.7 });
        s.Props.Add(new PropRef { Name = "canal" });
        s.Props.Add(new PropRef { Name = "palanquin" });
        s.Shots.Add(new RefShot { Line = 1, From = 0.5, Thing = "canal" });
        s.Shots.Add(new RefShot { Line = 1, From = 0.6, Place = "river" });       // the picture box chose the place: it stays
        var sets = VideoPipeline.SetTimes(s);
        Assert.Equal(2, sets.Count);
        Assert.Equal(10, sets[0].Start);
        Assert.Equal(new[] { "canal" }, sets[0].Hidden);                        // not there yet; the palanquin is
        Assert.InRange(sets[1].Start, 19.15 - VideoPipeline.ShotLead - 0.01, 19.15);
        Assert.Empty(sets[1].Hidden);
        Assert.All(sets, x => Assert.Equal("village", x.Background));

        // told by its spoken lines alone: the place changes when a line names another one
        s.Picture = "";
        sets = VideoPipeline.SetTimes(s);
        Assert.Equal("village", sets[0].Background);
        Assert.Equal("river", sets[^1].Background);

        // a room is not changed into another place, and a scene nobody times stays one drawing
        s.Background = "room";
        Assert.Empty(VideoPipeline.SetTimes(s));
        s.Background = "village";
        s.Shots.Clear();
        Assert.Empty(VideoPipeline.SetTimes(s));
    }

    [Fact]
    public void A_character_comes_in_when_the_words_reach_them()
    {
        var s = new Scene { Background = "village", Start = 0, End = 58 };
        s.Lines.Add(new Line { Start = 0.5, End = 2.8 });                              // the narrator names the hero
        s.Lines.Add(new Line { Start = 24.2, End = 34.1 });                            // … and, in the middle, a ghost
        s.Lines.Add(new Line { Start = 48.6, End = 52.7, SpeakerId = "villager" });    // the villager's first line
        var hero = new CastMember { Id = "hero", AppearLine = 0, AppearFrom = 0 };
        var ghost = new CastMember { Id = "ghost", AppearLine = 1, AppearFrom = 0.5 };
        var villager = new CastMember { Id = "villager", AppearLine = 2, AppearFrom = 0 };
        var chosen = new CastMember { Id = "chosen" };                                 // chosen by hand, named nowhere
        s.Cast.AddRange(new[] { hero, ghost, villager, chosen });
        var story = new StoryPlan(new List<Scene> { s }, new Dictionary<string, CharacterProfile>(), new List<string>());

        Assert.Equal(0, VideoPipeline.AppearTime(story, s, hero));                     // named in the first seconds: there from the start
        Assert.Equal(0, VideoPipeline.AppearTime(story, s, chosen));
        Assert.InRange(VideoPipeline.AppearTime(story, s, ghost), 27.0, 29.15);        // just before the word (29.15 s), not at second 0
        Assert.InRange(VideoPipeline.AppearTime(story, s, villager), 46.0, 48.0);      // just before their own line

        // somebody who walks through the scene is not held back, and one who was on screen in the scene before
        // (same place) does not vanish at the cut to walk in again
        ghost.Action = "walk";
        Assert.Equal(0, VideoPipeline.AppearTime(story, s, ghost));
        ghost.Action = "idle";
        var before = new Scene { Background = "village", Start = -10, End = 0 };
        before.Cast.Add(new CastMember { Id = "ghost" });
        story.Scenes.Insert(0, before);
        Assert.Equal(0, VideoPipeline.AppearTime(story, s, ghost));
        Assert.True(VideoPipeline.AppearTime(story, s, villager) > 0);
    }

    /// <summary>The real search (needs the internet and Python; without them there is nothing to check): a banyan tree
    /// in India is found, it is a free picture, and its cartoon drawing is written.</summary>
    [Fact]
    public async Task A_free_Indian_picture_is_found_and_redrawn()
    {
        var py = new[] { @"C:\Program Files\Python312\python.exe", @"C:\Python312\python.exe", Environment.GetEnvironmentVariable("STUDIO_PYTHON") ?? "" }
            .FirstOrDefault(File.Exists);
        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        while (dir is not null && !File.Exists(Path.Combine(dir.FullName, "Renderer2D", "refpick.py"))) dir = dir.Parent;
        if (py is null || dir is null) return;
        var root = Path.Combine(Path.GetTempPath(), "avs-reference-test");
        Directory.CreateDirectory(Path.Combine(root, "App_Data"));
        ReferenceFinder.Init(root);
        LinePictures.Python = () => py;
        LinePictures.ReaderScript = Path.Combine(dir.FullName, "Renderer2D", "picread.py");
        var said = new List<string>();
        ReferenceFinder.Found? found;
        try
        {
            found = await ReferenceFinder.FindAsync("banyan tree", "night", true, said.Add, CancellationToken.None);
            // (AVS_REF_TRY="canal village;ghat river;…": more searches, to look at what is chosen - the log is kept)
            foreach (var extra in (Environment.GetEnvironmentVariable("AVS_REF_TRY") ?? "").Split(';', StringSplitOptions.RemoveEmptyEntries))
            {
                var f = await ReferenceFinder.FindAsync(extra.Trim(), "day", true, said.Add, CancellationToken.None);
                said.Add($"== {extra} → {(f is null ? "nothing" : Path.GetFileName(f.File) + " " + f.Title + " | " + f.Licence + " | " + f.Source)}");
            }
            File.WriteAllLines(Path.Combine(root, "log.txt"), said);
        }
        catch (HttpRequestException) { return; }          // no internet here
        if (found is null && !said.Any(x => x.Contains("came back"))) return;      // both collections silent: no internet
        Assert.True(found is not null, string.Join("\n", said));
        Assert.True(File.Exists(found!.File));
        Assert.Matches("(?i)cc0|public domain|cc by", found.Licence);
        Assert.StartsWith("http", found.Page);
    }
}
