using System.Text.Json;
using AnimatedVideoStudio.Models;
using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>Phase 4: a story written as prose → a storyboard (rules + word lists, no AI service).</summary>
public sealed class StoryToScenesTests
{
    private static readonly IReadOnlyList<CharacterProfile> Library = CharacterStore.Builtins;

    public const string English = """
        A poor farmer named Ramu was travelling through a dark forest with his two oxen. Suddenly, he heard a strange sound coming from behind a tree.
        “Who is there?” Ramu shouted.
        A ghost floated out from behind the tree. “I am hungry,” said the ghost.

        The next morning, Ramu reached the village and told the king everything. The king laughed. “You are a brave man,” said the king.
        """;

    public const string Hindi = """
        रामू नाम का एक गरीब किसान अपने दो बैलों के साथ अँधेरे जंगल से जा रहा था। अचानक उसे एक पेड़ के पीछे से अजीब आवाज़ सुनाई दी।
        रामू ने पूछा, “कौन है वहाँ?”

        अगले दिन रामू गाँव पहुँचा और राजा को सब कुछ बताया। राजा हँसा। राजा ने कहा, “तुम बहुत बहादुर हो।”
        """;

    public const string Bengali = """
        রামু নামে এক গরিব কৃষক তার দুটো বলদ নিয়ে অন্ধকার বনের মধ্যে দিয়ে যাচ্ছিল। হঠাৎ সে একটা গাছের পেছন থেকে অদ্ভুত শব্দ শুনল।
        রামু চেঁচিয়ে বলল, “কে ওখানে?”

        পরের দিন রামু গ্রামে পৌঁছে রাজাকে সব বলল। রাজা হেসে বললেন, “তুমি খুব সাহসী।”
        """;

    private static StoryDraft Draft(string story)
    {
        var d = StoryToScenes.Draft(story, Library, narratorTells: true);   // (these tests are about what is SAID: the told sentences stay with the narrator here)
        var dump = Path.Combine(Path.GetTempPath(), "avs-story-draft-" + story.GetHashCode().ToString("x") + ".json");
        File.WriteAllText(dump, JsonSerializer.Serialize(d, new JsonSerializerOptions
            { WriteIndented = true, Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping }));
        return d;
    }

    [Theory]
    [InlineData(English, "Ramu", "Ox")]
    [InlineData(Hindi, "रामू", "बैल")]
    [InlineData(Bengali, "রামু", "বলদ")]
    public void The_farmer_story_becomes_two_scenes_in_every_language(string story, string ramuName, string ox)
    {
        var d = Draft(story);
        Assert.Equal(story == English ? 3 : 2, d.Scenes.Count);              // (the English story has a ghost appearing: a shot more)

        // scene 1: a dark forest, Ramu travelling with his two oxen
        var s1 = d.Scenes[0];
        Assert.Equal("forest", s1.Bg);
        Assert.Contains(s1.Time, new[] { "night", "spooky" });
        Assert.Equal("walk", s1.Cast.Single(c => c.Name == ramuName).Action);
        Assert.Equal(new[] { ox, ox + " 2" }, s1.Cast.Where(c => c.Name.StartsWith(ox)).Select(c => c.Name));
        Assert.All(s1.Cast.Where(c => c.Name.StartsWith(ox)), c => Assert.Equal("walk", c.Action));
        Assert.Contains(s1.Lines, l => l.Speaker == ramuName);             // “Who is there?” is Ramu's line
        Assert.Contains(s1.Lines, l => l.Speaker == "Narrator");

        // the last scene: the next day in the village, with the library's king
        var s2 = d.Scenes[^1];
        Assert.Equal("village", s2.Bg);
        Assert.Equal("day", s2.Time);
        Assert.Contains(s2.Cast, c => c.Name == "Raja Mahendra");
        Assert.Contains(s2.Cast, c => c.Name == ramuName);
        Assert.Equal("laugh", s2.Cast.Single(c => c.Name == "Raja Mahendra").Action);
        Assert.Contains(s2.Lines, l => l.Speaker == "Raja Mahendra");

        // what was found: Ramu is new (a farmer = man), the oxen have no library model (cow body), the king is the library's
        var ramu = d.Found.Single(f => f.Name == ramuName);
        Assert.Equal(("new", "man"), (ramu.Source, ramu.Base));
        Assert.Equal(2, d.Found.Count(f => f.Name.StartsWith(ox)));
        Assert.All(d.Found.Where(f => f.Name.StartsWith(ox)), f => Assert.Equal("cow", f.Base));
        Assert.Equal("library", d.Found.Single(f => f.Name == "Raja Mahendra").Source);
        Assert.DoesNotContain(d.Found, f => f.Name == "Farmer");           // the farmer IS Ramu
    }

    [Fact]
    public void The_english_ghost_appears_in_a_new_shot_and_speaks()
    {
        var d = Draft(English);
        Assert.Equal(3, d.Scenes.Count);
        var (s1, ghost) = (d.Scenes[0], d.Scenes[1]);
        Assert.Contains(s1.Lines, l => l.Speaker == "Ramu" && l.Text.Contains("Who is there") && l.Action == "angry");
        Assert.DoesNotContain(s1.Cast, c => c.Name == "Bhoot");             // not there before it appears
        // "A ghost floated out …": a new shot in the same dark forest, with Ramu and the oxen still there
        Assert.Equal(("forest", "spooky"), (ghost.Bg, ghost.Time));
        Assert.Equal("enter", ghost.Cast.Single(c => c.Name == "Bhoot").Action);
        Assert.Contains(ghost.Cast, c => c.Name == "Ramu");
        Assert.Contains(ghost.Lines, l => l.Speaker == "Bhoot" && l.Text == "I am hungry");   // (the comma before "said" is gone)
    }

    [Fact]
    public void An_unnamed_speaker_is_the_other_person_of_the_conversation()
    {
        var d = Draft("""
            The king called the minister. “Where is my crown?” asked the king.
            “I do not know, Your Majesty,” replied the minister.
            “Find it by tonight!”
            """);
        var lines = d.Scenes.Single().Lines.Where(l => l.Speaker != "Narrator").ToList();
        Assert.Equal(new[] { "Raja Mahendra", "Mantri", "Raja Mahendra" }, lines.Select(l => l.Speaker));
    }

