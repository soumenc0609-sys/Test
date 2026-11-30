using System.Text.RegularExpressions;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// 🎬 THE DIRECTOR: the story is followed as a chain of SITUATIONS, not as a list of words (rules, no AI).
///
/// A reader keeps in mind where everybody is. "He played in the field. He walked home, went inside and fell asleep.
/// In the morning his mother called him." - nobody says "the bedroom", yet everybody sees it: the boy leaves the
/// field, is at home, lies in his bed, and it is beside that bed that the mother calls him. The story reader used to
/// take the first place word of a scene for the whole scene and played every sentence there: the boy slept on the
/// playground and was woken in the classroom.
///
/// The director goes through the story in order and keeps that picture of the world:
///   • WHERE the story is now. It changes only when the words say that somebody IS somewhere or GOES somewhere
///     ("in the field", "ran to the school", "মাঠে", "स्कूल पहुँचा") - a place that is only spoken of ("the big one
///     behind the school", "a boy of the village") moves nobody. The place stays through a night and a new
///     paragraph until somebody moves: who fell asleep at home wakes up at home.
///   • what people DO there, and what that needs (the scenarios below): sleeping is done at home in a bed unless
///     the words say otherwise ("fell asleep under the tree"); cooking is done at the stove at home; bathing,
///     fishing at the river; ploughing in the field. Being on the way home ("walked home") is still outside -
///     what comes after it plays at home.
///   • who is ASLEEP: they stay lying in their bed in the scenes that follow, until the story says they wake.
/// One sentence can hold several of these moments ("He walked home, | went inside and fell asleep."): it is cut
/// where the situation changes, so each part of the sentence gets its own picture - the voice still reads every word.
///
/// The decisions go into the story's notes ("🎬 …"), so they can be seen - and changed by hand on the scene cards.
/// It is a list of rules: it knows the everyday situations written below, not every turn a story can take.
/// </summary>
public static partial class StoryToScenes
{
    // ------------------------------------------------------------------ 🎬 what is really there, and what is only a way of speaking
    // A word is not always the thing. "My breath was like a little cloud" has no cloud in it; "a mountain of peanuts"
    // is a heap, not a mountain; "the cold has not fallen yet" lets nobody fall down; "the road by the Bull Temple" has
    // no bull; "how sweetly the bangles jingle" has no sweets. The story reader took each of these words for the thing
    // and drew it. Before objects, people and movements are looked for, the text is made LITERAL: the words that are
    // only a comparison, a measure, a name or weather are blanked (the voice still reads them).
    private static Regex Fig(string p) => new(p, RegexOptions.IgnoreCase | RegexOptions.CultureInvariant | RegexOptions.Compiled);
    private const string W = @"[\p{L}\p{M}'’-]+";
    private const string WI = @"[\p{L}\p{M}]+";
    // (only the ONE word that is compared is blanked - never the word in front of it, which is often the subject:
    // "রাজু বাঘের মতো গর্জন করল" keeps Raju and loses only the tiger)
    private static readonly Regex[] Figures =
    {
        // comparisons: "মেঘের মতন", "বাঘের মতো গর্জন" (the word in the "of" form before the marker), "बादल जैसा", "शेर की तरह" …
        Fig($@"(?<![\p{{L}}\p{{M}}])(?<x>{WI}(?:ের|র))\s+(?:মতো|মতন|মতই)(?![\p{{L}}\p{{M}}])"),
        Fig($@"(?<![\p{{L}}\p{{M}}])(?<x>{WI})\s+(?:जैसा|जैसी|जैसे(?!\s+ही))(?![\p{{L}}\p{{M}}])"),
        Fig($@"(?<![\p{{L}}\p{{M}}])(?<x>{WI})\s+(?:की|के)\s+(?:तरह|समान|भाँति|भांति)(?![\p{{L}}\p{{M}}])"),
        Fig($@"(?<![\p{{L}}\p{{M}}])যেন\s+(?<x>{WI})"),
        // the name of an animal is not the person in it: a "tailor bird" is no tailor, a "king cobra" no king
        Fig(@"\b(?<x>tailor|weaver|secretary|butcher|king|queen|widow|monk|friar|hermit|soldier)\s+(?=(?:birds?|cobras?|vultures?|crabs?|ants?|bees?|fish|fishes|parrots?|penguins?)\b)"),
        // what somebody only THINKS they are is nobody else: "নিজেকে ভাবত বনের সবচেয়ে বড় রাজা", "নিজেকে বনের রাজা ভাবে",
        // "thought himself the king of the forest", "खुद को राजा समझता था" bring no king into the story (2026-11-30: a
        // cat who calls himself a king put a man in a royal robe into a story of a bird and a cat)
        Fig($@"(?<=(?<![\p{{L}}\p{{M}}])নিজেকে\s+(?:{WI}\s+){{0,6}})(?<x>{WI})(?=\s+(?:ভাব|মনে\s+কর))"),
        Fig($@"(?<=(?<![\p{{L}}\p{{M}}])নিজেকে\s+(?:ভাব{WI}|মনে\s+কর{WI})\s+(?:{WI}\s+){{0,6}})(?<x>{WI})(?=\s*(?:[।!?,;]|$))"),
        Fig($@"(?<=(?:खुद|स्वयं|अपने\s+आप)\s+को\s+(?:{WI}\s+){{0,6}})(?<x>{WI})(?=\s+(?:समझ|मान))"),
        Fig($@"\b(?:think|thinks|thought|believe|believes|believed|consider|considers|considered|call|calls|called|fancied|imagined)\s+(?:himself|herself|itself|themselves)\s+(?:to\s+be\s+|as\s+)?(?:a|an|the)\s+(?:(?!of\b){W}\s+){{0,3}}(?<x>{W})"),
        // … "like a little cloud", "as big as a mountain", "as if a tiger …" - not the verb: "did not like the farmer"
        Fig($@"(?<!\b(?:i|we|they|you|he|she|who|to|not|never|would|did|do|does|don't|didn't|doesn't|people|children|all)\s)\b(?:like|as if|as though)\s+(?:a|an|the|some)\s+(?<x>{W}(?:\s+(?!of\b|in\b|on\b|at\b|and\b|who\b|that\b){W}){{0,2}})"),
        Fig($@"\bas\s+(?!soon\b|long\b|well\b|far\b|much\b|many\b){W}\s+as\s+(?:a|an|the)\s+(?<x>{W})"),
        // a heap is not a mountain: "চিনেবাদামের পাহাড়", "mountains of peanuts", "किताबों का पहाड़"
        Fig(@"(?<=[\p{L}\p{M}](?:ের|র)\s+)(?<x>পাহা(?:\u09DC|\u09A1\u09BC)|পর্বত)(?![\p{L}\p{M}])"),
        Fig(@"\b(?<x>mountains?|hills?|sea|ocean|river|forest)\s+of\s+(?!the\b)"),
        Fig(@"(?<=\s(?:का|के|की)\s+)(?<x>पहाड़|अंबार)(?![\p{L}\p{M}])"),
        // a name is not the animal or thing in it: "বেঙ্গালুরুর মহিষ মন্দির" (the Bull Temple of a town) - only after
        // a word in the "of" form; "রাজা মন্দিরে গেলেন" is a king going to a temple
        Fig($@"(?<=[\p{{L}}\p{{M}}](?:ের|র)\s+)(?<x>{WI})\s+(?=মন্দির)"),
        Fig($@"(?<=\s(?:का|के|की)\s+)(?<x>{WI})\s+(?=मंदिर)"),
        // weather does not fall down or come walking: "শীত পড়েনি", "সন্ধ্যা নামল", "night fell", "ठंड पड़ी"
        Fig(@"(?<=(?:শীত|ঠান্ডা|ঠাণ্ডা|গরম|বৃষ্টি|বরফ|শিশির|কুয়াশা|রোদ|সন্ধ্যা|সন্ধে|রাত|অন্ধকার|আঁধার)\s+(?:\S+\s+)?)(?<x>প(?:\u09DC|\u09A1\u09BC)[\p{L}\p{M}]*|নামল[\p{L}\p{M}]*|নামে|নেমে[\p{L}\p{M}]*)"),
        Fig(@"(?<=\b(?:night|evening|darkness|dusk|rain|snow|cold|winter|silence|dew|fog|mist)\s+(?:had\s+|has\s+|was\s+)?)(?<x>fell|fallen|falling|came|comes|crept|set in)\b"),
        Fig(@"(?<=(?:ठंड|सर्दी|गर्मी|बारिश|बर्फ|ओस|रात|शाम|अँधेरा|अंधेरा)\s+)(?<x>पड़[\p{L}\p{M}]*|गिरी|गिरा|गिरने|गिर\s+गई|गिर\s+गया|आ गई|आ गया|हो गई)(?![\p{L}\p{M}])"),
    };
    // (Latin names: both words written with a capital - "Tiger Hill", "Elephant Gate", "Bull Temple Road")
    private static readonly Regex NamedPlaceEn = new(@"\b(?<x>[A-Z][a-z]+)\s+(?=(?:Temple|Gate|Hill|Road|Street|Lane|Bazaar|Chowk|Nagar)\b)", RegexOptions.Compiled);
    // "মিষ্টি" is "sweet" far more often than "sweets": the thing only when it is eaten, bought, made, given
    private static readonly Regex SweetWord = Fig(@"(?<![\p{L}\p{M}])(?<x>মিষ্টি|मीठा|मीठी|मीठे|sweet)(?![\p{L}\p{M}])");
    private static readonly Regex SweetsAreMeant = Fig(
        @"(?<![\p{L}\p{M}])(?:খাই|খাও|খায়|খায়|খাব|খাচ্ছ|খাওয়া|খেল(?![\p{L}\p{M}]|া|ছ|ত)|খেলাম|খেয়ে|খেতে|কিনল|কিনে|কিনতে|কিনব|কিনলাম|বানাল|বানানো|বানায়|হাঁড়ি|থালা|দোকান|বিলি|खाई|खाया|खाने|खाते|खरीद|दुकान|थाली)" +
        @"|\b(?:ate|eat|eats|eating|bought|buy|box of|plate of|shop)\b");

