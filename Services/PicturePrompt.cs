using System.Text.RegularExpressions;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// 🖼 Reads what the user wrote in a picture box ("Picture for this line" / "What should the picture show") as a
/// DIRECTION for the drawing - whether it is written as plain words ("evening, the old man sits on the left by the
/// well") or like a prompt for a picture AI ("wide shot, dark village at night, old man walking from the left, a
/// ghost behind the banyan tree, no other people, cinematic, 4k"). Word lists and patterns on this PC, no AI.
///   • the words that only ask for quality or a style ("cinematic", "4k", "unreal engine") are taken out, so they
///     are not mistaken for things to draw;
///   • "no …" / "without …" parts say what must NOT be in the picture;
///   • each part (between commas / full stops) can say where somebody or something is (left, right, middle, in
///     front, behind, far away) and how the camera looks (wide, whole body, waist up, close-up, …).
/// The planner (ScenePlanner) then draws what the box says instead of what it would have chosen from the lines.
/// </summary>
public static class PicturePrompt
{
    public sealed record Direction(string Positive, string Negative, IReadOnlyList<string> Clauses, bool NoPeople, bool NoObjects);

    private const RegexOptions Opt = RegexOptions.IgnoreCase | RegexOptions.CultureInvariant;

    // quality / style words of AI prompts: they say nothing about WHAT is in the picture
    private static readonly Regex Filler = new(
        @"--\w+(?:\s+[\w:./]+)?|\b(?:prompt|negative prompt)\s*:|\b(?:cinematic(?:\s+(?:lighting|shot|look|style))?|4k|8k|hd|uhd|full\s*hd|" +
        @"ultra[\s-]?(?:detailed|realistic|hd|sharp)|highly\s+detailed|hyper[\s-]?realistic|photo[\s-]?realistic|realistic|masterpiece|" +
        @"best\s+quality|high\s+quality|high\s+resolution|trending\s+on\s+\w+|octane\s+render|unreal\s+engine(?:\s+\d)?|sharp\s+focus|" +
        @"(?:dramatic|volumetric|soft|moody|studio)\s+lighting|depth\s+of\s+field|bokeh|" +
        @"2d\s+(?:animation|cartoon|art)(?:\s+style)?|(?:cartoon|anime|comic|flat|vector|pixar|ghibli|disney)\s+style|in\s+the\s+style\s+of\s+[\w ]{1,30}|" +
        @"digital\s+(?:art|painting|illustration)|concept\s+art|illustration|artstation|render(?:ed|ing)?|aspect\s+ratio\s+[\d:]+|16\s*:\s*9|9\s*:\s*16)\b",
        Opt | RegexOptions.Compiled);

    private static readonly Regex Split = new(@"[,;.।\n|]+|\s+(?:and then|then)\s+", Opt | RegexOptions.Compiled);

    // a part that says what is NOT there
    private static readonly Regex Negative = new(
        @"^\s*(?:no|without|not\s+any|none\s+of|nobody|no\s+one|empty\s+of)\b|\b(?:without|is\s+not\s+there|are\s+not\s+there)\b|ছাড়া|নেই|থাকবে\s*না|बिना|नहीं\s+(?:है|हैं|होगा|होंगे)",
        Opt | RegexOptions.Compiled);

    private static readonly Regex NoPeopleRx = new(
        @"\b(?:no\s+(?:other\s+)?(?:people|person|persons|humans?|characters?|one)|nobody|without\s+(?:any\s+)?(?:people|characters?)|empty\s+(?:street|road|village|room|place|scene))\b|কেউ\s*নেই|জনশূন্য|জনমানবহীন|কোনো\s*লোক\s*নেই|कोई\s+नहीं|सुनसान",
        Opt | RegexOptions.Compiled);

    private static readonly Regex NoObjectsRx = new(
        @"\b(?:no\s+(?:other\s+)?(?:objects?|things?|props?)|nothing\s+else|only\s+the\s+(?:people|characters?))\b|আর\s*কিছু\s*নেই|और\s+कुछ\s+नहीं",
        Opt | RegexOptions.Compiled);