    [Fact]
    public void Words_inside_other_words_are_not_characters()
    {
        // गायब ("vanished") is not गाय (cow), बाज़ार is not an eagle, মানুষ is not মা (mother), "mini skirt" is not Mini the cat
        var d = Draft("सोना गायब हो गया। वह बाजार गया। মানুষটা চুপ করে রইল। She wore a mini skirt.");
        Assert.DoesNotContain(d.Found, f => f.Base is "cow" or "eagle" or "cat" || f.Name == "Maa");
    }

    [Fact]
    public void Your_own_character_described_as_a_farmer_is_used_first()
    {
        var mine = new CharacterProfile { Id = "bhola", Name = "Bhola", Base = "man", Description = "a poor farmer from Bengal" };
        var d = StoryToScenes.Draft("The farmer walked to the river.", Library.Append(mine).ToList());
        var f = d.Found.Single(x => x.Kind == "person");
        Assert.Equal(("Bhola", "yours"), (f.Name, f.Source));
        Assert.Equal("Bhola", d.Scenes[0].Cast.Single().Name);
        Assert.Equal("river", d.Scenes[0].Bg);
    }

    [Fact]
    public void A_story_without_speech_is_given_to_the_ones_it_is_about_and_says_so()
    {
        // (2026-11-21, asked for by the user: the people of the story by default, the narrator only for what is about nobody)
        var d = StoryToScenes.Draft("Once upon a time a clever crow lived near a village. One day the crow was very thirsty. The sun was hot.", Library);
        var lines = d.Scenes.SelectMany(s => s.Lines).ToList();
        Assert.Contains(lines, l => l.Speaker == "Kaka" && l.Text.Contains("clever crow"));
        Assert.Contains(lines, l => l.Speaker == "Kaka" && l.Text.Contains("thirsty"));
        Assert.Contains(lines, l => l.Speaker == "Narrator" && l.Text.Contains("sun was hot"));
        Assert.Contains(d.Notes, n => n.Contains("no speech in it"));
        Assert.Contains(d.Found, f => f.Name == "Kaka" && f.Kind == "bird");
    }

    [Fact]
    public void In_a_fable_the_animals_speak_and_move()
    {
        var d = Draft("""
            Once upon a time, a clever crow lived on a banyan tree near a small village. One hot day, the crow flew from place to place looking for water.

            A naughty monkey sat on the wall and laughed at her. "You will never drink that water!" he said.
            "Just wait and watch," replied the crow.
            """);
        Assert.Equal(2, d.Scenes.Count);
        Assert.Equal("fly", d.Scenes[0].Cast.Single(c => c.Name == "Kaka").Action);
        Assert.Contains(d.Scenes[0].Props, p => p.Name == "banyan");
        var talk = d.Scenes[1].Lines.Where(l => l.Speaker != "Narrator").Select(l => (l.Speaker, l.Text)).ToList();
        Assert.Equal(new[] { ("Bandar", "You will never drink that water!"), ("Kaka", "Just wait and watch") }, talk);
        Assert.Equal("sit", d.Scenes[1].Cast.Single(c => c.Name == "Bandar").Action);
    }

    [Fact]
    public void Each_quote_goes_to_its_own_speaker_and_only_the_doer_moves()
    {
        var d = Draft("""
            এক গ্রামে মন্টু নামে এক বুদ্ধিমান ছেলে থাকত। একদিন সে নদীর ধারে বসে মাছ ধরছিল।

            হঠাৎ একটা বড় কুমির জল থেকে মাথা তুলল। কুমির বলল, “আমি খুব ক্ষুধার্ত! তোকে খাব।”
            মন্টু ভয় পেয়ে বলল, “আগে আমার কথা শোনো।”

            সন্ধ্যায় মন্টু দৌড়ে বাড়ি ফিরল আর মাকে সব বলল। মা হেসে বললেন, “তুই সত্যিই বুদ্ধিমান।”
            """);
        Assert.Equal("day", d.Scenes[0].Time);                              // "evening" later in the story is not the start
        Assert.Equal("boy", d.Found.Single(f => f.Name == "মন্টু").Base);
        var river = d.Scenes.Single(s => s.Cast.Any(c => c.Name == "Kumir"));
        Assert.Equal("river", river.Bg);
        var talk = river.Lines.Where(l => l.Speaker != "Narrator").Select(l => (l.Speaker, l.Text)).ToList();
        Assert.Equal(new[] { ("Kumir", "আমি খুব ক্ষুধার্ত! তোকে খাব।"), ("মন্টু", "আগে আমার কথা শোনো।") }, talk);
        Assert.Equal("scared", river.Cast.Single(c => c.Name == "মন্টু").Action);
        Assert.NotEqual("scared", river.Cast.Single(c => c.Name == "Kumir").Action);
        var home = d.Scenes[^1];
        Assert.Equal(("room", "evening"), (home.Bg, home.Time));
        Assert.Equal("run", home.Cast.Single(c => c.Name == "মন্টু").Action);
        Assert.Equal("laugh", home.Cast.Single(c => c.Name == "Maa").Action);  // he ran home – mother did not run, she laughs
        Assert.Contains(home.Lines, l => l.Speaker == "Maa" && l.Action == "laugh");
    }

    [Fact]
    public void Who_said_it_can_come_after_the_quote()
    {
        var d = Draft("""
            The king and the minister sat in the palace. “Where is my crown?” The king looked angry.
            “I have not seen it.” The minister replied.
            """);
        var talk = d.Scenes.SelectMany(s => s.Lines).Where(l => l.Speaker != "Narrator").Select(l => l.Speaker).ToList();
        Assert.Equal("Mantri", talk[^1]);                                   // "The minister replied." names the speaker
    }

