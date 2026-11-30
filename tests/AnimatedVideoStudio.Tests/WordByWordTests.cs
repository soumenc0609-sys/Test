using System.Text;
using AnimatedVideoStudio.Models;
using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>
/// "Word by word": what the narrator tells is what gets drawn - no person from an exclamation ("রে বাবা!"), "outside"
/// is outdoors, a named thing appears, a named relative who does something comes on doing it.
/// Fixture: the story "আমি ভয় পাই না!" (video 20261119-112505-fc8c2a), whose first video had a phantom father, a room
/// instead of the yard, no well, no sister and a mother who stood still.
/// </summary>
public sealed class WordByWordTests
{
    private static readonly IReadOnlyList<CharacterProfile> Library = CharacterStore.Builtins;

    public const string NotAfraid =
        "আমি বড় মেয়ে। বাড়ির বাইরে একা একা যাই। কী অন্ধকার রে বাবা! ওখানে কি কেউ আছো? কে? ও! ঐ বিড়ালটা! ভয় পাইনি আমি। " +
        "বাইরে বিরাট কালো কী যেন দেখতে পাচ্ছি! ওটা কী? ওহো! ওটা তো আমাদের কুঁয়ো। আমি কিন্তু ভয় পাইনি। " +
        "কিসের যেন একটা শব্দ হচ্ছে ক্যাঁচ ক্যাঁচ করে! ওটা কিসের শব্দ? দিদি কুঁয়ো থেকে জল তুলছেন, এ তো তারই শব্দ। আমি ভয় পাইনি। " +
        "কার যেন পায়ের শব্দ শোনা যাচ্ছে! কে? কে ওখানে?\n\n" +
        "ও তো আমারই মায়ের পায়ের শব্দ। মাঠ থেকে হেঁটে হেঁটে বাড়ি ফিরছেন। আমি এখন তো বড় মেয়ে। কোনো কিছুতেই আর ভয় পাই না!";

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
        var dir = Path.Combine(Path.GetTempPath(), "avs-plan-" + Guid.NewGuid().ToString("N"));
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

    /// <summary>The script the page makes of a draft: the scene cards' tags, "auto" left on, one line per line.</summary>
    private static string ScriptOf(StoryDraft d)
    {
        var sb = new StringBuilder();
        foreach (var s in d.Scenes)
        {
            var cast = string.Join(", ", s.Cast.Select(c => c.Action is "idle" or "" ? c.Name : $"{c.Name}:{c.Action}").Prepend("auto"));
            var props = string.Join(", ", s.Props.Select(p => p.Name).Prepend("auto"));
            sb.Append($"[bg={s.Bg}] [time={s.Time}] [cast={cast}] [props={props}]\n");
            foreach (var l in s.Lines) sb.Append(l.Speaker).Append(l.Action.Length > 0 ? $" ({l.Action})" : "").Append(": ").Append(l.Text).Append('\n');
            sb.Append('\n');
        }
        return sb.ToString();
    }

    private static string Dump(StoryDraft d, StoryPlan p)
    {
        var sb = new StringBuilder();
        foreach (var s in d.Scenes)
            sb.AppendLine($"DRAFT {s.Bg} {s.Time} cast[{string.Join(", ", s.Cast.Select(c => c.Name + ":" + c.Action))}] props[{string.Join(", ", s.Props.Select(x => x.Name))}] lines {s.Lines.Count}");
        foreach (var s in p.Scenes)
        {
            sb.AppendLine($"PLAN {s.Background} {s.Time} cast[{string.Join(", ", s.Cast.Select(c => p.Characters[c.Id].Name + ":" + c.Action))}] props[{string.Join(", ", s.Props.Select(x => x.Name))}]");
            foreach (var l in s.Lines) sb.AppendLine("    " + System.Text.Json.JsonSerializer.Serialize(l, new System.Text.Json.JsonSerializerOptions
                { Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping, DefaultIgnoreCondition = System.Text.Json.Serialization.JsonIgnoreCondition.WhenWritingDefault }));
        }
        foreach (var n in p.Notes) sb.AppendLine("NOTE " + n);
        return sb.ToString();
    }