    public static Direction Read(string? text)
    {
        var clean = Regex.Replace(Filler.Replace(text ?? "", " "), @"[ \t]{2,}", " ").Trim();
        var pos = new List<string>();
        var neg = new List<string>();
        foreach (var raw in Split.Split(clean))
        {
            var c = raw.Trim(' ', '-', ':', '"', '“', '”', '(', ')');
            if (c.Length < 2) continue;
            (Negative.IsMatch(c) ? neg : pos).Add(c);
        }
        return new Direction(string.Join(". ", pos), string.Join(". ", neg), pos,
            NoPeopleRx.IsMatch(clean), NoObjectsRx.IsMatch(clean));
    }

    // ---- where: left / right / middle (people and objects), in front / behind / far away (objects)
    private static readonly (string Where, Regex Rx)[] Sides =
    {
        ("farleft", new Regex(@"\bfar\s+left\b|\bleft\s+(?:edge|corner)\b|একদম\s*বাঁ|একেবারে\s*বাঁ|सबसे\s+बाएँ", Opt | RegexOptions.Compiled)),
        ("farright", new Regex(@"\bfar\s+right\b|\bright\s+(?:edge|corner)\b|একদম\s*ডান|একেবারে\s*ডান|सबसे\s+दाएँ", Opt | RegexOptions.Compiled)),
        ("left", new Regex(@"\b(?:on|to|at|in|from|towards?)\s+(?:the\s+|its\s+|his\s+|her\s+)?left\b|\bleft\s+(?:side|of|hand\s+side)\b|\b(?:stands?|standing|sits?|sitting|placed)\s+left\b|বাঁ\s*দিকে|বাঁদিকে|বাম\s*দিকে|বামদিকে|বাঁ\s*পাশে|বাম\s*পাশে|বামে|बाईं\s+(?:ओर|तरफ)|बायीं\s+(?:ओर|तरफ)|बाएँ|बाएं", Opt | RegexOptions.Compiled)),
        ("right", new Regex(@"\b(?:on|to|at|in|from|towards?)\s+(?:the\s+|its\s+|his\s+|her\s+)?right\b|\bright\s+(?:side|of|hand\s+side)\b|\b(?:stands?|standing|sits?|sitting|placed)\s+right\b|ডান\s*দিকে|ডানদিকে|ডান\s*পাশে|ডানে|दाईं\s+(?:ओर|तरफ)|दायीं\s+(?:ओर|तरफ)|दाएँ|दाएं", Opt | RegexOptions.Compiled)),
        ("center", new Regex(@"\b(?:in|at)\s+the\s+(?:middle|centre|center)\b|\bcent(?:re|er)(?:ed)?\s+(?:of|in)\b|\bin\s+between\b|মাঝখানে|মাঝে|মধ্যিখানে|बीच\s+में|बीचोबीच", Opt | RegexOptions.Compiled)),
    };

    private static readonly (string Where, Regex Rx)[] Depths =
    {
        ("far", new Regex(@"\bfar\s+away\b|\bin\s+the\s+distance\b|\bdistant\b|\bon\s+the\s+horizon\b|দূরে|দূরের|दूर", Opt | RegexOptions.Compiled)),
        ("front", new Regex(@"\bin\s+(?:the\s+)?front\b|\bforeground\b|\bin\s+front\s+of\b|সামনে|সামনের|आगे|सामने", Opt | RegexOptions.Compiled)),
        ("back", new Regex(@"\bbehind\b|\bin\s+the\s+(?:back|background)\b|\bbackground\b|পিছনে|পেছনে|পিছনের|पीछे", Opt | RegexOptions.Compiled)),
    };

    /// <summary>left / right / center / farleft / farright said in this part, or null.</summary>
    public static string? SideIn(string clause) => Sides.FirstOrDefault(s => s.Rx.IsMatch(clause)).Where;

    /// <summary>Where an OBJECT of this part goes: a side, else front / back / far, or null.</summary>
    public static string? PlaceIn(string clause)
    {
        var side = SideIn(clause);
        if (side is not null) return side is "farleft" ? "left" : side is "farright" ? "right" : side;
        return Depths.FirstOrDefault(d => d.Rx.IsMatch(clause)).Where;
    }

    /// <summary>-100 … 100 for a person's side.</summary>
    public static double StandAt(string side) => side switch { "farleft" => -100, "left" => -66, "right" => 66, "farright" => 100, _ => 0 };