    [Fact]
    public void The_video_planner_draws_every_new_character_with_its_body()
    {
        var dir = Path.Combine(Path.GetTempPath(), "avs-plan-" + Guid.NewGuid().ToString("N"));
        try
        {
            var opts = Microsoft.Extensions.Options.Options.Create(new StudioOptions
                { WorkFolder = Path.Combine(dir, "work"), OutputFolder = Path.Combine(dir, "videos") });
            var store = new CharacterStore(new StudioPaths(opts, new Env(dir)),
                Microsoft.Extensions.Logging.Abstractions.NullLogger<CharacterStore>.Instance);
            var req = new VideoRequest
            {
                Script = "[bg=forest] [cast=Ramu:walk, Ox:walk, Ox 2:walk, Sita]\nNarrator: They walked on.\nSita: Wait for me!",
                StandIns = new(StringComparer.OrdinalIgnoreCase) { ["Ramu"] = "man", ["Ox"] = "cow", ["Ox 2"] = "cow", ["Sita"] = "girl" },
            };
            var plan = ScenePlanner.Plan(req, store);
            var cast = plan.Scenes[0].Cast.Select(c => plan.Characters[c.Id]).ToDictionary(c => c.Name, c => c.Base);
            Assert.Equal(new Dictionary<string, string> { ["Ramu"] = "man", ["Ox"] = "cow", ["Ox 2"] = "cow", ["Sita"] = "girl" }, cast);
            Assert.NotEqual(plan.Characters.Values.Single(c => c.Name == "Ox").Id, plan.Characters.Values.Single(c => c.Name == "Ox 2").Id);
        }
        finally
        {
            try { Directory.Delete(dir, true); } catch { /* best effort */ }
        }
    }

    // ------------------------------------------------------------------ 🎬 storyboard (set by hand)
    [Fact]
    public void A_storyboard_line_keeps_its_camera_pause_and_what_the_others_do_and_none_of_it_is_spoken()
    {
        var plan = PlanOf(
            "[bg=village] [cast=Ramu, Sita] [stand=Ramu:farleft, Sita:40, Nobody:left]\n" +
            "Narrator: The evening came. {shot:wide} {pause:1.5}\n" +
            "Ramu (wave): Come here! {shot:close@Sita} {do:Sita=bow; Ghost=wave}\n" +
            "Sita: I am coming. {shot:ecu}\n" +
            "Ramu: Good.",
            r => r.StandIns = new(StringComparer.OrdinalIgnoreCase) { ["Ramu"] = "man", ["Sita"] = "girl" });
        var s = plan.Scenes[0];
        string Id(string name) => plan.Characters.Values.Single(c => c.Name == name).Id;
        Assert.Equal(new[] { "The evening came.", "Come here!", "I am coming.", "Good." }, s.Lines.Select(l => l.Text));
        Assert.Equal(new[] { "wide", "close", "ecu", "" }, s.Lines.Select(l => l.Shot));
        Assert.Equal(1.5, s.Lines[0].PauseAfter);
        Assert.Equal(Id("Sita"), s.Lines[1].ShotTarget);              // the listener, chosen by hand
        Assert.Null(s.Lines[2].ShotTarget);                           // nobody named = the speaker
        Assert.Equal("wave", s.Lines[1].Action);
        var act = Assert.Single(s.Lines[1].Acts);                     // Ghost is not in the scene: left out, with a note
        Assert.Equal((Id("Sita"), "bow"), (act.Id, act.Action));
        Assert.Equal(new Dictionary<string, double> { [Id("Ramu")] = -100, [Id("Sita")] = 40 }, s.Stand);
        Assert.Contains(plan.Notes, n => n.Contains("Ghost"));
        Assert.Contains(plan.Notes, n => n.Contains("Nobody"));
    }

    // ------------------------------------------------------------------ 🖼 the picture box is a direction
    [Fact]
    public void A_picture_box_written_like_a_prompt_decides_who_and_what_is_drawn_where_and_the_camera()
    {
        var plan = PlanOf(
            "[cast=auto] [props=auto] [show=wide shot, dark village at night, an old man standing on the left, a ghost on the right, " +
            "a cart in the background, no trees, cinematic, 4k, unreal engine]\n" +
            "Narrator: The king and the farmer talked about a boat by the banyan tree.");
        var s = plan.Scenes[0];
        string BaseOf(string id) => plan.Characters[id].Base;
        Assert.Equal("village", s.Background);
        Assert.Equal("night", s.Time);
        // only the people of the box - not the king and the farmer the narrator speaks of
        // (👻 the ghost is a ghost in a person's shape - a tall pale man who hovers - not the old ghost body)
        Assert.Equal(new[] { "oldman", "tallman" }, s.Cast.Select(c => BaseOf(c.Id)).OrderBy(b => b));
        Assert.Equal(-66, s.Stand[s.Cast.Single(c => BaseOf(c.Id) == "oldman").Id]);
        Assert.Equal(66, s.Stand[s.Cast.Single(c => plan.Characters[c.Id].Extras.Contains("float")).Id]);
        // only the things of the box, where it says - no boat, no banyan from the line, no train from "unreal engine"
        var cart = Assert.Single(s.Props);
        Assert.Equal(("cart", "back"), (cart.Name, cart.Pos));
        Assert.Equal("wide", s.Lines[0].Shot);
        Assert.Contains(plan.Notes, n => n.Contains("drawn as your picture box says"));
    }

    [Fact]
    public void A_picture_box_in_plain_words_gives_the_movement_the_place_to_stand_and_the_close_up()
    {
        var plan = PlanOf("[cast=auto] [props=auto] [show=Evening. The old man sits on the right by the well. Close-up of the old man]\n" +
                          "Narrator: He waited. {shot:wide}\nNarrator: Nobody came.");
        var s = plan.Scenes[0];
        var man = Assert.Single(s.Cast);
        Assert.Equal("oldman", plan.Characters[man.Id].Base);
        Assert.Equal("sit", man.Action);
        Assert.Equal(66, s.Stand[man.Id]);
        Assert.Equal("evening", s.Time);
        Assert.Equal("wide", s.Lines[0].Shot);                     // a camera set by hand on the line stays
        Assert.Equal(("close", man.Id), (s.Lines[1].Shot, s.Lines[1].ShotTarget));
        // a box that only describes the place leaves the people to the words of the lines, as before
        var t = PlanOf("[cast=auto] [show=a dark forest at night]\nNarrator: The old man walked on.").Scenes[0];
        Assert.NotEmpty(t.Cast);
        Assert.Equal("forest", t.Background);
    }