    /// <summary>The text with what is only a comparison, a measure, a name or weather blanked (same length: positions stay).</summary>
    internal static string Literal(string? text)
    {
        if (string.IsNullOrEmpty(text)) return text ?? "";
        var t = text;
        static string Blank(Match m)
        {
            var g = m.Groups["x"];
            return m.Value[..(g.Index - m.Index)] + new string(' ', g.Length) + m.Value[(g.Index - m.Index + g.Length)..];
        }
        foreach (var rx in Figures) t = rx.Replace(t, Blank);
        t = NamedPlaceEn.Replace(t, Blank);
        if (!SweetsAreMeant.IsMatch(t)) t = SweetWord.Replace(t, Blank);
        foreach (var rx in Senses) t = rx.Replace(t, Blank);
        return t;
    }

    // One spelling, two meanings - the words round it say which (the other meaning is blanked):
    private static readonly Regex[] Senses =
    {
        // "খেতে দেন / বসল / চাই / পারে / ভালো লাগে" is "to eat" - the field is "ধানের খেতে", "খেতে কাজ করে"
        Fig(@"(?<![\p{L}\p{M}])(?<!(?:ের|র)\s)(?<x>খেতে)(?=\s+(?:দে|দি|দা|বস|চা|পার|লাগ|ডাক|হবে|হল|ভালো|শুরু|থাক|ইচ্ছ|পেল|পাই|পাব|ভালবাস|ভালোবাস))"),
        // "রাগ" sung, played, learnt or named is a raga of music - nobody is angry
        Fig(@"(?<![\p{L}\p{M}])(?<x>রাগ)(?=(?:টি|টা|টির|ের|গুলি|গুলো)?\s+(?:গে|গাই|গাও|গান|বাজ|শিখ|শোন|শুন))"),
        Fig(@"(?<=(?:নামক|নামের|মল্হার|মল্লার|ভৈরবী|ইমন|মালকোষ|সঙ্গীতের|সংগীতের)\s+)(?<x>রাগ)"),
        Fig(@"(?<![\p{L}\p{M}])(?<x>राग)(?=\s+(?:गा|बजा|सुन|सीख|मल्हार|भैरवी|यमन))"),
    };

