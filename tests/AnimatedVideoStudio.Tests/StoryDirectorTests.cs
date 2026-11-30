using System.Text.RegularExpressions;
using AnimatedVideoStudio.Models;
using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>🎬 The director (Services/StoryDirector.cs): the story is followed as situations - where everybody is,
/// what they do there and what that needs - and each part of a sentence plays at its own place.</summary>
public sealed class StoryDirectorTests
{
    private static readonly IReadOnlyList<CharacterProfile> Library = CharacterStore.Builtins;

    private const string English = """
        Raju was a small boy of the village. Every afternoon he played with his ball in the field (the big one behind the school). When the sun went down he was very tired. He walked home, went inside and fell asleep. In the morning his mother called him, "Raju, wake up! It is time for school." Raju got up, washed his face and ate his rice. Then he ran to the school, where the teacher was already writing on the board. "You are late again," said the teacher, shaking his head. Raju sat down quietly and opened his book.
        """;

    private const string Bengali = """
        রাজু গ্রামের এক ছোট ছেলে। রোজ বিকেলে সে মাঠে বল নিয়ে খেলত। সূর্য ডুবে গেলে সে খুব ক্লান্ত হয়ে পড়ল। সে হেঁটে বাড়ি ফিরল, ঘরে ঢুকে ঘুমিয়ে পড়ল। সকালে তার মা ডাকলেন, "রাজু, ওঠ! স্কুলে যাওয়ার সময় হয়েছে।" রাজু উঠে মুখ ধুয়ে ভাত খেল। তারপর সে দৌড়ে স্কুলে গেল, সেখানে মাস্টারমশাই বোর্ডে লিখছিলেন। "তুই আবার দেরি করেছিস," মাথা নেড়ে বললেন মাস্টারমশাই। রাজু চুপচাপ বসে বই খুলল।
        """;

    private const string Hindi = """
        राजू गाँव का एक छोटा लड़का था। हर शाम वह मैदान में गेंद से खेलता था। सूरज डूबने पर वह बहुत थक गया। वह घर लौटा, अंदर गया और सो गया। सुबह उसकी माँ ने पुकारा, "राजू, उठो! स्कूल का समय हो गया।" राजू उठा, मुँह धोया और चावल खाए। फिर वह दौड़कर स्कूल पहुँचा, जहाँ मास्टरजी बोर्ड पर लिख रहे थे। "तुम फिर देर से आए," मास्टरजी ने सिर हिलाते हुए कहा। राजू चुपचाप बैठ गया और किताब खोली।
        """;

    private static string Act(DraftScene s, string name) => s.Cast.Single(c => c.Name == name).Action;

    [Theory]
    [InlineData(English, "fell asleep", "wake up", "got up", "ran to the school")]
    [InlineData(Bengali, "ঘুমিয়ে পড়ল", "ওঠ!", "রাজু উঠে", "স্কুলে গেল")]
    [InlineData(Hindi, "सो गया", "उठो!", "राजू उठा", "स्कूल पहुँचा")]
    public void The_boy_sleeps_in_his_bed_at_home_and_is_woken_there(string story, string asleep, string called, string up, string school)
    {
        var d = StoryToScenes.Draft(story, Library);
        DraftScene With(string words) => d.Scenes.Single(s => s.Lines.Any(l => l.Text.Contains(words)));

        // he plays in the field - and that is where the playing is shown, not the bedroom, not the school
        Assert.Contains(d.Scenes, s => s.Bg == "field");
        // "went inside and fell asleep": at home, on the bed, lying asleep - a picture of its own
        var bed = With(asleep);
        Assert.Equal("room", bed.Bg);
        Assert.Contains(bed.Props, p => p.Name == "bed");
        Assert.Equal("sleep", Act(bed, "Raju"));
        // the mother calls him where he sleeps - beside that bed, not in the classroom - and he is still asleep
        var call = With(called);
        Assert.Equal("room", call.Bg);
        Assert.Contains(call.Props, p => p.Name == "bed");
        Assert.Equal("sleep", Act(call, "Raju"));
        Assert.Contains(call.Cast, c => c.Name == "Maa");
        // he gets up: the same room, awake
        var awake = With(up);
        Assert.Equal("room", awake.Bg);
        Assert.NotEqual("sleep", Act(awake, "Raju"));
        // only when he goes to the school is the picture the school - and it is he who comes in, not the teacher
        var cls = With(school);
        Assert.Equal("school", cls.Bg);
        Assert.Equal("enter", Act(cls, "Raju"));
        Assert.NotEqual("enter", Act(cls, "Masterji"));
        // the places in the order of the story: nothing of the home is played in the field or the school
        var order = d.Scenes.Select(s => s.Bg).ToList();
        Assert.True(order.IndexOf("field") < order.IndexOf("room") && order.LastIndexOf("room") < order.IndexOf("school"), string.Join(" → ", order));
    }