    [Fact]
    public void Prompt_words_about_quality_are_not_things_to_draw()
    {
        var d = PicturePrompt.Read("Prompt: a village well, without any people, highly detailed, 8k, trending on artstation --ar 16:9");
        Assert.Equal("a village well", d.Positive);
        Assert.True(d.NoPeople);
        Assert.Equal("left", PicturePrompt.SideIn("an old man standing on the left"));
        Assert.Null(PicturePrompt.SideIn("he left the village"));
        Assert.Equal("right", PicturePrompt.SideIn("ডান দিকে একটি কুয়ো"));
        Assert.Equal("ecu", PicturePrompt.CameraIn("extreme close-up of her eyes"));
        Assert.Equal("close", PicturePrompt.CameraIn("close up of the face"));
        Assert.Null(PicturePrompt.CameraIn("the door is closed"));
    }

    // ------------------------------------------------------------------ 🎨 create an asset
    [Fact]
    public void What_an_asset_should_do_is_read_from_the_words()
    {
        Assert.Equal("bob", AssetMaker.MotionFromText("it bobs gently on the water"));
        Assert.Equal("sway", AssetMaker.MotionFromText("sways in the wind"));
        Assert.Equal("flicker", AssetMaker.MotionFromText("the flame flickers"));
        Assert.Equal("spin", AssetMaker.MotionFromText("the wheel turns round"));
        Assert.Equal("swing", AssetMaker.MotionFromText("ঘণ্টাটা দোল খায়"));
        Assert.Equal("none", AssetMaker.MotionFromText("it stands still"));
        // nothing said: what the thing usually does - a boat bobs, a lamp flickers, a cart stands
        Assert.Equal("bob", AssetMaker.MotionFromText("", "boat"));
        Assert.Equal("flicker", AssetMaker.MotionFromText("an old clay one", "lamp"));
        Assert.Equal("none", AssetMaker.MotionFromText("", "cart"));
        // every movement the page offers is one the renderer knows (Renderer2D/motion.py)
        var py = File.ReadAllText(Path.Combine(FindRoot(), "Renderer2D", "motion.py"));
        foreach (var (id, _) in AssetMaker.Motions) Assert.Contains($"\"{id}\":", py);
    }

    [Fact]
    public void An_asset_comes_into_a_story_by_its_tags_in_any_language_and_by_its_code()
    {
        var boat = new ImportedAsset("prop:old-boat", "prop", "Old boat", 1, @"C:\assets\old-boat\image.png")
            { Code = AssetLibrary.CodeOf("prop:old-boat"), Tags = new[] { "boat", "নৌকা", "नाव", "nouka" } };
        void Mine(VideoRequest r) => r.Imports = new(StringComparer.OrdinalIgnoreCase) { [boat.Name] = boat };
        PropRef? InScene(string script) => PlanOf(script, Mine).Scenes[0].Props.FirstOrDefault(p => p.AssetId == boat.Id);

        Assert.Matches("^A[2-9A-HJKMNP-Z]{5}$", boat.Code);
        Assert.Equal(boat.Code, AssetLibrary.CodeOf("prop:old-boat"));                    // always the same
        Assert.NotEqual(boat.Code, AssetLibrary.CodeOf("prop:new-boat"));
        // Bengali (with an ending), Hindi, English (plural), typed in English letters, and the code
        Assert.NotNull(InScene("[bg=river] [cast=auto]\nNarrator: মাঝি নৌকায় বসে ছিল।"));
        Assert.NotNull(InScene("[bg=river] [cast=auto]\nNarrator: नदी में एक नाव थी।"));
        Assert.NotNull(InScene("[bg=river] [cast=auto]\nNarrator: Two boats lay on the bank."));
        Assert.NotNull(InScene("[bg=river] [cast=auto]\nNarrator: Majhi tar nouka niye elo."));
        Assert.NotNull(InScene($"[bg=river] [cast=auto] [show=a river bank, {boat.Code} on the left]\nNarrator: It was quiet."));
        Assert.Equal("left", InScene($"[bg=village] [cast=auto] [show={boat.Code} on the left]\nNarrator: It was quiet.")!.Pos);
        Assert.NotNull(InScene("[bg=river] [cast=auto] [props=নৌকা:right]\nNarrator: It was quiet."));
        // the user's asset, not the studio's own boat as well - and no asset where the word is only part of another
        var s = PlanOf("[bg=village] [cast=auto]\nNarrator: মাঝি নৌকায় বসে ছিল।", Mine).Scenes[0];
        Assert.DoesNotContain(s.Props, p => p.Name == "boat");
        Assert.Null(InScene("[bg=village] [cast=auto]\nNarrator: The boatman sang about steamboating."));
        Assert.Contains(PlanOf("[bg=river] [cast=auto]\nNarrator: নৌকা এল।", Mine).Notes, n => n.Contains("Old boat") && n.Contains(boat.Code));
        // a Bengali tag stays one word in the library (letters with their signs)
        Assert.Contains("নৌকা", AssetLibrary.NormalizeTags(new[] { "নৌকা, boat" }));
        Assert.Contains("নৌকা", KeywordDetector.WordsForProp("boat"));
    }