    private static readonly Regex SeesRx = Fig(
        @"(?<![\p{L}\p{M}])(?:দেখলাম|দেখল|দেখলেন|দেখি|দেখছি|দেখছিল|দেখছিলাম|দেখতে|দেখেছি|দেখে|শুনলাম|শুনল|শুনতে|देखा|देखी|देखे|देख रह|देखने|देखता|देखती|सुना|सुनी)" +
        @"|\b(?:saw|watched|watching|watch|watches|looked at|heard|listened to)\b");

    /// <summary>
    /// "আমি ময়ূরের নাচ দেখলাম", "we watched the monkey's dance", "मैंने मोर का नाच देखा": the movement is SEEN - it is the
    /// owner's (the peacock dances), not the watcher's. True when the movement word stands right after an owner form
    /// and the sentence has a word of seeing or hearing.
    /// </summary>
    internal static bool SeenNotDone(string bare, string action)
    {
        if (!SeesRx.IsMatch(bare)) return false;
        int at = ActionWordAt(bare, action);
        if (at <= 0) return false;
        var before = TokenRx.Matches(bare[..at]).Select(m => m.Value).ToList();
        if (before.Count == 0) return false;
        var last = before[^1];
        if (last is "का" or "की" or "के" || last.Equals("s", StringComparison.OrdinalIgnoreCase) && bare[..at].TrimEnd().EndsWith("s")) return true;
        if (last.EndsWith("'s", StringComparison.OrdinalIgnoreCase) || last.EndsWith("’s", StringComparison.OrdinalIgnoreCase)) return true;
        return last.Length >= 3 && last.Any(c => c is >= 'ঀ' and <= '৿') && (last.EndsWith("ের") || last.EndsWith("দের") || last.EndsWith("র") && !last.EndsWith("আর"));
    }

    private static readonly HashSet<string> WherePreps = new(StringComparer.OrdinalIgnoreCase)
        { "on", "in", "under", "near", "by", "at", "to", "beside", "behind", "into", "onto", "over", "from", "with", "of" };

    /// <summary>
    /// "গাছের উপর অনেক পাখি বসে আছে", "the birds were sitting on the tree", "पेड़ पर चिड़िया बैठी थी": the THING named right
    /// before the movement is the one that does it - not the person the story happens to be following. (The father
    /// sat on the ground through a whole scene because birds sat on a tree.) Only a thing that stands there as the
    /// doer counts: "গাছের নিচে বসল", "sat under the tree", "पेड़ के नीचे बैठा" name where, not who.
    /// </summary>
    private static readonly Regex LooksRx = Fig(@"(?<![\p{L}\p{M}])(?:লাগবে|লাগে|লাগছে|লাগছিল|লাগল|দেখাচ্ছে|দেখাবে|দেখাচ্ছিল)(?![\p{L}\p{M}])");

    internal static bool ThingDoesIt(string bare, string action)
    {
        var toks = TokenRx.Matches(Literal(bare)).Select(m => m.Value).ToList();
        for (int i = 1; i < toks.Count; i++)
        {
            if (ActionOf(toks[i]) != action) continue;
            for (int k = i - 1; k >= Math.Max(0, i - (LooksRx.IsMatch(bare) ? 6 : 3)); k--)
            {
                var w = toks[k];
                bool ascii = w.All(c => c < 128);
                if (ascii && WherePreps.Contains(w)) break;
                if (PropsOf(w).Count == 0 && KeywordDetector.Character(w) is null && !Roles.Any(r => r.Animal && r.Words.Contains(w, StringComparer.OrdinalIgnoreCase))) continue;
                if (KeywordDetector.Character(w) is not null) break;                       // a person word: theirs after all
                if (!ascii)
                {
                    // (in the "of / in / on / to" form it is a place or an owner, not the doer)
                    // ("গাছপালাগুলোকে … খুশী লাগবে দেখতে": the trees LOOK happy - the feeling is the thing's, nobody rejoices)
                    if (w.EndsWith("কে") && LooksRx.IsMatch(bare)) return true;
                    if (w.EndsWith("ের") || w.EndsWith("তে") || w.EndsWith("ে") || w.EndsWith("য়") || w.EndsWith("য়") || w.EndsWith("কে")) break;
                    var next = k + 1 < toks.Count ? toks[k + 1] : "";
                    if (next is "के" or "में" or "पर" or "से" or "को" or "का" or "की") break;
                }
                return true;
            }
        }
        // (the feeling told in two words - "হাসি খুশি" - or by a word the lists know only inside a phrase: something
        // that "looks" so, named in its object form with no person in the sentence, is still the thing)
        if (LooksRx.IsMatch(bare) && action is "celebrate" or "laugh" or "cry" or "angry" or "scared")
            return toks.Any(w => w.EndsWith("কে") && w.Length > 3 && KeywordDetector.Character(w) is null && PropsOf(w).Count > 0);
        return false;
    }

    /// <summary>One moment of a sentence: its words, and what the director decided for them.</summary>
    internal sealed record Beat(string Text, string? Place, string? Scenario, string? Action, bool Wakes, List<string> Needs, string? Why, bool WayHome = false, bool Here = false);

    internal sealed class Director
    {
        private static Regex Rx(string p) => new(p, RegexOptions.IgnoreCase | RegexOptions.CultureInvariant | RegexOptions.Compiled);