    [Fact]
    public void One_sentence_is_cut_where_the_place_changes()
    {
        var d = StoryToScenes.Draft(English, Library);
        // "He walked home, | went inside and fell asleep.": the way home is still in the field, the rest is at home
        var way = d.Scenes.Single(s => s.Lines.Any(l => l.Text.Contains("He walked home")));
        Assert.Equal("field", way.Bg);
        Assert.Equal("walk", Act(way, "Raju"));
        Assert.DoesNotContain(way.Lines, l => l.Text.Contains("fell asleep"));
        Assert.Equal("room", d.Scenes.Single(s => s.Lines.Any(l => l.Text.Contains("went inside and fell asleep"))).Bg);
    }

    [Theory]
    [InlineData(English)]
    [InlineData(Bengali)]
    [InlineData(Hindi)]
    public void Every_word_of_the_story_is_spoken(string story)
    {
        var d = StoryToScenes.Draft(story, Library);
        static List<string> Words(string t) => Regex.Matches(t, @"[\p{L}\p{M}\p{N}]+").Select(m => m.Value.ToLowerInvariant()).ToList();
        var spoken = Words(string.Join(" ", d.Scenes.SelectMany(s => s.Lines).Select(l => l.Text)));
        var missing = Words(story).Where(w => !spoken.Remove(w)).ToList();
        // ("In the morning his mother called him", "said the teacher, shaking his head" used to be left out)
        Assert.True(missing.Count == 0, "not spoken: " + string.Join(" ", missing));
    }

    [Fact]
    public void Falling_asleep_under_a_tree_stays_under_the_tree()
    {
        var d = StoryToScenes.Draft("A tired woodcutter was walking through the forest. He sat down under a banyan tree and fell asleep. A monkey came down and took his axe. When he woke up, the axe was gone.", Library);
        Assert.All(d.Scenes, s => Assert.Equal("forest", s.Bg));
        var nap = d.Scenes.Single(s => s.Lines.Any(l => l.Text.Contains("fell asleep")));
        Assert.Equal("sleep", Act(nap, "Woodcutter"));
        Assert.DoesNotContain(nap.Props, p => p.Name == "bed");
        Assert.NotEqual("sleep", Act(d.Scenes.Single(s => s.Lines.Any(l => l.Text.Contains("woke up"))), "Woodcutter"));
    }

    [Fact]
    public void A_place_that_is_only_spoken_of_moves_nobody()
    {
        var d = StoryToScenes.Draft("Raju sat in the field with his friend. He talked about the market and the palace of the king, but he never went there. He could not sleep that night for joy.", Library);
        Assert.All(d.Scenes, s => Assert.Equal("field", s.Bg));
        Assert.All(d.Scenes, s => Assert.DoesNotContain(s.Cast, c => c.Action == "sleep"));
    }

