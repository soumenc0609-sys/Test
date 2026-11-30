using System.Text.RegularExpressions;
using AnimatedVideoStudio.Models;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// 🧭 THE STORY IS UNDERSTOOD AS A WHOLE FIRST (word lists, no AI) - before any single word is turned into a picture.
///
/// The same word does not mean the same picture in every story. "ভূত" in a tale of a village sorcerer who rides home on
/// a ghost he has bound by a mantra is a tame, thin spirit that obeys; in a story of blood, screams and a burning
/// ground it is a death's-head that frightens; where only "a dark shape" is told it is a shadow with two eyes. So the
/// whole text is read once for what KIND of story it is and what MOOD it has, and for how the story itself speaks of
/// each thing; the casting then chooses to fit (StoryToScenes.BuildEntities), and the choice is written into the
/// video's log so that it can be seen and changed.
///
/// What it decides today: the kind and mood of the story; which ghost a story's ghost is. It is a list of rules - it
/// cannot grasp a twist or an irony, and where no rule speaks the studio's usual choice stays.
/// </summary>
public static class StoryMind
{
    /// <summary>Kind: horror | ghostlore | folk | comic | royal | devotional | sad | everyday.</summary>
    public sealed record Understanding(string Kind, string Mood, IReadOnlyDictionary<string, int> Seen, string Summary);

    private static readonly (string Kind, string[] Words)[] Signs =
    {
        ("horror", new[] { "blood", "bloody", "corpse", "corpses", "skull", "skulls", "skeleton", "scream", "screamed", "screaming", "terror", "horror",
                           "murder", "murdered", "killed", "dead body", "fangs", "devoured", "रक्त", "खून", "लाश", "कंकाल", "चीख", "हत्या", "डरावना", "खौफ",
                           "রক্ত", "রক্তাক্ত", "লাশ", "মৃতদেহ", "কঙ্কাল", "খুলি", "চিৎকার", "আর্তনাদ", "আতঙ্ক", "ভয়ংকর", "ভয়ঙ্কর", "বীভৎস", "খুন", "হত্যা",
                           "ঘাড় মটকে", "গলা টিপে" }),
        ("ghostlore", new[] { "ghost", "ghosts", "spirit", "spirits", "haunted", "sorcerer", "exorcist", "mantra", "spell", "tantrik", "witch", "curse",
                              "भूत", "प्रेत", "चुड़ैल", "ओझा", "तांत्रिक", "मंत्र", "श्राप", "ভূত", "ভূতের", "প্রেত", "পেত্নী", "শাকচুন্নি", "ব্রহ্মদৈত্য", "গুনিন",
                              "ওঝা", "তান্ত্রিক", "মন্ত্র", "মন্ত্রের", "জপ", "অভিশাপ", "শ্মশান", "অমাবস্যা" }),
        ("comic", new[] { "laughed", "laughing", "funny", "fool", "foolish", "tricked", "trick", "clever", "joke", "silly", "हँस", "मज़ाक", "मूर्ख",
                          "चालाक", "बेवकूफ", "হাসি", "হাসতে", "হেসে", "মজা", "মজার", "বোকা", "চালাক", "ঠকিয়ে", "ঠকাল", "ফন্দি", "রসিক", "গোপাল" }),
        ("royal", new[] { "king", "queen", "prince", "princess", "kingdom", "minister", "court", "throne", "राजा", "रानी", "राजकुमार", "मंत्री", "दरबार",
                          "রাজা", "রানী", "রাণী", "রাজপুত্র", "রাজকন্যা", "মন্ত্রী", "রাজসভা", "রাজ্য", "সিংহাসন" }),
        ("devotional", new[] { "god", "goddess", "temple", "prayer", "blessing", "miracle", "saint", "भगवान", "देवी", "मंदिर", "पूजा", "आशीर्वाद",
                               "ভগবান", "দেবতা", "দেবী", "ঠাকুর", "মন্দির", "পুজো", "পূজা", "আশীর্বাদ", "বর দিলেন" }),
        ("sad", new[] { "wept", "cried", "tears", "died", "orphan", "hungry", "starving", "sorrow", "grief", "रोया", "आँसू", "मर गया", "भूखा", "दुख",
                        "কাঁদতে", "কান্না", "চোখের জল", "মারা গেল", "মারা গেলেন", "অনাথ", "ক্ষুধার্ত", "দুঃখ", "শোক" }),
        ("folk", new[] { "once upon a time", "long ago", "village", "farmer", "woodcutter", "fisherman", "एक समय की बात", "बहुत पहले", "गाँव", "किसान",
                         "এক যে ছিল", "অনেক দিন আগে", "সেকালে", "গ্রাম", "গাঁয়ে", "চাষি", "কাঠুরে", "জেলে", "তল্লাটে" }),
    };

    // how the story itself speaks of its ghost
    private static readonly string[] Tame =
    {
        "কাঁধে চেপে", "কাঁধে", "বশ", "বশে", "পোষা", "বেঁধে রেখে", "বেঁধে রাখ", "হুকুম", "মাথা নোয়া", "মাথা নত", "চাকর", "ফরমাশ", "বাধ্য",
        "obey", "obeyed", "obeys", "servant", "tamed", "bound by", "carried him", "carried her", "on its shoulders", "on the ghost's shoulder",
        "command", "bowed", "bows", "वश में", "हुक्म", "गुलाम", "कंधे पर", "सिर झुका",
    };
    private static readonly string[] Shadowy =
    {
        "ছায়া", "ছায়ামূর্তি", "কালো মূর্তি", "কালো ছায়া", "অন্ধকার মূর্তি", "shadow", "shadowy", "dark figure", "dark shape", "black figure",
        "परछाई", "काली छाया", "साया",
    };
    private static readonly string[] WhiteOne =
    {
        "সাদা কাপড়", "সাদা মূর্তি", "সাদা শাড়ি", "সাদা থান", "white figure", "white shape", "in white", "white sheet", "white saree", "सफेद साड़ी",
        "सफेद कपड़े",
    };