        // ---- going home (still on the way) / being home (arrived, inside)
        // (told as done - "walked home", "বাড়ি ফিরল", "घर लौटा". Somebody who "is coming home" - seen or heard from
        // where the story is - moves nobody: "মাঠ থেকে বাড়ি ফিরছেন", "was walking home")
        private static readonly Regex GoingHome = Rx(
            @"(?<!\b(?:was|were|is|are|be|been)\s)\b(?:walked|went|ran|hurried|returned|came|set off|started|headed|rode|trudged|rushed)\s+(?:back\s+)?(?:for\s+|towards?\s+)?(?:his\s+|her\s+|their\s+|the\s+)?home\b" +
            @"|(?:বাড়ি|বাড়ির দিকে|বাড়ির পথে|ঘরের দিকে)\s+(?:ফিরল|ফিরলেন|ফিরলো|ফিরে গেল|ফিরে চলল|চলল|চললেন|চলে গেল|রওনা (?:হল|দিল)|গেল|গেলেন)" +
            @"|घर\s+(?:लौटा|लौटी|लौटे|लौट गय|लौट गई|लौट आय|लौट आई|वापस (?:गया|गई|आया|आई|चला|चली)|चला गया|चली गई|चल दिय|चल दी|चल पड़|की ओर चल|की तरफ चल|के लिए निकल)");
        private static readonly Regex AtHomeNow = Rx(
            // ("went in" only as the end of what is said - not "came in the morning", "went in search of his cow")
            @"\b(?:went|came|stepped|walked|got|ran)\s+(?:inside|indoors|in(?=\s*(?:[,.;!?]|$)|\s+(?:and|then)\b))|\b(?:reached|got|arrived|came back)\s+home\b|\barrived at (?:his|her|their|the) (?:home|house|hut)\b" +
            @"|\b(?:entered|into|inside)\s+(?:the|his|her|their|a)\s+(?:little\s+|small\s+|old\s+|own\s+)?(?:house|hut|home|room|cottage)\b" +
            // ("ভিতরে ঢুকল" = into the house only when no other place stands before it: "মন্দিরের ভিতরে ঢুকল" is the temple)
            @"|(?:ঘরে|ঘরের ভিতরে|ঘরের ভেতরে|বাড়িতে|বাড়ি|(?<!(?:ের|র)\s)ভিতরে|(?<!(?:ের|র)\s)ভেতরে)\s*(?:ঢুক|পৌঁছ|এসে|ফিরে এ)|বাড়ি ফিরে\s" +
            @"|घर\s+(?:पहुँच|पहुंच|आ गय|आ गई|आकर|में घुस|के अंदर)|अंदर\s+(?:गया|गई|गए|आया|आई|चला|चली)");
        private static readonly Regex Outside = Rx(
            @"\b(?:went|came|stepped|ran|walked|got|rushed)\s+(?:out|outside|outdoors)\b|\b(?:left|out of)\s+(?:the|his|her|their)\s+(?:house|hut|home|room)\b" +
            @"|(?:বাইরে|ঘর থেকে|বাড়ি থেকে)\s*(?:এল|এসে|গেল|বেরি|বের হ|চলে)|ঘর ছেড়ে|बाहर\s+(?:आया|आई|गया|गई|निकल)|घर से निकल");