    [Fact]
    public void Words_typed_for_a_built_in_object_a_place_or_a_character_bring_it_into_a_story_and_stay()
    {
        var dir = Path.Combine(Path.GetTempPath(), "avs-tags-" + Guid.NewGuid().ToString("N"));
        try
        {
            var lib = new AssetLibrary(dir);
            lib.Upsert("prop:well", "prop", "Well", "", "builtin", "well", new { }, new[] { "water" });
            lib.Upsert("env:temple", "environment", "Temple", "", "builtin", "temple", new { }, Array.Empty<string>());
            lib.UseForStories();
            // (words no other test's story contains: the planner's library is shared by all tests of this run)
            Assert.True(lib.SetUserTags("prop:well", new[] { "zzindara, জ়জ়ইঁদারা" }));
            Assert.True(lib.SetUserTags("env:temple", new[] { "zzdeul" }));
            Assert.Equal(new[] { "zzindara", "জ়জ়ইঁদারা" }, lib.UserTagsOf("prop:well"));
            Assert.Contains("zzindara", lib.Get("prop:well")!.Asset.Tags);
            // the library writes its built-in assets again at every start: the user's words are still there after it
            lib.Upsert("prop:well", "prop", "Well", "changed", "builtin", "well", new { v = 2 }, new[] { "water" });
            Assert.Contains("zzindara", lib.Get("prop:well")!.Asset.Tags);
            Assert.Contains("water", lib.Get("prop:well")!.Asset.Tags);

            var s = PlanOf("[bg=forest] [cast=auto]\nNarrator: They stopped at the zzindara.").Scenes[0];
            Assert.Contains(s.Props, p => p.Name == "well");
            Assert.Contains(PlanOf("[bg=forest] [cast=auto]\nNarrator: জ়জ়ইঁদারার পাশে সে বসল।").Scenes[0].Props, p => p.Name == "well");
            Assert.Equal("temple", PlanOf("[cast=auto]\nNarrator: At night they reached the zzdeul.").Scenes[0].Background);
            // taking the words away again takes the effect away
            lib.SetUserTags("prop:well", Array.Empty<string>());
            Assert.DoesNotContain(PlanOf("[bg=forest] [cast=auto]\nNarrator: They stopped at the zzindara.").Scenes[0].Props, p => p.Name == "well");
            Assert.DoesNotContain("zzindara", lib.Get("prop:well")!.Asset.Tags);
            lib.SetUserTags("env:temple", Array.Empty<string>());
        }
        finally
        {
            Microsoft.Data.Sqlite.SqliteConnection.ClearAllPools();
            try { Directory.Delete(dir, true); } catch { /* best effort */ }
        }
    }

    [Fact]
    public void Only_the_words_of_a_story_count_toward_its_length()
    {
        // sixty scene cards made from the shots of a reference video: nothing is spoken yet
        var cards = string.Join("\n\n", Enumerable.Range(0, 60).Select(i => $"[dur=8] [ref=0123456789abcde{i % 10}] [cast=auto] [props=auto]"));
        Assert.Equal(0, ScenePlanner.SpokenLength(cards));
        Assert.Equal("Ramu: Hello.".Length, ScenePlanner.SpokenLength(
            "[bg=village] [cast=Ramu] [stand=Ramu:left] [show=a long description of the picture]\nRamu: Hello. {shot:close} {say:হ্যালো} {lip:-0.08} {img:0123456789abcdef}"));
    }

    // ------------------------------------------------------------------ 🎞 reference frames (a guide only)
    [Fact]
    public void The_cuts_of_a_reference_video_become_its_shots()
    {
        Assert.Equal(49.25, ReferenceFrames.CutTime("[Parsed_showinfo_2 @ 000001e98c15a800] n:   0 pts: 605184 pts_time:49.25   duration:    512"));
        Assert.Null(ReferenceFrames.CutTime("frame=  100 fps=0.0 q=-0.0 size=N/A time=00:00:04.16"));
        Assert.Equal(1881.6, ReferenceFrames.DurationOf("  Duration: 00:31:21.60, start: 0.000000, bitrate: 289 kb/s")!.Value, 3);
        // in order, never shorter than a second, the last one to the end of the video
        var shots = ReferenceFrames.Shots(new[] { 11.77, 0.07, 5.8, 6.1, 59.6 }, 60);
        Assert.Equal(new[] { (0d, 5.8), (5.8, 11.77), (11.77, 60d) }, shots);
        Assert.Equal(new[] { (0d, 10d) }, ReferenceFrames.Shots(Array.Empty<double>(), 10));
    }

    [Fact]
    public void A_frame_of_a_reference_video_is_only_ever_a_reference()
    {
        var dir = Path.Combine(Path.GetTempPath(), "avs-ref-" + Guid.NewGuid().ToString("N"));
        try
        {
            LinePictures.Init(dir);
            var frame = Path.Combine(dir, "frame.jpg");
            File.WriteAllBytes(frame, new byte[] { 0xFF, 0xD8, 0xFF, 0xE0, 0, 0 });
            var id = LinePictures.AddReferenceFrame(frame)!;
            Assert.True(LinePictures.IsReferenceFrame(id));
            Assert.False(LinePictures.IsReferenceFrame("0123456789abcdef"));
            // attached to a line and asked to be SHOWN ("{cam:whole}"): it stays a reference - never in the video
            var s = PlanOf($"[bg=village] [cast=Ramu]\nRamu: Look at this. {{img:{id}}} {{cam:whole}}",
                r => r.StandIns = new(StringComparer.OrdinalIgnoreCase) { ["Ramu"] = "man" }).Scenes[0];
            Assert.Empty(s.Lines[0].Images);
            Assert.Equal("village", s.Background);
            Assert.Null(s.BackgroundImage);
            Assert.EndsWith(id + ".jpg", s.ReferenceImage);
            // "[ref=…]" on a scene without lines: the reference of the whole scene
            var t = PlanOf($"[cast=auto] [dur=6] [ref={id}]").Scenes[0];
            Assert.EndsWith(id + ".jpg", t.ReferenceImage);
            Assert.Null(t.BackgroundImage);
        }
        finally
        {
            try { Directory.Delete(dir, true); } catch { /* best effort */ }
        }
    }

    // ------------------------------------------------------------------ 🔊 the sound of a line (set by hand)
    [Fact]
    public void A_line_keeps_its_say_it_as_spelling_and_mouth_shift_and_the_subtitle_keeps_the_written_words()
    {
        var s = PlanOf("[bg=village] [cast=Ramu]\nRamu: Acharyi came. {say:আচার্যি came.} {lip:-0.08}\nRamu: Good. {lip:9}",
            r => r.StandIns = new(StringComparer.OrdinalIgnoreCase) { ["Ramu"] = "man" }).Scenes[0];
        Assert.Equal("Acharyi came.", s.Lines[0].Text);                       // what the subtitle shows
        Assert.Equal("আচার্যি came.", s.Lines[0].Say);                         // what the voice reads
        Assert.Equal("আচার্যি came.", Storyboard.SpokenText(s.Lines[0]));
        Assert.Equal("Good.", Storyboard.SpokenText(s.Lines[1]));
        Assert.Equal(-0.08, s.Lines[0].LipShift);
        Assert.Equal(Storyboard.MaxLip, s.Lines[1].LipShift);                 // never more than half a second
        // another spelling = the line is spoken again; no spelling = the voice made before stays valid
        Assert.NotEqual(VideoPipeline.SpokenKeyText("Acharyi came.", "আচার্যি came."), VideoPipeline.SpokenKeyText("Acharyi came.", "আচাজ্জি came."));
        Assert.Equal("Acharyi came.", VideoPipeline.SpokenKeyText("Acharyi came."));
    }