    [Fact]
    public void A_way_of_speaking_is_not_a_thing_in_the_picture()
    {
        // from the user's story "গরম চা আর উষ্ণ কম্বল" (2026-11-20): each of these words was drawn as the thing
        var d = StoryToScenes.Draft("""
            আমরা আমাদের শীতকালের ইউনিফর্ম বার করেছি। এখনো অত শীত পড়েনি।

            বেঙ্গালুরুর মহিষ মন্দিরের কাছের রাস্তাটার দুই ধারে ঢাই করা চিনেবাদামের পাহাড়!

            আমার নতুন লাল চুড়িগুলো কী মিষ্টি ছন-ছন করে। আমার মুখের সামনে দেখতে পাই হালকা বরফের মেঘের মতন!
            """, Library);
        var things = d.Scenes.SelectMany(s => s.Props.Select(p => p.Name)).ToList();
        Assert.DoesNotContain("mountain", things);      // a heap of peanuts "like a hill"
        Assert.DoesNotContain("sweets", things);        // "how sweetly they jingle"
        Assert.DoesNotContain("clouds", things);        // "like a cloud"
        Assert.DoesNotContain(d.Found, f => f.Base == "buffalo");                         // the Bull Temple is a name
        Assert.All(d.Scenes, s => Assert.DoesNotContain(s.Cast, c => c.Action == "fall"));   // the cold has not "fallen" yet
        var e = StoryToScenes.Draft("Night fell over the village. Ramu was as strong as a tiger and his breath was like a little cloud. There was a mountain of rice.", Library);
        Assert.DoesNotContain(e.Found, f => f.Base == "tiger");
        Assert.Empty(e.Scenes.SelectMany(s => s.Props).Where(p => p.Name is "clouds" or "mountain"));
        Assert.All(e.Scenes, s => Assert.DoesNotContain(s.Cast, c => c.Action == "fall"));
    }

    [Fact]
    public void What_a_thing_does_is_not_done_by_the_person_the_story_follows()
    {
        // from the user's story "সব চক-চাকে নতুন" (2026-11-20): the father sat through the whole scene
        var d = StoryToScenes.Draft("বাবা-মা বলেন যে আজ বসন্ত ঋতুর প্রথম দিন। আমার বাড়ির কাছের গাছটার উপর অনেক পাখি বসে আছে।", Library);
        Assert.All(d.Scenes, s => Assert.DoesNotContain(s.Cast, c => c.Action == "sit"));
        var e = StoryToScenes.Draft("Ramu looked up. The birds were sitting on the old tree.", Library);
        Assert.All(e.Scenes, s => Assert.DoesNotContain(s.Cast, c => c.Action == "sit"));
        // … but sitting under a tree is the person's
        var f = StoryToScenes.Draft("Ramu was tired. He sat under the old tree.", Library);
        Assert.Contains(f.Scenes, s => s.Cast.Any(c => c.Name == "Ramu" && c.Action == "sit"));
        var g = StoryToScenes.Draft("রামু ক্লান্ত ছিল। সে গাছের নিচে বসল।", Library);
        Assert.Contains(g.Scenes, s => s.Cast.Any(c => c.Action == "sit"));
    }

    [Fact]
    public void What_is_done_says_where_it_is_done()
    {
        var d = StoryToScenes.Draft("The farmer worked all day. That night Raju slept. In the morning he bathed and went to the temple. His wife Meena was cooking rice.", Library);
        DraftScene With(string words) => d.Scenes.Single(s => s.Lines.Any(l => l.Text.Contains(words)));
        Assert.Equal(("room", "night"), (With("Raju slept").Bg, With("Raju slept").Time));
        Assert.Equal("river", With("he bathed").Bg);
        Assert.Equal("temple", With("went to the temple").Bg);
        Assert.Equal("room", With("cooking rice").Bg);
        Assert.Contains(With("cooking rice").Props, p => p.Name == "stove");
        Assert.Contains(d.Notes, n => n.StartsWith("🎬") && n.Contains("sleeping is done at home"));
    }
}