        // ---- the scenarios: what is done → where it is usually done, and what it needs there
        private static readonly Regex Sleeps = Rx(
            @"\b(?:slept|asleep|sleeping|sleeps|went to sleep|go to sleep|went to bed|dozed off|lay down to (?:sleep|rest))\b" +
            @"|ঘুমিয়ে|ঘুমোতে|ঘুমাতে|ঘুমোল|ঘুমাল|শুয়ে পড়|ঘুমে ঢলে|सो गय|सो गई|सो गए|सोने चल|सोने लग|सो रह|नींद आ गई|नींद में");
        private static readonly Regex Denies = Rx(@"\b(?:not|never|no)\b|n't\b|n’t\b|(?<![\p{L}\p{M}])(?:না|নয়|নয়|নেই|নি)(?![\p{L}\p{M}])|[\p{L}\p{M}]{2,}(?:েনি|য়নি|য়নি)(?![\p{L}\p{M}])|नहीं|ना सक|(?<![\p{L}\p{M}])(?:न|मत)(?![\p{L}\p{M}])");
        // "got up", "উঠল", "उठा" alone: waking only when it is the first thing told of somebody ("রাজু উঠে মুখ ধুল") - not
        // "একটা কুকুর চেঁচিয়ে উঠল" (cried out), "গাছে উঠল" (climbed), "লাঠি उठा ली" (picked up)
        private static readonly Regex GetsUp = Rx(@"^\W*(?:[\p{L}\p{M}'’]+\s+){0,2}(?:got up|gets up|sat up|উঠে|উঠল|উঠলেন|उठा|उठी|उठे|उठकर)(?![\p{L}\p{M}])(?!\s+(?:ली|लिया|লাগ))");
        // 🛏 GOING to bed (2026-11-21): these words always mean the bed at home - by day too ("দুপুরে ঘুমোতে গেল");
        // a bare "fell asleep" out of doors by day stays where it is (lying on a mat), as under the woodcutter's tree
        private static readonly Regex GoesToBed = Rx(
            @"\b(?:went to (?:bed|sleep)|go(?:es)? to (?:bed|sleep)|going to (?:bed|sleep)|got into bed|lay down (?:in|on) (?:the |his |her )?bed|in (?:his|her|the) bed)\b" +
            @"|ঘুমোতে গেল|ঘুমাতে গেল|ঘুমোতে যায়|ঘুমাতে যায়|ঘুমোতে চলল|শুতে গেল|শুতে যায়|বিছানায়|বিছানাতে|খাটে শুয়ে|" +
            @"सोने चला|सोने चली|सोने चले|सोने गया|सोने गई|सोने जा|बिस्तर|पलंग पर|खाट पर");
        private static readonly Regex SleepsOnTheSpot = Rx(
            @"\b(?:under|beneath|beside|on the (?:ground|grass|sand|road|floor|bench|boat|bank)|by the (?:road|river|fire)|in the (?:shade|field|forest|jungle|cart|boat))\b" +
            @"|গাছের (?:নিচে|তলায়)|মাটিতে|পথের ধারে|ছায়ায়|নৌকায়|पेड़ के नीचे|ज़मीन पर|जमीन पर|छाया में|नाव में");
        private static readonly Regex WakesUp = Rx(
            @"\b(?:woke|awoke|wakes up|woken|got out of bed|rose from (?:his|her|the) bed|opened (?:his|her) eyes)\b" +
            @"|ঘুম ভাঙ|জেগে উঠ|জাগল|ঘুম থেকে উঠ|উঠে পড়|বিছানা ছেড়ে|नींद खुल|जाग गय|जाग गई|जागा|जागी|उठ बैठ|बिस्तर छोड़");
        /// <summary>"the sun went down", "days went by", "the news ran through the village": nobody walks or runs.</summary>
        // (how LONG is not WHO: "তারা অনেক দিন ধরে দৌড়াল", "कई दिन तक दौड़े", "for days they ran" - the day does not run, they do)
        internal static readonly Regex NobodyGoes = Rx(
            @"\b(?:sun|moon|day|days|night|nights|time|years?|months?|weeks?|wind|rain|river|water|news|word|light|fire|price|road|path|smell|scent|aroma|sound|noise|clouds?|smoke|waves?)\s+(?!(?:they|he|she|we|i|the|a|an|his|her)\s)(?:\w+\s+)?(?:went|goes|ran|runs|came|comes|passed|rushed|drifted|floated|wafted|was going|was running|was coming)\b" +
            @"|(?:सूरज|दिन|रात|समय|साल|हवा|खबर|नदी|गंध|खुशबू|महक|आवाज़|आवाज|बादल|पानी|धुआँ|धुआं)\s+(?!(?:तक|से|बाद|भर)\s)(?:\S+\s+)?(?:चला|चली|चले|गया|गई|गए|बीत|डूब|ढल|दौड़|आई|आया|आ रह|फैल)" +
            // ("রান্নাঘর থেকে বড়া ভাজার গন্ধ ছুটে আসছে": the smell comes running - nobody runs)
            @"|(?:সূর্য|দিন|রাত|সম[য়য]়?|বছর|হাও[য়য]়?া|খবর|নদী|গন্ধ|সুবাস|শব্দ|আও[য়য]়?াজ|বাতাস|মেঘ|জল|বৃষ্টি|আলো|ঢেউ|ধোঁ[য়য]়?া)\s+(?!(?:ধরে|থেকে|পরে|পর)\s)(?:\S+\s+)?(?:চলে|গেল|কেটে|ডুবে|ব[য়য]়?ে|ছুটে|ভেসে|আসছ|এল|এসে|দৌ)");
        // ---- 📖 reading / studying (2026-11-23, the user: "the words say reading - he sits on a road and reads, the books
        // lie on the road … it must observe every word and think where what is done"). A book is read sitting down, at
        // home (by the lamp at night) - or where the words say: at school, under the tree, on the verandah. It is never
        // read out on a road, in a field or a market only because the story happened to be there a sentence ago.
        private const string Ra = @"(?:\u09DC|\u09A1\u09BC)";      // ড় (both ways it is typed)
        private const string Ya = @"(?:\u09DF|\u09AF\u09BC)";      // য়
        private const string Dha = @"(?:\u095D|\u0922\u093C)";     // ढ़
        internal static readonly Regex Reads = Rx(
            @"\b(?:reading|studying|reads? (?:a|an|the|his|her|their|that|some) (?:\w+ )?(?:books?|letter|newspaper|paper|story|scripture|lessons?)|(?:did|doing) (?:his|her|their) (?:homework|lessons)|sat (?:down )?to (?:read|study))\b" +
            $@"|(?:বই|বইটা|বইটি|বইখানা|চিঠি|চিঠিটা|কাগজ|পুঁথি|পাঠ)\s+(?:\S+\s+)?প{Ra}|প{Ra}তে (?:বস|লাগ)|প{Ra}াশোনা কর|প{Ra}াশুনা কর|লেখাপ{Ra}া কর|প{Ra}া মুখস্থ" +
            $@"|(?:किताब|किताबें|पुस्तक|चिट्ठी|अख़?बार|पाठ)\s+(?:\S+\s+)?प{Dha}|प{Dha} रह|प{Dha}ने (?:बैठ|लग)|प{Dha}ाई कर");
        private static readonly HashSet<string> NoPlaceToRead = new(StringComparer.OrdinalIgnoreCase)
            { "road", "city", "oldtown", "station", "haat", "field", "river", "forest", "jungle", "mountain", "sea", "beach", "haunted" };