    // ---- how the camera looks (the closest framing is looked for first)
    private static readonly (string Shot, Regex Rx)[] Cameras =
    {
        ("ecu", new Regex(@"\bextreme\s+close[\s-]?up\b|\bvery\s+close[\s-]?up\b|\bmacro\s+shot\b|খুব\s*কাছ\s*থেকে|बहुत\s+पास\s+से", Opt | RegexOptions.Compiled)),
        ("ots", new Regex(@"\bover[\s-]the[\s-]shoulder\b|কাঁধের\s*উপর\s*দিয়ে|कंधे\s+के\s+ऊपर\s+से", Opt | RegexOptions.Compiled)),
        ("close", new Regex(@"\bclose[\s-]?up\b|\bclose\s+shot\b|\bportrait\s+shot\b|\bhead\s*shot\b|\bface\s+(?:fills|only|shot)\b|ক্লোজ\s*আপ|কাছ\s*থেকে|क्लोज़?\s*अप|पास\s+से", Opt | RegexOptions.Compiled)),
        ("medium", new Regex(@"\bmedium\s+shot\b|\bmid\s+shot\b|\bwaist[\s-]up\b|\bhalf\s+body\b|\bupper\s+body\b|কোমর\s*পর্যন্ত|कमर\s+तक", Opt | RegexOptions.Compiled)),
        ("full", new Regex(@"\bfull[\s-]body\b|\bfull\s+shot\b|\bwhole\s+body\b|\bhead\s+to\s+toe\b|পুরো\s*শরীর|पूरा\s+शरीर", Opt | RegexOptions.Compiled)),
        ("wide", new Regex(@"\bwide(?:[\s-]angle)?\s+(?:shot|view)\b|\bwide[\s-]angle\b|\bestablishing\s+shot\b|\blong\s+shot\b|\bwhole\s+scene\b|\bpanoram\w+\b|\bbird'?s[\s-]eye\b|দূর\s*থেকে|পুরো\s*দৃশ্য|दूर\s+से|पूरा\s+दृश्य", Opt | RegexOptions.Compiled)),
    };