    /// <summary>The same story the way the 📚 Stories page sends it with "one line for every sentence" - no place, time,
    /// people or objects chosen: everything is left to the words.</summary>
    public const string NotAfraidLines = """
        [cast=auto] [props=auto]
        Narrator: আমি বড় মেয়ে। বাড়ির বাইরে একা একা যাই।
        Narrator: কী অন্ধকার রে বাবা!
        Narrator: ওখানে কি কেউ আছো? কে? ও! ঐ বিড়ালটা! ভয় পাইনি আমি।
        Narrator: বাইরে বিরাট কালো কী যেন দেখতে পাচ্ছি! ওটা কী? ওহো!
        Narrator: ওটা তো আমাদের কুঁয়ো।
        Narrator: আমি কিন্তু ভয় পাইনি।
        Narrator: কিসের যেন একটা শব্দ হচ্ছে ক্যাঁচ ক্যাঁচ করে!
        Narrator: ওটা কিসের শব্দ?
        Narrator: দিদি কুঁয়ো থেকে জল তুলছেন, এ তো তারই শব্দ। আমি ভয় পাইনি।
        Narrator: কার যেন পায়ের শব্দ শোনা যাচ্ছে! কে? কে ওখানে?

        [cast=auto] [props=auto]
        Narrator: ও তো আমারই মায়ের পায়ের শব্দ।
        Narrator: মাঠ থেকে হেঁটে হেঁটে বাড়ি ফিরছেন।
        Narrator: আমি এখন তো বড় মেয়ে।
        Narrator: কোনো কিছুতেই আর ভয় পাই না!
        """;

    private static List<string> Names(StoryPlan p, int scene) => p.Scenes[scene].Cast.Select(c => p.Characters[c.Id].Name).ToList();

    [Fact]
    public void The_story_as_a_draft_and_as_a_video_plan_is_what_its_words_tell()
    {
        var d = StoryToScenes.Draft(NotAfraid, Library);
        var p = PlanOf(ScriptOf(d));
        var q = PlanOf(NotAfraidLines);
        File.WriteAllText(Path.Combine(Path.GetTempPath(), "avs-wordbyword.txt"), ScriptOf(d) + "\n" + Dump(d, p) + "\n" + Dump(d, q), new UTF8Encoding(false));

        // 1. "কী অন্ধকার রে বাবা!" is an outcry: no father anywhere
        Assert.DoesNotContain(d.Found, f => f.Name == "Baba");
        Assert.All(d.Scenes, s => Assert.DoesNotContain(s.Cast, c => c.Name == "Baba"));
        foreach (var plan in new[] { p, q })
            Assert.DoesNotContain(plan.Characters.Values, c => c.Name == "Baba" && plan.Scenes.Any(s => s.Cast.Any(m => m.Id == c.Id)));

        // 2. "বাড়ির বাইরে একা একা যাই": out of doors (the yard of a village home), at night - not a room;
        //    "মাঠ থেকে হেঁটে হেঁটে বাড়ি ফিরছেন" is neither the field nor the room: the scene stays where it is
        Assert.Equal(new[] { "village", "village" }, d.Scenes.Select(s => s.Bg));
        Assert.All(d.Scenes, s => Assert.Equal("night", s.Time));
        foreach (var plan in new[] { p, q })
        {
            Assert.Equal(new[] { "village", "village" }, plan.Scenes.Select(s => s.Background));
            Assert.All(plan.Scenes, s => Assert.Equal("night", s.Time));
        }

        // … the well the words name is drawn (no painted village has one of its own)
        Assert.Contains(d.Scenes[0].Props, x => x.Name == "well");
        foreach (var plan in new[] { p, q }) Assert.Contains(plan.Scenes[0].Props, x => x.Name == "well");

        // … the sister ("দিদি") who draws water is there, and comes in at the line that names her
        Assert.Contains(d.Scenes[0].Cast, c => c.Name == "দিদি");
        Assert.Contains("দিদি", Names(q, 0));
        var didi = q.Scenes[0].Cast.Single(c => q.Characters[c.Id].Name == "দিদি");
        Assert.Equal("woman", q.Characters[didi.Id].Base);
        Assert.Equal(8, didi.AppearLine);                                   // "দিদি কুঁয়ো থেকে জল তুলছেন …" is line 9

        // 3. the mother walks while "মাঠ থেকে হেঁটে হেঁটে বাড়ি ফিরছেন" is told (the line names nobody: it is the mother
        //    of the line before)
        var maa = q.Scenes[1].Cast.Single(c => q.Characters[c.Id].Name == "Maa");
        Assert.Contains(q.Scenes[1].Lines[1].Acts, a => a.Id == maa.Id && a.Action == "walk");
        Assert.Contains(p.Scenes[1].Lines[0].Acts, a => a.Action == "walk" && p.Characters[a.Id].Name == "Maa");

        // 4. "I" is the girl who tells the story ("আমি বড় মেয়ে"): she is in both scenes, she goes out while
        //    "বাইরে একা একা যাই" is told - and nobody is frightened by "ভয় পাইনি" / "ভয় পাই না"
        foreach (var plan in new[] { p, q })
        {
            Assert.All(new[] { 0, 1 }, i => Assert.Contains("Tuni", Names(plan, i)));
            var tuni = plan.Scenes[0].Cast.Single(c => plan.Characters[c.Id].Name == "Tuni");
            Assert.Contains(plan.Scenes[0].Lines[0].Acts, a => a.Id == tuni.Id && a.Action == "walk");
            Assert.All(plan.Scenes, s => Assert.DoesNotContain(s.Cast, c => c.Action == "scared"));
            Assert.All(plan.Scenes.SelectMany(s => s.Lines), l => Assert.DoesNotContain(l.Acts, a => a.Action == "scared"));
        }
        Assert.All(d.Scenes, s => Assert.DoesNotContain(s.Cast, c => c.Action == "scared"));
    }