        // (Unfit: the places where this is NOT done - only from one of them does the story move to Place; anywhere
        // else it stays where it is. null = the older rule: it is done at Place, or indoors where they are.)
        private static readonly string[] Streets = { "road", "city", "oldtown", "station" };
        private static readonly string[] OpenLand = { "road", "city", "oldtown", "station", "haat", "field", "forest", "jungle", "mountain", "sky" };
        private static readonly (string Id, Regex Words, string Place, string? Needs, string Why, string[]? Unfit)[] Scenarios =
        {
            // (the kitchen is part of the house - also when something only comes FROM it: "রান্নাঘর থেকে গন্ধ আসছে")
            ("kitchen", Rx(@"রান্নাঘর|রসুইঘর|হেঁশেল|\bkitchen\b|रसोई"), "room", "stove", "the kitchen is in the house: they are at home", null),
            ("meal", Rx(@"খেতে (?:দেন|দিল|দিলেন|দিচ্ছ|বস)|খাবার (?:দিল|দিলেন|বাড়)|পরিবেশন|\b(?:served|laid the table|sat down to eat|gave (?:us|him|her|them) .{0,20}to (?:eat|drink))\b|खाने को दिय|परोस|खाना लगाय"),
                "room", null, "a meal is given at home", null),
            ("cook", Rx(@"\b(?:cooked|cooking|cooks|was making (?:rice|food|roti|dinner|supper)|lit the (?:stove|chulha))\b|রান্না কর|রাঁধ|রান্না চাপ|উনুন ধরা|खाना बना|खाना पका|रोटी बना|रोटियाँ बना|चूल्हा जला"),
                "room", "stove", "cooking is done at the stove at home", null),
            ("bathe", Rx(@"\b(?:bathed|bathing|took a bath|taking a bath|went for a bath|went to bathe)\b|স্নান কর|স্নান সের|নাইতে|ডুব দিল|नहाने|नहा रह|स्नान कर"),
                "river", null, "in a village one bathes at the river", null),
            ("fish", Rx(@"\b(?:fishing|caught (?:a |some |many )?fish|cast (?:his|her|the) net|threw (?:his|the) net)\b|মাছ ধর|জাল ফেল|मछली पकड़|जाल डाल|जाल फेंक"),
                "river", null, "fish are caught at the river", null),
            ("plough", Rx(@"\b(?:plough(?:ed|ing|s)?|plow(?:ed|ing|s)?|harvest(?:ed|ing)|reap(?:ed|ing)|sow(?:ed|ing)|tilling|tilled)\b|লাঙল|হাল চষ|চাষ কর|ধান কাট|ধান রো|हल चला|जुताई|फसल काट|बुवाई|खेत जोत"),
                "field", null, "ploughing and harvesting are done in the field", null),
            // 🧭 2026-11-23: more of everyday life - each moves the story only away from a place where it cannot be done
            ("eat", Rx(@"\b(?:ate|eating|eats) (?:his|her|their|the|some|a) (?:rice|meal|dinner|lunch|supper|food|breakfast)\b|\bhad (?:his|her|their) (?:dinner|lunch|supper|breakfast|meal)\b" +
                    $@"|ভাত খে|ভাত খা|খাও{Ya}া দাও{Ya}া|खाना खा|भोजन कर|रोटी खा"),
                "room", null, "a meal is eaten sitting down at home - not out on the road", Streets),
            ("worship", Rx(@"\b(?:worshipped|worshipping|offered (?:puja|prayers)|performed (?:the )?puja)\b|পুজো দি|পূজা দি|পুজো কর|পূজা কর|আরতি|पूजा कर|पूजा की|आरती"),
                "temple", null, "worship is offered at the temple", new[] { "road", "city", "oldtown", "station", "haat", "field", "sky" }),
            ("market", Rx(@"\b(?:bought|buying|buys|selling|sells|bargained|bargaining)\b|কিনল|কিনলেন|কিনতে গেল|কিনছ|বিক্রি কর|বেচতে|बेच रह|बेचने|खरीदा|खरीदी|खरीदने|खरीद रह"),
                "haat", null, "buying and selling are done at the market", new[] { "road", "field", "river", "forest", "jungle", "mountain", "sky" }),
            ("teach", Rx($@"\b(?:taught|teaching|teaches) (?:the |his |her )?(?:children|class|pupils|students|boys|girls)\b|ক্লাস নিচ্ছ|ক্লাস নিলেন|প{Ra}াচ্ছ|प{Dha}ा रह|कक्षा ले"),
                "school", null, "lessons are given at the school", OpenLand),
            ("washing", Rx($@"\b(?:washing|washed) (?:the |his |her |their )?(?:clothes|dishes|pots|utensils)\b|কাপ{Ra} কাচ|বাসন মাজ|कपड़े धो|बर्तन मांज|बर्तन धो"),
                "river", null, "clothes and pots are washed at the river ghat", OpenLand),
            ("swim", Rx(@"\b(?:swam|swimming|swims)\b|সাঁতার|तैर रह|तैरने|तैरा|तैरी"),
                "river", null, "swimming is done in the river", new[] { "village", "forestvillage", "road", "city", "oldtown", "station", "haat", "field", "forest", "jungle", "mountain", "sky", "school", "room", "temple", "palace" }),
            ("graze", Rx(@"\b(?:grazing|grazed|grazes)\b|চরাতে|চরাচ্ছ|ঘাস খাচ্ছ|चरा रह|चराने|चर रह"),
                "field", null, "cattle graze in the field", new[] { "road", "city", "oldtown", "station", "haat", "room", "school", "temple", "palace" }),
            ("water", Rx(@"\b(?:fetch(?:ed|ing)? water|drew water|drawing water|filled (?:her|his|the) (?:pot|pitcher|bucket))\b|জল আনতে|জল ভর|জল তুল|पानी भर|पानी लेने"),
                "river", null, "water is fetched from the river", new[] { "road", "city", "oldtown", "station", "haat", "field", "forest", "jungle", "mountain", "sky", "school", "room", "temple", "palace" }),
        };

        // ---- "somebody IS / GOES there": the words in front of a place (English), the endings and words after it (Bengali, Hindi)
        private static readonly Regex LocatedEn = Rx(
            @"\b(?<how>in|into|inside|at|on|onto|by|near|beside|across|through|to|towards?|reached|entered|outside|along)\s+(?<what>(?:[\p{L}'-]+\s+){0,3}[\p{L}'-]+)");
        private static readonly Regex MovesTo = Rx(@"^(?:to|into|towards?|reached|entered|onto)$");
        private static readonly Regex BnAfter = Rx(@"^(?:গেল|গেলেন|গিয়ে|যায়|পৌঁছ|ঢুক|এল|এলেন|এসে|চলল|হাজির|দিকে|ধারে|পাড়ে)");
        private static readonly Regex BnAbout = Rx(@"^(?:ধারে|পাশে|কাছে|মধ্যে|মাঝে|মাঝখানে|ভিতরে|ভেতরে|সামনে|পিছনে|পেছনে|পাড়ে|পাড়ে|তীরে|কিনারে|ওপারে|দিকে|পথে)$");
        private static readonly Regex HiAfter =Rx(@"^(?:में|पर|पहुँच|पहुंच|गया|गई|गए|आया|आई|आए|चला|चली|जाकर|की|के)$|^(?:पहुँच|पहुंच)");
        private static readonly Regex Clauses = Rx(@"(?<=[,;—–])\s+|\s+(?=(?:and then|and|then|where|until|और|फिर|तब|এবং|তারপর|আর)\s)");

