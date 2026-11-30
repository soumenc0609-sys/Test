using AnimatedVideoStudio.Models;
using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>
/// 📋 Every sentence is read before drawing (Services/StoryReview.cs). Fixture: the script of video
/// 20261119-220340-43fcc8 ("Lakshmi Acharya"), whose first video was one picture for a minute of story, without the
/// ghost every line speaks of.
/// </summary>
public class StoryReviewTests
{
    public const string Lakshmi =
        "[cast=auto, Villagers1] [props=auto]\n" +
        "Narrator (voice=male): Lakshmi Acharyi\n" +
        "Narrator (voice=male): হরিহরডাঙার চর। একদিকে নাডুগ্রাম, অন্যদিকে ভ্যালাইগাছি। মাঝখানে বাবুর মায়ের মরা খাল।\n" +
        "Narrator (voice=male): এই মরা খালের ওপারে মরা ঘাট। অর্থাৎ হরিহরভাঙার চর। তবে হরিহরডাঙা কেউ বলে না। বলে হরারডাঙা।\n" +
        "Narrator (voice=male): সেই হরারডাঙার চরে লক্ষ্মী Acharyi রোজ রাত্রিবেলা ভূতের কাঁধে চেপে জপ করতে যেতেন। আর ফিরে আসতেন প্রায় মাঝরাতে।\n" +
        "Narrator (voice=male): তিনি ছিলেন মস্ত গুনিন। তাঁর মতো গুনিন এ তল্লাটে কেন, গোটা বর্ধমান জেলাটার মধ্যে আর কেউ ছিল কিনা সন্দেহ।\" \"মন্ত্রের শক্তিতে ভূতকে তিনি বেঁধে রেখেছিলেন।\"\n" +
        "Villagers1 (voice=oldman): আচার্ষির মন্ত্রের কাছে ভূতও মাথা নোয়ায়!\n" +
        "Villagers1 (voice=oldman): তাঁর হুকুম অমান্য করার ক্ষমতা কারও নেই!\"";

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

    private static (StoryPlan Story, List<StoryReview.Sentence> Read, string Body, string Summary) Review(string script)
    {
        var dir = Path.Combine(Path.GetTempPath(), "avs-review-" + Guid.NewGuid().ToString("N"));
        try
        {
            var opts = Microsoft.Extensions.Options.Options.Create(new StudioOptions
                { WorkFolder = Path.Combine(dir, "work"), OutputFolder = Path.Combine(dir, "videos") });
            var store = new CharacterStore(new StudioPaths(opts, new Env(dir)),
                Microsoft.Extensions.Logging.Abstractions.NullLogger<CharacterStore>.Instance);
            var req = new VideoRequest { Script = script, Language = "bn-IN" };
            var story = ScenePlanner.Plan(req, store);
            var read = StoryReview.Read(story, req, store);
            var (body, summary) = StoryReview.Describe(story, read);
            // (for a look at the whole review while working on it)
            if (Environment.GetEnvironmentVariable("AVS_REVIEW_DUMP") is { Length: > 0 } dump && script == Lakshmi)
                File.WriteAllText(dump, summary + "\n\n" + body + "\n\nPLAN: " + string.Join(" || ", story.Scenes.Select(s =>
                    $"{s.Background},{s.Time} cast[{string.Join(",", s.Cast.Select(c => story.Characters[c.Id].Name + ":" + c.Action))}] props[{string.Join(",", s.Props.Select(p => p.Name))}]")));
            return (story, read, body, summary);
        }
        finally
        {
            try { Directory.Delete(dir, true); } catch { /* best effort */ }
        }
    }

    [Fact]
    public void Every_sentence_of_the_story_is_listed()
    {
        var (_, read, body, summary) = Review(Lakshmi);
        Assert.True(read.Count >= 12, $"only {read.Count} sentences were read");
        Assert.Contains("খালের ওপারে মরা ঘাট", body);
        Assert.Contains("picture moment", summary);
    }

    [Fact]
    public void The_ghost_the_words_name_is_in_the_scene()
    {
        var (story, _, _, _) = Review(Lakshmi);
        Assert.Contains(story.Scenes.SelectMany(s => s.Cast), c => story.Characters[c.Id].Extras.Contains("float"));
    }

    [Fact]
    public void The_story_on_the_sandbank_is_set_by_the_river_at_night()
    {
        var (story, read, _, _) = Review(Lakshmi);
        Assert.Equal("river", story.Scenes[0].Background);                  // "হরিহরডাঙার চর": the sandbank, not the village of that name
        Assert.Contains(story.Scenes[0].Time, new[] { "night", "spooky" });
        Assert.Contains(read, x => x.Text.Contains("চর") && x.Place == "river");
        Assert.Contains(read, x => x.Text.Contains("ওপারে") && x.Place == "river");
    }