    [Theory]
    [InlineData("कितना अँधेरा है, अरे बाप रे! रामू किसान डर गया।", "father")]
    [InlineData("हे राम! किसान ने अपना सिर पकड़ लिया।", "राम")]
    [InlineData("Oh boy, it was dark! Oh brother! The farmer walked on.", "boy,brother")]
    [InlineData("বাপ রে বাপ, কী বিরাট বাঘ! কৃষক পালাল।", "father")]
    [InlineData("ওমা! এ কী কাণ্ড! কৃষক অবাক হল।", "mother")]
    public void An_outcry_names_nobody(string story, string notThere)
    {
        var d = StoryToScenes.Draft(story, Library);
        var names = d.Found.Select(f => f.Name).ToList();
        foreach (var no in notThere.Split(','))
            Assert.DoesNotContain(names, n => n.Equals(no, StringComparison.OrdinalIgnoreCase)
                                             || StoryToScenes.RoleKeyFor(n) == no || n is "Baba" or "Maa" or "Raju" && no is "father" or "mother" or "boy");
        Assert.Contains(d.Found, f => f.Base is "man" or "tiger");          // (the farmer of the story is still found)
    }

    [Fact]
    public void A_father_who_is_really_there_still_is()
    {
        Assert.Contains(StoryToScenes.Draft("বাবা বাজার থেকে ফিরলেন। তিনি হাসলেন।", Library).Found, f => f.Name == "Baba");
        Assert.Contains(StoryToScenes.Draft("The boy ran to his mother.", Library).Found, f => f.Name == "Raju");
    }

    [Theory]
    [InlineData("বাড়ির বাইরে একা একা যাই।", "village")]
    [InlineData("সে ঘরের বাইরে এসে দাঁড়াল।", "village")]
    [InlineData("वह घर के बाहर खड़ी थी।", "village")]
    [InlineData("She stepped out of the house and looked up.", "village")]
    [InlineData("The children played in the courtyard.", "village")]
    [InlineData("He sat in the house.", "room")]
    [InlineData("The room was dark, and outside it rained.", "room")]
    [InlineData("মাঠ থেকে হেঁটে হেঁটে বাড়ি ফিরছেন।", null)]
    [InlineData("किसान खेत से घर लौट रहा था।", null)]
    [InlineData("Mother was coming back from the field, walking home.", null)]
    [InlineData("The farmer worked in the field.", "field")]
    [InlineData("কৃষক মাঠে কাজ করছিল।", "field")]
    public void Outside_the_house_is_out_of_doors_and_the_way_home_is_not_the_room(string words, string? place) =>
        Assert.Equal(place, StoryToScenes.PlaceFromWords(words));