    [Fact]
    public void A_mouth_shift_moves_only_the_shapes_of_its_own_line()
    {
        var file = Path.Combine(Path.GetTempPath(), "avs-cues-" + Guid.NewGuid().ToString("N") + ".json");
        try
        {
            File.WriteAllText(file, """
                {"metadata":{"duration":6},"mouthCues":[{"start":0,"end":1,"value":"X"},{"start":1,"end":1.2,"value":"D"},
                {"start":1.2,"end":2,"value":"B"},{"start":2,"end":3,"value":"X"},{"start":3,"end":3.3,"value":"C"},
                {"start":3.3,"end":4,"value":"A"},{"start":4,"end":6,"value":"X"}],"report":{"keep":1}}
                """);
            var lines = new[]
            {
                new Line { Start = 1, End = 2, LipShift = -0.1 },
                new Line { Start = 3, End = 4 },
            };
            Assert.Equal(1, Storyboard.ShiftMouth(file, lines));
            using var doc = System.Text.Json.JsonDocument.Parse(File.ReadAllText(file));
            var cues = doc.RootElement.GetProperty("mouthCues").EnumerateArray()
                .Select(c => (c.GetProperty("start").GetDouble(), c.GetProperty("end").GetDouble(), c.GetProperty("value").GetString())).ToList();
            Assert.Equal(new (double, double, string?)[]
            {
                (0, 0.9, "X"), (0.9, 1.1, "D"), (1.1, 1.9, "B"), (1.9, 3, "X"),       // the first line: 0.1 s earlier
                (3, 3.3, "C"), (3.3, 4, "A"), (4, 6, "X"),                             // the second line: untouched
            }, cues);
            Assert.Equal(1, doc.RootElement.GetProperty("report").GetProperty("keep").GetInt32());   // the rest of the file stays
            Assert.Equal(0, Storyboard.ShiftMouth(file, new[] { new Line { Start = 1, End = 2 } }));   // nothing to move
        }
        finally { try { File.Delete(file); } catch (IOException) { } }
    }

    [Fact]
    public void A_script_without_storyboard_tags_is_planned_as_before()
    {
        var s = PlanOf("[bg=village] [cast=Ramu]\nRamu: Hello there.", r => r.StandIns = new(StringComparer.OrdinalIgnoreCase) { ["Ramu"] = "man" }).Scenes[0];
        Assert.Empty(s.Stand);
        Assert.All(s.Lines, l => { Assert.Equal("", l.Shot); Assert.Null(l.ShotTarget); Assert.Equal(0, l.PauseAfter); Assert.Empty(l.Acts); });
    }

    // ------------------------------------------------------------------ ✨ auto design (the planner decides from the story)
    private static StoryPlan PlanOf(string script, Action<VideoRequest>? change = null)
    {
        var dir = Path.Combine(Path.GetTempPath(), "avs-plan-" + Guid.NewGuid().ToString("N"));
        try
        {
            var opts = Microsoft.Extensions.Options.Options.Create(new StudioOptions
                { WorkFolder = Path.Combine(dir, "work"), OutputFolder = Path.Combine(dir, "videos") });
            var store = new CharacterStore(new StudioPaths(opts, new Env(dir)),
                Microsoft.Extensions.Logging.Abstractions.NullLogger<CharacterStore>.Instance);
            var req = new VideoRequest { Script = script };
            change?.Invoke(req);
            return ScenePlanner.Plan(req, store);
        }
        finally
        {
            try { Directory.Delete(dir, true); } catch { /* best effort */ }
        }
    }

    private static CharacterProfile Who(StoryPlan plan, int scene, string name) =>
        plan.Scenes[scene].Cast.Select(c => plan.Characters[c.Id]).Single(c => c.Name == name);

    [Fact]
    public void Auto_reads_the_whole_story_so_the_farmer_of_scene_two_is_the_ramu_of_scene_one()
    {
        var plan = PlanOf("""
            Narrator: A poor old farmer named Ramu lived in a village. He always walked with a stick.

            Narrator: One night the farmer went into the dense forest and met a witch.
            Witch: Who dares to come here?
            """);
        Assert.Equal(2, plan.Scenes.Count);
        var ramu = Who(plan, 0, "Ramu");
        Assert.Equal(new[] { "Ramu" }, plan.Scenes[0].AutoCast);
        // designed from the story: old → an old man's body, farmer → lungi + gamchha, poor → washed-out clothes, the stick
        Assert.Equal("oldman", ramu.Base);
        Assert.Equal("lungi", ramu.Outfit);
        Assert.Equal("#b3a78c", ramu.Top);
        Assert.Contains("stick", ramu.Extras);
        // scene 2: "the farmer" is the same Ramu (not a second farmer), the witch joins as a speaker
        var names2 = plan.Scenes[1].Cast.Select(c => plan.Characters[c.Id].Name).ToList();
        Assert.Contains("Ramu", names2);
        Assert.DoesNotContain("Farmer", names2);
        Assert.Equal(ramu.Id, Who(plan, 1, "Ramu").Id);
        Assert.Equal("oldwoman", Who(plan, 1, "Witch").Base);
        // the places and the time come from the words
        Assert.Equal("village", plan.Scenes[0].Background);
        Assert.Equal("jungle", plan.Scenes[1].Background);
        Assert.Contains(plan.Scenes[1].Time, new[] { "night", "spooky" });
        Assert.True(plan.Scenes[0].AutoBg && plan.Scenes[1].AutoBg);
    }