    private static int Count(string text, string[] words)
    {
        int n = 0;
        foreach (var w in words)
            n += Regex.Matches(text, @"(?<![\p{L}\p{M}])" + Regex.Escape(w) + (w.All(c => c < 128) ? @"(?![\p{L}])" : ""), RegexOptions.IgnoreCase | RegexOptions.CultureInvariant).Count;
        return n;
    }

    private static string Flat(string? text) => Regex.Replace((text ?? "").Normalize(System.Text.NormalizationForm.FormC), @"\[[^\]]*\]|\{[^}]*\}", " ");

    /// <summary>What kind of story the whole text is, and its mood.</summary>
    public static Understanding Of(string? story)
    {
        var text = Flat(story);
        var seen = Signs.ToDictionary(s => s.Kind, s => Count(text, s.Words));
        int horror = seen["horror"], lore = seen["ghostlore"];
        string kind =
            horror >= 2 && horror * 2 >= lore ? "horror"                    // told to frighten
            : lore >= 2 ? "ghostlore"                                       // spirits and those who command them, told as a tale
            : seen.Where(kv => kv.Key is "comic" or "royal" or "devotional" or "sad").OrderByDescending(kv => kv.Value).FirstOrDefault() is { Value: >= 2 } top ? top.Key
            : seen["folk"] >= 1 ? "folk" : "everyday";
        string mood = kind switch
        {
            "horror" => "frightening",
            "ghostlore" => seen["comic"] >= 2 ? "eerie but light" : "eerie",
            "comic" => "light",
            "sad" => "sad",
            "devotional" => "calm",
            "royal" => "grand",
            _ => "plain",
        };
        string name = kind switch
        {
            "horror" => "a horror story (told to frighten)",
            "ghostlore" => "a tale of spirits and of those who deal with them",
            "comic" => "a funny story",
            "royal" => "a story of kings and courts",
            "devotional" => "a devotional story",
            "sad" => "a sad story",
            "folk" => "a village folk tale",
            _ => "an everyday story",
        };
        var signs = seen.Where(kv => kv.Value > 0).OrderByDescending(kv => kv.Value).Select(kv => $"{kv.Key} {kv.Value}").ToList();
        return new Understanding(kind, mood, seen, $"{name}, mood: {mood}" + (signs.Count > 0 ? $" (signs in the words: {string.Join(", ", signs)})" : ""));
    }

    /// <summary>
    /// Which ghost this story's ghost is: "tame" (a thin spirit that serves and obeys), "shadow" (a dark shape with two
    /// eyes), "white" (a white veiled figure), "skull" (the death's-head that frightens) - with the reason in words.
    /// </summary>
    public static (string Kind, string Why) GhostOf(string? story, Understanding u)
    {
        var text = Flat(story);
        int tame = Count(text, Tame), shadow = Count(text, Shadowy), white = Count(text, WhiteOne);
        if (shadow > 0 && shadow >= tame && shadow >= white) return ("shadow", "the story speaks of a dark shape / a shadow");
        if (white > 0 && white >= tame) return ("white", "the story speaks of a white figure");
        if (tame > 0 && u.Kind != "horror") return ("tame", "in this story the ghost serves somebody: it is bound, carries, obeys");
        if (u.Kind == "horror") return ("skull", "the story is told to frighten");
        if (u.Kind is "comic" or "folk" or "devotional") return ("tame", "the story is not a frightening one");
        return ("skull", "nothing in the story says what kind of ghost it is: the usual one");
    }

    /// <summary>The library's character for that kind of ghost (a ghost body with the look of the kind), or null when
    /// the library has none - then the role's own character is used.</summary>
    public static CharacterProfile? GhostIn(IReadOnlyList<CharacterProfile> library, string kind)
    {
        // 👻 a story's ghost is a ghost in a person's shape (pale, hovering: the extra "float" - as Petni is). The old
        // sheet / death's-head body (base "ghost") is never chosen for a story. The kind is marked by one more extra:
        // "wraith" = the tame one, "shadow" = the dark one, "veiled" = the white one; none of them = the one that frightens.
        bool Ghost(CharacterProfile c) => c.Base != "ghost" && (c.Extras ?? new()).Contains("float");
        bool Is(CharacterProfile c, string extra) => Ghost(c) && c.Extras!.Contains(extra);
        // (the usual one: the library's own ghost first; a ghost that is somebody in particular - the brahmin ghost with
        // his sacred thread - is not "a ghost" in general)
        bool Plain(CharacterProfile c) => Ghost(c) && !c.Extras!.Any(e => e is "wraith" or "shadow" or "veiled" or "janeu")
                                          && c.Base is "man" or "tallman" or "fatman" or "oldman";
        CharacterProfile? Usual() => library.FirstOrDefault(c => c.Id == "bhoot" && Ghost(c)) ?? library.FirstOrDefault(Plain);
        return kind switch
        {
            "tame" => library.FirstOrDefault(c => Is(c, "wraith")),
            "shadow" => library.FirstOrDefault(c => Is(c, "shadow")),
            "white" => library.FirstOrDefault(c => Is(c, "veiled")),
            _ => Usual(),
        } ?? Usual();
    }
}