    // ---- what somebody is doing, in the words a description uses ("sits", "is seated", "walking in from the left",
    // "বসে আছে", "रो रहा है") - the story's own word lists know only a few forms of each verb
    private static readonly (string Action, Regex Rx)[] Doing =
    {
        ("enter", new Regex(@"\b(?:enters?|entering|comes?\s+in|coming\s+in|walks?\s+in|walking\s+in|arrives?|arriving|appears?|appearing)\b|ঢুক|প্রবেশ|আসছে|এসে\s*দাঁড়া|आ\s+रहा|आ\s+रही|प्रवेश", Opt | RegexOptions.Compiled)),
        ("exit", new Regex(@"\b(?:leaves|leaving|walks?\s+(?:away|out|off)|walking\s+(?:away|out|off)|goes\s+away|going\s+away|exits?|exiting|disappears?|disappearing)\b|চলে\s*যা|বেরিয়ে|মিলিয়ে\s*যা|जा\s+रहा|जा\s+रही|चला\s+जा|निकल", Opt | RegexOptions.Compiled)),
        ("run", new Regex(@"\b(?:runs?|running|ran|rushing|rushes|fleeing|flees|chasing|chases)\b|দৌড়|ছুট|পালা|दौड़|भाग", Opt | RegexOptions.Compiled)),
        ("walk", new Regex(@"\b(?:walks?|walking|walked|strolls?|strolling|wanders?|wandering)\b|হাঁট|হেঁটে|चल\s+रहा|चल\s+रही|टहल", Opt | RegexOptions.Compiled)),
        ("sleep", new Regex(@"\b(?:sleeps?|sleeping|asleep|slept|lying\s+down|lies\s+down|resting)\b|ঘুম|শুয়ে|सो\s+रहा|सो\s+रही|लेटा|लेटी", Opt | RegexOptions.Compiled)),
        ("sit", new Regex(@"\b(?:sits?|sitting|sat|seated|squatting|squats|kneeling|kneels)\b|বসে|বসা|বসল|बैठ", Opt | RegexOptions.Compiled)),
        ("cry", new Regex(@"\b(?:cries|cry|crying|cried|weeps?|weeping|sobbing|sobs|in\s+tears)\b|কাঁদ|কান্না|रो\s+रहा|रो\s+रही|रोता|रोती", Opt | RegexOptions.Compiled)),
        ("laugh", new Regex(@"\b(?:laughs?|laughing|laughed|giggling|giggles|grinning)\b|হাস|हँस|हंस", Opt | RegexOptions.Compiled)),
        ("angry", new Regex(@"\b(?:angry|angrily|furious|shouting|shouts?|yelling|yells?|scolding|scolds?|rage)\b|রেগে|রাগ|চিৎকার|ধমক|गुस्स|चिल्ला|डाँट", Opt | RegexOptions.Compiled)),
        ("scared", new Regex(@"\b(?:scared|afraid|frightened|terrified|trembling|trembles|shivering|shivers|shaking\s+with\s+fear|in\s+fear)\b|ভয়|কাঁপ|আতঙ্ক|डर|काँप|कांप", Opt | RegexOptions.Compiled)),
        ("handshake", new Regex(@"\b(?:handshake|shak(?:e|es|ing)\s+hands|shook\s+hands)\b|করমর্দন|হাত\s*মেলা|हाथ\s+मिला", Opt | RegexOptions.Compiled)),
        ("namaste", new Regex(@"\b(?:namaste|namaskar|folded\s+hands|hands\s+folded|joined\s+hands|praying|prays?|greets?|greeting)\b|প্রণাম|নমস্কার|হাত\s*জোড়|জপ|नमस्ते|प्रणाम|हाथ\s+जोड़", Opt | RegexOptions.Compiled)),
        ("bow", new Regex(@"\b(?:bows?|bowing|bowed|bends?\s+(?:down|low)|head\s+(?:down|lowered|bowed))\b|মাথা\s*নো|নত\s*হ|ঝুঁক|सिर\s+झुक|झुक", Opt | RegexOptions.Compiled)),
        ("point", new Regex(@"\b(?:points?|pointing|pointed)\b|আঙুল\s*দেখ|দেখিয়ে|इशारा|उंगली\s+दिखा", Opt | RegexOptions.Compiled)),
        ("wave", new Regex(@"\b(?:waves?|waving|waved)\b|হাত\s*নাড়|हाथ\s+हिला", Opt | RegexOptions.Compiled)),
        ("think", new Regex(@"\b(?:thinks?|thinking|thoughtful|wondering|wonders?|pondering)\b|ভাব|চিন্তা|सोच", Opt | RegexOptions.Compiled)),
        ("dance", new Regex(@"\b(?:dances?|dancing|danced)\b|নাচ|नाच", Opt | RegexOptions.Compiled)),
        ("fight", new Regex(@"\b(?:fights?|fighting|fought|punch(?:es|ing)?|hits?|hitting|attack(?:s|ing)?)\b|মারামারি|লড়াই|মারছে|लड़|मार\s+रहा", Opt | RegexOptions.Compiled)),
        ("fall", new Regex(@"\b(?:falls?|falling|fell|collapses?|collapsing|faints?|fainting)\b|পড়ে\s*যা|পড়ে\s*গেল|অজ্ঞান|गिर|बेहोश", Opt | RegexOptions.Compiled)),
        ("jump", new Regex(@"\b(?:jumps?|jumping|jumped|leaps?|leaping)\b|লাফ|कूद|उछल", Opt | RegexOptions.Compiled)),
        ("clap", new Regex(@"\b(?:claps?|clapping|applaud(?:s|ing)?)\b|হাততালি|ताली", Opt | RegexOptions.Compiled)),
        ("celebrate", new Regex(@"\b(?:celebrat(?:es?|ing)|cheer(?:s|ing)?|arms\s+(?:up|raised)|rejoic(?:es?|ing))\b|উল্লাস|আনন্দে|जश्न|खुशी\s+से", Opt | RegexOptions.Compiled)),
        ("fly", new Regex(@"\b(?:flies|flying|flew|hovering|hovers)\b|উড়|उड़", Opt | RegexOptions.Compiled)),
    };

    /// <summary>What the people of a part are doing (an action id), or null when it only says they are there.</summary>
    public static string? ActionIn(string clause) => Doing.FirstOrDefault(d => d.Rx.IsMatch(clause)).Action ?? KeywordDetector.Action(clause);

    /// <summary>The camera a part asks for (wide, full, medium, close, ecu, ots), or null.</summary>
    public static string? CameraIn(string clause) => Cameras.FirstOrDefault(c => c.Rx.IsMatch(clause)).Shot;
}
