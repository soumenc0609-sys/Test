using AnimatedVideoStudio.Models;
using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>🗣 A story told by "I" is told by somebody on screen; the words are read for what they MEAN (a kitchen
/// is at home, a smell does not run, a dance that is watched is the dancer's, soil is not mother).</summary>
public sealed class StoryTellerTests
{
    private static readonly IReadOnlyList<CharacterProfile> Library = CharacterStore.Builtins;

    // (typed with the one-sign letters "য়" / "ড়" some keyboards give - the word lists use two signs)
    private const string Rain = """
        আমি আকাশে বড়, কালো মেঘ দেখতে পাচ্ছি। বর্ষা নেমেছে। আমার ভেজা মাটির গন্ধ ভীষণ ভালো লাগে। বৃষ্টি মাটির উপরে কত সুন্দর নকশা বানায়।

        শুভা মাসী আমায় খুব সুন্দর কয়েকটা গান শিখিয়েছেন। তোমরা কি জানো, মিয়া তানসেন, সম্রাট আকবরের রাজসভার বিখ্যাত গায়ক, শুধুমাত্র 'মল্হার' নামক রাগটি গেয়ে বৃষ্টি নামাতে পারতেন?

        আমাদের বাড়ির কাছের মাঠে আমি ময়ূরের নাচ দেখলাম।

        রান্নাঘর থেকে বড়া ভাজার গন্ধ ছুটে আসছে। মা আমাদের গরম দুধ খেতে দেন। সব গাছপালাগুলোকে সুন্দর সবুজ আর হাসি খুশি লাগবে দেখতে। ঠাকুরদা আমায় বলেছেন যে ভালো বৃষ্টি হলে চাষীরা ভালো ফসল তুলতে পারবে।

        বর্ষা কালে আমার আম গাছটা খুব লম্বা হয়েছে। আমার তাতে একটুও জল দিতে হয় না।
        """;

    private static StoryDraft Read() => StoryToScenes.Draft(Rain.Replace("\\u09DF", "য়").Replace("\\u09DC", "ড়"), Library);
    private static DraftScene With(StoryDraft d, string words) =>
        d.Scenes.Single(s => s.Lines.Any(l => l.Text.Normalize().Contains(words.Normalize())));

    [Fact]
    public void A_story_told_by_I_is_spoken_by_a_child_on_screen_not_by_the_narrator()
    {
        var d = Read();
        Assert.True(StoryToScenes.ToldByI(Rain));
        Assert.All(d.Scenes, s => Assert.All(s.Lines, l => Assert.Equal("Tuni", l.Speaker)));
        Assert.All(d.Scenes, s => Assert.Contains(s.Cast, c => c.Name == "Tuni"));
        Assert.Contains(d.Notes, n => n.StartsWith("🗣 The story is told by"));
        // a story that is not told by "I" keeps its narrator
        var plain = StoryToScenes.Draft("Ramu was a farmer. He went to the field. The sun was hot. He sat under a tree.", Library);
        Assert.All(plain.Scenes, s => Assert.All(s.Lines, l => Assert.NotEqual("Tuni", l.Speaker)));
    }

    [Fact]
    public void A_name_in_quotes_stays_in_its_sentence_and_history_brings_nobody()
    {
        var d = Read();
        var song = With(d, "তানসেন");
        // 'মল্হার' is the name of a raga: one line, nobody else speaks it, nobody is angry ("রাগ"), no emperor in the yard
        Assert.Contains(song.Lines, l => l.Text.Contains("মল্হার") && l.Text.Contains("তানসেন"));
        Assert.DoesNotContain(song.Cast, c => c.Name.Contains("আকবর"));
        Assert.All(song.Cast, c => Assert.NotEqual("angry", c.Action));
    }

    [Fact]
    public void Soil_is_not_mother_and_the_watched_dance_is_the_peacocks()
    {
        var d = Read();
        Assert.DoesNotContain(With(d, "মাটির গন্ধ").Cast, c => c.Name == "Maa");
        var field = With(d, "নাচ দেখলাম");
        Assert.Equal("field", field.Bg);
        Assert.Equal("dance", field.Cast.Single(c => c.Name == "Mor").Action);
        Assert.Equal("idle", field.Cast.Single(c => c.Name == "Tuni").Action);
    }

    [Fact]
    public void The_kitchen_and_the_meal_are_at_home_and_the_next_part_is_out_of_doors_again()
    {
        var d = Read();
        var home = With(d, "রান্নাঘর");
        Assert.Equal("room", home.Bg);
        Assert.Contains(home.Props, p => p.Name == "stove");
        // the smell "comes running": nobody runs; "খেতে দেন" is "gives to eat", not the field; the trees look happy, not mother
        Assert.All(home.Cast, c => Assert.Equal("idle", c.Action));
        Assert.Same(home, With(d, "খেতে দেন"));
        // the farmers grandfather only spoke of are not in the kitchen
        Assert.DoesNotContain(home.Cast, c => c.Name == "Farmer");
        Assert.Contains(home.Cast, c => c.Name == "Dadu");
        // "my mango tree has grown tall": a new part, of the open air - not the kitchen it follows
        Assert.NotEqual("room", With(d, "আম গাছটা").Bg);
    }

    [Fact]
    public void The_one_I_only_speak_of_or_to_does_not_become_the_teller()
    {
        // "grandfather wants me to plant a tree": the child tells it - not grandfather
        var bn = StoryToScenes.Draft("আজ বসন্ত পঞ্চমী। আমার বাড়ির কাছের গাছটার উপর অনেক পাখি বসে আছে। আমার মনে হয় ওরা আমারই জন্য গান গাইছে। ঠাকুরদা চান যে আমি একটা গাছ পুঁতি। “কিন্তু কেন?” আমি জিজ্ঞেস করি। “যাতে তোমার একটা বন্ধু থাকে,” বলেন ঠাকুরদা। আমরা বাগানে যাই।", Library);
        var lines = bn.Scenes.SelectMany(s => s.Lines).ToList();
        Assert.Equal("Tuni", lines.First(l => l.Text.Contains("বসন্ত পঞ্চমী")).Speaker);
        Assert.Equal("Tuni", lines.First(l => l.Text.Contains("কিন্তু কেন")).Speaker);
        Assert.Equal("Dadu", lines.First(l => l.Text.Contains("বন্ধু থাকে")).Speaker);

        // "मैंने अज्जी से पूछा": I asked grandmother - and "चाहता", "सो गया" say that "I" is a boy
        var hi = StoryToScenes.Draft("मैंने अज्जी से पूछा, “क्या मैं कुछ लड्डू खा लूँ?” “अभी नहीं बेटा, कल खा लेना।” लेकिन मैं कल तक रुकना नहीं चाहता। मैंने मम्मी से पूछा, “क्या मैं ये कपड़े पहन लूँ?” लेकिन मैं रुकना नहीं चाहता। उस रात मैं ग़ुस्से में सो गया।", Library);
        var teller = hi.Scenes.SelectMany(s => s.Lines).First(l => l.Text.Contains("रुकना नहीं चाहता")).Speaker;
        Assert.Equal("boy", Library.Single(c => c.Name == teller).Base);
    }

    [Fact]
    public void A_childs_name_is_not_gold_a_toy_cart_is_no_highway_and_the_right_one_laughs()
    {
        var d = StoryToScenes.Draft("সোনার বাবা সোনার জন্য একটা কাঠের গাড়ি তৈরি করছেন। \"আমিও পেরেক লাগাব,\" এই বলে সোনা হাতুড়িটা নিল। গাড়িটা তৈরি হল।\n\nবাবা ভেবে আকুল। বাবাকে দেখে সোনা হাসতে শুরু করল। বাবার কানের পিছন থেকে পেন্সিল আর সুতো বের করে দিল সোনা।", Library);
        var all = d.Scenes.SelectMany(s => s.Props).Select(p => p.Name).ToList();
        Assert.DoesNotContain("gold", all);                      // "সোনা" is the child
        Assert.DoesNotContain("car", all);
        Assert.Contains("toycart", all);
        Assert.Contains("hammer", all);
        Assert.Contains("pencil", all);
        Assert.Contains("thread", all);
        Assert.All(d.Scenes, s => Assert.NotEqual("road", s.Bg));
        // the father makes it - "সোনার বাবা" does not make Sona the maker; Sona, who has a father here, is a child
        Assert.Equal("work", d.Scenes[0].Cast.Single(c => c.Name == "Baba").Action);
        Assert.NotEqual("work", d.Scenes[0].Cast.Single(c => c.Name == "সোনা").Action);
        Assert.Contains(d.Found, f => f.Name == "সোনা" && f.Base is "boy" or "girl");
        // "বাবাকে দেখে সোনা হাসতে শুরু করল": Sona laughs, not the father she looks at
        var laugh = d.Scenes.Single(s => s.Lines.Any(l => l.Text.Contains("হাসতে")));
        Assert.Equal("laugh", laugh.Cast.Single(c => c.Name == "সোনা").Action);
        Assert.NotEqual("laugh", laugh.Cast.Single(c => c.Name == "Baba").Action);
    }

    [Fact]
    public void The_one_who_is_asked_answers_and_the_asker_asks()
    {
        var d = StoryToScenes.Draft("আমি দিদাকে জিগ্যেস করলাম \"আমাকে দুটো লাড্ডু দেবে?\" \"এখন নয় বাছা, কাল পাবে।\" কিন্তু আমি তো কাল অবধি অপেক্ষা করতে চাইনি! দাদুকে জিগ্যেস করলাম \"আমি কি বন্ধুদের সাথে খেলতে যেতে পারি?\" \"এখন নয় দাদুভাই, একটু শুয়ে নাও!\" আমি মাকে জিগ্যেস করলাম \"মা, আমি এই নতুন জামাগুলি পরতে পারি?\" \"এখন নয়, যখন আমরা বেড়াতে যাব, তখন পরবে!\"", Library);
        var lines = d.Scenes.SelectMany(s => s.Lines).ToList();
        string Who(string words) => lines.First(l => l.Text.Normalize().Contains(words.Normalize())).Speaker;
        var child = Who("লাড্ডু দেবে");
        Assert.Equal(child, Who("খেলতে যেতে পারি"));                 // "দাদুকে জিগ্যেস করলাম": the child asks - not grandfather
        Assert.Equal(child, Who("জামাগুলি পরতে পারি"));
        Assert.Equal("Dadu", Who("একটু শু"));                         // … and the one who was asked answers
        Assert.Equal("Maa", Who("তখন পরবে"));
        Assert.NotEqual(child, Who("কাল পাবে"));
        Assert.NotEqual("Dadu", Who("কাল পাবে"));
    }

    [Fact]
    public void Speech_written_with_a_dash_is_spoken_by_the_one_who_says_it()
    {
        var d = StoryToScenes.Draft("শঙ্কর গ্রামের ছেলে। একদিন তার মা ডেকে বল্লেন—শোন্ একটা কথা বলি। তোর বাবার শরীর ভালো নয়। তারপর শঙ্কর চুপ করে বসে রইল।", Library);
        var lines = d.Scenes.SelectMany(s => s.Lines).ToList();
        Assert.Equal("Maa", lines.First(l => l.Text.Contains("শোন্")).Speaker);
        Assert.Contains(lines, l => l.Text.Contains("বাবার শরীর") && l.Speaker == "Maa");
        Assert.NotEqual("Maa", lines.First(l => l.Text.Contains("চুপ করে")).Speaker);          // the telling goes on
    }

    [Fact]
    public void The_tellers_own_lines_are_read_like_narration_by_the_video_planner()
    {
        var cast = StoryToScenes.ReadCast("Tuni: আমি বাইরে যাই। আমি মাঠে খেলি। আমি বাড়ি ফিরি। আমার খুব ভালো লাগে।\nMaa: এসো, খেতে বসো।", Library);
        Assert.True(cast.Tells("Tuni"));
        Assert.False(cast.Tells("Maa"));
    }
}