    [Theory]
    [InlineData("ওটা তো আমাদের কুঁয়ো।", true)]
    [InlineData("দিদি কুয়ো থেকে জল তুলছেন।", true)]
    [InlineData("वह कुएँ के पास बैठी थी।", true)]
    [InlineData("She drew water from the old well.", true)]
    [InlineData("Well, I am not afraid.", false)]
    [InlineData("He knew the road very well.", false)]
    public void A_well_is_a_well_in_every_spelling_but_not_the_word_well(string words, bool there) =>
        Assert.Equal(there, StoryToScenes.ObjectsIn(words).Contains("well"));

    [Theory]
    [InlineData("আমি ভয় পাইনি।", null)]
    [InlineData("কোনো কিছুতেই আর ভয় পাই না!", null)]
    [InlineData("मैं नहीं डरती।", null)]
    [InlineData("मुझे डर नहीं लगता।", null)]
    [InlineData("I am not afraid.", null)]
    [InlineData("She wasn't scared at all.", null)]
    [InlineData("He did not run, he laughs.", "laugh")]
    [InlineData("সে খুব ভয় পেল।", "scared")]
    [InlineData("वह बहुत डर गया।", "scared")]
    [InlineData("He was afraid.", "scared")]
    public void A_feeling_or_movement_the_words_deny_is_none(string words, string? action) =>
        Assert.Equal(action, KeywordDetector.ActionNotDenied(words));

    [Fact]
    public void Hindi_and_English_tellers_do_what_they_tell_and_others_move_at_their_line()
    {
        var hi = PlanOf("""
            [cast=auto] [props=auto]
            Narrator: मैं एक छोटा लड़का हूँ। मैं नहीं डरता।
            Narrator: अरे बाप रे, कितना अँधेरा है!
            Narrator: माँ खेत से घर लौट रही थी।
            """);
        Assert.Equal(new[] { "Maa", "Raju" }, Names(hi, 0).OrderBy(n => n));
        var maa = hi.Scenes[0].Cast.Single(c => hi.Characters[c.Id].Name == "Maa");
        Assert.Equal(2, maa.AppearLine);
        Assert.Contains(hi.Scenes[0].Lines[2].Acts, a => a.Id == maa.Id && a.Action == "walk");
        Assert.All(hi.Scenes[0].Cast, c => Assert.NotEqual("scared", c.Action));

        var en = PlanOf("""
            [cast=auto] [props=auto]
            Narrator: I am a little girl. I am not afraid.
            Narrator: Oh boy, how dark it is!
            Narrator: My sister was coming back from the old well.
            """);
        Assert.Equal(new[] { "Sister", "Tuni" }, Names(en, 0).OrderBy(n => n));
        var sis = en.Scenes[0].Cast.Single(c => en.Characters[c.Id].Name == "Sister");
        Assert.Contains(en.Scenes[0].Lines[2].Acts, a => a.Id == sis.Id && a.Action == "walk");
        Assert.Contains(en.Scenes[0].Props, x => x.Name == "well");
        Assert.All(en.Scenes[0].Cast, c => Assert.NotEqual("scared", c.Action));
    }

    [Fact]
    public void A_movement_chosen_by_hand_is_not_changed_by_the_words()
    {
        // [cast=Maa:sit] is the user's choice; "{do:…}" on a line too; and with Auto off nothing is added at all
        var p = PlanOf("[cast=auto, Maa:sit, Tuni] [props=auto]\nNarrator: মা মাঠ থেকে হেঁটে হেঁটে বাড়ি ফিরছেন। {do:Tuni=wave}");
        Assert.Equal("sit", p.Scenes[0].Cast.Single(c => p.Characters[c.Id].Name == "Maa").Action);
        Assert.Equal(new[] { "wave" }, p.Scenes[0].Lines[0].Acts.Select(a => a.Action));
        var off = PlanOf("[cast=Maa, Tuni] [props=none]\nNarrator: মা মাঠ থেকে হেঁটে হেঁটে বাড়ি ফিরছেন।");
        Assert.Empty(off.Scenes[0].Lines[0].Acts);
    }