    [Fact]
    public void Auto_objects_are_the_things_the_story_tells_about_in_the_order_it_names_them()
    {
        var plan = PlanOf("""
            [bg=forest] [time=day]
            Narrator: The woodcutter put his axe beside a sack and a bucket near the tent. The moon and the sun were not there.
            Woodcutter: I will find the treasure!
            """);
        var s = plan.Scenes[0];
        // (the treasure is only talked about: no chest; a forest has its trees anyway)
        Assert.Equal(new[] { "axe", "sack", "bucket", "tent" }, s.AutoProps);
        Assert.Equal(new[] { "axe", "sack", "bucket", "tent" }, s.Props.Select(p => p.Name));
        Assert.Equal("man", Who(plan, 0, "Woodcutter").Base);
    }

    [Fact]
    public void Auto_keeps_what_you_chose_and_none_switches_it_off()
    {
        var plan = PlanOf("""
            [bg=palace] [cast=none] [props=none]
            Narrator: The king saw a lamp near the well.

            [bg=river] [cast=auto, Tuni] [props=auto, pot:left]
            Narrator: The king walked to the river with a lamp.
            """);
        Assert.Empty(plan.Scenes[0].Cast);
        Assert.Empty(plan.Scenes[0].Props);
        Assert.False(plan.Scenes[0].AutoBg);
        Assert.Equal("palace", plan.Scenes[0].Background);
        var s = plan.Scenes[1];
        Assert.Equal(new[] { "Tuni", "Raja Mahendra" }, s.Cast.Select(c => plan.Characters[c.Id].Name));   // yours first, then the story's
        Assert.Equal(new[] { "Raja Mahendra" }, s.AutoCast);
        Assert.Equal("walk", s.Cast.Single(c => plan.Characters[c.Id].Name == "Raja Mahendra").Action);
        Assert.Equal(new[] { "pot", "lamp" }, s.Props.Select(p => p.Name));                         // (the river is the place itself)
        Assert.Equal("left", s.Props[0].Pos);
    }

    [Theory]
    [InlineData("Narrator: एक मोटा व्यापारी श्मशान के पास से जा रहा था।", "व्यापारी", "fatman", "haunted")]
    [InlineData("Narrator: এক বুড়ো জেলে নদীর ধারে জাল নিয়ে বসে ছিল।", "জেলে", "oldman", "river")]
    [InlineData("Narrator: The princess sat in the palace garden.", "Princess", "woman", "palace")]
    public void Auto_designs_new_characters_in_every_language(string script, string name, string body, string place)
    {
        var plan = PlanOf(script);
        Assert.Equal(body, Who(plan, 0, name).Base);
        Assert.Equal(place, plan.Scenes[0].Background);
    }

    [Fact]
    public void A_speaker_with_a_womans_name_is_drawn_as_a_woman_and_the_prince_is_not_the_princess()
    {
        var plan = PlanOf("""
            Narrator: राजकुमारी बगीचे में थी।
            Sita: Who is there?
            Mohan: It is me.
            """);
        var names = plan.Scenes[0].Cast.Select(c => plan.Characters[c.Id]).ToDictionary(c => c.Name, c => c.Base);
        Assert.Equal("woman", names["Sita"]);
        Assert.Equal("man", names["Mohan"]);
        Assert.Equal("woman", names["राजकुमारी"]);
        Assert.DoesNotContain("राजकुमार", names.Keys);
    }

    [Fact]
    public void Auto_reads_every_box_names_and_spoken_lines_bring_their_people()
    {
        var plan = PlanOf("""
            Narrator: Gopal walked through the thick jungle. Bimal said nothing.
            Gopal: Mother, the monster is coming!
            """);
        var names = plan.Scenes[0].Cast.Select(c => plan.Characters[c.Id]).ToDictionary(c => c.Name, c => c.Base);
        Assert.Equal("jungle", plan.Scenes[0].Background);
        Assert.Contains("Gopal", names.Keys);                    // a name from the name list
        Assert.Contains("Bimal", names.Keys);                    // "Bimal said": a word where only a name can stand
        Assert.Contains("Maa", names.Keys);                      // named in what Gopal says → the library's mother
        Assert.Contains("Rakshas", names.Keys);                  // … and the monster
        Assert.Single(names.Keys, k => k == "Gopal");            // the speaker and the named Gopal are one person
    }

    [Fact]
    public void A_library_character_named_in_other_letters_is_the_same_person()
    {
        // the built-in boy Raju and girl Tuni, written in Hindi and Bengali letters inside what people say
        var plan = PlanOf("""
            [cast=auto, Raju]
            Raju: टुनी, जल्दी आओ! राजू यहाँ है।

            [cast=auto, Raju]
            Raju: টুনি, তাড়াতাড়ি এসো!
            """);
        foreach (var sc in plan.Scenes)
        {
            var names = sc.Cast.Select(c => plan.Characters[c.Id].Name).ToList();
            Assert.Equal(new[] { "Raju", "Tuni" }, names);
        }
        Assert.Equal("bhl", StoryToScenes.Skeleton("भोलू"));
        Assert.Equal(StoryToScenes.Skeleton("Kalu"), StoryToScenes.Skeleton("কালু"));
    }

    [Fact]
    public void Narrator_and_characters_take_turns_in_one_scene()
    {
        var plan = PlanOf("""
            Narrator: Evening came to the village.
            Raju: Where is everybody?
            Narrator: Nobody answered.
            Tuni: I am here!
            Narrator: The two friends laughed.
            """);
        Assert.Single(plan.Scenes);
        Assert.Equal(new[] { "Narrator", "Raju", "Narrator", "Tuni", "Narrator" }, plan.Scenes[0].Lines.Select(l => l.SpeakerName));
    }