        /// <summary>"he", "she", "সে", "वह" at the head of a sentence: its doer is the one the story is following.</summary>
        internal static readonly HashSet<string> SubjectWords = new(StringComparer.OrdinalIgnoreCase)
            { "he", "she", "they", "সে", "তিনি", "তারা", "ও", "वह", "वो", "वे" };

        private static readonly HashSet<string> Indoors =new(StringComparer.OrdinalIgnoreCase) { "room", "school", "palace", "abandoned", "eatinghouse", "boatcabin" };

        private string? _place;          // where the story is now
        private string? _outdoor;        // the last open-air place (stepping out of the house leads back to it)
        private bool _homeward;          // somebody is on the way home: what is told next plays at home
        private string _time = "day";
        private string _whole = "";      // the whole sentence the part being decided belongs to
        private bool _placedHere;        // … and whether a part of it has already said where it is

        /// <summary>The moments of one sentence. <paramref name="place"/>: where the scene is that it would join.</summary>
        public List<Beat> Cut(string sentence, string place, string time, bool known = true)
        {
            if (_place is not null && _place != place) _homeward = false;      // (the story reader moved the scene itself)
            _place = place;
            _time = time;
            _whole = sentence;
            _placedHere = false;
            if (known && !Indoors.Contains(place)) _outdoor = place;      // (a place the story has really been at)
            // a sentence with speech in it stays whole: what is said is one moment
            if (QuoteRx.IsMatch(sentence)) return new() { Decide(sentence, QuoteRx.Replace(sentence, " ")) };
            var parts = Clauses.Split(sentence).Select(p => p.Trim()).Where(p => p.Length > 0).ToList();
            if (parts.Count < 2) return new() { Decide(sentence, sentence) };

            // each part of the sentence in its turn; then the parts that play at the same place are put together again.
            // A part is its own moment when it says where it is (a place, being home) or is the way home.
            var beats = new List<(Beat B, bool Anchor)>();
            foreach (var p in parts)
            {
                bool wasHomeward = _homeward;
                var b = Decide(p, p);
                beats.Add((b, b.Place is not null || (_homeward && !wasHomeward)));
            }
            var groups = new List<List<Beat>>();
            string? at = place;
            foreach (var (b, anchor) in beats)
            {
                bool moves = b.Place is not null && b.Place != at;
                bool leaves = anchor && b.Place is null;                              // the way home
                bool afterWay = groups.Count > 0 && groups[^1].Any(x => x.WayHome) && b.Place is not null;
                if (groups.Count == 0 || moves || afterWay || (leaves && groups[^1].Any(x => x.Place is not null)))
                    groups.Add(new List<Beat>());
                groups[^1].Add(b);
                if (b.Place is not null) at = b.Place;
            }
            // (a part with no place of its own in front of the first placed one belongs to it: "He took his ball | and
            // went to the field" is one moment - unless it is the way home)
            if (groups.Count > 1 && groups[0].All(x => x.Place is null && !x.Here && !x.WayHome))
            {
                groups[1].InsertRange(0, groups[0]);
                groups.RemoveAt(0);
            }
            // (a moment of one or two words is not a picture of its own: it goes with what follows, else with what was)
            for (int i = 0; i < groups.Count && groups.Count > 1; i++)
                if (groups[i].Sum(x => TokenRx.Matches(x.Text).Count) < 2)
                {
                    if (i + 1 < groups.Count) groups[i + 1].InsertRange(0, groups[i]); else groups[i - 1].AddRange(groups[i]);
                    groups.RemoveAt(i--);
                }
            return groups.Select(g => new Beat(
                string.Join(" ", g.Select(x => x.Text)),
                g.Select(x => x.Place).FirstOrDefault(x => x is not null),
                g.Select(x => x.Scenario).FirstOrDefault(x => x is not null),
                g.Any(x => x.Action == "sleep") ? "sleep" : g.Select(x => x.Action).FirstOrDefault(x => x is not null),
                g.Any(x => x.Wakes),
                g.SelectMany(x => x.Needs).Distinct().ToList(),
                g.Select(x => x.Why).FirstOrDefault(x => x is not null),
                g.Any(x => x.WayHome) && g.All(x => x.Place is null), g.Any(x => x.Here))).ToList();
        }