    [Fact]
    public void Stepping_out_of_the_house_starts_a_new_scene_out_of_doors()
    {
        var d = StoryToScenes.Draft("Ramu sat in his room. He was thinking about the harvest. Then Ramu went outside the house. The moon was bright.", Library);
        Assert.Equal(new[] { "room", "village" }, d.Scenes.Select(s => s.Bg));
    }

    /// <summary>🗣 Video 20261121-175158-4d8ade "মোটা রাজার কুকুর" (the user: "raja douralo but raja still standing"): the
    /// Stories page gives each told sentence to the one it is about - it stays the telling, and what it tells is done
    /// while it is said: by the one who says it, by both of "X আর Y", by "তারা" = those named just before.</summary>
    [Fact]
    public void A_told_sentence_spoken_by_its_own_character_is_still_done()
    {
        const string story =
            "ইনি মোটা রাজা। মোটা রাজার একটা রোগা কুকুর আছে। মোটা রাজা আর রোগা কুকুর হাঁটতে বেরল। রোগা কুকুর একটা পাখি দেখল। " +
            "রোগা কুকুর পাখিটার পিছনে দৌড়াল। মোটা রাজা দৌড়াল রোগা কুকুরের পিছনে। তারা খুব দৌড়াল। তারা অনেক দিন ধরে দৌড়াল। " +
            "শেষে, মোটা রাজা রোগা কুকুরকে ধরল। দৌড়ে দৌড়ে মোটা রাজা এখন রোগা হয়ে গেছে।";
        var d = StoryToScenes.Draft(story, Library);
        var p = PlanOf(ScriptOf(d));
        File.WriteAllText(Path.Combine(Path.GetTempPath(), "avs-fatking.txt"), ScriptOf(d) + "\n" + Dump(d, p), new UTF8Encoding(false));
        var lines = p.Scenes.SelectMany(s => s.Lines).ToList();
        string Who(string id) => p.Characters[id].Name;
        var king = p.Characters.Values.Single(c => c.Base == "fatman").Name;
        var dog = p.Characters.Values.Single(c => c.Base == "dog").Name;
        List<string> Does(string part, string action)
        {
            var l = lines.Single(x => x.Text.Contains(part));
            var who = l.Acts.Where(a => a.Action == action).Select(a => Who(a.Id)).ToList();
            if (l.Action == action && l.SpeakerId is not null) who.Add(Who(l.SpeakerId));
            return who;
        }
        Assert.Equal(new[] { dog, king }.OrderBy(n => n), Does("হাঁটতে বেরল", "walk").OrderBy(n => n));       // "রাজা আর কুকুর": both
        Assert.Contains(dog, Does("পাখিটার পিছনে দৌড়াল", "run"));
        Assert.Contains(king, Does("দৌড়াল রোগা কুকুরের পিছনে", "run"));
        Assert.Equal(new[] { dog, king }.OrderBy(n => n), Does("তারা খুব দৌড়াল", "run").OrderBy(n => n));      // "তারা": both
        Assert.Equal(new[] { dog, king }.OrderBy(n => n), Does("অনেক দিন ধরে দৌড়াল", "run").OrderBy(n => n));
        Assert.Contains(king, Does("দৌড়ে দৌড়ে", "run"));
        // … and the king is at home in his palace
        Assert.All(p.Scenes, s => Assert.Equal("palace", s.Background));
    }

    [Fact]
    public void Somebody_who_really_speaks_is_not_the_telling()
    {
        // "I" / "you": speech - nobody runs because Raju says he will
        var p = PlanOf("[cast=auto, Raju, Maa] [props=auto]\nRaju: I will run to the market, Maa.\nMaa: You walk slowly, Raju.");
        Assert.All(p.Scenes[0].Lines, l => Assert.DoesNotContain(l.Acts, a => a.Action is "run" or "walk"));
        Assert.All(p.Scenes[0].Lines, l => Assert.DoesNotContain(l.Action, new[] { "run", "walk" }));
    }
}