    [Fact]
    public void A_village_on_each_side_puts_huts_left_and_right()
    {
        var (story, _, _, _) = Review(Lakshmi);
        Assert.Contains(story.Scenes[0].Props, p => p.Name == "hut" && p.Pos == "left");
        Assert.Contains(story.Scenes[0].Props, p => p.Name == "hut" && p.Pos == "right");
    }

    [Fact]
    public void The_word_ghost_brings_the_ghost_itself_not_a_look_alike()
    {
        // (the library of 19 Nov 2026: besides the ghost there is "Old ghost", an old man in rags whose description
        // speaks of a ghost - the word "ভূত" chose him, and the video showed a man instead of a ghost)
        var library = CharacterStore.Builtins.Append(new CharacterProfile
        {
            Id = "oldghost", Name = "Old ghost", Base = "oldman", Outfit = "rags",
            Description = "👕 the ghost of an old man: pale skin, messy white hair, a torn purple shirt",
        }).ToList();
        var cast = StoryToScenes.ReadCast(Lakshmi, library);
        var people = StoryToScenes.PeopleIn(cast, "সেই চরে লক্ষ্মী রোজ রাত্রিবেলা ভূতের কাঁধে চেপে জপ করতে যেতেন।", told: true);
        Assert.Contains(people, p => p.Role == "ghost");
        Assert.DoesNotContain(people, p => p.Name == "Old ghost");
        // the first word of a describing name is not that character: "Old" in a story is not the Old ghost
        var english = StoryToScenes.ReadCast("Old trees stood by the road. A farmer walked home.", library);
        Assert.DoesNotContain(StoryToScenes.PeopleIn(english, "Old trees stood by the road. A farmer walked home."), p => p.Name == "Old ghost");
    }
    [Fact]
    public void The_one_who_rides_on_the_ghosts_shoulder_chants_not_the_ghost()
    {
        // "ভূতের কাঁধে চেপে জপ করতে যেতেন": "ভূতের" is the owner of the shoulder - Lakshmi is the one who chants
        var (story, _, _, _) = Review(Lakshmi);
        var ghost = story.Scenes[0].Cast.First(c => story.Characters[c.Id].Extras.Contains("float"));
        Assert.NotEqual("namaste", ghost.Action);
        var cast = StoryToScenes.ReadCast("The old man rode on the ghost's shoulders and chanted.", CharacterStore.Builtins);
        Assert.DoesNotContain(StoryToScenes.PeopleIn(cast, "The old man rode on the ghost's shoulders and chanted.", told: true),
            p => p.Role == "ghost" && p.Action == "namaste");
    }

    [Fact]
    public void What_a_spoken_line_says_the_ghost_does_is_done_during_that_line()
    {
        var (story, _, _, _) = Review(Lakshmi);
        var ghost = story.Scenes[0].Cast.First(c => story.Characters[c.Id].Extras.Contains("float"));
        Assert.Contains(story.Scenes[0].Lines, l => l.Text.Contains("মাথা নোয়ায়") && l.Acts.Any(a => a.Id == ghost.Id && a.Action == "bow"));
    }

    [Fact]
    public void The_canal_and_the_ghat_are_in_the_picture()
    {
        var (story, read, _, _) = Review(Lakshmi);
        var props = story.Scenes.SelectMany(s => s.Props).Select(p => p.Name).ToList();
        Assert.Contains("canal", props);
        Assert.Contains("ghat", props);
        Assert.Contains(read, x => x.Things.Contains("canal"));
        Assert.Contains(read, x => x.Things.Contains("ghat"));
    }

    [Fact]
    public void A_thing_a_sentence_names_and_the_plan_left_out_is_put_in()
    {
        // (eight things in one scene: more than the planner adds by itself - the review puts the rest in)
        var (story, read, _, _) = Review("Narrator: There was a well. Beside it stood a cart. A boat lay near the pond. " +
                                         "A ladder leaned on the hut. A drum and a bell hung by the gate. A lamp burned. A flag flew.");
        var props = story.Scenes[0].Props.Select(p => p.Name).ToList();
        foreach (var t in read.SelectMany(x => x.Things).Distinct())
            Assert.True(props.Contains(t) || ScenePlanner.BackgroundHas(story.Scenes[0].Background, t) || read.Any(x => x.LeftOut.Any(o => o.StartsWith(t))),
                $"“{t}” is named and neither drawn nor reported");
    }

    [Fact]
    public void Words_without_a_picture_are_reported_and_plain_words_are_not()
    {
        var (_, read, _, _) = Review("Narrator: The zamindar kept a xylophone in the old house and he was very happy.");
        var none = read.SelectMany(x => x.NoPicture).ToList();
        Assert.Contains("xylophone", none);
        Assert.DoesNotContain("the", none);
        Assert.DoesNotContain("and", none);
        Assert.DoesNotContain("very", none);
    }
}