        /// <summary>What one part of a sentence means for the picture. <paramref name="told"/>: its words without what is spoken in quotes.</summary>
        private Beat Decide(string text, string told)
        {
            var needs = new List<string>();
            string? place = null, scenario = null, action = null, why = null;
            bool inside = _place is not null && Indoors.Contains(_place);
            var (said, movedThere) = PlaceHere(told);
            // (what the words deny did not happen: "never returned home", "did not go to the school", "সে স্কুলে গেল না")
            bool denied = Denies.IsMatch(told);
            if (denied && movedThere) said = null;
            bool going = !denied && GoingHome.IsMatch(told), home = !denied && AtHomeNow.IsMatch(told);
            bool wakes = !denied && (WakesUp.IsMatch(told) || GetsUp.IsMatch(told));
            bool sleeps = Sleeps.IsMatch(told) && !Denies.IsMatch(told), way = false;
            bool reads = !sleeps && !denied && Reads.IsMatch(Literal(told));
            // (where it is done may stand in another part of the same sentence: "He sat under a tree by the road, |
            // reading a book.", "মাঠে বসে, | সে বই পড়ছিল")
            bool onTheSpot = _placedHere || said is not null || SleepsOnTheSpot.IsMatch(_whole.Length > 0 ? _whole : told);
            if (said is not null) _placedHere = true;

            if (inside && Outside.IsMatch(told))
            {
                place = said is not null && !Indoors.Contains(said) ? said : _outdoor ?? "village";
                why = "they step out of the house";
            }
            else if (said is not null)
            {
                place = said;
                if (movedThere && said != _place) action = "enter";
            }
            else if (home)
            {
                place = "room";
                why = "they have come home and are inside";
                if (_place != "room") action = "enter";
            }
            if (sleeps)
            {
                scenario = "sleep";
                action = "sleep";
                string at = place ?? _place ?? "village";
                if (place is null && !inside && !SleepsOnTheSpot.IsMatch(told)
                    && (_homeward || _time is "night" or "spooky" || KeywordDetector.Time(told) == "night" || PropsOf(told).Contains("bed")
                        || GoesToBed.IsMatch(told)))
                {
                    place = at = "room";
                    why = "sleeping is done at home, in bed" + (_homeward ? " (they were on the way home)" : GoesToBed.IsMatch(told) ? " (they go to bed)" : " (it is night)");
                }
                if (Indoors.Contains(at) && at is "room" or "abandoned" or "palace") needs.Add("bed");
            }
            else if (reads)
            {
                // 📖 the book is in the reader's hands, and the reader sits where one sits down with a book
                scenario = "read";
                action ??= "read";                          // ("went to the school and studied": first he comes in)
                string at = place ?? _place ?? "village";
                if (place is null && !inside && NoPlaceToRead.Contains(at) && !onTheSpot)
                {
                    place = at = "room";
                    why = "a book is read sitting down at home - not out where the story was a moment ago";
                }
                if (at == "room" && (_time is "night" or "spooky" or "evening" || KeywordDetector.Time(told) == "night")) needs.Add("lamp");
            }
            else if (place is null && !going)
            {
                foreach (var sc in Scenarios)
                {
                    if (!sc.Words.IsMatch(told) || Denies.IsMatch(told)) continue;
                    scenario = sc.Id;
                    if (sc.Unfit is not null)
                    {
                        // (done wherever it can be done: the story moves only from a place where it cannot)
                        if (_place is not null && sc.Unfit.Contains(_place) && !onTheSpot)
                        {
                            place = sc.Place;
                            why = sc.Why;
                        }
                    }
                    // (cooking where they are when that is indoors; else at home. The others: at their own place.)
                    else if (!(sc.Place == "room" && inside) && sc.Place != _place)
                    {
                        place = sc.Place;
                        why = sc.Why;
                    }
                    if (sc.Needs is not null) needs.Add(sc.Needs);
                    break;
                }
                // the way home was told: what comes next is at home
                if (place is null && scenario is null && _homeward && !inside)
                {
                    place = "room";
                    why = "they were on the way home: this is at home";
                }
            }
            if (going && place is null && !inside)
            {
                _homeward = true;
                way = true;                                  // (walking or running: the words say which)
            }
            bool here = place is not null;                  // (the words say where this is - also when the story is there already)
            if (place is not null)
            {
                if (place == _place) place = null;          // (already there)
                else
                {
                    _place = place;
                    if (!Indoors.Contains(place)) _outdoor = place;
                }
                if (!going) _homeward = false;
            }
            return new Beat(text, place, scenario, action, wakes, needs, why, way, here);
        }

        /// <summary>The place a text says somebody is at or goes to (not a place it only speaks of), and whether it is gone to.</summary>
        /// <summary>🚶 Somebody GOES to a place in these words ("সে বাসস্ট্যান্ডে গেল", "वह बाज़ार गया", "he went to the
        /// bus stop") - and is not denied doing so.</summary>
        internal static bool GoesSomewhere(string told)
        {
            try { return PlaceHere(told) is { Place: not null, MovedThere: true } && !Denies.IsMatch(told); }
            catch (Exception) { return false; }
        }

        private static (string? Place, bool MovedThere) PlaceHere(string told)
        {
            var text = ForPlace(Literal(told)).Text;                  // ("outside the house", "walking home" … are not the house)
            static string? Real(string? p) => p is null or "night" or "sky" or "image" or "plain" ? null : p;
            foreach (Match m in LocatedEn.Matches(text))
            {
                // the nearest words after "in / to / at …" that name a place ("to the old school", "in the paddy field")
                var words = m.Groups["what"].Value.Split(' ', StringSplitOptions.RemoveEmptyEntries);
                for (int n = 1; n <= words.Length; n++)
                    if (Real(PlaceIn(string.Join(" ", words.Take(n)))) is { } p)
                        return (p, MovesTo.IsMatch(m.Groups["how"].Value));
            }
            var tokens = TokenRx.Matches(text).Select(m => m.Value).ToList();
            for (int i = 0; i < tokens.Count; i++)
            {
                var w = tokens[i];
                if (w.All(c => c < 128)) continue;
                var next = i + 1 < tokens.Count ? tokens[i + 1] : "";
                bool bengali = w.Any(c => c is >= 'ঀ' and <= '৿');
                if (bengali)
                {
                    // "মাঠে", "স্কুলে", "নদীতে", "বাড়িতে" (in / to it) - not "গ্রামের" (of it); or the place and then "গেল / পৌঁছল / দিকে"
                    bool of = w.EndsWith("ের") || w.EndsWith("র");
                    bool located = !of && (w.EndsWith("ে") || w.EndsWith("তে") || w.EndsWith("য়") || w.EndsWith("য়"));
                    bool goes = BnAfter.IsMatch(next);
                    // ("নদীর ধারে", "বনের মধ্যে", "মন্দিরের ভিতরে": OF the place + where about it = at that place)
                    bool about = of && BnAbout.IsMatch(next);
                    if ((located || (goes && !of) || about) && Real(PlaceIn(w)) is { } p)
                        return (p, goes || (about && i + 2 < tokens.Count && BnAfter.IsMatch(tokens[i + 2])));
                }
                else if (HiAfter.IsMatch(next) && next is not ("की" or "के") && Real(PlaceIn(w)) is { } p)
                    return (p, next.StartsWith("पहुँच") || next.StartsWith("पहुंच") || next is "गया" or "गई" or "गए" or "जाकर");
            }
            return (null, false);
        }
    }
}