    [Fact]
    public void A_line_can_have_a_voice_of_its_own()
    {
        var plan = PlanOf("""
            Narrator (male): Evening came to the village.
            Narrator (female): Nobody answered.
            Raju (wave, happy, voice=brian): I am here!
            Raju: Come with me.
            Narrator: The two friends laughed.
            """);
        var l = plan.Scenes[0].Lines;
        Assert.Equal(new[] { "male", "female", "brian" }, l.Take(3).Select(x => x.Voice));
        Assert.Equal("wave", l[2].Action);
        Assert.Equal("happy", l[2].Tone);
        Assert.NotEqual("brian", l[3].Voice);                    // the next line: the character's own voice again
        Assert.DoesNotContain(plan.Characters.Values, c => c.Name is "Evening" or "Nobody");   // a time of day is not a person
        Assert.Equal("male", Catalog.VoiceKind("brian"));
        Assert.Equal("en-US-BrianMultilingualNeural", Catalog.NamedVoices["brian"].Edge);
    }

    [Fact]
    public void Every_object_the_auto_choice_knows_can_be_drawn()
    {
        // a word list entry that is not in the catalogue would silently never appear
        var scenery = File.ReadAllText(Path.Combine(FindRoot(), "Renderer2D", "scenery.py"));
        foreach (var word in new[] { "axe", "sack", "bucket", "ladder", "drum", "bell", "flag", "tent", "bridge", "chair", "stove", "plough",
                     "net", "books", "cage", "swing", "stall", "gate", "gold", "umbrella",
                     "train", "searchlight", "shelves", "counter", "hospitalbed" })
        {
            Assert.True(Catalog.Has(Catalog.Props, word), word + " is not in the catalogue");
            Assert.Contains($"\"{word}\": _sp_{word}", scenery);
            Assert.Equal(word, ScenePlanner.ParseProp(word)?.Name);
        }
    }

    private static string FindRoot()
    {
        var d = new DirectoryInfo(AppContext.BaseDirectory);
        // (the build output has its own copy of Renderer2D, so this also works when the tests run from another folder)
        while (d is not null && !File.Exists(Path.Combine(d.FullName, "Renderer2D", "scenery.py"))) d = d.Parent;
        return d?.FullName ?? throw new InvalidOperationException("project root not found");
    }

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

    [Fact]
    public void Stand_in_bodies_come_from_the_role()
    {
        Assert.Equal("cow", StoryToScenes.BaseForRole("Ox 2"));
        Assert.Equal("man", StoryToScenes.BaseForRole("Farmer"));
        Assert.Equal("oldwoman", StoryToScenes.BaseForRole("बुढ़िया"));
        Assert.Equal("cow", StoryToScenes.BaseForRole("বলদ 2"));
        Assert.Null(StoryToScenes.BaseForRole("Ramu"));
    }

    [Fact]
    public void Auto_a_speaker_and_the_same_name_in_bengali_letters_are_one_person_and_plain_words_are_nobody()
    {
        var plan = PlanOf("""
            Narrator: এক গ্রামে রামু নামে এক গরিব চাষি থাকত। তার একটি গরু ছিল।
            Ramu: আজ আমি হাটে গিয়ে গরুটা বিক্রি করব।

            Narrator: পথে জঙ্গলের ধারে এক বুড়ো সাধুর সঙ্গে তার দেখা হল।
            Sadhu: বাবা রামু, তুমি কোথায় যাচ্ছ?
            Ramu: সাধুবাবা, আমি হাটে যাচ্ছি। আমার ঘরে খাবার নেই।

            Narrator: রাতে রামু বাড়ি ফিরে তার বউ মিনাকে সব কথা বলল।
            Mina: ওগো, এত সোনা কোথায় পেলে?
            Ramu: এক সাধুবাবা দিয়েছেন। আজ থেকে আমাদের আর কোনো দুঃখ নেই!
            """, r => r.Language = "bn-IN");
        string[] Names(int i) => plan.Scenes[i].Cast.Select(c => plan.Characters[c.Id].Name).ToArray();
        Assert.Equal(new[] { "Ramu", "Gauri" }, Names(0));               // not "Ramu" + a second "রামু"
        Assert.Equal(new[] { "Sadhu Baba", "Ramu" }, Names(1));          // "বুড়ো" describes the sage - no extra old man
        Assert.Equal(new[] { "Mina", "Ramu" }, Names(2));                // no "কথা", no Moni, no sage who is only talked about
        Assert.Equal("room", plan.Scenes[2].Background);                 // "বাড়ি ফিরে" at night: the home, not the forest again
        Assert.Equal("night", plan.Scenes[2].Time);
        Assert.All(plan.Scenes[2].Lines, l => Assert.NotEqual("cry", l.Action));   // "দুঃখ নেই": no sorrow - nobody cries
    }

    [Fact]
    public void Auto_who_is_only_talked_about_stays_out_and_the_one_named_before_the_movement_does_it()
    {
        var plan = PlanOf("""
            Narrator: Once upon a time, a poor farmer named Ramu lived in a small village with his wife Mina.
            Mina: Please come back before evening.

            Narrator: On the road through the forest, Ramu met an old sage sitting under a tree.
            Sage: Where are you going, my son?
            Ramu: I am going to the market. We have no food at home.
            Sage: Take this bag of gold coins. Do not sell your cow.
            """);
        Assert.Equal("day", plan.Scenes[0].Time);                        // "before evening" is said, not told
        var cast = plan.Scenes[1].Cast.ToDictionary(c => plan.Characters[c.Id].Name, c => c.Action);
        Assert.Equal(new[] { "Ramu", "Sadhu Baba" }, cast.Keys.OrderBy(k => k).ToArray());   // no boy for "my son", no cow
        Assert.Equal("sit", cast["Sadhu Baba"]);                         // the sage sits, not Ramu
        Assert.Equal("idle", cast["Ramu"]);
        Assert.Equal("forest", plan.Scenes[1].Background);               // not the "home" Ramu talks about
    }

    [Fact]
    public void Name_key_is_the_same_in_every_script_but_not_for_other_names()
    {
        Assert.True(StoryToScenes.SameName("Ramu", "রামু"));
        Assert.True(StoryToScenes.SameName("Mina", "মিনা"));
        Assert.True(StoryToScenes.SameName("Meena", "मीना"));
        Assert.True(StoryToScenes.SameName("Mohan", "मोहन"));
        Assert.False(StoryToScenes.SameName("Moni", "মিনা"));
        Assert.False(StoryToScenes.SameName("Rima", "রামু"));
    }
}
