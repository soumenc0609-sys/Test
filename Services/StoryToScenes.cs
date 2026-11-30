using System.Text;
using System.Text.RegularExpressions;
using AnimatedVideoStudio.Models;

namespace AnimatedVideoStudio.Services;

// ---- the storyboard the page shows (same shape as the scene cards in app.js)
public sealed record DraftCast(string Name, string Action);
public sealed record DraftProp(string Name, int Count, string Pos);
public sealed record DraftLine(string Speaker, string Action, string Text, bool Told = false);
public sealed record DraftScene(string Bg, string Time, double Dur, bool Music, List<DraftCast> Cast, List<DraftProp> Props, List<DraftLine> Lines);

/// <summary>Who / what the story mentions and what it became: a library character, or a new one with a default look.</summary>
public sealed record DraftEntity(string Name, string Kind, string Source, string? LibraryId, string Base, string Words, List<int> Scenes, string? Note);
public sealed record StoryDraft(List<DraftScene> Scenes, List<DraftEntity> Found, List<string> Places, List<string> Objects, List<string> Notes);

/// <summary>
/// Phase 4 – story → scenes, without any AI service (rules + word lists in English, Hindi and Bengali, all on this PC).
/// A story written as normal prose becomes a storyboard the user then checks and edits on the scene cards:
///  • scenes: a new paragraph, a jump in time ("next morning", "अगले दिन", "পরের দিন"), arriving at another place, or a
///    scene getting long
///  • characters / animals: names from the character library first, then role words ("king" → the library's king,
///    "farmer" → your own farmer character if you made one, otherwise a new character with a default look);
///    "two oxen" = two animals; he / she / वह / সে = the person mentioned last
///  • dialogue: text in quotes goes to the speaker named next to it ("…," said the farmer / किसान ने कहा / কৃষক বলল),
///    otherwise to the other person of the conversation; everything else is read by the narrator
///  • place, time of day, objects and movements from the words of each scene
/// What it does NOT do (it is not an AI): invent dialogue the story does not contain, or understand subtle meaning.
/// </summary>
public static partial class StoryToScenes
{
    public const int MaxCast = 4;            // characters on screen per scene (more get crowded)
    private const int MaxSceneChars = 420;   // a longer scene is split (a new shot)
    private const int MaxLineChars = 240;    // one narrator line

    // ------------------------------------------------------------------ word lists
    /// <summary>A role word: the base body, and (optional) the built-in character it means.</summary>
    private sealed record Role(string Key, string Display, string Base, string? Builtin, bool Animal, string[] Words);

    // ➕ the user's own types (Services/CustomTypes.cs) are roles too: their words bring a character drawn like the
    // listed type chosen for them, in their size and colours (ScenePlanner.MakeAdHoc). The young ones stay last (they
    // take the body of an animal found before them).
    private static Role[]? _roles;
    private static Role[] Roles => _roles ??= AllRoles();
    private static Role[] AllRoles()
    {
        var mine = CustomTypes.All();
        if (mine.Count == 0) return BuiltinRoles;
        // (a word you gave one of your types is yours: "tailorbird" no longer means the studio's plain bird as well)
        var taken = new HashSet<string>(mine.SelectMany(t => t.Words), StringComparer.OrdinalIgnoreCase);
        var listed = BuiltinRoles.Select(r => r.Words.Any(taken.Contains) ? r with { Words = r.Words.Where(w => !taken.Contains(w)).ToArray() } : r).ToList();
        return listed.Where(r => r.Key != YoungKey)
            .Concat(mine.Select(t => new Role(CustomTypes.RolePrefix + t.Id, t.Label, t.Like, null, Catalog.IsAnimal(t.Like), t.Words.ToArray())))
            .Concat(listed.Where(r => r.Key == YoungKey)).ToArray();
    }
    /// <summary>the list of own types changed: the word lists are put together again</summary>
    public static void RolesChanged() => _roles = null;

    private static readonly Role[] BuiltinRoles =
    {
        // people with a built-in character
        new("king", "King", "fatman", "raja", false, new[] { "king", "raja", "maharaja", "राजा", "महाराज", "महाराजा", "রাজা", "মহারাজ" }),
        new("queen", "Queen", "woman", "rani", false, new[] { "queen", "rani", "maharani", "रानी", "महारानी", "রানী", "রাণী", "মহারানী" }),
        new("minister", "Minister", "tallman", "mantri", false, new[] { "minister", "mantri", "मंत्री", "मन्त्री", "দেওয়ান", "মন্ত্রী" }),
        new("guard", "Guard", "man", "sipahi", false, new[] { "guard", "soldier", "sentry", "सिपाही", "सैनिक", "পাহারাদার", "সেপাই", "সৈনিক" }),
        new("sage", "Sage", "oldman", "sadhu", false, new[] { "sage", "hermit", "sadhu", "monk", "साधु", "संत", "ऋषि", "সাধু", "সন্ন্যাসী", "ঋষি" }),
        new("thief", "Thief", "tallman", "chor", false, new[] { "thief", "robber", "चोर", "চোর" }),
        new("dacoit", "Dacoit", "man", "dakat", false, new[] { "dacoit", "bandit", "डाकू", "ডাকাত" }),
        new("teacher", "Teacher", "man", "masterji", false, new[] { "teacher", "master", "शिक्षक", "मास्टर", "मास्टरजी", "मास्टर जी", "अध्यापक", "गुरुजी", "শিক্ষক", "মাস্টার", "মাস্টারমশাই", "মাস্টারমশায়", "পণ্ডিতমশাই" }),
        new("priest", "Priest", "man", "purohit", false, new[] { "priest", "brahmin", "पुजारी", "पंडित", "ब्राह्मण", "পুরোহিত", "ব্রাহ্মণ", "পুরুতমশাই" }),
        new("boatman", "Boatman", "man", "majhi", false, new[] { "boatman", "मल्लाह", "नाविक", "माझी", "মাঝি" }),
        new("demon", "Demon", "fatman", "rakshas", false, new[] { "demon", "monster", "राक्षस", "দানব", "রাক্ষস" }),
        new("ghost", "Ghost", "ghost", "bhoot", false, new[] { "ghost", "ghosts", "spirit", "spirits", "shadow figure", "shadow figures", "shadowy figure",
            "shadowy figures", "भूत", "प्रेत", "प्रेतात्मा", "ভূত", "প্রেত", "প্রেতাত্মা", "ছায়ামূর্তি", "অশরীরী", "পেত্নি" }),
        new("jester", "Jester", "fatman", "bholu", false, new[] { "jester", "joker", "विदूषक", "ভাঁড়" }),
        // people without a built-in character (a new one with a default look, unless you made one)
        new("farmer", "Farmer", "man", null, false, new[] { "farmer", "peasant", "किसान", "कृषक", "কৃষক", "চাষি", "চাষী" }),
        new("woodcutter", "Woodcutter", "man", null, false, new[] { "woodcutter", "लकड़हारा", "लकड़हारे", "কাঠুরে", "কাঠুরিয়া" }),
        new("fisherman", "Fisherman", "man", null, false, new[] { "fisherman", "मछुआरा", "मछुआरे", "জেলে" }),
        new("merchant", "Merchant", "fatman", null, false, new[] { "merchant", "trader", "shopkeeper", "व्यापारी", "सेठ", "दुकानदार", "বণিক", "ব্যবসায়ী", "দোকানদার", "সওদাগর" }),
        new("potter", "Potter", "man", null, false, new[] { "potter", "कुम्हार", "কুমোর" }),
        new("washerman", "Washerman", "man", null, false, new[] { "washerman", "धोबी", "ধোপা" }),
        new("barber", "Barber", "man", null, false, new[] { "barber", "नाई", "নাপিত" }),
        new("doctor", "Doctor", "man", null, false, new[] { "doctor", "physician", "vaidya", "डॉक्टर", "वैद्य", "ডাক্তার", "বৈদ্য", "কবিরাজ" }),
        new("villager", "Villager", "man", null, false, new[] { "villager", "villagers", "गाँववाले", "ग्रामीण", "গ্রামবাসী" }),
        new("oldman", "Old man", "oldman", null, false, new[] { "old man", "बूढ़ा", "बूढ़े", "वृद्ध", "বুড়ো", "বৃদ্ধ" }),
        new("oldwoman", "Old woman", "oldwoman", null, false, new[] { "old woman", "बुढ़िया", "বুড়ি", "বৃদ্ধা" }),
        new("wife", "Wife", "woman", null, false, new[] { "wife", "पत्नी", "बीवी", "বউ", "স্ত্রী" }),
        new("husband", "Husband", "man", null, false, new[] { "husband", "पति", "স্বামী" }),
        // ✨ more people of village / folk / ghost stories – each is designed for its role (ScenePlanner.MakeAdHoc)
        new("prince", "Prince", "man", null, false, new[] { "prince", "राजकुमार", "রাজকুমার", "রাজপুত্র" }),
        new("princess", "Princess", "woman", null, false, new[] { "princess", "राजकुमारी", "রাজকুমারী", "রাজকন্যা" }),
        new("hunter", "Hunter", "man", null, false, new[] { "hunter", "शिकारी", "শিকারি", "শিকারী" }),
        new("shepherd", "Shepherd", "teenboy", null, false, new[] { "shepherd", "cowherd", "चरवाहा", "चरवाहे", "রাখাল" }),
        new("beggar", "Beggar", "oldman", null, false, new[] { "beggar", "भिखारी", "ভিখারি", "ভিখারী" }),
        new("witch", "Witch", "oldwoman", null, false, new[] { "witch", "डायन", "चुड़ैल", "ডাইনি", "ডাইনী", "পেত্নী", "শাকচুন্নি" }),
        new("police", "Policeman", "man", null, false, new[] { "policeman", "police", "constable", "inspector", "पुलिस", "दरोगा", "পুলিশ", "দারোগা" }),
        new("servant", "Servant", "man", null, false, new[] { "servant", "नौकर", "सेवक", "চাকর", "ভৃত্য" }),
        new("maid", "Maid", "woman", null, false, new[] { "maid", "नौकरानी", "दासी", "দাসী" }),
        new("tailor", "Tailor", "man", null, false, new[] { "tailor", "दर्जी", "দর্জি" }),
        new("weaver", "Weaver", "man", null, false, new[] { "weaver", "जुलाहा", "जुलाहे", "তাঁতি" }),
        new("blacksmith", "Blacksmith", "man", null, false, new[] { "blacksmith", "लोहार", "কামার" }),
        new("milkman", "Milkman", "man", null, false, new[] { "milkman", "दूधवाला", "ग्वाला", "গোয়ালা" }),
        new("landlord", "Landlord", "fatman", null, false, new[] { "landlord", "zamindar", "जमींदार", "ज़मींदार", "জমিদার" }),
        new("moneylender", "Moneylender", "fatman", null, false, new[] { "moneylender", "साहूकार", "महाजन", "মহাজন" }),
        new("student", "Student", "boy", null, false, new[] { "student", "pupil", "छात्र", "विद्यार्थी", "ছাত্র" }),
        new("traveller", "Traveller", "man", null, false, new[] { "traveller", "traveler", "मुसाफिर", "राहगीर", "यात्री", "পথিক", "মুসাফির" }),
        new("youngman", "Young man", "man", null, false, new[] { "young man", "युवक", "नौजवान", "যুবক" }),
        new("youngwoman", "Young woman", "woman", null, false, new[] { "young woman", "युवती", "যুবতী", "তরুণী" }),
        new("friend", "Friend", "man", null, false, new[] { "friend", "friends", "दोस्त", "मित्र", "বন্ধু" }),
        // (the elder ones are called by what they are: দাদা / भैया, দিদি / दीदी)
        new("brother", "Brother", "man", null, false, new[] { "brother", "भाई", "भैया", "भइया", "ভাই", "দাদা" }),
        new("sister", "Sister", "woman", null, false, new[] { "sister", "बहन", "दीदी", "जीजी", "বোন", "দিদি", "আপা" }),
        new("uncle", "Uncle", "man", null, false, new[] { "uncle", "चाचा", "मामा", "काका", "কাকা", "মামা" }),
        new("aunt", "Aunt", "woman", null, false, new[] { "aunt", "aunty", "चाची", "मामी", "मौसी", "কাকিমা", "মাসি", "পিসি" }),
        new("child", "Child", "boy", null, false, new[] { "child", "kid", "बच्चा", "बच्चे", "বাচ্চা", "শিশু" }),
        // family / children: the built-in family
        new("grandfather", "Grandfather", "oldman", "dadu", false, new[] { "grandfather", "grandpa", "दादा", "दादाजी", "नाना", "দাদু", "ঠাকুরদা" }),
        new("grandmother", "Grandmother", "oldwoman", "thakuma", false, new[] { "grandmother", "grandma", "granny", "दादी", "नानी", "ঠাকুমা", "দিদিমা", "দিদা", "দিদুন", "ঠাম্মা", "ঠাম্মি", "নানি", "দাদি" }),
        new("mother", "Mother", "woman", "maa", false, new[] { "mother", "mom", "माँ", "मां", "माता", "মা" }),
        new("father", "Father", "man", "baba", false, new[] { "father", "dad", "पिता", "पिताजी", "पापा", "বাবা" }),
        new("boy", "Boy", "boy", "raju", false, new[] { "boy", "son", "लड़का", "लड़के", "बेटा", "ছেলে", "খোকা" }),
        new("girl", "Girl", "girl", "tuni", false, new[] { "girl", "daughter", "लड़की", "बेटी", "মেয়ে", "খুকি" }),
        // animals (the library animal of that kind; no ox / bullock in the library → a cow body)
        new("ox", "Ox", "cow", null, true, new[] { "ox", "oxen", "bullock", "bullocks", "bull", "बैल", "বলদ", "ষাঁড়" }),
        new("cow", "Cow", "cow", "gauri", true, new[] { "cow", "cows", "गाय", "গরু", "গাভী" }),
        new("buffalo", "Buffalo", "buffalo", "mohish", true, new[] { "buffalo", "buffaloes", "भैंस", "মহিষ" }),
        new("goat", "Goat", "goat", "bakri", true, new[] { "goat", "goats", "बकरी", "बकरा", "ছাগল" }),
        new("sheep", "Sheep", "sheep", "bhera", true, new[] { "sheep", "भेड़", "ভেড়া" }),
        new("dog", "Dog", "dog", "kalu", true, new[] { "dog", "dogs", "कुत्ता", "कुत्ते", "কুকুর" }),
        new("cat", "Cat", "cat", "mini", true, new[] { "cat", "cats", "बिल्ली", "বিড়াল" }),
        new("horse", "Horse", "horse", "ghoda", true, new[] { "horse", "horses", "घोड़ा", "घोड़े", "ঘোড়া" }),
        new("elephant", "Elephant", "elephant", "hathi", true, new[] { "elephant", "elephants", "हाथी", "হাতি" }),
        new("tiger", "Tiger", "tiger", "bagha", true, new[] { "tiger", "बाघ", "বাঘ" }),
        new("lion", "Lion", "lion", "sher", true, new[] { "lion", "शेर", "সিংহ" }),
        new("deer", "Deer", "deer", "harin", true, new[] { "deer", "हिरण", "हिरन", "হরিণ" }),
        new("rabbit", "Rabbit", "rabbit", "khargosh", true, new[] { "rabbit", "hare", "खरगोश", "খরগোশ" }),
        new("fox", "Fox", "fox", "lomri", true, new[] { "fox", "लोमड़ी", "খেঁকশিয়াল" }),
        new("jackal", "Jackal", "jackal", "shiyal", true, new[] { "jackal", "सियार", "গিদড়", "শিয়াল" }),
        new("bear", "Bear", "bear", "bhalu", true, new[] { "bear", "भालू", "ভালুক" }),
        new("monkey", "Monkey", "monkey", "bandar", true, new[] { "monkey", "monkeys", "बंदर", "বানর", "বাঁদর" }),
        new("snake", "Snake", "snake", "saap", true, new[] { "snake", "cobra", "साँप", "सांप", "সাপ" }),
        new("crocodile", "Crocodile", "crocodile", "kumir", true, new[] { "crocodile", "मगरमच्छ", "कुमीर", "কুমির" }),
        new("wolf", "Wolf", "wolf", "nekre", true, new[] { "wolf", "wolves", "भेड़िया", "নেকড়ে" }),
        new("camel", "Camel", "camel", "ut", true, new[] { "camel", "ऊँट", "ऊंट", "উট" }),
        new("pig", "Pig", "pig", "shuor", true, new[] { "pig", "सूअर", "শূকর", "শুয়োর" }),
        new("crow", "Crow", "crow", "kaka", true, new[] { "crow", "कौआ", "कौवा", "কাক" }),
        new("parrot", "Parrot", "parrot", "mitthu", true, new[] { "parrot", "तोता", "টিয়া" }),
        new("sparrow", "Sparrow", "sparrow", "chiri", true, new[] { "sparrow", "चिड़िया", "गौरैया", "চড়ুই" }),
        // 🐦 "a bird" with no kind named ("কুকুর একটা পাখি দেখল। পাখিটার পিছনে দৌড়াল।", 2026-11-21): somebody of the story
        // - seen, chased, spoken to - so it is IN the scene as a little bird, indoors too. (It was only the flock of
        // marks high in the sky, which cannot be put in a room: "no bird where the story says bird".)
        // (🐦 a tailorbird - "tailor bird", টুনটুনি - is a small bird, not a tailor: the longer word is the one meant, 2026-11-30)
        new("bird", "Bird", "sparrow", "chiri", true, new[] { "bird", "birds", "tailorbird", "tailor bird", "tailor birds", "পাখি", "টুনটুনি", "पक्षी", "पंछी", "परिंदा", "टुनटुनी" }),
        new("peacock", "Peacock", "peacock", "mor", true, new[] { "peacock", "मोर", "ময়ূর" }),
        new("owl", "Owl", "owl", "pencha", true, new[] { "owl", "उल्लू", "পেঁচা", "প্যাঁচা" }),
        new("hen", "Hen", "hen", "murgi", true, new[] { "hen", "chicken", "मुर्गी", "মুরগি", "মুরগী" }),
        new("duck", "Duck", "duck", "hans", true, new[] { "duck", "बत्तख", "হাঁস" }),
        new("eagle", "Eagle", "eagle", "eagle", true, new[] { "eagle", "गरुड़", "ঈগল" }),
        new("pigeon", "Pigeon", "pigeon", "payra", true, new[] { "pigeon", "कबूतर", "পায়রা", "কবুতর" }),
        new("crane", "Crane", "crane", "bok", true, new[] { "crane", "stork", "बगुला", "বকপাখি" }),
        new("vulture", "Vulture", "vulture", "shokun", true, new[] { "vulture", "गिद्ध", "শকুন" }),
        // 🐟 fishes (2026-11-23): the kind named, else "a fish"; drawn in the water of the place (Renderer2D/fish2d.py)
        new("rohu", "Rohu fish", "rohu", "rui", true, new[] { "rohu", "rui fish", "रोहू", "রুই মাছ", "রুইমাছ", "রুই" }),
        new("catla", "Catla fish", "catla", "katla", true, new[] { "catla", "katla", "कतला", "কাতলা মাছ", "কাতলা" }),
        new("hilsa", "Hilsa fish", "hilsa", "ilish", true, new[] { "hilsa", "ilish", "हिलसा", "ইলিশ মাছ", "ইলিশ" }),
        new("punti", "Punti fish", "punti", "punti", true, new[] { "punti", "পুঁটি মাছ", "পুঁটিমাছ", "পুঁটি" }),
        new("fish", "Fish", "fish", "machh", true, new[] { "fish", "fishes", "मछली", "मछलियाँ", "মাছ" }),
        // 🐣 the young of an animal of the story ("টুনি পাখি আর তার তিনটে ছানা", "the cat and her kittens"): small ones of
        // that same animal, as many as the story says - their body is the parent's (BuildEntities), never a person's
        new(YoungKey, "Young one", "sparrow", null, true, new[] { "chick", "chicks", "cub", "cubs", "kitten", "kittens", "puppy", "puppies", "hatchling", "hatchlings",
            "ছানা", "ছানাপোনা", "শাবক", "चूज़ा", "चूज़े", "चूजा", "चूजे", "शावक" }),
    };
    private const string YoungKey = "young";

    /// <summary>A new scene starts when a sentence begins with one of these (a jump in time).</summary>
    private static readonly string[] TimeJumps =
    {
        "next day", "next morning", "the next day", "the next morning", "the following day", "the following morning", "that night",
        "that evening", "later", "after a while", "after some time", "some time later", "meanwhile", "years later", "one day",
        "in the morning", "in the evening", "at night", "at dawn", "the next night",
        "अगले दिन", "अगली सुबह", "उस रात", "उसी रात", "कुछ देर बाद", "कुछ समय बाद", "थोड़ी देर बाद", "इसी बीच", "एक दिन", "सुबह", "शाम को", "रात को",
        "दूसरे दिन",
        "পরের দিন", "পরদিন", "সেই রাতে", "সে রাতে", "কিছুক্ষণ পরে", "কিছু পরে", "এদিকে", "একদিন", "সকালে", "সন্ধ্যায়", "রাতে", "ভোরে",
    };

    /// <summary>The time of day a time jump means ("next day" = day, "that night" = night); null = unchanged ("later").</summary>
    private static string? TimeOfJump(string head)
    {
        if (HasAny(head, new[] { "night", "रात", "রাতে", "রাত" })) return "night";
        if (HasAny(head, new[] { "evening", "शाम", "সন্ধ্যায়", "সন্ধ্যা" })) return "evening";
        if (HasAny(head, new[] { "next day", "next morning", "following day", "following morning", "one day", "morning", "dawn",
                "अगले दिन", "अगली सुबह", "दूसरे दिन", "एक दिन", "सुबह", "পরের দিন", "পরদিন", "একদিন", "সকালে", "ভোরে" })) return "day";
        return null;
    }

    private static readonly string[] ArriveWords =
        { "reached", "arrived", "entered", "came to", "went to", "पहुँचा", "पहुंचा", "पहुँचे", "पहुंचे", "पहुँची", "पहुंची", "पहुँच", "पहुंच", "পৌঁছল", "পৌঁছলো", "পৌঁছাল", "পৌঁছে", "ঢুকল",
          // 🎬 2026-11-21: going and coming back in phrases that only mean that ("ফিরে এল", "लौट आया", "went into") - not a bare
          // "গেল / गया", which also ends "দেখা গেল" (was seen), "डर गया" (got scared). (A place with "in / to" - "জঙ্গলে গেল" - the director reads.)
          "চলে গেল", "চলে এল", "ফিরে এল", "ফিরে এলেন", "ফিরল", "ফিরলেন", "ফিরে গেল", "ঢুকলো", "ঢুকলেন", "ঢুকে", "প্রবেশ করল", "রওনা দিল", "হাজির হল", "এসে পড়ল", "গিয়ে পড়ল", "लौटा", "लौटी", "लौटे", "लौट आया", "घुसा", "घुसी", "चला गया", "चली गई", "went into", "walked into", "went inside", "came back", "returned", "ran to", "ran into", "went back", "headed to", "set off for", "got to" };

    private static readonly (string Time, string[] Words)[] ExtraTimeWords =
    {
        ("night", new[] { "dark", "darkness", "moonlight", "अँधेरा", "अंधेरा", "अँधेरे", "अंधेरे", "अंधेरी", "अँधेरी", "চাঁদের আলো", "অন্ধকার", "অন্ধকারে" }),
        ("day", new[] { "morning", "sunny", "noon", "afternoon", "midday", "daytime", "by day", "in the day", "broad daylight", "दिन में", "दिन के समय", "দিনের বেলা", "দিনে", "বিকেলে", "বিকেল","सुबह", "दोपहर", "धूप", "সকাল", "সকালে", "দুপুর", "রোদ" }),
    };

    private static readonly string[] GhostWords = { "ghost", "haunted", "spirit", "भूत", "प्रेत", "भूतिया", "ভূত", "পেত্নী", "ভূতুড়ে" };

    /// <summary>Movements the keyword detector does not know (travelling, fear, falling asleep …).</summary>
    private static readonly (string Action, string[] Words)[] ExtraActions =
    {
        // 🚲 going by cycle / 🚗 by car (2026-11-22, the user: "going by cycle but cycle image was not generated"): the
        // person rides / drives across the scene - before "went" can make it a walk
        // 🚶 crossing / passing by (2026-11-22, the user: "only if the words say so it will move sideways"): the one
        // movement that goes across the picture side-on - coming and going are toward / away from the camera now
        ("cross",  new[] { "crossed", "crossing", "crosses", "passed by", "walked past", "walking past", "went past", "passing by", "walked across",
                           "পার হয়ে", "পার হল", "পার হলো", "পার হচ্ছ", "পার হলেন", "পেরিয়ে", "পাশ দিয়ে", "পাশ কাটিয়ে", "সামনে দিয়ে চলে গেল",
                           "पार किया", "पार की", "पार कर", "पार करके", "पार करते", "पार करती", "पार करने", "बगल से", "पास से गुज़र", "पास से गुजर", "सामने से गुज़र", "सामने से गुजर", "गुज़र गया",
                           "गुजर गया", "गुज़री", "गुजरी" }),
        ("ride",   new[] { "by cycle", "by bicycle", "by bike", "on a bicycle", "on his bicycle", "on her bicycle", "on a cycle", "on his cycle", "on her cycle",
                           "rode a bicycle", "rode his bicycle", "rode her bicycle", "rode a cycle", "rode his cycle", "riding a bicycle", "riding his bicycle",
                           "riding a cycle", "cycled", "cycling to", "pedalled", "pedaled",
                           "সাইকেলে চড়ে", "সাইকেলে চেপে", "সাইকেলে করে", "সাইকেল চালিয়ে", "সাইকেল চালাচ্ছ", "সাইকেল চালাল", "সাইকেল চালাতে",
                           "সাইকেল নিয়ে বেরো", "সাইকেলে বসে", "সাইকেলে উঠে",
                           "साइकिल चलाकर", "साइकिल चलाते", "साइकिल चला रहा", "साइकिल चला रही", "साइकिल चलाई", "साइकिल चलाया", "साइकिल से", "साइकिल पर",
                           "साइकल से", "साइकल पर", "साइकिल पे" }),
        ("drive",  new[] { "by car", "drove to", "drove off", "drove away", "drove home", "driving to", "driving his car", "driving the car", "drove his car", "drove the car", "in his car", "in her car", "in the car to", "by taxi",
                           "গাড়ি চালিয়ে", "গাড়ি চালাচ্ছ", "গাড়ি চালাল", "গাড়ি চালাতে", "গাড়িতে করে", "গাড়িতে চড়ে", "গাড়িতে চেপে", "গাড়ি নিয়ে বেরো",
                           "ট্যাক্সিতে", "মোটরগাড়িতে",
                           "गाड़ी चलाकर", "गाड़ी चलाते", "गाड़ी चला रहा", "गाड़ी चला रही", "गाड़ी चलाई", "गाड़ी से", "कार चलाकर", "कार चला रहा", "कार चलाई",
                           "कार से", "कार में बैठकर", "गाड़ी में बैठकर", "टैक्सी से" }),
        // someone appearing in the middle of a scene walks in (instead of standing there from the start)
        ("enter",  new[] { "appeared", "floated out", "came out", "stepped out", "jumped out", "came in", "walked in", "arrived",
                           "निकला", "निकली", "निकले", "प्रकट", "आ पहुँचा", "आ गया", "आ गई", "বেরিয়ে এল", "বেরিয়ে আসে", "হাজির", "এসে হাজির" }),
        ("scared", new[] { "frightened", "terrified", "trembling", "trembled", "startled", "shivered", "screamed",
                           "डरा", "डरी", "डर गया", "घबरा", "चौंक", "काँप", "कांप", "ভয় পেয়ে", "চমকে", "কাঁপ", "ভয়ে" }),
        // (running before walking: "দৌড়ে যাচ্ছিল" / "ran away, going home" is a run)
        ("run",    new[] { "ran", "fled", "rushed", "running", "भागा", "भागे", "भागी", "दौड़ा", "दौड़े", "दौड़कर", "दौड़ते", "পালাল", "দৌড়াল", "দৌড়ে", "ছুটল", "ছুটে" }),
        ("walk",   new[] { "travelling", "traveling", "travelled", "walked", "going", "went", "journey", "wandered",
                           "जा रहा", "जा रही", "जा रहे", "चल रहा", "चल रही", "चला", "यात्रा", "যাচ্ছিল", "যাচ্ছিলেন", "চলেছে", "চলছিল", "হাঁটছিল", "যাত্রা",
                           // walking somewhere / coming back, as it happens ("হেঁটে হেঁটে বাড়ি ফিরছেন", "घर लौट रही थी",
                           // "walking home"), and told by the one who goes ("বাইরে একা একা যাই", "I go out alone")
                           "returning", "coming back", "coming home", "on foot", "go out", "goes out", "go outside", "goes outside",
                           "went out", "went outside", "लौट रहा", "लौट रही", "लौट रहे", "पैदल", "जाता हूँ", "जाती हूँ", "जाता हूं", "जाती हूं",
                           // (not যাচ্ছে: "শব্দ শোনা যাচ্ছে" - a sound "is being heard" - goes nowhere)
                           "হেঁটে", "হাঁটতে", "হাঁটছে", "হাঁটছেন", "ফিরছে", "ফিরছেন", "ফিরছিল", "ফিরছিলেন", "যাই" }),
        // (bowing before sitting: "the ghosts bow their heads" is told of the ghosts, "sits chanting" of the one who sits)
        ("bow",    new[] { "bowed", "bow their heads", "bows", "bowing", "knelt", "kneeling", "झुक गया", "झुक गए", "झुकाया", "सिर झुका", "प्रणाम किया",
                           "মাথা নিচু", "মাথা নোয়া", "মাথা নোয়ায়", "মাথা নোয়াল", "মাথা নোয়ালো", "মাথা নোয়াত", "মাথা নত", "নতজানু", "প্রণাম কর" }),
        ("sit",    new[] { "sat", "sitting", "seated", "बैठा", "बैठी", "बैठे", "বসল", "বসে" }),
        ("namaste", new[] { "praying", "prayed", "chanting", "chanted", "meditating", "जप कर", "प्रार्थना कर", "ध्यान कर", "पूजा कर",
                            "জপ কর", "প্রার্থনা কর", "ধ্যান কর", "পূজা কর" }),
        ("point",  new[] { "pointed", "pointing", "warned", "warning", "इशारा", "चेतावनी", "ইশারা", "দেখিয়ে", "সতর্ক কর" }),
        ("sleep", new[] { "slept", "asleep", "सो गया", "सो गई", "ঘুমিয়ে" }),
        ("laugh",  new[] { "laughed", "smiled", "हँसा", "हंसा", "मुस्कुरा", "হাসল", "হেসে" }),
        ("cry",    new[] { "wept", "cried", "रोया", "रोने", "কাঁদল", "কেঁদে" }),
        ("angry",  new[] { "furious", "shouted", "yelled", "गुस्से", "चिल्लाया", "रेगে", "রেগে", "চেঁচিয়ে" }),
        ("fall",   new[] { "fell", "tripped", "गिर पड़ा", "गिरा", "পড়ে গেল" }),
        ("think",  new[] { "wondered", "thought", "सोचा", "सोचने", "ভাবল", "ভাবতে" }),
        ("fly",    new[] { "flew", "flies", "fluttered", "उड़ा", "उड़ी", "उड़कर", "উড়ে", "উড়ল", "উড়ছিল" }),
    };

    private static readonly string[] SpeechVerbs =
    {
        "said", "says", "asked", "shouted", "cried", "replied", "whispered", "yelled", "screamed", "called", "laughed", "answered",
        "exclaimed", "told", "muttered", "added",
        "कहा", "कहने", "बोला", "बोली", "बोले", "पूछा", "चिल्लाया", "चिल्लाई", "चीखा", "जवाब", "फुसफुसाया", "ने",
        "বলল", "বললেন", "বলে", "বলল,", "জিজ্ঞেস", "চেঁচিয়ে", "চিৎকার", "উত্তর", "ফিসফিস", "বলে উঠল",
    };

    private static readonly string[] TogetherWords =
        { "with", "together", "both", "along with", "साथ", "संग", "मिलकर", "दोनों", "সঙ্গে", "সাথে", "নিয়ে", "দুজনে", "একসাথে" };

    private static readonly string[] HePronouns = { "he", "him", "his", "she", "her", "वह", "वो", "उसने", "उसे", "उसको", "उसका", "उसकी", "সে", "তিনি", "তাকে", "তার" };
    private static readonly string[] TheyPronouns = { "they", "them", "their", "वे", "उन्होंने", "उन्हें", "তারা", "ওরা" };

    private static readonly (string Prop, string[] Words)[] ExtraProps =
    {
        ("cart", new[] { "cart", "bullock cart", "बैलगाड़ी", "बैल गाड़ी", "গরুর গাড়ি" }),
        ("banyan", new[] { "banyan", "बरगद", "বটগাছ", "বট গাছ" }),
        ("tree", new[] { "tree", "पेड़", "পেড়", "গাছ" }),
        ("lamp", new[] { "lamp", "lantern", "diya", "दीया", "दिया", "लालटेन", "प्रदीप", "প্রদীপ", "লণ্ঠন", "হারিকেন" }),
        ("pot", new[] { "pot", "matka", "घड़ा", "मटका", "কলসি", "হাঁড়ি" }),
        ("basket", new[] { "basket", "टोकरी", "ঝুড়ি" }),
        ("haystack", new[] { "haystack", "hay", "भूसा", "খড়" }),
        // (with its endings: কুঁয়োর, কুয়োতে, कुएँ से - the English word is checked apart: "well, …" is no well)
        ("well", new[] { "कुआँ", "कुआं", "कुँआ", "कुंआ", "कुएँ", "कुएं", "कुँए", "कूप", "কুয়ো", "কূপ", "ইঁদারা", "ইন্দারা",
                         "কুয়ো", "কুয়ো", "কুঁয়ো", "কুঁয়ো",
                         "কুয়া", "কুয়া", "কুঁয়া", "কুঁয়া",
                         "পাতকুয়ো", "পাতকুয়ো" }),
    };

    // ------------------------------------------------------------------ 🗣 word by word: what the words do NOT mean
    private static string BothNuktas(string pattern) => pattern
        .Replace("য়", "য়").Replace("য়", "(?:য়|য়)")
        .Replace("ড়", "ড়").Replace("ড়", "(?:ড়|ড়)");

    private static Regex Phrases(IEnumerable<string> phrases, string tail = "") => new(
        @"(?<![\p{L}\p{M}])(?:" + string.Join("|", phrases.OrderByDescending(p => p.Length)
            .Select(p => BothNuktas(Regex.Escape(p).Replace(@"\ ", @"\s+")))) + @")(?![\p{L}\p{M}])" + tail,
        RegexOptions.IgnoreCase | RegexOptions.Compiled);

    /// <summary>
    /// An outcry that happens to hold a family word or a god's name is nobody: "কী অন্ধকার রে বাবা!" is "oh my, how
    /// dark" (no father), "बाप रे बाप", "हे राम", "oh boy", "oh brother", "holy cow" likewise.
    /// </summary>
    private static readonly Regex ExclaimRx = Phrases(new[]
    {
        "ওরে বাবা রে", "ওরে বাবা", "ও রে বাবা", "আরে বাবা", "রে বাবা", "বাবা রে বাবা", "বাবা রে", "বাবারে", "বাবা গো", "বাবাগো", "বাব্বা", "উরি বাবা",
        "ওরে বাপ রে", "ওরে বাপ", "বাপ রে বাপ", "বাপ রে", "বাপরে বাপ", "বাপরে", "ওরে মা রে", "ওরে মা", "হায় ভগবান", "হে ভগবান", "হায় রাম", "হে রাম",
        "রাম রাম", "দুগ্গা দুগ্গা", "দুর্গা দুর্গা", "হরি হরি",
        "अरे बाप रे बाप", "बाप रे बाप", "अरे बाप रे", "बाप रे", "अरे बाबा रे", "बाबा रे", "अरे बाबा", "मेरे बाप", "हे भगवान", "हाय राम", "हे राम",
        "राम राम", "अरे राम", "हाय दैया", "हाय रे", "हे माँ", "हे मां",
        "oh boy", "boy oh boy", "oh man", "man oh man", "man alive", "oh brother", "oh mother", "oh mama", "mamma mia", "oh my god", "oh god",
        "my god", "good god", "good lord", "dear lord", "oh lord", "holy cow", "holy moly", "holy smoke", "holy smokes", "good heavens",
        "for god's sake", "by god",
    });

    /// <summary>… and "মা গো!" / "ওমা!" / "ও মা!" / "ও বাবা!" when it is cried out by itself (not "মা গো, খেতে দাও").</summary>
    private static readonly Regex ExclaimAloneRx = Phrases(new[] { "মা গো", "মাগো", "ও মা গো", "ওমা", "ও মা", "ও বাবা", "ওরে বাবা", "मैया री", "अरी मैया" }, @"(?=\s*!)");

    /// <summary>The text with every such outcry blanked out (same length: positions in it stay the same).</summary>
    internal static string WithoutOutcries(string text) =>
        ExclaimAloneRx.Replace(ExclaimRx.Replace(text, m => new string(' ', m.Length)), m => new string(' ', m.Length));

    private static readonly string[] HomeBn = { "বাড়ি", "ঘর", "কুঁড়েঘর", "কুটির", "বাসা" };
    private const string HomeHi = "घर|मकान|कमरे|कमरा|झोपड़ी|कुटिया";
    private const string HomeEn = "house|home|hut|room|cottage|door|doorway";

    /// <summary>"outside the house", "বাড়ির বাইরে", "घर के बाहर": the house is named, but the scene is not in it.</summary>
    private static readonly Regex OutsideHomeRx = new(BothNuktas(
        $@"(?<![\p{{L}}\p{{M}}])(?:{string.Join("|", HomeBn)})(?:র|ের|এর)?\s+(?:থেকে\s+)?(?:বাইরে|বাইরেই|বাহিরে|বেরিয়ে|বেরিয়ে|বেরোল|বের\s+হ)" +
        $@"|(?<![\p{{L}}\p{{M}}])(?:{HomeHi})\s+(?:के|से)\s+(?:बाहर|निकल)" +
        $@"|\b(?:outside|out\s+of|out\s+from|leaving|left|stepped\s+out\s+of|in\s+front\s+of|behind)\s+(?:(?:the|his|her|my|their|our|its|a)\s+)?(?:\w+\s+)?(?:{HomeEn})\b"),
        RegexOptions.IgnoreCase | RegexOptions.Compiled);

    /// <summary>Out of doors, said in a word: the yard - or "outside" together with somebody going / standing there
    /// ("went outside", "বাইরে গেল"; "outside it was raining", told in a room, moves nobody).</summary>
    private static readonly Regex OutdoorsRx = new(BothNuktas(
        @"(?<![\p{L}\p{M}])(?:উঠোন|উঠান|আঙিনা|आँगन|आंगन)[\p{L}\p{M}]*" +
        @"|\b(?:outdoors|out\s+of\s+doors|courtyard|yard|backyard)\b" +
        @"|(?<![\p{L}\p{M}])(?:বাইরে|বাইরেই|বাহিরে)\s+(?:[\p{L}\p{M}]+\s+){0,3}(?:যাই|যাচ্ছ|গেল|গিয়ে|গেলাম|এল|এলো|এসে|বেরি|বেরো|দাঁড়ি|খেল)[\p{L}\p{M}]*" +
        @"|(?<![\p{L}\p{M}])बाहर\s+(?:[\p{L}\p{M}]+\s+){0,3}(?:गया|गई|गए|गयी|जा|आया|आई|आए|निकल|खड़|खेल)[\p{L}\p{M}]*" +
        @"|\b(?:go|goes|going|went|gone|came|come|comes|coming|stepped|steps|walked|walks|ran|runs|stood|stands|standing|play|plays|played|playing|waited|waiting|sat|sitting)\s+(?:\w+\s+){0,2}(?:outside|out\s+into)\b"),
        RegexOptions.IgnoreCase | RegexOptions.Compiled);

    /// <summary>On the way home - "বাড়ি ফিরছেন", "घर लौट रही थी", "walking home": home is where they are going, the
    /// scene is not inside it yet.</summary>
    private static readonly Regex HomewardRx = new(BothNuktas(
        $@"(?<![\p{{L}}\p{{M}}])(?:{string.Join("|", HomeBn)})(?:র|ের|এর)?\s+(?:ফিরছ|ফিরছিল|ফিরতে|ফিরে\s+আসছ|আসছ|যাচ্ছ|দিকে|পথে)[\p{{L}}\p{{M}}]*" +
        $@"|(?<![\p{{L}}\p{{M}}])(?:{HomeHi})\s+(?:(?:की\s+(?:ओर|तरफ़|तरफ))|(?:(?:वापस\s+)?(?:लौट|आ|जा)\s+रह[ाीे]))" +
        @"|\b(?:on\s+(?:the|his|her|my|their|our)\s+way\s+(?:back\s+)?home|(?:walking|walked|returning|heading|coming|going|came|went|ran|running|hurrying|hurried)\s+(?:back\s+)?home(?:ward)?|towards?\s+(?:the|his|her|my|their|our)\s+(?:house|home|hut))\b"),
        RegexOptions.IgnoreCase | RegexOptions.Compiled);

    /// <summary>"coming back from the field", "মাঠ থেকে … ফিরছেন", "खेत से लौट रहा": where somebody comes FROM is not
    /// where the scene is.</summary>
    private static readonly Regex ComesBackRx = new(
        @"(?<![\p{L}\p{M}])(?:ফিরছ|ফিরল|ফিরে|ফিরলেন|ফিরছিল|আসছ|এল|এলো|এলেন|लौट|वापस|आ\s+रह|आया|आई|आए)" +
        @"|\b(?:return(?:s|ed|ing)?|c(?:o|a)m(?:e|es|ing)\s+(?:back|home)|came\s+from|coming\s+from|back\s+from)\b",
        RegexOptions.IgnoreCase | RegexOptions.Compiled);
    private static readonly Regex FromPlaceRx = new(
        @"(?<w>[\p{L}\p{M}]+)\s+(?:থেকে|से)(?![\p{L}\p{M}])|\bfrom\s+(?:(?:the|his|her|my|their|our|a)\s+)?(?<w>[\p{L}]+(?:\s+[\p{L}]+)?)",
        RegexOptions.IgnoreCase | RegexOptions.Compiled);

    /// <summary>The text as it counts for "where is this scene": without the house somebody stands outside of or walks
    /// home to, and without the place somebody comes back from. Outdoors = it says "outside" / "the yard".</summary>
    private static (string Text, bool Outdoors) ForPlace(string text)
    {
        static string Blank(Match m) => new(' ', m.Length);
        // (a toy cart is no road to be on: see StorySense)
        if (Sense.Value?.Toy == true) text = VehicleRx.Replace(text, Blank);
        bool outdoors = OutsideHomeRx.IsMatch(text);
        var t = OutsideHomeRx.Replace(text, Blank);
        t = HomewardRx.Replace(t, Blank);
        // 🎬 "on the way to school", "স্কুলে যাওয়ার পথে": not there yet - the scene is out of doors, on the way
        if (OnTheWayRx.IsMatch(t))
        {
            t = OnTheWayRx.Replace(t, Blank);
            outdoors = true;
        }
        // 🎬 "স্কুলের ইউনিফর্ম", "গ্রামের ছেলে": OF the place - a thing or person that belongs to it, not where the scene is
        // ("নদীর ধারে", "বনের মধ্যে", "স্কুলের সামনে" do say where: the word after it is a position)
        t = OfPlaceRx.Replace(t, m => PlaceIn(m.Groups["p"].Value) is null ? m.Value : new string(' ', m.Groups["p"].Length) + m.Value[m.Groups["p"].Length..]);
        if (ComesBackRx.IsMatch(text)) t = FromPlaceRx.Replace(t, Blank);
        return (t, outdoors || OutdoorsRx.IsMatch(t));
    }

    private static readonly Regex OnTheWayRx = new(
        @"\bon\s+(?:the|my|his|her|their|our)\s+way\s+(?:back\s+)?to\s+(?:the\s+|my\s+|his\s+|her\s+)?[\p{L}'-]+(?:\s+[\p{L}'-]+)?" +
        // ("য়" is written as one sign or as "য" + a dot: both)
        @"|(?:[\p{L}\p{M}]+\s+){1,3}(?:যাও(?:\u09DF|\u09AF\u09BC)ার|যাবার|ফেরার|যেতে)\s+(?:পথে|সম(?:\u09DF|\u09AF\u09BC)|যেতে)|(?:[\p{L}\p{M}]+\s+){1,2}(?:जाते\s+(?:समय|हुए|वक़्त|वक्त)|के\s+रास्ते\s+में)",
        RegexOptions.IgnoreCase | RegexOptions.Compiled);
    private static readonly Regex OfPlaceRx = new(
        @"(?<![\p{L}\p{M}])(?<p>[\p{L}\p{M}]{2,}(?:ের|র))\s+(?!(?:ধারে|ধার|পাশে|পাশ|কাছে|কাছের|মধ্যে|মাঝে|মাঝখানে|ভিতরে|ভেতরে|ভিতর|ভেতর|সামনে|পিছনে|পেছনে|ওপারে|এপারে|উপর|উপরে|ওপর|ওপরে|নিচে|নীচে|দিকে|পাড়ে|পাড়ে|পথে|বাইরে|কিনারে|তীরে|চরে|ঘাটে|মাঠে|বুকে|মধ্য)(?![\p{L}\p{M}]))(?=[\p{L}\p{M}])",
        RegexOptions.Compiled);

    private static readonly Regex TermRx = new(
        @"বলা হয়|বলা হত|নামক|নামে পরিচিত|নাম হল|নাম ছিল|ডাকা হয়|শুনতে পা|শব্দ|আওয়াজ|कहा जाता|कहते हैं|नामक|नाम है|नाम था|आवाज़|आवाज|\b(?:called|named|known as|the word|the sound|a sound)\b",
        RegexOptions.IgnoreCase | RegexOptions.Compiled);

    /// <summary>"I": আমি, मैं, I (as a word of the telling, not inside quotes).</summary>
    private static readonly Regex IRx = new(@"(?<![\p{L}\p{M}])(?:আমি|আমিও|मैं|मैंने|मैँ)(?![\p{L}\p{M}])|(?<![\p{L}'’])I(?:'m|’m)?(?![\p{L}])", RegexOptions.Compiled);

    // (somebody is spoken TO: a line with "you" in it is speech, not the telling)
    private static readonly Regex YouRx = new(
        @"(?<![\p{L}\p{M}])(?:তুমি|তোমার|তোমাকে|তোমরা|তুই|তোর|তোকে|আপনি|আপনার|আপনাকে|तुम|तुम्हारा|तुम्हारी|तुम्हें|तू|तेरा|तेरी|आप|आपका|आपकी|आपको|you|your|yours)(?![\p{L}\p{M}])",
        RegexOptions.IgnoreCase | RegexOptions.Compiled);

    // running AFTER somebody
    private static readonly string[] ChaseWords =
        { "after", "chased", "chasing", "chase", "behind", "পিছনে", "পেছনে", "পিছু", "পিছু পিছু", "তাড়া", "के पीछे", "पीछे", "पीछा", "खदेड़" };

    // "X and Y": the word that joins two who do a thing together
    private static readonly HashSet<string> AndWords = new(StringComparer.OrdinalIgnoreCase) { "and", "আর", "ও", "এবং", "और", "तथा", "व" };

    /// <summary>
    /// "মোটা রাজা আর রোগা কুকুর হাঁটতে বেরল", "the king and his dog ran", "राजा और कुत्ता दौड़े": two of those named are
    /// joined by "and" (at most a describing word or two between them) - what the sentence tells, both do.
    /// </summary>
    private static bool JoinedByAnd(string bare, List<Entity> mentioned)
    {
        if (mentioned.Count < 2) return false;
        var spans = mentioned.Select(m => m.Words.Append(m.Name).Select(w => FindWord(bare, w, m.NeedCapital && IsAscii(w))).Where(p => p.At >= 0)
                                           .OrderBy(p => p.At).FirstOrDefault((At: -1, End: -1)))
                             .Where(p => p.At >= 0).OrderBy(p => p.At).ToList();
        for (int i = 0; i + 1 < spans.Count; i++)
        {
            if (spans[i + 1].At <= spans[i].End) continue;
            var between = TokenRx.Matches(bare[spans[i].End..spans[i + 1].At]).Select(m => m.Value).ToList();
            // (up to six words: the word books put a helper after a word - "রাজা king আর রোগা thin কুকুর")
            if (between.Count is >= 1 and <= 6 && between.Any(AndWords.Contains)) return true;
        }
        return false;
    }

    /// <summary>
    /// A story told by "I": who that is - the one the teller says he or she is ("আমি বড় মেয়ে", "मैं एक छोटा लड़का हूँ",
    /// "I am a little girl"). Null = not said (then nobody is drawn for "I").
    /// </summary>
    private static readonly Regex SpeakerLineRx = new(
        @"^\s*(?<name>[^:：\[\]()（）\r\n।!?.]{1,40}?)\s*(?:[(（][^)）]{1,48}[)）])?\s*[:：]\s*(?<text>.*)$", RegexOptions.Compiled);

    private static Entity? TellerOf(string text, List<Entity> entities)
    {
        // (only what is told: in a script, "Raju: I am a boy" is Raju speaking, not the narrator)
        var toldLines = text.Split('\n').Select(l => SpeakerLineRx.Match(l) is { Success: true } m
            ? (ScenePlanner.IsNarrator(m.Groups["name"].Value) ? m.Groups["text"].Value : "") : l);
        foreach (var sentence in toldLines.SelectMany(Sentences))
        {
            var bare = QuoteRx.Replace(sentence, " ");
            if (!IRx.IsMatch(bare) || TokenRx.Matches(bare).Count > 9) continue;
            var who = Mentions(bare, entities).Where(e => !e.Animal).ToList();
            // ("I am a big girl" - not "I saw a girl", "আমি মাকে ডাকলাম")
            if (who.Count == 1 && ActionOf(bare) is null && !Regex.IsMatch(bare, @"(?<![\p{L}\p{M}])(?:কে|को|saw|see|met|called|told|asked|with|have|had|has|my|আমার|मेरा|मेरी|मेरे)(?![\p{L}\p{M}])|কে(?![\p{L}\p{M}])",
                    RegexOptions.IgnoreCase))
            {
                // 🗣 … and only when the sentence SAYS who "I" am: "I" first, then the person, then the sentence ends
                // ("আমি বড় মেয়ে।", "मैं एक छोटा लड़का हूँ।", "I am a little girl."). Not "ঠাকুরদা চান যে আমি একটা গাছ পুঁতি"
                // (grandfather wants me to …), not "मैंने अज्जी से पूछा" (I asked grandmother): in both the other person
                // became the teller and spoke the child's whole story in an old voice.
                var toks = TokenRx.Matches(bare).ToList();
                int iAt = toks.FindIndex(t => IRx.IsMatch(t.Value));
                var (pAt, pEnd) = who[0].Words.Append(who[0].Name).Select(w => FindWord(bare, w, who[0].NeedCapital && IsAscii(w)))
                    .Where(p => p.At >= 0).OrderBy(p => p.At).FirstOrDefault((At: -1, End: -1));
                if (iAt < 0 || iAt > 1 || pAt < 0 || pAt < toks[iAt].Index) continue;
                if (toks[iAt].Value is "मैंने") continue;                                    // "I did …", not "I am …"
                int between = toks.Count(t => t.Index > toks[iAt].Index && t.Index < pAt);
                var after = toks.Where(t => t.Index >= pEnd).Select(t => t.Value).ToList();
                if (between > 4 || after.Count > 2) continue;
                if (after.Count > 0 && after[0] is "से" or "को" or "के" or "का" or "की" or "ने" or "पर" or "में" or "সাথে" or "সঙ্গে" or "কাছে" or "and" or "আর" or "और") continue;
                return who[0];
            }
        }
        return null;
    }

    /// <summary>The words of one part of a sentence round the place [at, end): for "is it denied?".</summary>
    private static bool DeniedAt(string text, int at, int end)
    {
        const string stops = ",;:।॥!?.\n—–";
        int from = at > 0 ? text.LastIndexOfAny(stops.ToCharArray(), at - 1) + 1 : 0;
        int to = text.IndexOfAny(stops.ToCharArray(), Math.Min(end, text.Length));
        if (to < 0) to = text.Length;
        return KeywordDetector.Denied(TokenRx.Matches(text[from..at]).Select(m => m.Value).ToList(),
                                      TokenRx.Matches(text[Math.Min(end, to)..to]).Select(m => m.Value).ToList());
    }

    private static readonly Dictionary<string, int> Numbers = new(StringComparer.OrdinalIgnoreCase)
    {
        ["two"] = 2, ["both"] = 2, ["pair"] = 2, ["three"] = 3, ["दो"] = 2, ["दोनों"] = 2, ["तीन"] = 3,
        ["দুটো"] = 2, ["দুটি"] = 2, ["দুই"] = 2, ["দুজন"] = 2, ["তিনটি"] = 3, ["তিনটে"] = 3, ["তিন"] = 3,
    };

    // ------------------------------------------------------------------ text helpers
    private static readonly Regex QuoteRx = new("[“\"«](?<q>[^”\"»]{1,600})[”\"»]|(?<=^|[\\s(—–-])‘(?<q>[^’]{1,600})’", RegexOptions.Compiled);
    private static readonly Regex ScriptLineRx = new(@"^\s*(?<name>[^:：\[\]()\r\n।!?.""“”]{1,30}?)\s*[:：]\s*(?<text>.+)$", RegexOptions.Compiled);
    private static readonly Regex TokenRx = new(@"[\p{L}\p{M}\p{Nd}']+", RegexOptions.Compiled);

    private static bool IsAscii(string s) => s.All(c => c < 128);

    /// <summary>
    /// Indian-language words take endings: Hindi only vowel signs (गाय → गायों, but not गायब "vanished", बाज → not बाजार),
    /// Bengali case endings (কৃষক → কৃষকের, গরু → গরুটা / গরুগুলো, but মা → not মানুষ).
    /// </summary>
    private static readonly string[] BengaliEndings =
        { "টি", "টা", "টো", "গুলো", "গুলি", "রা", "েরা", "েরাও", "রাও", "দের", "দেরকে", "কে", "র", "ের", "এর", "য়ের", "য়ে", "তে", "ে", "ও", "ই", "টির", "টার", "কেই", "গুলোর", "গুলোকে" };

    private static bool IsMark(char c) => char.GetUnicodeCategory(c) is
        System.Globalization.UnicodeCategory.NonSpacingMark or System.Globalization.UnicodeCategory.SpacingCombiningMark;

    private static bool EndingOk(string word, string ending)
    {
        if (ending.Length == 0) return true;
        bool bengali = word.Any(c => c is >= 'ঀ' and <= '৿');
        // (Bengali: only its own endings. "হাঁসি" is not the duck "হাঁস", and "মাটি" / "মাটির" - soil - is not "মা" with
        // an article: a word of one or two letters does not take "টি / টা")
        if (bengali) return BengaliEndings.Contains(ending) && !(word.Length <= 2 && ending.StartsWith('ট'));
        if (ending.All(IsMark)) return true;                          // गायों, लड़के, किसानों
        if (ending.Length >= 2 && ending[..^1].All(IsMark) && ending[^1] == 'ं') return true;
        return false;
    }

    /// <summary>Where (character index) a word or phrase occurs in the text; -1 = not there.</summary>
    private static int IndexOfWord(string text, string word, bool needCapital = false) => FindWord(text, word, needCapital).At;

    private static readonly System.Collections.Concurrent.ConcurrentDictionary<(string, bool), Regex> WordRx = new();

    /// <summary>The first occurrence of a word or phrase: where it starts and where the written word (with its
    /// ending: oxen → "ox", কৃষকের → "কৃষক") ends; At -1 = not there.</summary>
    private static (int At, int End) FindWord(string text, string word, bool needCapital = false)
    {
        if (word.Length == 0) return (-1, -1);
        if (IsAscii(word))
        {
            var rx = WordRx.GetOrAdd((word, needCapital), k => new Regex($@"(?<![\p{{L}}\p{{M}}]){Regex.Escape(k.Item1)}(?:s|es)?(?![\p{{L}}\p{{M}}])",
                (k.Item2 ? RegexOptions.None : RegexOptions.IgnoreCase) | RegexOptions.Compiled));
            var m = rx.Match(text);
            return m.Success ? (m.Index, m.Index + m.Length) : (-1, -1);
        }
        int from = 0;
        while (from < text.Length)
        {
            int i = text.IndexOf(word, from, StringComparison.Ordinal);
            if (i < 0) return (-1, -1);
            bool startOk = i == 0 || !char.IsLetter(text[i - 1]) && !IsMark(text[i - 1]);
            int end = i + word.Length;
            int stop = end;
            while (stop < text.Length && (char.IsLetter(text[stop]) || IsMark(text[stop]))) stop++;
            if (startOk && EndingOk(word, text[end..stop])) return (i, stop);
            from = i + 1;
        }
        return (-1, -1);
    }

    private static bool HasAny(string text, IEnumerable<string> words) => words.Any(w => IndexOfWord(text, w) >= 0);

    /// <summary>Sentences (quotes stay whole).</summary>
    internal static List<string> Sentences(string paragraph)
    {
        var list = new List<string>();
        var sb = new StringBuilder();
        bool inQuote = false;
        for (int i = 0; i < paragraph.Length; i++)
        {
            char ch = paragraph[i];
            sb.Append(ch);
            if (ch is '“' or '«') inQuote = true;
            else if (ch is '”' or '»') inQuote = false;
            else if (ch == '"') inQuote = !inQuote;
            if (!inQuote && ch is '.' or '!' or '?' or '।' or '॥')
            {
                // "…!" followed by a closing quote / more marks stays in this sentence
                while (i + 1 < paragraph.Length && paragraph[i + 1] is '.' or '!' or '?' or '”' or '"' or '’' or '»')
                {
                    i++;
                    sb.Append(paragraph[i]);
                    if (paragraph[i] is '”' or '»' or '"') inQuote = false;
                }
                // the attribution after a quote ("…!" said the farmer.) belongs to the same sentence
                if (sb.ToString().TrimEnd().EndsWith('”') || sb.ToString().TrimEnd().EndsWith('"'))
                {
                    var rest = paragraph[(i + 1)..].TrimStart();
                    if (rest.Length > 0 && char.IsLower(rest[0])) continue;
                }
                if (sb.ToString().Trim().Length > 0) list.Add(sb.ToString().Trim());
                sb.Clear();
            }
            else if (!inQuote && ch is '”' or '»' or '"' && i >= 1 && paragraph[i - 1] is '.' or '!' or '?' or '।' or '॥')
            {
                // a quote that ends its own sentence (“… खाब।” গোপাল বলল …): the next speaker starts a new sentence,
                // unless an English attribution follows in small letters (“…!” said the farmer)
                var rest = paragraph[(i + 1)..].TrimStart();
                if (rest.Length > 0 && char.IsLower(rest[0])) continue;
                if (sb.ToString().Trim().Length > 0) list.Add(sb.ToString().Trim());
                sb.Clear();
            }
        }
        if (sb.ToString().Trim().Length > 0) list.Add(sb.ToString().Trim());
        return list;
    }

    // ------------------------------------------------------------------ the people / animals of the story
    internal sealed class Entity
    {
        public HashSet<string> Traits = new();     // old, fat, tall, poor, rich, little, huge (new characters)
        public List<string> Extras = new();        // what the story says they hold / wear
        public string? Role;                       // farmer, king … (what a name stands for: Ramu the farmer)
        public string Name = "";
        public string Key = "";              // role key or "lib:<id>"
        public bool Teller;                  // 🗣 the one an "I" story is told by, when the story does not say who
        public string Base = "man";
        public bool Animal;
        public CharacterProfile? Library;     // the library character it is
        public string Source = "new";         // library | yours | new
        public string? Note;
        public string[] Words = Array.Empty<string>();
        public bool NeedCapital;
        public readonly SortedSet<int> Scenes = new();
    }

    /// <summary>The body used for a character that is not in the library, from its name ("Farmer" → man, "Ox" → cow).</summary>
    public static string? BaseForRole(string name)
    {
        name = MyWords.MeaningOf(name) ?? name;         // 📖 a name that is one of the user's own words ("Jola" = weaver)
        var n =CharacterStore.Normalize(System.Text.RegularExpressions.Regex.Replace(name, @"\s+\d+$", ""));
        foreach (var r in Roles)
            if (CharacterStore.Normalize(r.Display) == n || r.Words.Any(w => CharacterStore.Normalize(w) == n))
                return r.Base;
        if (IsAscii(n) && n.Length >= 4)
            foreach (var r in Roles)
                if (r.Words.Any(w => !IsAscii(w) && SameName(w, n)))
                    return r.Base;
        // 👑 describing words in the name ("Fatty King", "Old Farmer", "মোটা রাজা", "बूढ़ा किसान"): the role from the rest,
        // the body from the describing words (before 2026-11-21 the whole name had to be a role word, so "Fatty King"
        // became a plain man in a kurta - no crown, not fat)
        var (rest, traits) = SplitTraits(name);
        if (traits.Count > 0)
        {
            if (rest.Length == 0) return BaseWithTraits("man", traits);          // ("Motu", "Fatty": a round man)
            if (BaseForRole(rest) is { } rb) return BaseWithTraits(rb, traits);
        }
        // 🌐 a word the lists do not know, looked up on the internet ("Sultan" → king): Services/WordLookup.cs
        return WordLookup.RoleFor(name) is { } found ? Roles.FirstOrDefault(r => r.Key == found)?.Base : null;
    }

    /// <summary>
    /// The first person or animal a description names ("an old fisherman with a white moustache …" → fisherman;
    /// "একটি বুড়ো চাষি" → farmer): the role, its usual name and its body. Word lists only - nothing is looked up on
    /// the internet here (a long description has many words that are no names). Null = it names nobody.
    /// </summary>
    /// <summary>🐾 the words that name an animal or bird of this base (for its calls: Services/AnimalSounds.cs)</summary>
    /// <summary>🐾 Every animal and bird the studio knows a word for, with those words in English, Hindi and Bengali
    /// ("cat", "बिल्ली", "বিড়াল" → cat; "bird", "tailor bird", "টুনটুনি", "পাখি" → the small bird). The Characters page
    /// reads a description with the same words as the story reader (GET /api/options: animalWords).</summary>
    public static IEnumerable<(string Base, string[] Words)> AnimalRoleWords() =>
        BuiltinRoles.Where(r => r.Animal && r.Key != YoungKey).Select(r => (r.Base, r.Words));

    public static IEnumerable<string> AnimalWords(string animalBase) =>
        Roles.Where(r => r.Animal && r.Base == animalBase).SelectMany(r => r.Words).Append(animalBase).Distinct();

    public static (string Key, string Display, string Base, bool Animal)? RoleInWords(string? text)
    {
        if (string.IsNullOrWhiteSpace(text)) return null;
        var t = RomanWords.Expand(Literal(text));
        (int At, int Len, Role R)? best = null;
        foreach (var r in Roles)
            foreach (var w in r.Words)
            {
                int at = IndexOfWord(t, w);
                // the earliest word counts; of two that start together the longer one ("old woman" before "woman")
                if (at >= 0 && (best is null || at < best.Value.At || (at == best.Value.At && w.Length > best.Value.Len)))
                    best = (at, w.Length, r);
            }
        // plain "a man / a woman / a lady" (no role of its own in the lists)
        foreach (var (w, b, name) in new[] { ("woman", "woman", "Woman"), ("lady", "woman", "Woman"), ("man", "man", "Man"), ("মহিলা", "woman", "Woman"),
                     ("নারী", "woman", "Woman"), ("পুরুষ", "man", "Man"), ("লোক", "man", "Man"), ("औरत", "woman", "Woman"), ("महिला", "woman", "Woman"), ("आदमी", "man", "Man") })
        {
            int at = IndexOfWord(t, w);
            if (at >= 0 && (best is null || at < best.Value.At))
                best = (at, w.Length, new Role(b, name, b, null, false, Array.Empty<string>()));
        }
        return best is { } hit ? (hit.R.Key, hit.R.Display, hit.R.Base, hit.R.Animal) : null;
    }

    /// <summary>The role a name stands for ("Farmer", "किसान", "Old man 2" → "farmer" / "oldman"), or null.</summary>
    public static string? RoleKeyFor(string name)
    {
        name = MyWords.MeaningOf(name) ?? name;         // 📖 (as above)
        var n =CharacterStore.Normalize(System.Text.RegularExpressions.Regex.Replace(name, @"\s+\d+$", ""));
        foreach (var r in Roles)
            if (CharacterStore.Normalize(r.Display) == n || r.Words.Any(w => CharacterStore.Normalize(w) == n))
                return r.Key;
        // a Hindi / Bengali role word typed in Latin letters as a speaker ("Bhikhari:" = भिखारी, "Kisan:" = किसान)
        if (IsAscii(n) && n.Length >= 4)
            foreach (var r in Roles)
                if (r.Words.Any(w => !IsAscii(w) && SameName(w, n)))
                    return r.Key;
        var (rest, traits) = SplitTraits(name);                                   // 👑 ("Fatty King" → king)
        if (traits.Count > 0 && rest.Length > 0 && RoleKeyFor(rest) is { } rk) return rk;
        return WordLookup.RoleFor(name) is { } found && Roles.Any(r => r.Key == found) ? found : null;
    }

    private static readonly Regex ClothColourRx = new(
        @"\b(?<deep>deep|dark|bright|light|pale)?[\s-]*(?<c>red|crimson|maroon|saffron|orange|white|black|blue|green|yellow|brown|grey|gray|pink|purple)\b[^.;:]{0,45}?\b(cloth|clothing|clothes|costume|robe|robes|dress|kurta|dhoti|saree|sari|garment|garments|attire|lungi|outfit)",
        RegexOptions.IgnoreCase | RegexOptions.Compiled);

    /// <summary>
    /// 🖼 A person the text describes in so many words ("Lakshmi Acharyi, an elderly … mystic. He is exceptionally
    /// tall, with dark skin, a large bald head … He wears deep-red ritual clothing, rudraksha necklaces …") is drawn
    /// that way: the sentences that name them and the "He … / She … / His …" sentences right after are read for age,
    /// height, skin, hair, the colour and kind of the clothes and what they wear. Word lists only (no AI). Returns what
    /// was taken over, for the note in the log.
    /// </summary>
    public static List<string> ApplyDescription(CharacterProfile c, string? text, string name)
    {
        var done = new List<string>();
        if (string.IsNullOrWhiteSpace(text) || Catalog.IsAnimal(c.Base) || c.Base == "ghost") return done;
        var first = TokenRx.Match(name).Value;
        if (first.Length < 2) return done;
        var about = new List<string>();
        foreach (var block in text.Replace("\r\n", "\n").Split('\n'))
        {
            bool on = false;
            foreach (var s in Sentences(block))
            {
                var bare = s.Trim();
                bool names = IndexOfWord(bare, first, IsAscii(first)) >= 0;
                bool goesOn = on && Regex.IsMatch(bare, @"^(he|she|his|her)\b", RegexOptions.IgnoreCase);
                on = names || goesOn;
                if (on) about.Add(bare.ToLowerInvariant());
            }
        }
        if (about.Count == 0) return done;
        var d = " " + string.Join(" . ", about) + " ";
        bool Has(params string[] words) => words.Any(w => d.Contains(w, StringComparison.Ordinal));
        bool woman = c.Base is "woman" or "girl" or "oldwoman" or "fatwoman" or "teengirl";
        void Extra(string e, string say)
        {
            if (!Catalog.Has(Catalog.Extras, e) || c.Extras.Contains(e)) return;
            if (e is "beard" or "longbeard") c.Extras.RemoveAll(x => x is "beard" or "longbeard");
            if (e is "turban" or "crown" or "cap") c.Extras.RemoveAll(x => x is "turban" or "crown" or "cap");
            c.Extras.Add(e);
            done.Add(say);
        }

        if (Has("elderly", " aged ", "old man", "old woman", "very old", "grey-haired", "white-haired", "বৃদ্ধ", "বুড়ো", "बूढ़ा", "वृद्ध")
            && c.Base is "man" or "tallman" or "fatman" or "woman" or "fatwoman")
        {
            c.Base = woman ? "oldwoman" : "oldman";
            c.Voice = Catalog.VoiceForBase(c.Base);
            c.HairColor = "#e6e3dc";
            done.Add("old");
        }
        if (Has("exceptionally tall", "very tall", "towering", "giant", "6 feet", "7 feet", "six feet", "seven feet")) { c.Size = Math.Max(c.Size, 1.16); done.Add("very tall"); }
        else if (Has(" tall")) { c.Size = Math.Max(c.Size, 1.1); done.Add("tall"); }
        if (Has("bald") && !woman) { c.Hair = "bald"; done.Add("bald head"); }
        else if (Has("long hair", "matted hair", "dreadlocks", "jata")) { c.Hair = "long"; done.Add("long hair"); }
        if (Has("dark skin", "dark-skinned", "dark complexion", "dusky", "black skin", "কালো গায়ের", "सांवला", "साँवला")) { c.Skin = "#8a5637"; done.Add("dark skin"); }
        else if (Has("fair skin", "fair-skinned", "fair complexion", "pale skin")) { c.Skin = "#f0c8a0"; done.Add("fair skin"); }
        if (!woman && Has("ritual", "occult", "mystic", "tantrik", "tantric", "ascetic", "sorcerer", "shaman", "exorcist", "গুনিন", "ওঝা", "তান্ত্রিক", "ओझा", "तांत्रिक")
            && c.Outfit is "kurta" or "shirt" or "lungi" or "dhoti" or "")
        {
            c.Outfit = "robe";
            done.Add("ritual robe");
        }
        if (ClothColourRx.Match(d) is { Success: true } cm)
        {
            var deep = cm.Groups["deep"].Value.ToLowerInvariant();
            string col = cm.Groups["c"].Value.ToLowerInvariant() switch
            {
                "red" => deep is "deep" or "dark" ? "#8e1b1b" : "#c0392b", "crimson" => "#a01c2c", "maroon" => "#6e1a1a",
                "saffron" or "orange" => "#e67e22", "white" => "#f4f1e8", "black" => "#26221f",
                "blue" => deep is "deep" or "dark" ? "#1f3a6e" : "#2e86de", "green" => deep is "deep" or "dark" ? "#1e5631" : "#27ae60",
                "yellow" => "#f1c40f", "brown" => "#7a5230", "grey" or "gray" => "#7f8c8d", "pink" => "#e88ca8", _ => "#8e44ad",
            };
            c.Top = col;
            c.Bottom = col;
            done.Add($"{(deep.Length > 0 ? deep + " " : "")}{cm.Groups["c"].Value.ToLowerInvariant()} clothes");
        }
        if (Has("necklace", "rudraksha", "beads", "garland", " mala", "রুদ্রাক্ষ", "মালা", "रुद्राक्ष", "माला")) Extra("necklace", "necklaces / beads");
        if (Has("vermilion", "tilak", "sindoor", "mark on his forehead", "forehead mark", "তিলক", "সিঁদুর", "तिलक", "सिंदूर")) Extra(woman ? "bindi" : "tilak", "mark on the forehead");
        if (!woman && !Has("no beard", "beardless", "clean-shaven", "clean shaven"))
        {
            if (Has("long beard", "flowing beard", "white beard")) Extra("longbeard", "long beard");
            else if (Has(" beard")) Extra("beard", "beard");
            if (Has("mustache", "moustache")) Extra("mustache", "mustache");
        }
        if (Has("walking stick", " staff", " cane", "লাঠি", "लाठी")) Extra("stick", "stick");
        if (Has("turban", "pagri", "পাগড়ি", "पगड़ी")) Extra("turban", "turban");
        if (Has("glasses", "spectacles", "চশমা", "चश्मा")) Extra("glasses", "glasses");
        if (Has("shawl", "চাদর", "शॉल")) Extra("shawl", "shawl");
        return done;
    }

    private static readonly string[] GatherWords =
    {
        "gathered", "gather", "gathering", "crowd", "murmur", "murmuring", "murmured", "whispering among", "stood around", "standing around",
        "in a circle", "huddled", "assembled", "meeting", "panchayat", "discussing", "discussed", "gossip", "gossiping",
        "भीड़", "इकट्ठा", "इकट्ठे", "जमा हो", "जमा थे", "फुसफुसा", "कानाफूसी", "खुसर-फुसर", "खुसुर-फुसुर", "घेरकर", "घेर कर", "पंचायत", "चर्चा", "सभा",
        "ভিড়", "ভীড়", "জড়ো", "জটলা", "ফিসফিস", "কানাকানি", "গুঞ্জন", "ঘিরে", "সভা", "পঞ্চায়েত", "বলাবলি", "আলোচনা", "গুজগুজ",
    };

    /// <summary>The words say people have come together and talk among themselves ("the villagers gathered", "ভিড়", "कानाफूसी").</summary>
    public static bool SpeaksOfGathering(string? text) => !string.IsNullOrWhiteSpace(text) && HasAny(RomanWords.Expand(Literal(text)), GatherWords);

    /// <summary>
    /// A speaker written with a number stuck to the name ("Villagers1:", "Villager 1:", "Soldier2:") - the name the
    /// story reader uses for that person: the first of a kind is the role's own name ("Villager" - the same one the
    /// narration's "an old villager" brings into the scene), the others get the number ("Villager 2"). A name
    /// without a number comes back as it is.
    /// </summary>
    public static string SpeakerAlias(string name)
    {
        var m = System.Text.RegularExpressions.Regex.Match(name.Trim(), @"^(?<w>.*?[^\d\s#\-_])[\s#\-_]*(?<n>\d{1,2})$");
        if (!m.Success) return name.Trim();
        var w = m.Groups["w"].Value.Trim();
        int num = int.Parse(m.Groups["n"].Value);
        var key = RoleKeyFor(w);
        var display = key is null ? w : Roles.FirstOrDefault(r => r.Key == key)?.Display ?? w;
        // (a role word in other letters keeps its letters: "গ্রামবাসী 1" → "গ্রামবাসী")
        if (key is not null && !IsAscii(CharacterStore.Normalize(w))) display = w;
        return num <= 1 && key is not null ? display : $"{display} {Math.Max(1, num)}";
    }

    /// <summary>Exactly one of the role words of the studio's lists ("farmer", "boatman", "tiger") - no names, no guessing.</summary>
    public static bool IsRoleWord(string word)
    {
        var n = CharacterStore.Normalize(word);
        return n.Length > 0 && Roles.Any(r => CharacterStore.Normalize(r.Display) == n || r.Words.Any(w => CharacterStore.Normalize(w) == n));
    }

    /// <summary>A word the studio's own lists know: a role ("king", "किसान") or a name on the name lists.</summary>
    public static bool KnownWord(string name)
    {
        var n = CharacterStore.Normalize(name);
        return MaleNames.Contains(name.Trim()) || FemaleNames.Contains(name.Trim())
               || Roles.Any(r => CharacterStore.Normalize(r.Display) == n || r.Words.Any(w => CharacterStore.Normalize(w) == n));
    }

    public static StoryDraft Draft(string story, IReadOnlyList<CharacterProfile> library, bool narratorTells = false)
    {
        var notes = new List<string>();
        // (🔤 one spelling for every letter: "য়", "ড়", "ज़" are written as one sign by some keyboards and as two by others -
        // the word lists of the studio use two. Without this "ময়ূর", "বাড়ি", "মায়ের" of such a text were not known at all.)
        var text = (story ?? "").Replace("\r\n", "\n").Trim().Normalize(System.Text.NormalizationForm.FormC);
        if (text.Length == 0) throw new ArgumentException("Write or paste a story first.");
        text = DashSpeech(text);
        // (who the story is about is read once before, so that a sentence which names one of them is known as told)
        var known = BuildEntities(Literal(text), library);
        text = CommaSpeech(text, s => Mentions(s, known).Any(e => e.Key.StartsWith("name:") || e.Key.StartsWith("lib:")));

        var entities = BuildEntities(Literal(text), library);
        ChildrenOfTheStory(text, entities);
        SetSense(text, entities);
        // 🗣 A story told by "I" ("আমি … দেখতে পাচ্ছি", "मैं …", "I saw …") is told by SOMEBODY: when the story does not say
        // who ("I am a little girl"), a child of the library tells it - on screen, in a child's voice. Before, such a
        // story had nobody: every line went to the narrator and what "I" did was done by no one.
        if (ToldByI(text) && TellerOf(WithoutOutcries(text), entities) is null && DefaultTeller(entities, library, text) is { } who)
        {
            entities.Add(who);
            notes.Add($"🗣 The story is told by “I”: {who.Name} tells it on screen, in {who.Name}'s own voice. " +
                      "(Somebody else: choose them under “Played by” in the character table, or set a line back to 🎙 Narrator.)");
        }
        return DraftScenes(text, entities, notes, narratorTells);
    }

    // 💬 Speech written the old Bengali way, with a dash and no quotation marks: "মা ডেকে বল্লেন—শোন্ একটা কথা বলি শঙ্কর।
    // তোর বাবার শরীর ভালো নয়।", "শঙ্কর বললে—উঃ …", or a paragraph that begins with "—". It is the same as speech in
    // quotes: the one who says it speaks it. (Whole novels written this way were read by the narrator from end to end.)
    /// <summary>Marks a line that is TOLD (not said in the story) but given to the one it is about.</summary>
    private const string ToldMark = "\u0001told";

    private static readonly Regex DashSaidRx = new(
        @"(?<verb>(?<![\p{L}\p{M}])(?:বল্লেন|বল্লে|বললে|বললেন|বলল|বললো|বলিল|বলিলেন|বলে উঠল|বলে উঠলেন|জিজ্ঞাসা করলেন|জিজ্ঞাসা করলে|জিজ্ঞাসা করল|জিজ্ঞেস করলেন|জিজ্ঞেস করলে|জিজ্ঞেস করল|উত্তর দিলেন|উত্তর দিলে|উত্তর দিল|कहा|बोला|बोली|बोले|पूछा|said|asked|replied|cried))\s*[—–]\s*(?<said>[^\n]+)",
        RegexOptions.IgnoreCase | RegexOptions.Compiled);
    private static readonly Regex DashLineRx = new(@"(?m)^(?<lead>[ \t]*)[—–]\s*(?<said>[^\n]+)$", RegexOptions.Compiled);
    private static readonly Regex ToldAgainRx = new(@"^\W*(?:তারপর|এরপর|অতঃপর|তখন|then|after that|फिर|तब|उसके बाद)(?![\p{L}\p{M}])", RegexOptions.IgnoreCase | RegexOptions.Compiled);

    internal static string DashSpeech(string text)
    {
        if (text.IndexOf('—') < 0 && text.IndexOf('–') < 0) return text;
        static string Quoted(string said)
        {
            if (said.IndexOfAny(new[] { '"', '“', '”', '«', '»' }) >= 0) return "";      // (already has quotes: left alone)
            // what is said ends where the telling goes on: "… না? তারপর সে কাগজটা খুললে।"
            var parts = Sentences(said);
            int n = parts.Count;
            for (int i = 1; i < parts.Count; i++) if (ToldAgainRx.IsMatch(parts[i])) { n = i; break; }
            var speech = string.Join(" ", parts.Take(n)).Trim();
            var rest = string.Join(" ", parts.Skip(n)).Trim();
            return speech.Length == 0 ? "" : "“" + speech + "”" + (rest.Length > 0 ? " " + rest : "");
        }
        text = DashSaidRx.Replace(text, m => Quoted(m.Groups["said"].Value) is { Length: > 0 } q ? m.Groups["verb"].Value + ", " + q : m.Value);
        return DashLineRx.Replace(text, m => Quoted(m.Groups["said"].Value) is { Length: > 0 } q ? m.Groups["lead"].Value + q : m.Value);
    }

    // 💬 Speech written without quotation marks, the way many Bengali and Hindi stories are typed (2026-11-30):
    // "গুল্টু বুক ফুলিয়ে বলল, এই পুঁচকে পাখি! তোর ছানাগুলোকে দে তো, আমার খুব খিদে পেয়েছে।" What follows the word of saying
    // and its comma is what was said - to the end of that sentence, and on through the next sentences as long as
    // they still speak as "I / you" ("আপনি এসেছেন মহারাজ?", "কী সৌভাগ্য আমার!"). It gets its quotation marks, so the one
    // who says it speaks it (with a moving mouth), its "I" is not taken for somebody telling the whole story, and
    // the people it only speaks to or about are read as spoken of. A sentence that tells again is left as it is.
    private static readonly Regex CommaSaidRx = new(
        @"^(?<head>.*?(?<![\p{L}\p{M}])(?:বলল|বললো|বললেন|বলত|বলতো|বলতেন|বলে\s+উঠল|বলে\s+চলল|ভাবল|ভাবলো|ভাবত|জিজ্ঞেস\s+করল|জিজ্ঞাসা\s+করল|হাঁক\s+ছাড়ল|হাঁক\s+দিল|চেঁচিয়ে\s+উঠল|চিৎকার\s+করে\s+উঠল|ডাকল|ডাকত|ডাক\s+দিল|উত্তর\s+দিল|জবাব\s+দিল|ইশারা\s+করল|গান\s+গাইল|আওয়াজ\s+এল" +
        @"|कहा|बोला|बोली|बोले|पूछा|सोचा|चिल्लाया|चिल्लाई|said|asked|shouted|cried|replied|thought|answered|whispered))\s*[,:—–]\s*(?<said>\S.*)$",
        RegexOptions.IgnoreCase | RegexOptions.Compiled | RegexOptions.Singleline);
    private static readonly Regex SpokenOnRx = new(
        @"(?<![\p{L}\p{M}])(?:আমি|আমিও|আমার|আমায়|আমাকে|আমরা|আমাদের|তুমি|তোমার|তোমাকে|তোমরা|তুই|তোর|তোকে|তোরা|তোদের|আপনি|আপনার|আপনাকে|আপনারা" +
        @"|मैं|मैंने|मेरा|मेरी|मेरे|मुझे|तुम|तुम्हारा|तुम्हारी|तुम्हें|तू|तेरा|तेरी|आप|आपका|आपकी|आपको)(?![\p{L}\p{M}])|(?<![\p{L}'’])(?:I|my|you|your)(?![\p{L}])",
        RegexOptions.IgnoreCase | RegexOptions.Compiled);

    internal static string CommaSpeech(string text, Func<string, bool>? namesSomebody = null)
    {
        static bool HasQuote(string s) => s.IndexOfAny(new[] { '"', '“', '”', '«', '»' }) >= 0;
        var lines = text.Split('\n');
        for (int li = 0; li < lines.Length; li++)
        {
            var line = lines[li];
            // (a script line "Raju: …" is spoken already; a line with quotation marks is left to its own marks)
            if (line.Trim().Length == 0 || HasQuote(line) || ScriptLineRx.IsMatch(line) && TokenRx.Matches(ScriptLineRx.Match(line).Groups["name"].Value).Count <= 3) continue;
            var parts = Sentences(line);
            var made = new List<string>();
            bool open = false, any = false;
            foreach (var raw in parts)
            {
                var s = raw.Trim();
                if (s.Length == 0) continue;
                if (CommaSaidRx.Match(s) is { Success: true } m && m.Groups["said"].Value.Any(char.IsLetter))
                {
                    made.Add(m.Groups["head"].Value + ", “" + m.Groups["said"].Value.Trim() + "”");
                    open = any = true;
                }
                // (… and its short outcries and questions that tell of no movement: "বাহ! কচি ছানার গন্ধ পাচ্ছি!" - while
                // "…ধপাস করে পড়ল ফুলের ঝোপে!" is told, not said)
                else if (open && !ToldAgainRx.IsMatch(s) && (SpokenOnRx.IsMatch(s)
                         || (s[^1] is '!' or '?') && TokenRx.Matches(s).Count <= 12 && ActionOf(s) is null && namesSomebody?.Invoke(s) != true))
                    made[^1] = made[^1][..^1] + " " + s + "”";
                else
                {
                    made.Add(s);
                    open = false;
                }
            }
            if (any) lines[li] = string.Join(" ", made);
        }
        return string.Join("\n", lines);
    }

    private static readonly Regex FirstPersonRx = new(
        @"(?<![\p{L}\p{M}])(?:আমি|আমিও|আমার|আমায়|আমাকে|আমাদের|আমরা|मैं|मैंने|मेरा|मेरी|मेरे|मुझे|हम|हमारा|हमारी|हमारे)(?![\p{L}\p{M}])|(?<![\p{L}'’])(?:I|My|my|We|we|our|me)(?![\p{L}])",
        RegexOptions.Compiled);

    /// <summary>Is the story told by "I"? At least three of its sentences (outside what is spoken in quotes), and at
    /// least a fifth of them, speak of "I / my / we".</summary>
    public static bool ToldByI(string text)
    {
        var all = Sentences(Regex.Replace(text, @"\s+", " ")).Select(s => QuoteRx.Replace(s, " ")).Where(s => s.Any(char.IsLetter)).ToList();
        int mine = all.Count(s => FirstPersonRx.IsMatch(s));
        return mine >= 3 && mine * 5 >= all.Count;
    }

    /// <summary>The child who tells an "I" story that does not say who "I" is: a girl of the library who is not
    /// already somebody in the story (else a boy).</summary>
    private static Entity? DefaultTeller(List<Entity> entities, IReadOnlyList<CharacterProfile> library, string? storyText = null)
    {
        bool Free(CharacterProfile c) => !entities.Any(e => e.Library?.Id == c.Id || SameName(e.Name, c.Name));
        // (Hindi says whether "I" is a boy or a girl in its verbs: "मैं रुकना नहीं चाहता", "मैं सो गया" - a boy;
        // "मैं चाहती", "मैं गई" - a girl. Bengali and English do not: a girl, as before.)
        var mine = string.Join(" ", Sentences(Regex.Replace(storyText ?? "", @"\s+", " ")).Select(s => QuoteRx.Replace(s, " ")).Where(s => Regex.IsMatch(s, @"(?<![\p{L}\p{M}])मैं(?![\p{L}\p{M}])")));
        int he = Regex.Matches(mine, @"(?<![\p{L}\p{M}])(?:चाहता|गया|उठा|करता|जाता|आया|था|रहा|सकता|लगा|खाता|देखता|सोया|बोला|पहुँचा|पहुंचा)(?![\p{L}\p{M}])").Count;
        int she = Regex.Matches(mine, @"(?<![\p{L}\p{M}])(?:चाहती|गई|गयी|उठी|करती|जाती|आई|आयी|थी|रही|सकती|लगी|खाती|देखती|सोई|बोली|पहुँची|पहुंची)(?![\p{L}\p{M}])").Count;
        bool boy = he > she;
        var c = (boy ? null : library.FirstOrDefault(x => x.Id == "tuni" && Free(x)))
                ?? library.FirstOrDefault(x => x.Builtin && x.Base == (boy ? "boy" : "girl") && Free(x))
                ?? library.FirstOrDefault(x => x.Builtin && x.Base == (boy ? "girl" : "boy") && Free(x));
        return c is null ? null : new Entity
        {
            Name = c.Name, Key = "lib:" + c.Id, Base = c.Base, Library = c, Source = c.Builtin ? "library" : "yours",
            Words = new[] { c.Name }, NeedCapital = true, Teller = true, Note = "tells the story (“I”)",
        };
    }

    /// <summary>The people / animals the story mentions, library first; the new ones designed from the story's words.</summary>
    private static List<Entity> BuildEntities(string text, IReadOnlyList<CharacterProfile> library)
    {
        // 🗣 an outcry is nobody: "কী অন্ধকার রে বাবা!" brings no father into the story, "हे राम" no Ram
        text = WithoutOutcries(text);
        var entities = new List<Entity>();
        foreach (var c in library)
        {
            // (a saved character whose "name" is an ordinary word - an earlier video misread "কথাও বলল" ("also told")
            // as somebody called কথাও and kept him - is not looked for in a story: the word is everywhere)
            if (!c.Builtin && (NotPeople.Contains(c.Name.Trim()) || NotSpeakers.Contains(c.Name.Trim()))) continue;
            var words = new List<string> { c.Name };
            var first = c.Name.Split(' ')[0];
            // (a first name stands for the person - "Raja" for Raja Mahendra. The first word of a describing name does
            // not - "Old" is not the Old man, "Village" is not the Village elder: there the second word is written small)
            var second = c.Name.Split(' ').Skip(1).FirstOrDefault() ?? "";
            bool describing = second.Length > 0 && IsAscii(second) && char.IsLower(second[0]);
            if (first.Length >= 3 && first != c.Name && !describing) words.Add(first);
            var e = new Entity
            {
                Name = c.Name, Key = "lib:" + c.Id, Base = c.Base, Animal = Catalog.IsAnimal(c.Base), Library = c,
                Source = c.Builtin ? "library" : "yours", Words = words.Where(w => w.Length >= 3).ToArray(), NeedCapital = true,
            };
            if (e.Words.Length > 0 && e.Words.Any(w => IndexOfWord(text, w, IsAscii(w)) >= 0)) entities.Add(e);
        }
        // "a farmer named Ramu" / "रामू नाम का एक गरीब किसान" / "রামু নামে এক কৃষক": a new name, who is also "the farmer" later
        var claimed = new HashSet<string>();
        foreach (var (name, roleWord) in NameIntroductions(text))
        {
            // ("সোনার বাবা", "रामू के पिता", "Mina's mother": the role word is ANOTHER person - Sona is not the father.
            // Read as "Sona the father", the child became a grown man and did what the father does.)
            var roleHead = Regex.Escape(roleWord.Split(' ')[0]);
            if (roleHead.Length > 0 && Regex.IsMatch(text, $@"(?<![\p{{L}}\p{{M}}]){Regex.Escape(name)}(?:র|ের|য়ের|য়ের|['’]s|\s+(?:के|की|का))\s+{roleHead}", RegexOptions.IgnoreCase)
                && Roles.Any(r => r.Key is "father" or "mother" or "grandfather" or "grandmother" or "uncle" or "aunt" or "brother" or "sister" or "husband" or "wife" or "son" or "daughter" or "friend"
                                  && r.Words.Any(w => IndexOfWord(roleWord, w) == 0)))
                continue;
            // every role word of the description ("বুড়ো ভিখারি", "an old beggar"): the trade is who they are, "old" /
            // "child" only describes them - and all of those words mean this person from now on (else "the beggar"
            // of the next sentence became a second character)
            var roles = Roles.Where(r => r.Words.Any(w => IndexOfWord(roleWord, w) >= 0)).ToList();
            var role = roles.FirstOrDefault(r => r.Key is not ("oldman" or "oldwoman" or "child")) ?? roles.FirstOrDefault();
            // (also when the library / the speaker label writes the name in other letters: "Haridas" = "হরিদাস")
            var have = entities.FirstOrDefault(e => !e.Animal && (SameName(e.Name, name) || e.Words.Any(w => SameName(w, name))));
            if (have is not null && !have.Words.Contains(name)) have.Words = have.Words.Append(name).ToArray();
            foreach (var r in roles.Where(r => r != role))
                if (have is not null && claimed.Add(r.Key)) have.Words = have.Words.Concat(r.Words).Distinct().ToArray();
            if (have is null)
            {
                var lib = library.FirstOrDefault(c => SameName(c.Name, name) || SameName(c.Name.Split(' ')[0], name));
                have = new Entity
                {
                    Name = lib?.Name ?? name, Key = "name:" + CharacterStore.Normalize(name), Library = lib,
                    Base = lib?.Base ?? role?.Base ?? "man", Animal = lib is not null ? Catalog.IsAnimal(lib.Base) : role?.Animal ?? false,
                    Source = lib is null ? "new" : lib.Builtin ? "library" : "yours", Words = new[] { name }, Role = role?.Key,
                    Note = lib is null ? $"A new character{(role is null ? "" : $" ({role.Display.ToLowerInvariant()})")} – drawn with a default look. Press ➕ Create to give it its own look and voice." : null,
                };
                entities.Add(have);
            }
            foreach (var r in roles)
                if (claimed.Add(r.Key)) have.Words = have.Words.Concat(r.Words).Distinct().ToArray();
        }
        // 👧 "সোনার বাবা", "मीना की माँ", "Tara's father": whoever HAS a father or a mother in the story is a person of it -
        // their child - also when the name is an everyday word ("সোনা" gold, "তারা" stars, "মণি" a jewel) that no
        // name list would dare to take. The name must come back in the story (so a stray "কারখানার মা" brings nobody).
        foreach (Match m in ChildOfRx.Matches(text))
        {
            var name = m.Groups["bn"].Success ? m.Groups["bn"].Value : m.Groups["hi"].Success ? m.Groups["hi"].Value : m.Groups["en"].Value;
            if (name.Length < 2 || NotChildNames.Contains(name) || NotNames.Contains(name) || NotPeople.Contains(name) || IsRoleWord(name)
                || KeywordDetector.Character(name) is not null || Roles.Any(r => r.Words.Contains(name, StringComparer.OrdinalIgnoreCase))) continue;
            if (entities.Any(e => SameName(e.Name, name) || e.Words.Any(w => SameName(w, name)))) continue;
            if (Regex.Matches(text, $@"(?<![\p{{L}}\p{{M}}]){Regex.Escape(name)}").Count < 2) continue;
            var lib = library.FirstOrDefault(c => SameName(c.Name, name));
            entities.Add(new Entity
            {
                Name = lib?.Name ?? name, Key = lib is not null ? "lib:" + lib.Id : "name:" + CharacterStore.Normalize(name), Library = lib,
                Base = lib?.Base ?? (FemaleNames.Contains(name) ? "girl" : "boy"), Animal = lib is not null && Catalog.IsAnimal(lib.Base),
                Source = lib is null ? "new" : lib.Builtin ? "library" : "yours", Words = new[] { name }, NeedCapital = IsAscii(name),
                Note = lib is null ? "A child of the story (their father / mother is in it) – the computer designed this child. Press ➕ Create to give them their own look and voice." : null,
            });
        }
        // ✨ anyone the story simply names ("Ramu went to the forest", "श्याम ने कहा", "গোপাল বলল") is a person of the
        // story too: names from the name lists, and words that stand where only a person's name can stand
        foreach (var name in PlainNames(text))
        {
            var norm = CharacterStore.Normalize(name);
            if (entities.Any(e => CharacterStore.Normalize(e.Name) == norm || e.Words.Any(w => CharacterStore.Normalize(w) == norm))) continue;
            if (Roles.Any(r => r.Words.Any(w => CharacterStore.Normalize(w) == norm))) continue;          // "Raja", "মা": a role, found below
            // the same person written in other letters ("Ramu:" speaks, the narrator tells about "রামু"): one person
            if (entities.FirstOrDefault(e => !e.Animal && (SameName(e.Name, name) || e.Words.Any(w => SameName(w, name)))) is { } same)
            {
                same.Words = same.Words.Append(name).Distinct().ToArray();
                continue;
            }
            // the library's character of that name - also when the story writes it in other letters (भोलू = Bholu,
            // কালু = Kalu): the same person, not a second one
            var lib = library.FirstOrDefault(c => CharacterStore.Normalize(c.Name) == norm)
                      ?? (IsAscii(name) ? null : library.FirstOrDefault(c => IsAscii(c.Name) && SameName(c.Name.Split(' ')[0], name)));
            if (lib is not null && entities.Any(e => e.Library?.Id == lib.Id))
            {
                var have = entities.First(e => e.Library?.Id == lib.Id);
                have.Words = have.Words.Append(name).Distinct().ToArray();
                continue;
            }
            entities.Add(new Entity
            {
                Name = lib?.Name ?? name, Key = lib is not null ? "lib:" + lib.Id : "name:" + norm, Library = lib, Base = lib?.Base ?? (FemaleNames.Contains(name) ? "woman" : "man"),
                Animal = lib is not null && Catalog.IsAnimal(lib.Base), Source = lib is null ? "new" : lib.Builtin ? "library" : "yours",
                Words = new[] { name }, NeedCapital = IsAscii(name),
                Note = lib is null ? "A name the story mentions – the computer designed this person. Press ➕ Create to give them their own look and voice." : null,
            });
        }
        AnimalsByName(text, entities, claimed);
        var named = entities.ToList();

        foreach (var r in Roles)
        {
            if (claimed.Contains(r.Key)) continue;
            int at = r.Words.Select(w => IndexOfWord(text, w)).Where(i => i >= 0).DefaultIfEmpty(-1).Min();
            if (at < 0) continue;
            // 🐣 the young ones are the young of the animal named before them (else of the story's first animal);
            // a story with no animal has none ("ছানা" is also the curd of a sweet shop)
            string? youngOf = null;
            if (r.Key == YoungKey)
            {
                youngOf = entities.Where(e => e.Animal)
                    .Select(e => (e, At: e.Words.Append(e.Name).Where(w => w.Length >= 2).Select(w => IndexOfWord(text, w, e.NeedCapital && IsAscii(w))).Where(i => i >= 0).DefaultIfEmpty(int.MaxValue).Min()))
                    .Where(x => x.At != int.MaxValue).OrderBy(x => x.At < at ? 0 : 1).ThenBy(x => x.At < at ? -x.At : x.At)
                    .Select(x => x.e.Base).FirstOrDefault();
                if (youngOf is null) continue;
            }
            // 👑 among animals, "মহারাজ", "your majesty" said to one of them is flattery, not a king who walks in: a story
            // whose named ones are all animals and whose narration never tells of a king has none (2026-11-30: the
            // bird calls the cat "মহারাজ" - the library's king was put into the story)
            if (r.Key is "king" or "queen" && entities.Count > 0 && entities.All(e => e.Animal)
                && r.Words.All(w => IndexOfWord(QuoteRx.Replace(text, " "), w) < 0)) continue;
            // (🐦 "অনেক পাখি বসে আছে", "the birds were sitting", "कई पक्षी": many birds are the flock in the sky, not somebody)
            if (r.Key == "bird" && OnlyAFlock(text)) continue;
            // a named library character already covers this role ("King" when the story names Raja Mahendra)
            // - and "the sage" / "সাধু" in the story is that character
            if (r.Builtin is not null && named.FirstOrDefault(n => n.Library?.Id == r.Builtin) is { } covers)
            {
                covers.Words = covers.Words.Concat(r.Words).Distinct().ToArray();
                continue;
            }
            int count = CountAt(text, r.Words);
            for (int k = 0; k < count; k++)
            {
                var e = new Entity { Key = r.Key + (k > 0 ? "#" + (k + 1) : ""), Base = youngOf ?? r.Base, Animal = r.Animal, Words = r.Words, Role = r.Key };
                if (youngOf is not null) e.Traits.Add("young");
                // 1. your own character whose description says it is this ("a poor farmer")
                //    (📋 not a description that only says how somebody LOOKS - "👕 …the ghost of an old man: pale skin…":
                //    the word "ভূত" once picked such a look-alike, an old man in rags, instead of the ghost itself. And a
                //    character that IS the role - the library's own ghost, or one called by the role's name - is not passed over.)
                var own = k == 0 && youngOf is null ? library.FirstOrDefault(c => (r.Builtin is not null && c.Id == r.Builtin)
                                                               || string.Equals(c.Name, r.Display, StringComparison.OrdinalIgnoreCase)) : null;
                // 🧭 the story is understood as a whole first: WHICH ghost a story's ghost is depends on the story - a
                // tame spirit that carries the sorcerer, a shadow, a white figure, or the death's-head of a horror story
                // (Services/StoryMind.cs). The library's ghost of that kind is taken; without one, the usual ghost.
                if (k == 0 && r.Key == "ghost")
                {
                    var mind = StoryMind.Of(text);
                    var (ghostKind, _) = StoryMind.GhostOf(text, mind);
                    own = StoryMind.GhostIn(library, ghostKind) ?? own;
                }
                var yours = k == 0 && own is null && youngOf is null ? library.FirstOrDefault(c => !c.Builtin && !LookOnly(c.Description)
                                                                && r.Words.Any(w => IndexOfWord(c.Description ?? "", w) >= 0)
                                                                && Catalog.IsAnimal(c.Base) == r.Animal
                                                                // (an animal must BE that animal: a cat whose description speaks of
                                                                // a bird - "…the cat who wanted the bird's chicks" - is not the bird)
                                                                && (!r.Animal || c.Base == r.Base)) : null;
                // 2. the built-in library character of this role (only one of them – the second ox is a new one)
                var builtin = k == 0 && yours is null ? own : null;
                // 3. a built-in whose description mentions it ("Boatman with his oar")
                builtin ??= k == 0 && yours is null && youngOf is null ? library.FirstOrDefault(c => c.Builtin && Catalog.IsAnimal(c.Base) == r.Animal
                    && IndexOfWord(c.Description ?? "", r.Key) >= 0) : null;
                var lib = yours ?? builtin;
                if (lib is not null && entities.Any(x => x.Library?.Id == lib.Id)) lib = null;
                if (lib is not null)
                {
                    e.Library = lib;
                    e.Name = lib.Name;
                    e.Base = lib.Base;
                    e.Source = lib.Builtin ? "library" : "yours";
                }
                else
                {
                    // named in the story's own language ("बैल", "বলদ"; English stories: "Ox")
                    var asWritten = r.Words.Where(w => !IsAscii(w) && !w.Contains(' ')).Select(w => (w, At: IndexOfWord(text, w)))
                        .Where(x => x.At >= 0).OrderBy(x => x.At).Select(x => x.w).FirstOrDefault();
                    e.Name = (asWritten ?? r.Display) + (k > 0 ? " " + (k + 1) : "");
                    e.Source = "new";
                    e.Note = r.Key == "ox"
                        ? "The library has no ox / bullock yet – drawn with the cow's body. Make one on the Characters page."
                        : "Not in the library yet – drawn with a default look. Press ➕ Create to give it its own look and voice.";
                }
                entities.Add(e);
            }
        }

        DesignFromStory(text, entities);
        return entities;
    }

    /// <summary>
    /// 🐾 An animal that has a NAME (2026-11-30, "টুনি পাখি … গুল্টু বিড়াল"): a name written right before the word of an
    /// animal - "গুল্টু বিড়াল", "টুনি পাখি", "Gultu cat", "शेरू कुत्ता" - is that animal, and from then on the animal's word
    /// means the one with the name ("বিড়ালটা" = Gultu), not a second, nameless cat. This holds also for a name the
    /// library knows as a person (Tuni the girl): the story says it is a bird. A word nobody knew as a name counts
    /// when the story also uses it the way only a name is used - in its owner or object form ("গুল্টুর কান", "টুনিকে",
    /// "Gultu's", "शेरू ने") - so "বোকা বিড়াল", "ছোট্ট পাখি", "বনের বিড়াল" name nobody.
    /// </summary>
    private static void AnimalsByName(string text, List<Entity> entities, HashSet<string> claimed)
    {
        const string L = @"[\p{L}\p{M}]";
        foreach (var r in Roles.Where(r => r.Animal && r.Key != YoungKey))
            foreach (var w in r.Words)
            {
                var rx = new Regex($@"(?<!{L})(?<n>{L}{{2,}})\s+{Regex.Escape(w)}" + (IsAscii(w) ? @"(?:s|es)?(?![\p{L}])" : $@"{L}{{0,4}}(?!{L})"), RegexOptions.IgnoreCase);
                foreach (Match m in rx.Matches(text))
                {
                    var n = m.Groups["n"].Value;
                    if (IsAscii(n) && !char.IsUpper(n[0])) continue;
                    var have = entities.FirstOrDefault(e => (e.Key.StartsWith("name:") || e.Key.StartsWith("lib:"))
                                                            && e.Words.Append(e.Name).Any(x => string.Equals(x, n, StringComparison.OrdinalIgnoreCase)));
                    if (have is null)
                    {
                        if (!CanBeName(n) || NotPeople.Contains(n) || NotNames.Contains(n, StringComparer.OrdinalIgnoreCase) || Numbers.ContainsKey(n)
                            || Roles.Any(x => x.Words.Any(y => IndexOfWord(n, y) == 0)) || KeywordDetector.Character(n) is not null) continue;
                        var e = Regex.Escape(n);
                        bool usedAsName = Regex.IsMatch(text, IsAscii(n) ? $@"\b{e}['’]s\b" : $@"(?<!{L}){e}(?:(?:র|ের|এর|কে)(?!{L})|\s+(?:ने|का|की|के|को)(?!{L}))");
                        if (!usedAsName) continue;
                        have = new Entity { Name = n, Key = "name:" + CharacterStore.Normalize(n), Words = new[] { n }, NeedCapital = IsAscii(n) };
                        entities.Add(have);
                    }
                    else if (have.Animal)
                    {
                        // (already that animal - your own character Gultu the cat: the animal's word still means him)
                        if (have.Base == r.Base && claimed.Add(r.Key)) have.Words = have.Words.Concat(r.Words).Distinct().ToArray();
                        continue;
                    }
                    // (a library person of that name is not this animal: a new character of the story)
                    if (have.Library is not null)
                    {
                        have.Library = null;
                        have.Words = have.Words.Append(have.Name).Append(n).Distinct().ToArray();
                        have.Name = n;                       // (as the story writes it)
                        have.Key = "name:" + CharacterStore.Normalize(n);
                        have.NeedCapital = IsAscii(n);
                    }
                    have.Base = r.Base;
                    have.Animal = true;
                    have.Role = null;
                    have.Source = "new";
                    have.Note = $"An animal of the story with a name ({r.Display.ToLowerInvariant()}) – the computer designed it. Press ➕ Create to give it its own look and voice.";
                    if (claimed.Add(r.Key)) have.Words = have.Words.Concat(r.Words).Distinct().ToArray();
                }
            }
    }

    // ------------------------------------------------------------------ ✨ designed from the story's own words
    private static readonly (string Trait, string[] Words)[] TraitWords =
    {
        ("old", new[] { "old", "elderly", "aged", "बूढ़ा", "बूढ़ी", "बूढ़े", "वृद्ध", "বুড়ো", "বুড়ি", "বৃদ্ধ", "বৃদ্ধা" }),
        // (also the everyday and misspelt forms: "fatty king", "faty raja", "chubby", "potbellied", মোটকা, ভুঁড়িওয়ালা, तोंदू …)
        ("fat", new[] { "fat", "fatty", "faty", "fatt", "fattie", "plump", "stout", "chubby", "obese", "overweight", "potbellied",
                        "pot-bellied", "big-bellied", "bulky", "heavyset", "tubby", "podgy", "rotund", "mota", "motu", "mota-sota",
                        "मोटा", "मोटी", "मोटे", "मोटू", "मोटा-ताजा", "तोंदू", "तोंदवाला", "तोंदवाले", "गोल-मटोल", "भारी-भरकम",
                        "মোটা", "মোটাসোটা", "মোটকা", "মোটু", "মোটাসোটো", "ভুঁড়িওয়ালা", "ভুঁড়িওলা", "নাদুসনুদুস", "হোঁৎকা", "স্থূল" }),
        ("tall", new[] { "tall", "लंबा", "लम्बा", "लंबे", "লম্বা" }),
        ("poor", new[] { "poor", "गरीब", "ग़रीब", "निर्धन", "গরিব", "গরীব", "দরিদ্র" }),
        ("rich", new[] { "rich", "wealthy", "अमीर", "धनी", "ধনী", "বড়লোক" }),
        ("little", new[] { "little", "tiny", "छोटा", "छोटी", "छोटे", "नन्हा", "नन्ही", "ছোট", "ছোট্ট" }),
        ("huge", new[] { "huge", "giant", "enormous", "विशाल", "विशालकाय", "বিশাল", "প্রকাণ্ড" }),
    };

    /// <summary>Things a person holds / wears in the story → the extra the studio draws on them.</summary>
    private static readonly (string Extra, string[] Words)[] CarryWords =
    {
        ("stick", new[] { "stick", "staff", "लाठी", "छड़ी", "লাঠি" }),
        ("sword", new[] { "sword", "तलवार", "তলোয়ার", "তরবারি" }),
        ("lantern", new[] { "lantern", "लालटेन", "লণ্ঠন", "হারিকেন" }),
        ("torch", new[] { "torch", "मशाल", "টর্চ", "মশাল" }),
        ("bag", new[] { "bag", "थैला", "झोला", "ব্যাগ", "ঝোলা", "থলে" }),
        ("flute", new[] { "flute", "बाँसुरी", "बांसुरी", "বাঁশি" }),
        ("gun", new[] { "gun", "rifle", "बंदूक", "বন্দুক" }),
        ("turban", new[] { "turban", "पगड़ी", "পাগড়ি" }),
        ("crown", new[] { "crown", "मुकुट", "মুকুট" }),
        ("glasses", new[] { "glasses", "spectacles", "चश्मा", "চশমা" }),
        ("shawl", new[] { "shawl", "शॉल", "চাদর" }),
        ("longbeard", new[] { "long beard", "लंबी दाढ़ी", "लम्बी दाढ़ी", "লম্বা দাড়ি" }),
        ("beard", new[] { "beard", "bearded", "दाढ़ी", "দাড়ি" }),
    };

    private static readonly string[] HoldWords =
    {
        "with", "holding", "held", "carrying", "carried", "wearing", "wore", "had", "took", "picked",
        "हाथ में", "लिए", "लेकर", "पहने", "पहनकर", "पहना", "हाथ", "হাতে", "নিয়ে", "পরে", "পরা", "পরনে",
    };

    /// <summary>Men's names the stories use (with the women's names below: a name on these lists is a person as soon as
    /// the story mentions it).</summary>
    private static readonly HashSet<string> MaleNames = new(StringComparer.OrdinalIgnoreCase)
    {
        "ramu", "shyam", "mohan", "sohan", "gopal", "hari", "raju", "kalu", "bholu", "ravi", "amit", "arjun", "karan", "vijay", "ajay",
        "suresh", "ramesh", "mahesh", "dinesh", "ganesh", "rakesh", "mukesh", "rajesh", "naresh", "deepak", "rahul", "rohan", "sanjay",
        "manoj", "anil", "sunil", "kishan", "krishna", "govind", "madhav", "keshav", "shankar", "shiva", "birbal", "akbar", "tenali",
        "haru", "nimai", "nitai", "bishu", "bhola", "panchu", "kanai", "balai", "jadu", "tapan", "swapan", "ratan",
        "rahim", "karim", "salim", "jamal", "kamal", "hasan", "ali", "abdul", "babu", "chotu", "pappu", "bablu", "tinku", "montu", "bantu",
        "रामू", "श्याम", "मोहन", "सोहन", "गोपाल", "हरि", "राजू", "कालू", "भोलू", "रवि", "अमित", "अर्जुन", "करण", "विजय", "अजय", "सुरेश",
        "रमेश", "महेश", "दिनेश", "गणेश", "राकेश", "मुकेश", "राजेश", "दीपक", "राहुल", "रोहन", "संजय", "मनोज", "अनिल", "सुनील", "किशन",
        "कृष्ण", "गोविंद", "शंकर", "बीरबल", "अकबर", "तेनाली", "रहीम", "करीम", "सलीम", "छोटू", "पप्पू", "बबलू", "चिंटू", "मोंटू",
        "রামু", "শ্যাম", "মোহন", "গোপাল", "হরি", "রাজু", "কালু", "ভোলু", "রবি", "অমিত", "অর্জুন", "বিজয়", "সুরেশ", "রমেশ", "মহেশ", "গণেশ",
        "দীপক", "রাহুল", "সঞ্জয়", "অনিল", "সুনীল", "কৃষ্ণ", "গোবিন্দ", "শঙ্কর", "বীরবল", "আকবর", "হারু", "নিমাই", "নিতাই", "বিশু", "ভোলা",
        "পাঁচু", "কানাই", "বলাই", "যদু", "তপন", "স্বপন", "রতন", "রহিম", "করিম", "সেলিম", "জামাল", "কামাল", "হাসান", "ছোটু",
        "বাবলু", "মন্টু", "পল্টু", "ন্যাপলা", "ফটিক",
    };

    private static readonly HashSet<string> NotPeople = new(StringComparer.OrdinalIgnoreCase)
    {
        // English words that start sentences or name things, never a person of the story
        "the", "a", "an", "he", "she", "it", "they", "we", "you", "i", "his", "her", "their", "this", "that", "these", "those", "then", "there",
        "when", "what", "who", "why", "how", "where", "one", "once", "but", "and", "so", "now", "yes", "no", "oh", "god", "sir", "madam",
        // (ordinary words that stand in front of "said / told": "কথাও বলল" = "also told of", not somebody called কথাও)
        "কথা", "কথাও", "কথাটা", "গল্প", "গল্পও", "সবাই", "সকলে", "কেউ", "লোকেরা", "সত্যি", "মিথ্যা", "বात", "बात", "सब", "सबने", "कोई", "लोग", "सच",
        "narrator", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "india", "bengal", "kolkata", "delhi",
        "mumbai", "ganga", "suddenly", "next", "later", "everyone", "everybody", "nobody", "someone", "all", "both", "after", "before",
        // times, weather and nature that "came" / "went" / "said" like a person does ("Evening came to the village")
        "morning", "evening", "night", "noon", "afternoon", "day", "dawn", "dusk", "midnight", "today", "tomorrow", "yesterday", "tonight", "summer", "winter",
        "spring", "autumn", "monsoon", "rain", "rains", "storm", "wind", "night-time", "darkness", "silence", "time", "days", "years", "months", "weeks", "soon",
        "finally", "meanwhile", "nothing", "something", "everything", "here", "some", "many", "two", "three", "four", "five", "again", "still", "only", "just",
        // Hindi / Bengali pronouns and small words that stand before "ने कहा" / "বলল"
        "उस", "उन्हों", "उन", "इस", "इन", "किस", "किसी", "जिस", "मैं", "मैंने", "तुम", "तुमने", "हम", "हमने", "आप", "आपने", "सब", "सभी", "दोनों", "वह", "वे",
        "সে", "তিনি", "তারা", "ওরা", "আমি", "তুমি", "আপনি", "আমরা", "তোমরা", "সবাই", "দুজনে", "কেউ", "কে", "এবং", "তারপর", "তখন", "আর", "ও",
    };

    private static readonly Regex NameEnAfter = new(@"\b(?<n>[A-Z][a-z]{2,})\s+(?:said|asked|replied|shouted|laughed|cried|went|came|ran|walked|saw|looked|took|gave|told|was|is|had|lived|thought|smiled|sat|stood|called|answered|whispered|screamed)\b", RegexOptions.Compiled);
    private static readonly Regex NameEnBefore = new(@"\b(?:said|asked|replied|shouted|called|named|friend|brother|sister|uncle|aunt|wife|husband|son|daughter|Mr\.?|Mrs\.?)\s+(?<n>[A-Z][a-z]{2,})\b", RegexOptions.Compiled);
    private static readonly Regex NameHi = new(@"(?<n>[\p{L}\p{M}]{2,})\s+(?:ने\s+(?:कहा|पूछा|सोचा|देखा|जवाब|हँसकर|चिल्लाकर|धीरे)|बोला|बोली|चिल्लाया|चिल्लाई|हँसा|हँसी)", RegexOptions.Compiled);
    private static readonly Regex NameBn = new(@"(?<n>[\p{L}\p{M}]{2,})\s+(?:বলল|বললেন|বলে\s+উঠল|জিজ্ঞেস\s+করল|চেঁচিয়ে|হেসে\s+বলল|রেগে\s+বলল|ভাবল|উত্তর\s+দিল)", RegexOptions.Compiled);

    private static readonly Dictionary<char, string> IndicConsonants = new()
    {
        ['क'] = "k", ['ख'] = "kh", ['ग'] = "g", ['घ'] = "gh", ['च'] = "ch", ['छ'] = "ch", ['ज'] = "j", ['झ'] = "jh", ['ट'] = "t", ['ठ'] = "th",
        ['ड'] = "d", ['ढ'] = "dh", ['ण'] = "n", ['त'] = "t", ['थ'] = "th", ['द'] = "d", ['ध'] = "dh", ['न'] = "n", ['प'] = "p", ['फ'] = "ph",
        ['ब'] = "b", ['भ'] = "bh", ['म'] = "m", ['य'] = "y", ['र'] = "r", ['ल'] = "l", ['व'] = "v", ['श'] = "sh", ['ष'] = "sh", ['स'] = "s", ['ह'] = "h",
        ['ক'] = "k", ['খ'] = "kh", ['গ'] = "g", ['ঘ'] = "gh", ['চ'] = "ch", ['ছ'] = "ch", ['জ'] = "j", ['ঝ'] = "jh", ['ট'] = "t", ['ঠ'] = "th",
        ['ড'] = "d", ['ঢ'] = "dh", ['ণ'] = "n", ['ত'] = "t", ['থ'] = "th", ['দ'] = "d", ['ধ'] = "dh", ['ন'] = "n", ['প'] = "p", ['ফ'] = "ph",
        ['ব'] = "b", ['ভ'] = "bh", ['ম'] = "m", ['য'] = "y", ['র'] = "r", ['ল'] = "l", ['শ'] = "sh", ['ষ'] = "sh", ['স'] = "s", ['হ'] = "h",
    };

    /// <summary>The consonants of a name in Latin letters ("भोलू", "ভোলু", "Bholu" → "bhl"): the same name written in
    /// other letters has the same skeleton.</summary>
    public static string Skeleton(string name)
    {
        var sb = new StringBuilder();
        if (IsAscii(name))
        {
            foreach (var ch in name.ToLowerInvariant())
                if (ch is >= 'a' and <= 'z' && ch is not ('a' or 'e' or 'i' or 'o' or 'u'))
                    sb.Append(ch == 'w' ? 'v' : ch == 'z' ? 'j' : ch);
        }
        else
        {
            foreach (var ch in name)
                if (IndicConsonants.TryGetValue(ch, out var c)) sb.Append(c);
        }
        var s = Regex.Replace(sb.ToString(), @"(.)\1+", "$1");     // "mm" = "m"
        return s.Replace("chh", "ch");
    }

    private static readonly Dictionary<char, string> IndicVowels = new()
    {
        ['ि'] = "i", ['ी'] = "i", ['इ'] = "i", ['ई'] = "i", ['ु'] = "u", ['ू'] = "u", ['उ'] = "u", ['ऊ'] = "u",
        ['े'] = "e", ['ै'] = "i", ['ए'] = "e", ['ऐ'] = "i", ['ो'] = "o", ['ौ'] = "o", ['ओ'] = "o", ['औ'] = "o", ['ृ'] = "ri",
        ['ি'] = "i", ['ী'] = "i", ['ই'] = "i", ['ঈ'] = "i", ['ু'] = "u", ['ূ'] = "u", ['উ'] = "u", ['ঊ'] = "u",
        ['ে'] = "e", ['ৈ'] = "i", ['এ'] = "e", ['ঐ'] = "i", ['ো'] = "o", ['ৌ'] = "o", ['ও'] = "o", ['ঔ'] = "o", ['ৃ'] = "ri",
    };

    /// <summary>A name as it sounds, the same for Latin, Hindi and Bengali letters ("Ramu" = "रामू" = "রামু", "Mina" =
    /// "মিনা" = "Meena", but not "Moni"): the consonants plus every vowel except the plain "a" (which Indian scripts
    /// often do not write). Used to see that a speaker "Ramu:" and the "রামু" of the narration are one person.</summary>
    public static string NameKey(string name)
    {
        var sb = new StringBuilder();
        name = (name ?? "").Trim();
        if (IsAscii(name))
        {
            var s = Regex.Replace(name.ToLowerInvariant(), "[^a-z]", "");
            // ("ai" / "oi" count as "i": Nitai = নিতাই (…া + ই), Kailash = कैलाश - the "a" is dropped below anyway)
            s = s.Replace("ee", "i").Replace("oo", "u").Replace("aa", "a").Replace("ai", "i").Replace("oi", "i").Replace("au", "o").Replace("ou", "o");
            if (s.EndsWith('y')) s = s[..^1] + "i";
            foreach (var ch in s)
                if (ch != 'a') sb.Append(ch is 'w' or 'v' ? 'b' : ch == 'z' ? 'j' : ch);
        }
        else
        {
            foreach (var ch in name.Normalize(NormalizationForm.FormC))
                if (IndicConsonants.TryGetValue(ch, out var c)) sb.Append(c == "v" ? "b" : c);
                else if (IndicVowels.TryGetValue(ch, out var v)) sb.Append(v);
        }
        var key = Regex.Replace(sb.ToString(), @"(.)\1+", "$1");
        return key.Replace("chh", "ch").Replace("sh", "s");
    }

    /// <summary>The same name, also when one is written in other letters (needs at least two sounds to compare).</summary>
    public static bool SameName(string a, string b)
    {
        if (CharacterStore.Normalize(a) == CharacterStore.Normalize(b)) return true;
        if (IsAscii(a.Trim()) == IsAscii(b.Trim())) return false;
        var ka = NameKey(a);
        return ka.Length >= 2 && ka == NameKey(b);
    }

    // words that stand before "বলল" / "बोला" / "said" without being anybody's name
    private static readonly HashSet<string> NotSpeakers = new(StringComparer.OrdinalIgnoreCase)
    {
        "কথা", "কথাটা", "কথাই", "কথাও", "গল্প", "গল্পও", "গল্পটা", "খবর", "খবরটা", "সব", "সত্যি", "মিথ্যা", "আবার", "তাকে", "তাদের", "ওকে", "আমাকে", "তোমাকে", "ধীরে", "জোরে", "আস্তে",
        "চুপিচুপি", "এই", "সেই", "যা", "তা", "কী", "কি", "না", "হ্যাঁ", "এবার", "শেষে", "মনে", "কিছু", "একটু", "তাই", "কেন", "খুব",
        "फिर", "धीरे", "ज़ोर", "जोर", "से", "तब", "और", "रोते", "गुस्से", "बात", "कुछ", "यह", "वह", "क्या", "सच", "झूठ", "अब", "भी", "ही", "तो",
    };

    private static bool CanBeName(string n)
    {
        if (NotSpeakers.Contains(n)) return false;
        // Bengali "হেসে / রেগে / দেখে / তাকে বলল", Hindi "हँसकर / मुस्कुराकर बोला": how it was said, not who said it
        if (n.EndsWith("ে") || n.EndsWith("য়ে") || n.EndsWith("কে") || n.EndsWith("कर") || n.EndsWith("ते")) return false;
        return true;
    }

    /// <summary>The plain names a story mentions: names on the lists, and words standing where only a person's name
    /// can stand ("Bimal said", "said Bimal", "बिमल ने कहा", "বিমল বলল").</summary>
    private static List<string> PlainNames(string text)
    {
        var found = new List<string>();
        void Add(string n)
        {
            n = n.Trim();
            if (n.Length < 2 || NotPeople.Contains(n) || found.Contains(n, StringComparer.OrdinalIgnoreCase)) return;
            found.Add(n);
        }
        foreach (var list in new[] { MaleNames, FemaleNames })
            foreach (var name in list)
            {
                int at = IndexOfWord(text, name);
                if (at < 0) continue;
                // as the story writes it (Ramu, not ramu); a Latin name must start with a capital letter
                var written = IsAscii(name) ? text.Substring(at, name.Length) : name;
                if (IsAscii(name) && !char.IsUpper(written[0])) continue;
                Add(written);
            }
        foreach (var rx in new[] { NameEnAfter, NameEnBefore, NameHi, NameBn })
            foreach (Match m in rx.Matches(QuoteRx.Replace(text, " ")))
            {
                var n = m.Groups["n"].Value;
                // Bengali names take endings before the verb less often than nouns do; a role word is found as a role
                if (Roles.Any(r => r.Words.Any(w => IndexOfWord(n, w) == 0))) continue;
                if (!CanBeName(n)) continue;
                // "Gold was …", "Food is …": an ordinary word at the start of a sentence - the story also writes it small
                if (IsAscii(n) && Regex.IsMatch(text, $@"(?<![\p{{L}}]){Regex.Escape(n.ToLowerInvariant())}(?![\p{{L}}])")) continue;
                Add(n);
            }
        return found;
    }

    /// <summary>Women's names the stories use (a name the reader does not know is drawn as a man).</summary>
    private static readonly HashSet<string> FemaleNames = new(StringComparer.OrdinalIgnoreCase)
    {
        "tuni", "टुनी", "টুনি", "sita", "gita", "geeta", "radha", "mina", "meena", "rina", "reena", "lata", "maya", "laxmi", "lakshmi", "parvati", "durga",
        "kamala", "mala", "rupa", "munni", "pinki", "rekha", "anita", "sunita", "kavita", "savita", "pooja", "puja", "priya", "riya",
        "nisha", "asha", "usha", "shanti", "champa", "chameli", "jamuna", "ganga", "saraswati", "sarala", "bimala", "kusum", "padma",
        "mamata", "mamta", "shila", "sheela", "fatima", "ayesha", "rahima", "salma", "anjali", "komal", "neha", "sneha", "ritu",
        "putul", "moyna", "rima", "shima", "dipa", "deepa", "lila", "leela", "mira", "meera", "indira", "sarita", "babita", "kajal",
        "payel", "tumpa", "jhuma", "soma", "uma", "gauri", "sundari", "malati", "kamini", "rukmini", "savitri", "damayanti",
        "सीता", "गीता", "राधा", "मीना", "रीना", "लता", "माया", "लक्ष्मी", "पार्वती", "दुर्गा", "कमला", "माला", "रूपा", "मुन्नी", "पिंकी",
        "रेखा", "अनीता", "सुनीता", "कविता", "सविता", "पूजा", "प्रिया", "रिया", "निशा", "आशा", "उषा", "शांति", "चंपा", "चमेली", "गंगा",
        "सरला", "कुसुम", "पद्मा", "ममता", "शीला", "फातिमा", "अंजलि", "नेहा", "स्नेहा", "मीरा", "लीला", "गुड़िया", "गौरी", "सुंदरी", "मालती",
        "সীতা", "গীতা", "রাধা", "মিনা", "রিনা", "লতা", "মায়া", "লক্ষ্মী", "পার্বতী", "দুর্গা", "কমলা", "মালা", "রূপা", "মুন্নি", "রেখা",
        "অনিতা", "সুনিতা", "কবিতা", "পূজা", "প্রিয়া", "রিয়া", "নিশা", "আশা", "ঊষা", "শান্তি", "চম্পা", "গঙ্গা", "সরলা", "কুসুম", "পদ্মা",
        "মমতা", "শিলা", "ফাতেমা", "আয়েশা", "রহিমা", "সালমা", "অঞ্জলি", "মীরা", "লীলা", "পুতুল", "খুকু", "ময়না", "রিমা", "দীপা", "সোমা",
        "উমা", "ঝুমা", "টুম্পা", "গৌরী", "সুন্দরী", "মালতী",
    };

    private static readonly string[] FemaleTitles =
    {
        "devi", "bai", "begum", "bibi", "khatun", "kumari", "didi", "boudi", "mashi", "kaki", "rani", "mrs", "miss",
        "देवी", "बाई", "बेगम", "कुमारी", "दीदी", "रानी", "দেবী", "বেগম", "বিবি", "খাতুন", "দিদি", "বৌদি", "মাসি", "কাকি", "রানী",
    };

    private static readonly string[] FemaleVerbs = { "बोली", "गई", "आई", "हँसी", "हंसी", "रोई", "चली", "पहुँची", "पहुंची", "थी", "रही" };

    /// <summary>woman, or null (not known – a man): from the name itself, a title in it, or "she / her" next to it.</summary>
    private static string? WomanByName(string name, string text)
    {
        var parts = TokenRx.Matches(name).Select(m => m.Value).ToList();
        if (parts.Any(p => FemaleNames.Contains(p)) || parts.Any(p => FemaleTitles.Contains(p, StringComparer.OrdinalIgnoreCase))) return "woman";
        foreach (var s in text.Split('\n').SelectMany(Sentences))
        {
            var bare = QuoteRx.Replace(s, " ");
            if (IndexOfWord(bare, name, IsAscii(name)) < 0) continue;
            var words = TokenRx.Matches(bare).Select(m => m.Value.ToLowerInvariant()).ToList();
            bool she = words.Any(w => w is "she" or "her" or "herself") || words.Any(w => FemaleVerbs.Contains(w));
            bool he = words.Any(w => w is "he" or "him" or "his" or "himself");
            if (she && !he) return "woman";
        }
        return null;
    }

    /// <summary>The describing words right before a mention ("a poor old farmer", "बूढ़ा किसान", "মোটা বণিক").</summary>
    private static HashSet<string> TraitsOf(string text, IEnumerable<string> words)
    {
        var traits = new HashSet<string>();
        var names = words.Where(w => !w.Contains(' ')).ToList();
        // sentence by sentence: the words before a mention describe it only inside its own sentence ("… back to his
        // little shop." followed by the speaker label "Cobbler:" on the next line made the cobbler a little boy)
        foreach (var sentence in text.Split('\n').SelectMany(Sentences))
        {
            var tokens = TokenRx.Matches(sentence).Select(m => m.Value).ToList();
            for (int i = 0; i < tokens.Count; i++)
            {
                var t = tokens[i];
                bool hit = names.Any(w => IsAscii(w)
                    ? string.Equals(t, w, StringComparison.OrdinalIgnoreCase) || string.Equals(t, w + "s", StringComparison.OrdinalIgnoreCase)
                    : t.StartsWith(w, StringComparison.Ordinal) && EndingOk(w, t[w.Length..]));
                if (!hit) continue;
                for (int j = Math.Max(0, i - 3); j < i; j++)
                    foreach (var (trait, list) in TraitWords)
                        if (list.Contains(tokens[j], StringComparer.OrdinalIgnoreCase)) traits.Add(trait);
            }
        }
        return traits;
    }

    /// <summary>A name split into its describing words (fat, old, tall, little, poor, rich, huge - as traits) and the
    /// rest: "Fatty King" → ("King", {fat}), "মোটা রাজা" → ("রাজা", {fat}), "Ramu" → ("Ramu", {}).</summary>
    public static (string Role, HashSet<string> Traits) SplitTraits(string name)
    {
        var traits = new HashSet<string>();
        var rest = new List<string>();
        foreach (var tok in Regex.Split(name.Normalize(NormalizationForm.FormC).Trim(), @"[\s_]+").Where(t => t.Length > 0))
        {
            var hit = TraitWords.FirstOrDefault(tw => tw.Words.Contains(tok, StringComparer.OrdinalIgnoreCase)
                                                      || tw.Words.Contains(tok.Trim('-', '.', ','), StringComparer.OrdinalIgnoreCase));
            if (hit.Trait is not null) traits.Add(hit.Trait);
            else rest.Add(tok);
        }
        return (string.Join(" ", rest), traits);
    }

    private static string BaseWithTraits(string b, HashSet<string> traits)
    {
        if (traits.Contains("old")) return b is "man" or "tallman" or "fatman" ? "oldman" : b is "woman" or "fatwoman" ? "oldwoman" : b;
        if (traits.Contains("little")) return b is "man" ? "boy" : b is "woman" ? "girl" : b;
        if (traits.Contains("fat")) return b is "man" or "tallman" ? "fatman" : b is "woman" ? "fatwoman" : b;
        if (traits.Contains("tall")) return b is "man" ? "tallman" : b;
        return b;
    }

    /// <summary>What the sentences about someone say they hold / wear.</summary>
    private static List<string> CarriedIn(IEnumerable<string> sentencesAbout)
    {
        var extras = new List<string>();
        foreach (var bare in sentencesAbout)
        {
            if (!HasAny(bare, HoldWords)) continue;
            foreach (var (extra, words) in CarryWords)
                if (HasAny(bare, words) && !extras.Contains(extra)) extras.Add(extra);
        }
        if (extras.Contains("longbeard")) extras.Remove("beard");
        return extras;
    }

    /// <summary>✨ the new characters get their body, size and the things they carry from the story.</summary>
    private static void DesignFromStory(string text, List<Entity> entities)
    {
        var fresh = entities.Where(e => e.Source == "new").ToList();
        if (fresh.Count == 0) return;
        var sentences = text.Split('\n').SelectMany(Sentences).Select(s => QuoteRx.Replace(s, " ")).ToList();
        // who each sentence is about: the first one it names, or - "He always walked with a stick." - the one before
        var first = new List<Entity?>();
        Entity? last = null;
        foreach (var s in sentences)
        {
            var who = Mentions(s, entities).FirstOrDefault();
            if (who is null && HePronounOrThey(s, HePronouns)) who = last;
            else if (who is not null) last = who;
            first.Add(who);
        }
        foreach (var e in fresh)
        {
            e.Traits = TraitsOf(text, e.Words.Append(e.Name));
            if (!e.Animal)
            {
                // a name nobody described: a woman's name is drawn as a woman
                if (e.Key.StartsWith("name:") && e.Base == "man" && !e.Words.Skip(1).Any() && WomanByName(e.Name, text) is { } w) e.Base = w;
                // 👧 somebody whose father or mother is in the story ("সোনার বাবা", "Mina's mother", "राजू की माँ") is
                // their child - not a grown man with a man's voice
                if (e.Key.StartsWith("name:") && e.Base is "man" or "woman" && HasParentInStory(text, e.Name)) e.Base = e.Base == "woman" ? "girl" : "boy";
                e.Base = BaseWithTraits(e.Base, e.Traits);
                e.Extras = CarriedIn(sentences.Where((_, i) => first[i] == e));
            }
        }
    }

    // ------------------------------------------------------------------ ✨ auto cast for the video planner
    /// <summary>Who a story is about (read once for the whole script, so "the farmer" in scene 3 is the Ramu of scene 1).</summary>
    public sealed class StoryCast
    {
        internal List<Entity> Entities = new();
        internal string Text = "";
        internal string Raw = "";     // the story as written (Text has the word books' helper words in it: "Raja king Mahendra: …")
        internal Entity? Teller;      // 🗣 the "I" of a story told by somebody in it ("আমি বড় মেয়ে" → the girl)
        internal string? TellerSpeaks; // … and the name they speak under, when their own lines are the telling

        /// <summary>Is this speaker the one who tells the whole story as "I" (their lines are the telling)?</summary>
        public bool Tells(string? speaker) => TellerSpeaks is not null && !string.IsNullOrWhiteSpace(speaker) && SameName(TellerSpeaks, speaker);

        private HashSet<string>? _toldThrough;

        /// <summary>
        /// 🗣 Is this line a sentence of the TELLING, spoken by the one it is about? The Stories page gives each told
        /// sentence to its character ("Raja Mahendra: মোটা রাজা দৌড়াল রোগা কুকুরের পিছনে।") - own voice, moving mouth -
        /// but it stays what the story tells: who is there and who does what is read from it as from a narrator's
        /// line. (2026-11-21, the user: "raja douralo but raja still standing" - read as the king's speech, the
        /// running was nobody's.) A speaker tells this way when one of their lines names THEM as a third person; of
        /// such a speaker every line without "I" / "you" is the telling. Somebody who really talks ("Raju: I am
        /// coming, wait!") never names himself so, and his lines stay speech.
        /// </summary>
        public bool TellsLine(string? speaker, string? line)
        {
            if (string.IsNullOrWhiteSpace(speaker) || string.IsNullOrWhiteSpace(line)) return false;
            if (_toldThrough is null)
            {
                var set = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                // (the names as written: in Text a speaker called "Raja Mahendra" reads "Raja king Mahendra")
                foreach (var m in Raw.Split('\n').Select(l => SpeakerLineRx.Match(l)).Where(m => m.Success))
                {
                    var name = m.Groups["name"].Value.Trim();
                    if (set.Contains(name) || ScenePlanner.IsNarrator(name)) continue;
                    var words = QuoteRx.Replace(RomanWords.Expand(m.Groups["text"].Value), " ");
                    if (IRx.IsMatch(words) || YouRx.IsMatch(words)) continue;
                    var self = Entities.Where(e => SameName(e.Name, name) || e.Words.Any(w => SameName(w, name))).ToList();
                    if (self.Count > 0 && Mentions(words, self).Count > 0) set.Add(name);
                }
                _toldThrough = set;
            }
            if (!_toldThrough.Any(n => SameName(n, speaker))) return false;
            var bare = QuoteRx.Replace(RomanWords.Expand(line), " ");
            return !IRx.IsMatch(bare) && !YouRx.IsMatch(bare);
        }
    }

    /// <summary>Someone a scene mentions: a library character, or a new one (IsNew) with the body the story gives it.</summary>
    public sealed record StoryPerson(string Name, string Base, bool IsNew, string Action, string? Role = null);

    private static string? RoleOf(Entity e) => e.Role ?? (e.Key.StartsWith("lib:") || e.Key.StartsWith("name:") ? null : e.Key.Split('#')[0]);

    /// <summary>How the story describes a new character.</summary>
    public sealed record StoryLook(string? Base, bool Poor, bool Rich, double Size, IReadOnlyList<string> Extras, string? Role = null);

    public static StoryCast ReadCast(string? story, IReadOnlyList<CharacterProfile> library)
    {
        // (🗣 outcries first - "রে বাবা!" is nobody, and must not be explained as "dad" by the word books)
        var text = RomanWords.Expand(WithoutOutcries((story ?? "").Replace("\r\n", "\n").Trim().Normalize(System.Text.NormalizationForm.FormC)));   // (🔤 "raja", "bhoot" typed in English letters)
        var entities = text.Length == 0 ? new() : BuildEntities(Literal(text), library);
        ChildrenOfTheStory(text, entities);
        SetSense(text, entities);
        var teller = text.Length == 0 ? null : TellerOf(text, entities);
        // 🗣 a script whose "I" story is told by one of its people ("Tuni: আমি বাইরে যাই। …"): that one's lines are the
        // telling - what they tell is read like what a narrator tells (who is there, who does what on which line)
        string? speaks = null;
        if (text.Length > 0)
        {
            var own = text.Split('\n').Select(l => SpeakerLineRx.Match(l)).Where(m => m.Success && !ScenePlanner.IsNarrator(m.Groups["name"].Value))
                .GroupBy(m => m.Groups["name"].Value.Trim(), StringComparer.OrdinalIgnoreCase)
                .Select(g => (Name: g.Key, Text: string.Join(" ", g.Select(m => m.Groups["text"].Value))))
                .Where(g => ToldByI(g.Text)).OrderByDescending(g => g.Text.Length).FirstOrDefault();
            if (own.Name is not null && (teller is null || SameName(teller.Name, own.Name))
                && entities.FirstOrDefault(e => !e.Animal && (SameName(e.Name, own.Name) || e.Words.Any(w => SameName(w, own.Name)))) is { } me)
            {
                teller = me;
                speaks = own.Name;
            }
        }
        return new StoryCast { Text = text, Raw = WithoutOutcries((story ?? "").Replace("\r\n", "\n").Trim().Normalize(System.Text.NormalizationForm.FormC)),
            Entities = entities, Teller = teller, TellerSpeaks = speaks };
    }

    /// <summary>
    /// 🗣 Word by word: who does what WHILE each line is told. One entry per line (empty for a line somebody speaks,
    /// or one that tells of no movement). "মাঠ থেকে হেঁটে হেঁটে বাড়ি ফিরছেন" names nobody - it is the mother of the line
    /// before; "বাইরে একা একা যাই" is the one who tells the story. A movement the words deny is none.
    /// </summary>
    /// <summary>
    /// ⏱ Where in a told line the sentence stands that tells of a movement: the offset (in characters of
    /// <paramref name="lineText"/>) of the first sentence whose own reading (the same one <see cref="LineActions"/>
    /// uses) gives a movement that <paramref name="isIt"/> accepts. -1 when no single sentence can be pointed at -
    /// the movement then belongs to the whole line, as it always did.
    /// </summary>
    public static int ActionSentenceAt(string? lineText, Func<string, bool> isIt)
    {
        var text = lineText ?? "";
        int from = 0;
        foreach (var sentence in Sentences(WithoutOutcries(text).Replace("\r\n", "\n")))
        {
            var s = sentence.Trim();
            if (s.Length == 0) continue;
            int at = text.IndexOf(s, from, StringComparison.Ordinal);
            if (at < 0) return -1;                      // (the sentence is not in the text as written: no guessing)
            from = at + s.Length;
            var bare = QuoteRx.Replace(RomanWords.Expand(s), " ");
            var action = ActionOf(bare) ?? (Director.GoesSomewhere(bare) ? "walk" : null);
            if (action is not null && isIt(action)) return at;
        }
        return -1;
    }

    public static List<List<(string Name, string Action)>> LineActions(StoryCast cast, IReadOnlyList<(string Text, bool Told)> lines) =>
        ReadLineActions(cast, lines, steps: false).Select(l => l.Select(x => (x.Name, x.Action)).ToList()).ToList();

    /// <summary>
    /// ⏱ The same reading as <see cref="LineActions"/>, but every movement a line tells of, in the order it is told:
    /// "Ramu opened the door, looked around and ran away." gives Ramu three steps, "Ramu sat down. Then he stood up
    /// and walked home." two. At = where in the line's text (characters) the sentence / the part of the sentence
    /// that tells of it begins (-1 = not known). A sentence is read part by part only where at least two of its
    /// parts (cut at commas, "and", "then", "তারপর", "এবং", "আর", "और", "फिर") have a movement of their own; a part the
    /// words deny, or one of which it is not certain who does it, adds nothing.
    /// </summary>
    public static List<List<(string Name, string Action, int At)>> LineActionSteps(StoryCast cast, IReadOnlyList<(string Text, bool Told)> lines) =>
        ReadLineActions(cast, lines, steps: true);

    // where a sentence may be cut into parts that each tell of a movement
    private static readonly Regex ClauseJoinRx = new(
        @"[,;،]|(?<![\p{L}\p{M}])(?:and\s+then|and|then|তারপর|এবং|আর|और|फिर)(?![\p{L}\p{M}])", RegexOptions.IgnoreCase | RegexOptions.Compiled);

    private static string? MovementOf(string bare) => ActionOf(bare) ?? (Director.GoesSomewhere(bare) ? "walk" : null);

    /// <summary>The sentences of a line as written, each with where it begins in the line (null = one of them could
    /// not be found again: nothing is guessed).</summary>
    private static List<(string Text, int At)>? SentencesAt(string lineText)
    {
        var text = WithoutOutcries(lineText);            // (same length: the places stay the same)
        var list = new List<(string Text, int At)>();
        int from = 0;
        foreach (var sentence in text.Replace("\r\n", "\n").Split('\n').SelectMany(Sentences))
        {
            var s = sentence.Trim();
            if (s.Length == 0) { list.Add((s, from)); continue; }
            int at = text.IndexOf(s, from, StringComparison.Ordinal);
            if (at < 0) return null;
            list.Add((s, at));
            from = at + s.Length;
        }
        return list;
    }

    /// <summary>The parts of one sentence that each tell of a movement, in order: the words of the part (with the
    /// parts before it that tell of none - the one who does it may be named there) and where it begins in the line.
    /// Null = the sentence has fewer than two such parts: it is read whole, as always. What stands in quotes is not
    /// told, it is said: it is blanked out first.</summary>
    private static List<(string Text, int At)>? ClauseUnits(string sentence, int sentenceAt)
    {
        var masked = QuoteRx.Replace(sentence, m => new string(' ', m.Length));
        var cuts = ClauseJoinRx.Matches(masked);
        if (cuts.Count == 0) return null;
        var units = new List<(string Text, int At)>();
        int pending = -1;
        void Piece(int a, int b)
        {
            while (a < b && !char.IsLetterOrDigit(masked[a])) a++;
            if (a >= b) return;
            if (pending < 0) pending = a;
            if (MovementOf(RomanWords.Expand(masked[a..b])) is null) return;
            units.Add((masked[pending..b], units.Count == 0 ? sentenceAt : sentenceAt + a));
            pending = -1;
        }
        int from = 0;
        foreach (Match cut in cuts)
        {
            Piece(from, cut.Index);
            from = cut.Index + cut.Length;
        }
        Piece(from, masked.Length);
        return units.Count >= 2 ? units : null;
    }

    /// <summary>In a later part of a sentence: is the one named here the one who does it? Named before the word of
    /// the movement, and not as the one it is done to ("সীতাকে", "सीता को") or the owner of something ("Sita's").</summary>
    private static bool SubjectOfPart(string bare, Entity en, string action)
    {
        var hit = en.Words.Append(en.Name).Select(w => FindWord(bare, w, en.NeedCapital && IsAscii(w))).Where(p => p.At >= 0).OrderBy(p => p.At).FirstOrDefault((At: -1, End: -1));
        if (hit.At < 0) return false;
        if (bare[hit.At..hit.End].EndsWith("কে", StringComparison.Ordinal) || Regex.IsMatch(bare[hit.End..], @"^\s+(?:को|से)(?![\p{L}\p{M}])") || OwnerForm(bare, hit.End)) return false;
        int verb = ActionWordAt(bare, action);
        // (the word of the movement is not known - "opened the door" is three words: only a name the part begins with)
        return verb >= 0 ? hit.At < verb : TokenRx.Matches(bare[..hit.At]).Count <= 2;
    }

    private static List<List<(string Name, string Action, int At)>> ReadLineActions(StoryCast cast, IReadOnlyList<(string Text, bool Told)> lines, bool steps)
    {
        var result = new List<List<(string Name, string Action, int At)>>();
        Entity? focus = cast.Teller;
        var lastNamed = new List<Entity>();     // those the telling named last: "they" of the next sentence ("তারা খুব দৌড়াল")
        foreach (var (lineText, told) in lines)
        {
            var acts = new List<(string Name, string Action, int At)>();
            result.Add(acts);
            if (!told) continue;
            // (one movement per person and line - or, step by step, no movement twice in a row)
            bool Has(string name, string action) => steps
                ? acts.FindLastIndex(x => x.Name == name) is >= 0 and var last && acts[last].Action == action
                : acts.Any(x => x.Name == name);

            // One sentence, or one part of it, read: who does what. Returns who did it (null = nobody / not certain).
            List<Entity>? Read(string bare, List<Entity> mentioned, bool they, List<Entity>? group, int at, List<Entity>? carried = null, List<Entity>? named = null)
            {
                named ??= mentioned;          // (everybody the words name: the one who is run after is among them)
                // 🚶 going somewhere is walking there WHILE it is told - not appearing at the place (2026-11-21, the user:
                // "going to the bus stop, but he is suddenly at the bus stop")
                var action = MovementOf(bare);
                if (action is null) return null;
                // (the same reading as the story reader's: "the smell came running" moves nobody; a dance that is
                // WATCHED is the dancer's)
                if (action is "walk" or "run" && Director.NobodyGoes.IsMatch(bare)) return null;
                if (named.Count == 0 && ThingDoesIt(bare, action)) return null;
                if (SeenNotDone(bare, action))
                {
                    if (named.LastOrDefault(m => m != cast.Teller) is { } seen && AnimalSafe(seen, action) is var sa && sa != "idle" && !Has(seen.Name, sa))
                        acts.Add((seen.Name, sa, at));
                    return null;
                }
                bool together = action is "walk" or "run" or "dance" or "fight" && (they || HasAny(bare, TogetherWords) || JoinedByAnd(bare, mentioned));
                var who = carried
                    ?? (mentioned.Count > 0 ? (together ? mentioned : SubjectFirst(bare, mentioned).Take(1).ToList())
                    : group is not null && together ? group
                    : focus is not null ? new List<Entity> { focus } : new());
                foreach (var w in who)
                    if (AnimalSafe(w, action) is var a && a != "idle" && !Has(w.Name, a)) acts.Add((w.Name, a, at));
                // 🏃 a chase has two in it: "কুকুর পাখিটার পিছনে দৌড়াল", "the dog ran after the bird", "कुत्ते के पीछे भागा" -
                // the one who is run after does not stand and wait, it flees (a bird flies off)
                if (action is "run" && !together && (carried is not null || named.Count >= 2) && HasAny(bare, ChaseWords))
                    foreach (var fled in named.Where(m => !who.Contains(m)))
                    {
                        var how = fled.Animal && Catalog.BirdBases.Any(b => b.Id == fled.Base) ? "fly" : "run";
                        if (!Has(fled.Name, how)) acts.Add((fled.Name, how, at));
                    }
                return who.Count > 0 ? who : null;
            }

            var sentences = RomanWords.Expand(WithoutOutcries(lineText ?? "")).Replace("\r\n", "\n").Split('\n').SelectMany(Sentences).ToList();
            // ⏱ step by step: where each sentence stands in the line as written (not known = read as always, no place)
            List<(string Text, int At)>? written = null;
            if (steps)
            {
                try { written = SentencesAt(lineText ?? ""); } catch (Exception) { written = null; }
                if (written is not null && written.Count != sentences.Count) written = null;
            }
            for (int si = 0; si < sentences.Count; si++)
            {
                var bare = QuoteRx.Replace(sentences[si], " ");
                var mentioned = Mentions(bare, cast.Entities);
                if (cast.Teller is { } me && IRx.IsMatch(bare) && !mentioned.Contains(me)) mentioned.Insert(0, me);
                if ((mentioned.FirstOrDefault(m => !m.Animal) ?? mentioned.FirstOrDefault()) is { } named) focus = named;
                bool they = HePronounOrThey(bare, TheyPronouns);
                var group = mentioned.Count == 0 && they && lastNamed.Count > 1 ? lastNamed : null;
                if (mentioned.Count > 1 || (mentioned.Count == 1 && !they)) lastNamed = mentioned.ToList();
                else if (mentioned.Count == 1 && !lastNamed.Contains(mentioned[0])) lastNamed.Add(mentioned[0]);
                List<(string Text, int At)>? parts = null;
                if (written is not null)
                {
                    try { parts = ClauseUnits(written[si].Text, written[si].At); } catch (Exception) { parts = null; }
                }
                if (parts is null)
                {
                    Read(bare, mentioned, they, group, written is null ? -1 : written[si].At);
                    continue;
                }
                // ⏱ the sentence tells of several movements: each part is read by itself, in order
                List<Entity>? doer = null;
                for (int pi = 0; pi < parts.Count; pi++)
                {
                    var part = RomanWords.Expand(parts[pi].Text);
                    var inPart = Mentions(part, cast.Entities);
                    if (cast.Teller is { } me2 && IRx.IsMatch(part) && !inPart.Contains(me2)) inPart.Insert(0, me2);
                    bool partThey = HePronounOrThey(part, TheyPronouns);
                    if (pi == 0)
                    {
                        // (the first part: read like the sentence - the one who does it may be named later in it)
                        doer = inPart.Count > 0 ? Read(part, inPart, partThey, null, parts[pi].At) : Read(part, mentioned, they, group, parts[pi].At);
                        continue;
                    }
                    if (MovementOf(part) is not { } movement) continue;
                    var subjects = inPart.Where(e => SubjectOfPart(part, e, movement)).ToList();
                    if (subjects.Count > 0)
                    {
                        doer = Read(part, subjects, partThey, null, parts[pi].At, named: inPart);
                        continue;
                    }
                    // nobody of its own: the one of the part before does it ("… and ran away") - unless a "he" / "she" /
                    // "they" stands there and the sentence names more than one it could be: then nothing is added
                    int verb = ActionWordAt(part, movement);
                    var lead = verb > 0 ? part[..verb] : part;
                    bool he = HePronounOrThey(lead, HePronouns), them = HePronounOrThey(lead, TheyPronouns);
                    bool certain = doer is { Count: > 0 }
                                   && !(he && (mentioned.Count > 1 || doer.Count != 1))
                                   && !(them && doer.Count < 2);
                    doer = certain ? Read(part, inPart, false, null, parts[pi].At, carried: doer, named: inPart) : null;
                }
            }
        }
        return result;
    }

    /// <summary>The people and animals the words of one scene name (outside quotes), with their first movement.
    /// <paramref name="told"/>: the text is the narrator's - its "I" is the one who tells the story.</summary>
    public static List<StoryPerson> PeopleIn(StoryCast cast, string? sceneText, bool told = false)
    {
        var found = new List<Entity>();
        var actions = new Dictionary<string, string>();
        var toldAt = new Dictionary<string, int>();
        int sentences = 0;
        foreach (var sentence in RomanWords.Expand(WithoutOutcries(sceneText ?? "")).Replace("\r\n", "\n").Split('\n').SelectMany(Sentences))
        {
            sentences++;
            var bare = QuoteRx.Replace(sentence, " ");
            var mentioned = Mentions(bare, cast.Entities);
            if (told && cast.Teller is { } me && IRx.IsMatch(bare) && !mentioned.Contains(me)) mentioned.Insert(0, me);
            foreach (var m in mentioned) if (!found.Contains(m)) found.Add(m);
            if (mentioned.Count == 0 || ActionOf(bare) is not { } action) continue;
            if (action is "walk" or "run" && Director.NobodyGoes.IsMatch(bare)) continue;
            bool together = action is "walk" or "run" or "dance" or "fight" && (HePronounOrThey(bare, TheyPronouns) || HasAny(bare, TogetherWords) || JoinedByAnd(bare, mentioned));
            // "Ramu met an old sage sitting under a tree": the one named right before the movement word does it
            var doer = SubjectFirst(bare, mentioned)[0];
            // ("আমি ময়ূরের নাচ দেখলাম": the dance that is watched is the peacock's)
            if (SeenNotDone(bare, action))
            {
                if (mentioned.LastOrDefault(m => m != cast.Teller) is not { } seen) continue;
                (doer, together) = (seen, false);
                mentioned = new List<Entity> { seen };
            }
            int at = ActionWordAt(bare, action);
            if (!together && mentioned.Count > 1 && at >= 0)
            {
                foreach (var m in mentioned)
                {
                    int end = m.Words.Append(m.Name).Select(w => FindWord(bare, w, m.NeedCapital && IsAscii(w))).Where(p => p.At >= 0)
                        .Select(p => p.End).DefaultIfEmpty(-1).Min();
                    // 📋 "…ভূতের কাঁধে চেপে জপ করতে যেতেন", "on the ghost's shoulders he chanted", "भूत के कंधे पर": somebody named
                    // as the owner of something (ghost's, ভূতের, भूत का) is not the one who does it, however near the word stands
                    if (end >= 0 && end <= at && TokenRx.Matches(bare[end..at]).Count <= 2 && !OwnerForm(bare, end)) doer = m;
                }
            }
            foreach (var w in together ? mentioned : new List<Entity> { doer })
                if (!actions.ContainsKey(w.Key))
                {
                    actions[w.Key] = AnimalSafe(w, action);
                    toldAt[w.Key] = sentences;
                }
        }
        // 🗣 going somewhere, told as one moment of a longer telling, is not walking through the whole scene - the
        // planner plays it while its own line is told (LineActions)
        if (told && sentences > 3)
            foreach (var key in actions.Where(a => a.Value is "walk" or "run" && toldAt[a.Key] > 1).Select(a => a.Key).ToList())
                actions.Remove(key);
        return found.Select(e => new StoryPerson(e.Name, e.Base, e.Source == "new", actions.TryGetValue(e.Key, out var a) ? a : "idle", RoleOf(e))).ToList();
    }

    /// <summary>🐣 When the words put several of a NAMED animal there ("three small tailor birds" in a story whose
    /// bird is Tuni): there is one Tuni - the others are the story's young ones, if it has any (their names), else
    /// nobody more. null = not a named one: several of them are drawn as usual.</summary>
    public static List<string>? OthersOfNamed(StoryCast cast, string name)
    {
        var n = CharacterStore.Normalize(name);
        var e = cast.Entities.FirstOrDefault(x => CharacterStore.Normalize(x.Name) == n);
        // (a name of the story, or your own saved character - Tuni the bird you made; the library's own animals are
        // "the dog", "the cow" of any story: several of those are several)
        bool yours = e?.Library is { Builtin: false };
        if (e is null || !e.Animal || !(e.Key.StartsWith("name:") || yours)) return null;
        var young = cast.Entities.Where(x => x.Key.Split('#')[0] == YoungKey && x.Base == e.Base).Select(x => x.Name).ToList();
        return young.Count == 0 && yours ? null : young;
    }

    /// <summary>A description that only tells how the character looks ("👕 …", written for the characters of the
    /// reference library): it does not say what the character is, so a role word does not choose by it.</summary>
    public static bool LookOnly(string? description) => (description ?? "").TrimStart().StartsWith("👕", StringComparison.Ordinal);

    /// <summary>The name that ends at <paramref name="end"/> stands in its owner form: "ghost's", "ভূতের" / "মায়ের" /
    /// "তাদের", "भूत का / की / के".</summary>
    private static bool OwnerForm(string text, int end)
    {
        // (FindWord may stop before or after the ending: look at the letters of the word around its end)
        int a = end;
        while (a > 0 && (char.IsLetter(text[a - 1]) || char.GetUnicodeCategory(text[a - 1]) is System.Globalization.UnicodeCategory.NonSpacingMark or System.Globalization.UnicodeCategory.SpacingCombiningMark)) a--;
        int b = end;
        while (b < text.Length && (char.IsLetter(text[b]) || char.GetUnicodeCategory(text[b]) is System.Globalization.UnicodeCategory.NonSpacingMark or System.Globalization.UnicodeCategory.SpacingCombiningMark)) b++;
        var word = text[a..b];
        var after = text[b..];
        if (word.EndsWith("ের", StringComparison.Ordinal) || word.EndsWith("দের", StringComparison.Ordinal)) return true;
        if (after.StartsWith("'s", StringComparison.OrdinalIgnoreCase) || after.StartsWith("’s", StringComparison.OrdinalIgnoreCase)) return true;
        return System.Text.RegularExpressions.Regex.IsMatch(after, @"^\s+(का|की|के)\s");
    }

    private const string ManyWords = "several|many|some|a few|few|a group of|a crowd of|three|four|five|কয়েকটি|কয়েকজন|কয়েকটা|কয়েক|অনেক|অনেকগুলো|তিনটি|তিনটে|তিনজন|চারটি|চারজন|कई|कुछ|अनेक|तीन|चार|बहुत से";
    private const string TwoWords = "two|both|a pair of|দুটি|দুটো|দুজন|দু'জন|দুই|दो|दोनों";

    /// <summary>
    /// ✨ How many of somebody the words of a scene put there: 3 for "several ghosts" / "কয়েকটি ভূত" / "कई भूत", 2 for
    /// "two guards" or a plain plural ("ghosts", "ভূতেরা", "भूतों"), else 1.
    /// </summary>
    public static int HowMany(StoryCast cast, string? sceneText, string name)
    {
        var text = RomanWords.Expand(Literal(sceneText ?? ""));
        if (text.Length == 0) return 1;
        var n = CharacterStore.Normalize(name);
        var e = cast.Entities.FirstOrDefault(x => CharacterStore.Normalize(x.Name) == n);
        var words = (e?.Words ?? Array.Empty<string>()).Append(name).Where(w => w.Length >= 2).Distinct().ToList();
        int best = 1;
        foreach (var w in words)
        {
            var word = Regex.Escape(w);
            bool ascii = IsAscii(w);
            // (up to two describing words may stand between: "several frightening ghostly figures")
            string before(string list) => $@"(?<![\p{{L}}\p{{M}}])(?:{list})\s+(?:[\p{{L}}\p{{M}}]+\s+){{0,2}}{word}";
            if (Regex.IsMatch(text, before(ManyWords), RegexOptions.IgnoreCase)) return 3;
            if (Regex.IsMatch(text, before(TwoWords), RegexOptions.IgnoreCase)) best = Math.Max(best, 2);
            var plural = ascii ? $@"(?<![\p{{L}}]){word}(?:s|es)(?![\p{{L}}])" : $@"(?<![\p{{L}}\p{{M}}]){word}(?:েরা|রা|গুলো|গুলি|দের|ों|ें)";
            if (Regex.IsMatch(text, plural, RegexOptions.IgnoreCase)) best = Math.Max(best, 2);
        }
        return best;
    }

    private static readonly string[] HereWords =
    {
        "is coming", "are coming", "is here", "are here", "has come", "have come", "look", "there is", "there he", "there she",
        "आ रहा", "आ रही", "आ रहे", "आ गया", "आ गई", "आ गए", "देखो", "यहाँ है", "यहां है",
        "আসছে", "আসছেন", "এসেছে", "এসেছেন", "এসে গেছে", "দেখো", "দেখ", "ওই যে", "এখানে",
    };

    /// <summary>Of the people a spoken line names, the ones who are there: spoken to ("Mother, …") or said to be
    /// here / coming ("the monster is coming!"). Someone a line only talks about ("a sage gave it to me") is not.</summary>
    public static List<StoryPerson> PeopleSpokenTo(StoryCast cast, string? said)
    {
        var found = new List<Entity>();
        foreach (var sentence in RomanWords.Expand(WithoutOutcries(said ?? "")).Replace("\r\n", "\n").Split('\n').SelectMany(Sentences))
        {
            bool here = HasAny(sentence, HereWords);
            foreach (var m in Mentions(sentence, cast.Entities))
            {
                var (at, end) = m.Words.Append(m.Name).Select(w => FindWord(sentence, w, m.NeedCapital && IsAscii(w)))
                    .Where(p => p.At >= 0).OrderBy(p => p.At).FirstOrDefault((-1, -1));
                bool called = at >= 0 && sentence[..at].Trim().Length == 0 && end < sentence.Length
                              && sentence[end..].TrimStart() is { Length: > 0 } rest && rest[0] is ',' or '!' or '،';
                if ((here || called) && !found.Contains(m)) found.Add(m);
            }
        }
        return found.Select(e => new StoryPerson(e.Name, e.Base, e.Source == "new", "idle", RoleOf(e))).ToList();
    }

    /// <summary>How the story describes a character that is not in the library ("a poor old farmer with a stick").</summary>
    public static StoryLook LookFor(StoryCast cast, string name)
    {
        var n = CharacterStore.Normalize(name);
        var e = cast.Entities.FirstOrDefault(x => x.Source == "new" && CharacterStore.Normalize(x.Name) == n)
                ?? cast.Entities.FirstOrDefault(x => x.Source == "new" && !x.Animal && x.Key.StartsWith("name:")
                                                     && (SameName(x.Name, name) || x.Words.Any(w => SameName(w, name))));
        if (e is not null)
            return new StoryLook(e.Base, e.Traits.Contains("poor"), e.Traits.Contains("rich"),
                e.Traits.Contains("young") ? 0.6 : e.Traits.Contains("little") && e.Animal ? 0.85 : e.Traits.Contains("huge") ? 1.2 : 1.0, e.Extras, e.Role);
        // a name the story only uses as a speaker ("Sita: …")
        if (cast.Text.Length == 0 || name.Trim().Length < 2) return new StoryLook(null, false, false, 1.0, Array.Empty<string>());
        var traits = TraitsOf(cast.Text, new[] { name.Trim() });
        var role = BaseForRole(name);
        var b = role ?? WomanByName(name.Trim(), cast.Text);
        var about = cast.Text.Split('\n').SelectMany(Sentences).Select(s => QuoteRx.Replace(s, " "))
            .Where(s => IndexOfWord(s, name.Trim(), IsAscii(name.Trim())) >= 0 && Mentions(s, cast.Entities).Count == 0);
        return new StoryLook(b is null && traits.Count == 0 ? null : BaseWithTraits(b ?? "man", traits), traits.Contains("poor"), traits.Contains("rich"),
            traits.Contains("huge") ? 1.2 : 1.0, role is not null && Catalog.IsAnimal(role) ? Array.Empty<string>() : CarriedIn(about));
    }

    /// <summary>✨ the objects the words of a scene name (the planner's auto choice), in the order they are named.</summary>
    public static List<string> ObjectsIn(string? text) => string.IsNullOrWhiteSpace(text) ? new() : PropsOf(RomanWords.Expand(Literal(text)));

    private static readonly Regex NotThereRx = new(
        // (only "it is not there" - "nobody will go to the ghat" still has its ghat)
        @"\b(there (is|was|are|were) no|(is|was|are|were) not there|(was|were|is|are)n't there|not there|no more|without|gone|vanished|disappeared)\b" +
        @"|नहीं था|नहीं थी|नहीं थे|नहीं है|बिना|गायब|\bnei\b|\bchilo na\b|\bnahi (hai|tha|thi)\b|নেই|নাই|ছিল না|ছাড়া|উধাও",
        RegexOptions.IgnoreCase | RegexOptions.Compiled);
    private static readonly Regex OnlyWantedRx = new(
        @"\b(will find|shall find|look for|looking for|search|searching|want|wants|wish|need|needs|bring me|buy|where is|where are|if only|someday|one day|dream|imagine)\b" +
        @"|ढूँढ|ढूंढ|खोज|चाहिए|चाहता|चाहती|लाओ|काश|कहाँ है|कहां है|খুঁজ|চাই|আনো|কোথায়|যদি|স্বপ্ন|\b(chai|khujchi|khuj|kothay|jodi|chahiye|dhundh|kahan)\b",
        RegexOptions.IgnoreCase | RegexOptions.Compiled);

    /// <summary>
    /// ✨ The objects the lines of a scene name, sentence by sentence, in the order they are named. Every line is read -
    /// what the narrator tells and what the people say. Left out: a sentence that says the thing is not there
    /// ("the moon was not there", "নেই") and, in what people say, one that only wants or looks for it
    /// ("I will find the treasure", "where is my pot?").
    /// </summary>
    public static List<string> ObjectsNamed(string? text, bool spoken)
    {
        var found = new List<string>();
        foreach (var sentence in RomanWords.Expand(Literal(text ?? "")).Replace("\r\n", "\n").Split('\n').SelectMany(Sentences))
        {
            if (NotThereRx.IsMatch(sentence) || (spoken && OnlyWantedRx.IsMatch(sentence))) continue;
            foreach (var p in PropsOf(sentence)) if (!found.Contains(p)) found.Add(p);
        }
        if (found.Contains("banyan")) found.Remove("tree");
        return found;
    }

    private static StoryDraft DraftScenes(string text, List<Entity> entities, List<string> notes, bool narratorTells = false)
    {
        // ---- paragraphs → sentences → scenes
        var paragraphs =Regex.Split(text, @"\n\s*\n").Select(p => Regex.Replace(p, @"\s+", " ").Trim()).Where(p => p.Length > 0).ToList();
        // the opening: the first paragraph's words (an "evening" at the end of the story does not make the start evening)
        string? namedBg = BackgroundOf(paragraphs[0]) ?? BackgroundOf(text);
        string defaultBg = namedBg ?? "village";
        string defaultTime = TimeOf(paragraphs[0], defaultBg) ?? "day";

        var scenes = new List<SceneBuild>();
        SceneBuild? cur = null;
        // 🗣 a story told by "I": the one who tells it is in it, and what "I" do is theirs
        var teller = TellerOf(WithoutOutcries(text), entities) ?? entities.FirstOrDefault(e => e.Teller);
        // 🗣 an "I" story is its teller's own telling: every line that is not somebody else's speech is said by the
        // teller - on screen, with a moving mouth - not by a narrator nobody sees
        Entity? told = teller is not null && ToldByI(text) ? teller : null;
        // 🗣 A story with NO speech in it and no "I" ("মোটা রাজার একটা রোগা কুকুর আছে। রোগা কুকুর একটা পাখি দেখল।") used to be
        // the narrator from the first line to the last. The user asked (2026-11-21, for the third time) for the
        // people of the story by default: each sentence is given to the one it is ABOUT - who is on screen and whose
        // mouth moves - and a sentence about nobody stays with the narrator. Set any line back to 🎙 Narrator on the page.
        Entity? focus = teller;
        // (… and the same in a story that HAS speech: what is told about somebody is given to that one too - "all the
        // lines show Narrator by default" was still true for every told sentence between the quotes. A line marked
        // as told can be given back to the narrator in one go on the Stories page: "🎙 The narrator tells the story".)
        bool noSpeech = told is null && !text.Split('\n').Any(l => ScriptLineRx.IsMatch(l));
        Entity? Subject(string words)
        {
            var bare0 = QuoteRx.Replace(words, " ");
            var about = SubjectFirst(bare0, Mentions(bare0, entities));
            if (about.Count > 0) return IsObjectForm(bare0, about[0]) ? null : about[0];
            // ("সে …", "তিনি …", "He …": the one the story is following)
            return focus is not null && TokenRx.Matches(bare0).Take(2).Any(m => Director.SubjectWords.Contains(m.Value)) ? focus : null;
        }
        bool saidSo = false;
        void Tell(SceneBuild scn, string words)
        {
            var who = told ?? (noSpeech && !narratorTells && !string.IsNullOrWhiteSpace(words) ? Subject(words) : null);
            if (who is not null && !string.IsNullOrWhiteSpace(words)) scn.AddCast(who);
            if (who is not null && told is null && !saidSo)
            {
                saidSo = true;
                notes.Add((QuoteRx.IsMatch(text) ? "🗣 What the story tells about somebody is given to that one" : "🗣 This story has no speech in it: each sentence is given to the one it is about") +
                          " (their own voice, a moving mouth); a sentence about nobody stays with the 🎙 Narrator. " +
                          "(Tick “🎙 The narrator tells the story” on the Stories page – or set single lines back to 🎙 Narrator – if you prefer it told by the narrator.)");
            }
            scn.AddLine(who, who is null ? "" : ToldMark, words);
        }
        var lastSpeakers = new List<Entity?>();
        int pendingQuote = -1;   // first line of a quote that had nobody named next to it
        Entity? answerFrom = null;   // 💬 who was asked last: the next thing said with nobody named is their answer

        SceneBuild NewScene(string reason)
        {
            var s = new SceneBuild { Bg = cur?.Bg ?? defaultBg, Time = cur?.Time ?? defaultTime, Reason = reason };
            // the people of the previous scene stay unless the story moves on to others (he / she …)
            if (cur is not null) s.Carry.AddRange(cur.Cast.Keys);
            scenes.Add(s);
            cur = s;
            lastSpeakers.Clear();
            pendingQuote = -1;
            return s;
        }

        // 🎬 the director follows where the story is and what is done there (StoryDirector.cs): a sentence is cut where
        // the situation changes, and each moment plays at its own place
        var director = new Director();
        Entity? sleeper = null;      // who is asleep (stays lying in bed until the story says they wake)
        string? sleepBg = null;

        foreach (var para in paragraphs)
        {
            NewScene(scenes.Count == 0 ? "start" : "paragraph");
            bool firstInPara = true;
            foreach (var whole in Sentences(para))
            foreach (var beat in director.Cut(whole, cur!.Bg, cur.Time, cur.BgSet || cur.Lines.Count > 0))
            {
                var sentence = beat.Text;
                var bare = QuoteRx.Replace(sentence, " ");
                // ---- 🎬 the director: another place, or the sleeper wakes = a new picture
                bool directed = beat.Place is not null && beat.Place != cur!.Bg;
                // (it is the sleeper who wakes: "his mother got up early", "a dog cried out" leave him asleep)
                var named = beat.Wakes ? Mentions(bare, entities) : new List<Entity>();
                bool wakes = beat.Wakes && sleeper is not null && cur!.Cast.ContainsKey(sleeper.Key) && (named.Count == 0 || named[0] == sleeper);
                // (the way home is a picture of its own: they walk off, then the cut to the house)
                bool wayHome = beat.WayHome;
                var followed = focus;        // the one the story was following when this moment begins
                // (falling asleep where they are - "sat down under a tree and fell asleep" - is a picture of its own
                // too: from here on they lie there)
                bool liesDown = beat.Scenario == "sleep" && !directed;
                // (📖 … and so is sitting down with a book: from here on they sit and read - what they did before in
                // this place is not done book in hand)
                bool sitsToRead = beat.Scenario == "read" && !directed && beat.Action == "read";
                liesDown |= sitsToRead;
                if (cur!.Lines.Count > 0 && (directed || wakes || wayHome || liesDown))
                {
                    var prev = cur;
                    var ns = NewScene(directed ? "director" : wakes ? "wakes" : wayHome ? "way" : sitsToRead ? "reads" : "sleeps");
                    // (the time of day goes on, until the words of the new moment say another: "At noon …")
                    if (!directed)
                    {
                        ns.BgSet = true;
                        // the same place a moment later: its people and what stands in it (the bed)
                        if (wakes || liesDown) foreach (var k in prev.Cast.Keys) ns.AddCast(prev.Cast[k]);
                        if (wakes || liesDown) ns.Needed.AddRange(prev.Needed);
                    }
                }
                // (asleep in bed at home is at night, unless the words say it is day: an afternoon nap)
                if (beat.Scenario == "sleep" && (beat.Place ?? cur.Bg) == "room" && cur.Time == "day"
                    && !HasAny(bare, new[] { "afternoon", "noon", "midday", "nap", "morning", "দুপুর", "দুপুরে", "সকাল", "সকালে", "दोपहर", "सुबह" }))
                    (cur.Time, cur.TimeSet) = ("night", true);
                if (directed)
                {
                    cur.Bg = beat.Place!;
                    if (beat.Why is not null) cur.Why = $"“{(sentence.Length > 70 ? sentence[..70] + "…" : sentence)}” plays at “{Catalog.Backgrounds.FirstOrDefault(b => b.Id == beat.Place)?.Label ?? beat.Place}” – {beat.Why}.";
                    if (beat.Place != sleepBg) sleeper = null;
                }
                if (directed || beat.Place is not null || wakes) cur.BgSet = true;
                if (wakes || (beat.Wakes && sleeper is not null && (named.Count == 0 || named[0] == sleeper))) sleeper = null;
                // ---- does a new scene start here?
                if (!firstInPara && cur!.Lines.Count > 0)
                {
                    var head = string.Join(" ", TokenRx.Matches(bare).Take(4).Select(m => m.Value));
                    bool jump = TimeJumps.Any(w => IndexOfWord(head, w) >= 0);
                    var place = BackgroundOf(bare);
                    // (… or stepping out of the house the scene was in: "সে ঘরের বাইরে এল", "she went outside")
                    bool arrive = place is not null && place != cur.Bg
                                  && (HasAny(bare, ArriveWords) || Interiors.Contains(cur.Bg) && !Interiors.Contains(place) && ForPlace(bare).Outdoors);
                    // someone new appears ("a ghost floated out"): a new shot, so they come in instead of being there all along
                    bool entrance = !jump && !arrive && ActionOf(bare) == "enter"
                                    && Mentions(bare, entities).Any(m => !cur.Cast.ContainsKey(m.Key));
                    if (jump || arrive || entrance || cur.Chars > MaxSceneChars)
                    {
                        var prev = cur;
                        var ns = NewScene(jump ? "time" : arrive ? "place" : entrance ? "entrance" : "long");
                        if (entrance || ns.Reason == "long")
                        {
                            // the same place, a moment later: the same place, time and people
                            (ns.Bg, ns.Time, ns.BgSet, ns.TimeSet) = (prev.Bg, prev.Time, true, true);
                            foreach (var k in prev.Cast.Keys) ns.AddCast(prev.Cast[k]);
                        }
                    }
                }
                if (cur!.Lines.Count == 0 && TimeOfJump(string.Join(" ", TokenRx.Matches(bare).Take(4).Select(m => m.Value))) is { } jt)
                    cur.Time = jt;   // "next morning" = day again, unless the sentence itself says otherwise (below)
                firstInPara = false;
                var sc = cur!;

                // ---- place / time of the scene (the first sentence that says so)
                // (🎬 only at the start of a scene: a place that is merely spoken of later - "the big one behind the
                // school" - does not move a scene that is already playing; the director cuts when somebody goes there)
                if (!sc.BgSet && (sc.Lines.Count == 0 || scenes.Count == 1) && BackgroundOf(bare) is { } bg && bg != "night")
                {
                    sc.Bg = bg;
                    sc.BgSet = true;
                }
                if (!sc.TimeSet && TimeOf(bare, sc.Bg) is { } tm)
                {
                    sc.Time = tm;
                    sc.TimeSet = true;
                }
                if (HasAny(bare, GhostWords) && sc.Time is "night" or "evening") sc.Time = "spooky";

                // ---- who is mentioned (outside the quotes), in order
                var mentioned = Mentions(bare, entities);
                if (teller is not null && IRx.IsMatch(bare) && !mentioned.Contains(teller)) mentioned.Insert(0, teller);
                sc.Sentences++;
                bool they = HePronounOrThey(bare, TheyPronouns);
                // (the people of the scene before come along only when this scene speaks of "he / she / they" - not into
                // a scene that names nobody: the buffalo of the temple road is not at the fair "I" went to)
                if (they || HePronounOrThey(bare, HePronouns)) sc.SaidThey = true;
                bool he = (mentioned.Count == 0 || focus is { Animal: false } && !mentioned.Any(m => !m.Animal)) && HePronounOrThey(bare, HePronouns);
                if (he && focus is not null && !mentioned.Contains(focus))
                {
                    mentioned.Insert(0, focus);
                    sc.Assumed.Add(focus.Name);
                }
                if (they && mentioned.Count == 0)
                    mentioned.AddRange(sc.Cast.Keys.Concat(sc.Carry).Distinct().Select(k => entities.First(e => e.Key == k)));
                foreach (var m in mentioned) sc.AddCast(m);
                // the one the story follows: a person if one is named, else an animal (fables: the crow, the monkey)
                if ((mentioned.FirstOrDefault(m => !m.Animal) ?? mentioned.FirstOrDefault()) is { } person) focus = person;

                // ---- movements: the sentence's verbs, for the people it is about (and animals going with them)
                var action = beat.Action ?? ActionOf(bare) ?? (beat.WayHome ? "walk" : null);
                // ("when the sun went down", "days went by": it is not a person who goes)
                if (beat.Action is null && action is "walk" or "run" && Director.NobodyGoes.IsMatch(bare)) action = null;
                // ("many birds are sitting on the tree": the birds sit - nobody of the story does)
                if (beat.Action is null && action is not null && mentioned.Count == 0 && ThingDoesIt(bare, action)) action = null;
                // ("রাজুর ঘুম ভাঙল" names sleep, but it is the waking)
                if (beat.Wakes && action == "sleep") action = null;
                // ("আমি ময়ূরের নাচ দেখলাম": the peacock dances - the one who watches does not)
                if (beat.Action is null && action is not null && SeenNotDone(bare, action))
                {
                    if (mentioned.LastOrDefault(m => m != teller) is { } seen) sc.SetAction(seen, action);
                    action = null;
                }
                if (action is not null)
                {
                    var who = mentioned.Count > 0 ? SubjectFirst(bare, mentioned) : focus is not null ? new List<Entity> { focus } : new List<Entity>();
                    // (what "I" do is done by the one who tells the story - when nobody is drawn for "I", by nobody:
                    // not by whoever was named last. "আমি স্কুলে হেঁটে যাই" made a farmer of two pages before walk.)
                    if (mentioned.Count == 0 && teller is null && IRx.IsMatch(bare)) who = new List<Entity>();
                    // (🎬 "he ran to the school, where the teacher was writing": the one who comes in, sleeps or walks
                    // home is "he" - the one the story was following - not the first name in the sentence)
                    // The same for every movement: "He ran to the king" - it is not the king who runs.
                    if (followed is not null && !who.Take(1).Contains(followed)
                        && TokenRx.Matches(bare).Take(2).Any(m => Director.SubjectWords.Contains(m.Value)))
                        who = new List<Entity> { followed }.Concat(who.Where(w => w != followed)).ToList();
                    // the one doing it; others only when they go together ("with his two oxen", "के साथ", "নিয়ে", "they")
                    bool together = action is "walk" or "run" or "dance" or "fight" && (they || HasAny(bare, TogetherWords));
                    foreach (var w in together ? who : who.Take(1))
                        sc.SetAction(w, action);
                    if (beat.Scenario == "sleep" && who.Count > 0) (sleeper, sleepBg) = (who[0], sc.Bg);
                }
                // 🎬 what the situation needs (the bed, the stove); and who fell asleep here earlier is still lying there
                foreach (var need in beat.Needs) if (!sc.Needed.Contains(need)) sc.Needed.Add(need);
                if (sleeper is not null && sc.Bg == sleepBg && beat.Scenario != "sleep")
                {
                    sc.SetAction(sleeper, "sleep");
                    if (Interiors.Contains(sc.Bg) && !sc.Needed.Contains("bed")) sc.Needed.Add("bed");
                }

                // ---- objects
                // (📖 the book somebody reads is in their hands - it is not also a pile of books on the ground)
                foreach (var p in PropsOf(bare)) if (!(p == "books" && beat.Scenario == "read")) sc.AddProp(p);

                // ---- "…?" — then "Ramu asked." / "रामू ने पूछा।" / "রামু জিজ্ঞেস করল।": the quote before was Ramu's
                int guessedFrom = pendingQuote;
                pendingQuote = -1;
                // ---- "…!" — then "আমি জোরে বলি …" / "I said …": the one who tells the story said it (the narrator's
                // voice when nobody is drawn for "I") - not whoever was named last, pages ago
                if (guessedFrom >= 0 && guessedFrom < sc.Lines.Count && !QuoteRx.IsMatch(sentence) && IRx.IsMatch(bare)
                    && (HasAny(bare, SpeechVerbs.Where(v => v != "ने")) || Regex.IsMatch(bare, @"(?<![\p{L}\p{M}])(?:বলি|বললাম|বলেছিলাম|চেঁচিয়ে উঠি|कहती|कहता|कहा|बोली|बोला|say|said|shout|shouted|cried)(?![\p{L}\p{M}])", RegexOptions.IgnoreCase)))
                {
                    var guessed = sc.Lines[guessedFrom].Speaker;
                    for (int li = guessedFrom; li < sc.Lines.Count; li++) sc.Lines[li] = (teller, "", sc.Lines[li].Text);
                    if (guessed is not null && guessed != teller)
                    {
                        sc.Assumed.Remove(guessed.Name);
                        lastSpeakers.Remove(guessed);
                        // (they were only in this scene as the guessed speaker)
                        if (!sc.Lines.Any(l => l.Speaker == guessed) && !sc.Actions.ContainsKey(guessed.Key) && sc.GuessedIn.Contains(guessed.Key)) sc.Cast.Remove(guessed.Key);
                    }
                }
                if (guessedFrom >= 0 && guessedFrom < sc.Lines.Count && !QuoteRx.IsMatch(sentence) && mentioned.Count > 0
                    && HasAny(bare, SpeechVerbs.Where(v => v != "ने")) && TokenRx.Matches(bare).Count <= 8)
                {
                    var who = mentioned[0];
                    var act = SpeechAction(bare) ?? "";
                    var guessed = sc.Lines[guessedFrom].Speaker;
                    for (int li = guessedFrom; li < sc.Lines.Count; li++)
                        sc.Lines[li] = (who, act, sc.Lines[li].Text);
                    if (guessed is not null)
                    {
                        sc.Assumed.Remove(guessed.Name);
                        lastSpeakers.Remove(guessed);
                    }
                    sc.AddCast(who);
                    Remember(lastSpeakers, who);
                    focus = who;
                    // (🗣 every word is read: more than a bare "Ramu asked." is told by the narrator)
                    if (Narration(bare, mentioned) is { } toldToo) Tell(sc, toldToo);
                    continue;
                }

                // ---- dialogue in quotes, or "Name: text"
                var quotes = QuoteRx.Matches(sentence).Select(m => m.Groups["q"].Value.Trim().TrimEnd(',', ';', ':', '—', '–', ' '))
                    .Where(q => q.Length > 0).ToList();
                // 📛 a word or two in quotes inside a sentence is a NAME or a sound, not something said: "… গান, যাদের বলা হয়
                // 'কজরি'", "… নামক রাগটি", "ওই 'বাড়াবুম' শুনতে পাচ্ছি", the song called "Kajri". It stays in the sentence.
                // (It was cut out and spoken by whoever stood nearest in the text - mother said "কজরি", an emperor said
                // the name of a raga - and the sentence round it was left with a hole.)
                if (quotes.Count > 0 && quotes.All(q => TokenRx.Matches(q).Count <= 3) && TokenRx.Matches(bare).Count >= 3
                    && (TermRx.IsMatch(bare) || !HasAny(bare, SpeechVerbs.Where(v => v != "ने"))))
                    quotes.Clear();
                var scriptLine = quotes.Count == 0 ? ScriptLineRx.Match(sentence) : Match.Empty;
                // ("Raju: come here" - the part before the colon is the name and nothing else. "The farmer had three
                // things: a cow, a plough and a hut." is a sentence: its first half used to be dropped, the rest "said")
                Entity? scriptSpeaker = scriptLine.Success && TokenRx.Matches(scriptLine.Groups["name"].Value).Count <= 3
                    ? Mentions(scriptLine.Groups["name"].Value, entities).FirstOrDefault() : null;
                if (scriptSpeaker is not null && TokenRx.Matches(scriptLine.Groups["name"].Value).Select(m => m.Value)
                        .Any(w => !scriptSpeaker.Words.Concat(scriptSpeaker.Name.Split(' ')).Any(x => SameName(x, w) || x.Equals(w, StringComparison.OrdinalIgnoreCase))
                                  && !new[] { "the", "a", "an", "old", "little" }.Contains(w.ToLowerInvariant())))
                    scriptSpeaker = null;
                if (scriptSpeaker is not null)
                {
                    sc.AddCast(scriptSpeaker);
                    sc.AddLine(scriptSpeaker, "", scriptLine.Groups["text"].Value.Trim());
                    Remember(lastSpeakers, scriptSpeaker);
                    focus = scriptSpeaker;
                    continue;
                }
                if (quotes.Count > 0)
                {
                    var speaker = mentioned.FirstOrDefault();
                    // 💬 "দাদুকে জিগ্যেস করলাম “…?”", "राजू को कहा “…”": the one who is asked or told does not say it - the
                    // asker does ("I" in a story told by I, else the one the story follows) - and the next thing said
                    // with nobody named is the answer of the one who was asked.
                    Entity? addressed = mentioned.FirstOrDefault(m => m != teller && IsObjectForm(bare, m));
                    if (speaker is not null && speaker == addressed)
                        speaker = mentioned.FirstOrDefault(m => m != addressed && !IsObjectForm(bare, m)) ?? told ?? (IRx.IsMatch(bare) || FirstPersonVerb.IsMatch(bare) ? teller : null) ?? (followed != addressed ? followed : null);
                    // ("সে রাজাকে বলল, “…”" / "He said to the king, “…”": he says it - the one the story follows - not the
                    // king, who is only the first NAME in the sentence)
                    if (speaker is not null && followed is not null && speaker != followed
                        && TokenRx.Matches(bare).Take(2).Any(m => Director.SubjectWords.Contains(m.Value)))
                        speaker = followed;
                    // a quote with nothing around it: the next sentence may say who it was ("Ramu shouted.")
                    if (speaker is null && QuoteRx.Replace(sentence, "").Trim().Trim('.', ',', '!', '?', '।').Length == 0)
                        pendingQuote = sc.Lines.Count;
                    // ("…" আমি জোরে বলি / "…," I said: the one who tells the story says it - the narrator's own voice
                    // when nobody is drawn for "I" - not whoever was named last)
                    bool iSaid = speaker is null && IRx.IsMatch(bare)
                        && Regex.IsMatch(bare, @"(?<![\p{L}\p{M}])(?:বলি|বললাম|বলেছিলাম|বলে উঠি|कहती|कहता|कहा|बोली|बोला|say|said|shout|shouted|cried|asked|ask)(?![\p{L}\p{M}])", RegexOptions.IgnoreCase);
                    if (iSaid) speaker = teller;
                    if (speaker is null && !iSaid)
                    {
                        // nobody named: the other person of the conversation, or the one we are following
                        var last = lastSpeakers.LastOrDefault();
                        var other = lastSpeakers.LastOrDefault(e => e != last);
                        var present = sc.Cast.Keys.Concat(sc.Carry).Select(k => entities.First(e => e.Key == k)).ToList();
                        speaker = (answerFrom is not null && answerFrom != last ? answerFrom : null) ?? other ?? present.FirstOrDefault(e => e != last && !e.Animal) ?? focus;
                        if (speaker is not null) sc.Assumed.Add(speaker.Name);
                        if (speaker is not null && !sc.Cast.ContainsKey(speaker.Key)) sc.GuessedIn.Add(speaker.Key);
                    }
                    answerFrom = addressed is not null && addressed != speaker ? addressed : null;
                    if (addressed is not null) sc.AddCast(addressed);
                    if (speaker is not null) sc.AddCast(speaker);
                    var lineAction = speaker is null ? "" : SpeechAction(bare) ?? "";
                    // more than "…," said the farmer: the rest is told by the narrator - before the speech when it
                    // stands before it in the story ("In the morning his mother called him, “Raju, wake up!”")
                    var rest = Narration(bare, mentioned);
                    var firstQuote = QuoteRx.Match(sentence);
                    bool restFirst = rest is not null && sentence[..firstQuote.Index].Count(char.IsLetter) > sentence[(firstQuote.Index + firstQuote.Length)..].Count(char.IsLetter);
                    if (rest is not null && restFirst) Tell(sc, rest);
                    // 💬 question and answer written one after the other with nothing between them ("আমি দিদাকে জিগ্যেস
                    // করলাম “…দেবে?” “এখন নয় বাছা…”"): the second is the answer of the one who was asked - both used to
                    // be said by the asker
                    var qm = QuoteRx.Matches(sentence);
                    bool exchange = addressed is not null && speaker is not null && addressed != speaker && quotes.Count >= 2 && qm.Count == quotes.Count
                                    && Enumerable.Range(1, qm.Count - 1).All(k => sentence[(qm[k - 1].Index + qm[k - 1].Length)..qm[k].Index].Trim().Length == 0);
                    for (int qi = 0; qi < quotes.Count; qi++)
                        sc.AddLine(exchange && qi % 2 == 1 ? addressed : speaker, exchange && qi % 2 == 1 ? "" : lineAction, quotes[qi]);
                    if (exchange && quotes.Count % 2 == 0) answerFrom = null;      // (answered already)
                    if (speaker is not null)
                    {
                        Remember(lastSpeakers, speaker);
                        focus = speaker;
                    }
                    if (rest is not null && !restFirst) Tell(sc, rest);
                    continue;
                }
                Tell(sc, sentence);
            }
        }

        // 🎬 a new part of the story that only INHERITED the room of the part before, and speaks of things that stand
        // under the open sky (a tree, a well, a field of crops): it is out of doors again - the yard of the house,
        // or the open place the story was at last. (Nobody said they were inside; a mango tree does not grow in a kitchen.)
        string? lastOpen = null;
        foreach (var s in scenes.Where(s => s.Lines.Count > 0))
        {
            if (!s.BgSet && s.Reason == "paragraph" && s.Bg is "room" or "school" or "palace" or "abandoned" && s.Needed.Count == 0
                && s.Props.Keys.Any(p => !ScenePlanCheck.IndoorThings.Contains(p)))
            {
                s.Bg = lastOpen ?? "village";
                s.Why = $"this part speaks of {string.Join(", ", s.Props.Keys.Where(p => !ScenePlanCheck.IndoorThings.Contains(p)).Take(2))} – things of the open air – and nobody is said to be indoors: it plays outside";
            }
            if (!Interiors.Contains(s.Bg)) lastOpen = s.Bg;
        }

        // 👑 A ruler's home is the palace (2026-11-21, the user: "the raja standing on ground … king always stand in his
        // palace inside only"). A story that names no place at all ("ইনি মোটা রাজা। মোটা রাজার একটা রোগা কুকুর আছে।")
        // got the general fallback - the village - and the king stood on bare village ground. Where the words have
        // not placed the story yet, a scene with a king, queen, prince or princess in it plays inside the palace.
        // A place the words name (a forest he hunts in, a river, a village he visits) stays as told.
        bool placedByWords = namedBg is not null;
        foreach (var s in scenes.Where(s => s.Lines.Count > 0))
        {
            if (s.BgSet) placedByWords = true;
            if (placedByWords || s.Bg != "village" || s.Cast.Values.FirstOrDefault(IsRuler) is not { } ruler) continue;
            s.Bg = "palace";
            s.Why = $"{ruler.Name} is a ruler and the words name no place – a ruler is at home inside the palace";
        }

        // ---- scenes → storyboard
        var drafts = new List<DraftScene>();
        foreach (var (s, i) in scenes.Where(s => s.Lines.Count > 0).Select((s, i) => (s, i)))
        {
            var castKeys = s.Cast.Keys.ToList();
            if (castKeys.Count == 0 && s.SaidThey) castKeys = s.Carry.Take(MaxCast).ToList();   // "he / she" with nobody named: the previous people
            if (castKeys.Count > MaxCast)
            {
                notes.Add($"Scene {i + 1}: {castKeys.Count} characters – only the first {MaxCast} are shown (the others still speak as a voice).");
                castKeys = castKeys.Take(MaxCast).ToList();
            }
            var cast = castKeys.Select(k => entities.First(e => e.Key == k)).ToList();
            foreach (var e in cast) e.Scenes.Add(i + 1);
            foreach (var e in s.Cast.Keys.Select(k => entities.First(x => x.Key == k))) e.Scenes.Add(i + 1);
            var props = s.Needed.Select(n => new DraftProp(n, 1, "auto"))
                .Concat(s.Props.Where(p => !s.Needed.Contains(p.Key) && !BackgroundHasProp(s.Bg, p.Key)).Take(5).Select(p => new DraftProp(p.Key, p.Value, "auto"))).ToList();
            if (s.Why is not null) notes.Add($"🎬 Scene {i + 1}: {s.Why} (Another place: change it on the scene card.)");
            drafts.Add(new DraftScene(s.Bg, s.Time, 0, false,
                cast.Select(e => new DraftCast(e.Name, AnimalSafe(e, s.SceneAction(e)))).ToList(),
                props,
                MergeNarration(s.Lines).Select(l => new DraftLine(l.Speaker?.Name ?? "Narrator", l.Action == ToldMark ? "" : l.Action, l.Text, l.Action == ToldMark)).ToList()));
            if (s.Assumed.Count > 0)
                notes.Add($"Scene {i + 1}: “he / she / they” and unnamed speakers were taken as {string.Join(", ", s.Assumed.Distinct())} – check the speakers.");
        }

        if (!drafts.Any(d => d.Lines.Any(l => l.Speaker != "Narrator")))
            notes.Add("The story has no dialogue in quotes, so the narrator reads it all. Put what people say in quotes (“…”) to make them speak.");
        var found = entities.Where(e => e.Scenes.Count > 0)
            .Select(e => new DraftEntity(e.Name, e.Animal ? (Catalog.BirdBases.Any(b => b.Id == e.Base) ? "bird" : "animal") : "person",
                e.Source, e.Library?.Id, e.Base, string.Join(", ", e.Words.Take(3)), e.Scenes.ToList(), e.Note)).ToList();
        var places = drafts.Select(d => d.Bg).Distinct().ToList();
        var objects = drafts.SelectMany(d => d.Props.Select(p => p.Name)).Distinct().ToList();
        return new StoryDraft(drafts, found, places, objects, notes);
    }

    private static readonly Regex IntroEn = new(@"(?:\b(?<role>[A-Za-z]+)\s+)?(?:named|called)\s+(?<name>[A-Z][\p{L}]+)", RegexOptions.Compiled);
    private static readonly Regex IntroHi = new(@"(?<name>[\p{L}\p{M}]+)\s+नाम\s+(?:का|की|के)\s+(?:एक\s+)?(?<w1>[\p{L}\p{M}]+)(?:\s+(?<w2>[\p{L}\p{M}]+))?", RegexOptions.Compiled);
    private static readonly Regex IntroBn = new(@"(?<name>[\p{L}\p{M}]+)\s+নামে(?:র)?\s+(?:এক(?:টি|টা|জন)?\s+)?(?<w1>[\p{L}\p{M}]+)(?:\s+(?<w2>[\p{L}\p{M}]+))?", RegexOptions.Compiled);
    private static readonly string[] NotNames = { "The", "A", "An", "He", "She", "It", "They", "His", "Her", "One", "This", "That", "एक", "এক" };

    /// <summary>(name, the role word next to it) for every "X named Y" in the story.</summary>
    private static IEnumerable<(string Name, string Role)> NameIntroductions(string text)
    {
        foreach (Match m in IntroEn.Matches(text))
            if (!NotNames.Contains(m.Groups["name"].Value)) yield return (m.Groups["name"].Value, m.Groups["role"].Value);
        foreach (var rx in new[] { IntroHi, IntroBn })
            foreach (Match m in rx.Matches(text))
            {
                if (NotNames.Contains(m.Groups["name"].Value)) continue;
                // "एक गरीब किसान": the role is the first of the next two words that is a role word
                var w1 = m.Groups["w1"].Value;
                var w2 = m.Groups["w2"].Value;
                // (both words go on: "बूढ़ा भिखारी" / "বুড়ো ভিখারি" is an old man AND a beggar - the caller takes the
                // trade as the role; only the first role word was kept, so the beggar became a second person)
                bool r1 = Roles.Any(r => r.Words.Any(w => IndexOfWord(w1, w) == 0));
                bool r2 = w2.Length > 0 && Roles.Any(r => r.Words.Any(w => IndexOfWord(w2, w) == 0));
                var role = r1 && r2 ? w1 + " " + w2 : r1 ? w1 : w2;
                yield return (m.Groups["name"].Value, role);
            }
    }

    // ------------------------------------------------------------------ one scene while it is being built
    private sealed class SceneBuild
    {
        public string Bg = "village", Time = "day", Reason = "";
        public bool BgSet, TimeSet;
        public readonly Dictionary<string, Entity> Cast = new();     // in order of appearance (Dictionary keeps insertion order)
        public readonly List<string> Carry = new();
        public readonly Dictionary<string, string> Actions = new();
        public readonly Dictionary<string, int> Props = new();
        /// <summary>🎬 What the scene cannot do without (the bed somebody sleeps on): kept before the other objects.</summary>
        public readonly List<string> Needed = new();
        /// <summary>🎬 Why the director put this scene where it is (goes into the story's notes).</summary>
        public string? Why;
        public bool SaidThey;
        /// <summary>Who came into the scene only as the guessed speaker of an unnamed quote.</summary>
        public readonly HashSet<string> GuessedIn = new();
        public readonly List<(Entity? Speaker, string Action, string Text)> Lines = new();
        public readonly List<string> Assumed = new();
        public int Chars => Lines.Sum(l => l.Text.Length);

        public void AddCast(Entity e)
        {
            if (!Cast.ContainsKey(e.Key)) Cast[e.Key] = e;
        }

        public int Sentences;                                         // told so far
        public readonly Dictionary<string, int> ActionAt = new();     // the sentence (1 = first) that told each one's movement

        public void SetAction(Entity e, string action)
        {
            AddCast(e);
            if (!Actions.ContainsKey(e.Key))
            {
                Actions[e.Key] = action;   // the first movement of the scene
                ActionAt[e.Key] = Sentences;
            }
        }

        /// <summary>What somebody does through the whole scene. 🗣 Going somewhere that is told as one moment of a
        /// longer scene ("I go outside. How dark! Who is there? …") is not walking all through it - the planner plays
        /// it while its own line is told (StoryToScenes.LineActions).</summary>
        public string SceneAction(Entity e) =>
            !Actions.TryGetValue(e.Key, out var a) ? "idle"
            : a is "walk" or "run" && Sentences > 3 && ActionAt.GetValueOrDefault(e.Key, 1) > 1 ? "idle" : a;

        public void AddProp(string p) => Props[p] = Props.TryGetValue(p, out var n) ? n : 1;

        public void AddLine(Entity? who, string action, string text)
        {
            text = text.Trim();
            if (text.Length > 0) Lines.Add((who, action, text));
        }
    }

    private static void Remember(List<Entity?> speakers, Entity e)
    {
        speakers.Remove(e);
        speakers.Add(e);
    }

    /// <summary>Consecutive narrator sentences become one line (up to ~240 letters).</summary>
    private static List<(Entity? Speaker, string Action, string Text)> MergeNarration(List<(Entity? Speaker, string Action, string Text)> lines)
    {
        var outp = new List<(Entity? Speaker, string Action, string Text)>();
        foreach (var l in lines)
        {
            if (outp.Count > 0 && outp[^1].Speaker == l.Speaker && outp[^1].Action == l.Action
                && outp[^1].Text.Length + l.Text.Length < MaxLineChars)
                outp[^1] = (l.Speaker, l.Action, outp[^1].Text + " " + l.Text);
            else
                outp.Add(l);
        }
        return outp;
    }

    // ------------------------------------------------------------------ word finders
    /// <summary>The people / animals a piece of text names, in the order they appear.</summary>
    private static List<Entity> Mentions(string text, List<Entity> entities)
    {
        text = Literal(WithoutOutcries(text));        // 🗣 "রে বাবা!", "oh boy!" name nobody; nor does "like a tiger", "the Bull Temple"
        // 💬 what somebody is only SAID to have told ("ঠাকুরদা বলেছেন যে … চাষীরা ভালো ফসল তুলতে পারবে", "Grandfather said
        // that the farmers …", "दादाजी ने कहा कि किसान …"): the people inside that are spoken of, they are not here
        text = ReportedRx.Replace(text, m => m.Groups["head"].Value + new string(' ', m.Groups["x"].Length));
        var hits =new List<(int At, int End, int Len, bool Role, List<Entity> Es)>();
        foreach (var group in entities.GroupBy(e => e.Key.Split('#')[0]))
        {
            var list = group.ToList();
            var best = (At: -1, End: -1, Len: 0);
            foreach (var w in list[0].Words)
            {
                var (at, end) = FindWord(text, w, list[0].NeedCapital && IsAscii(w));
                if (at >= 0 && (best.At < 0 || at < best.At || at == best.At && w.Length > best.Len)) best = (at, end, w.Length);
            }
            if (best.At < 0) continue;
            // "two oxen" / "the oxen" = all of them; "the ox" = the first
            int n = Math.Min(list.Count, CountAt(text, list[0].Words));
            // (🐣 "ছানারা", "the chicks": the young ones of the story together - all of them, not two of the three)
            if (n >= 2 && list[0].Key.Split('#')[0] == YoungKey) n = list.Count;
            bool role = !list[0].Key.StartsWith("lib:") && !list[0].Key.StartsWith("name:");
            hits.Add((best.At, best.End, best.Len, role, list.Take(Math.Max(1, n)).ToList()));
        }
        // "বাবুর মায়ের মরা খাল" (the dead canal of Babu's mother), "the king's garden", "राजा का बाग़": a place or
        // thing called after somebody - that somebody is not standing in the scene
        hits.RemoveAll(h => h.Role && OwnsAPlace(text, h.At, h.Len, h.End));
        // … and a court, a kingdom, a time called after somebody by NAME ("সম্রাট আকবরের রাজসভার গায়ক", "in Akbar's
        // court", "अकबर के दरबार में") is history that is told - the emperor does not stand in the yard
        hits.RemoveAll(h => !h.Role && OwnsAPlace(text, h.At, h.Len, h.End, Realms));
        // the longer word at the same place is the one meant (राजकुमारी is the princess, not the prince + an ending)
        hits.RemoveAll(h => hits.Any(o => o.Es != h.Es && o.At <= h.At && o.End >= h.End && o.Len > h.Len));
        // "his sister Tuni", "the farmer Ramu": a role word right before a name is that person, not somebody else
        hits.RemoveAll(h => h.Role && hits.Any(o => !o.Role && o.At >= h.End && text[h.End..o.At].Trim().Length == 0));
        // … and right after a name, the way Bengali and Hindi say it: "নিতাই মাঝি", "रामू किसान" = Nitai the boatman
        // (not when the name stands in its "of" form: "সোনার বাবা" is Sona's FATHER - another person, and the one who acts)
        bool OfForm((int At, int End, int Len, bool Role, List<Entity> Es) o) =>
            text[Math.Min(text.Length, o.At + o.Len)..Math.Min(text.Length, o.End)] is "র" or "ের" or "এর" or "য়ের" or "দের";
        hits.RemoveAll(h => h.Role && hits.Any(o => !o.Role && !OfForm(o) && o.End <= h.At && text[o.End..h.At].Trim().Length == 0));
        // "বুড়ো ভিখারি", "बूढ़ा किसान", "the old man farmer": "old" right before somebody describes them - it is not a second person
        hits.RemoveAll(h => h.Role && h.Es[0].Key.Split('#')[0] is "oldman" or "oldwoman" or "child"
                            && hits.Any(o => o.Es != h.Es && o.At >= h.End && text[h.End..o.At].Trim().Length == 0));
        return hits.OrderBy(h => h.At).SelectMany(h => h.Es).Distinct().ToList();
    }

    private static readonly Regex ChildOfRx = new(
        @"(?<![\p{L}\p{M}])(?<bn>[ঀ-৿]{2,}?)(?:ের|র)\s+(?:বাবা|মা|ঠাকুমা|ঠাকুরদা|দাদু)(?![\p{L}\p{M}])" +
        @"|(?<![\p{L}\p{M}])(?<hi>[ऀ-ॿ]{2,})\s+(?:के|की)\s+(?:पिता|पिताजी|पापा|माँ|मां|मम्मी)(?![\p{L}\p{M}])" +
        @"|\b(?<en>[A-Z][a-z]{2,})['’]s\s+(?:father|mother|dad|mom|mum|papa|mama)\b", RegexOptions.Compiled);
    private static readonly HashSet<string> NotChildNames = new(StringComparer.OrdinalIgnoreCase)
    {
        "তা", "তার", "তাঁ", "তাঁর", "আমা", "আমার", "তোমা", "তোমার", "তো", "তোর", "ও", "ওর", "এ", "এর", "তাদে", "তাদের", "আমাদে", "আমাদের", "তোমাদে", "ওদে", "এদে",
        "যা", "যার", "কা", "কার", "নিজে", "নিজের", "সবা", "সবার", "আপনা", "আপনার", "ছেলেটি", "মেয়েটি", "ছেলেটা", "মেয়েটা", "ছেলে", "মেয়ে", "শিশু", "বাচ্চা", "খোকা", "খুকি",
        "उस", "इस", "उन", "इन", "किस", "जिस", "आप", "तुम", "हम", "सब", "बच्चे", "बच्ची", "लड़के", "लड़की",
        "His", "Her", "The", "That", "This", "Their", "Your", "Our",
    };

    private static void ChildrenOfTheStory(string text, List<Entity> entities)
    {
        foreach (var en in entities.Where(x => x.Key.StartsWith("name:") && x.Library is null && !x.Animal && x.Base is "man" or "woman"))
            if (HasParentInStory(text, en.Name))
            {
                en.Base = en.Base == "woman" ? "girl" : "boy";
                en.Note = "A child of the story (their father / mother is in it) – the computer designed this child. Press ➕ Create to give them their own look and voice.";
            }
    }

    private static bool HasParentInStory(string text, string name)
    {
        var n = Regex.Escape(name);
        return Regex.IsMatch(text, $@"(?<![\p{{L}}\p{{M}}]){n}(?:র|ের|য়ের)\s+(?:বাবা|মা|মায়ের|বাবার|ঠাকুমা|ঠাকুরদা|দাদু|দিদিমা|দিদা)(?![\p{{L}}\p{{M}}]*ছ)" +
                                   $@"|(?<![\p{{L}}\p{{M}}]){n}\s+(?:के|की)\s+(?:पिता|पापा|माँ|मां|मम्मी|दादी|दादा|नानी|नाना)" +
                                   $@"|\b{n}['’]s\s+(?:father|mother|dad|mom|mum|papa|mama|grandmother|grandfather|grandma|grandpa|parents)\b", RegexOptions.IgnoreCase);
    }

    // 🧠 What the WHOLE story settles for each of its sentences (set when a story is read, used by every reading below):
    //  - its people's names are names: "সোনা" the child is not gold, "মণি" is not a jewel, "তারা" is not stars
    //  - a cart / car that is a TOY in this story ("কাঠের গাড়ি", "a toy car") is a toy all through it: it is not a
    //    car on a road, and the story is not on a highway because of it
    private sealed class StorySense
    {
        public List<string> Names = new();
        public bool Toy;
    }
    private static readonly System.Threading.AsyncLocal<StorySense?> Sense = new();
    private static readonly Regex ToyStoryRx = new(
        @"(?:কাঠের|খেলনা|খেলনার|মাটির)\s+গাড়ি|\b(?:toy|wooden)\s+(?:car|cart|train|truck)\b|लकड़ी की गाड़ी|खिलौना गाड़ी|खिलौने की गाड़ी", RegexOptions.IgnoreCase | RegexOptions.Compiled);
    private static readonly Regex VehicleRx = new(@"গাড়ি[\p{L}\p{M}]*|गाड़ी[\p{L}\p{M}]*|\b(?:cars?|carts?)\b", RegexOptions.IgnoreCase | RegexOptions.Compiled);

    private static void SetSense(string text, List<Entity> entities)
    {
        Sense.Value = new StorySense
        {
            Names = entities.Where(x => x.Key.StartsWith("name:") || x.Key.StartsWith("lib:")).SelectMany(x => x.Words.Append(x.Name))
                .Where(w => w.Length >= 2 && !IsRoleWord(w)).Distinct().ToList(),
            Toy = ToyStoryRx.IsMatch(text),
        };
    }

    private static string WithoutNames(string text)
    {
        if (Sense.Value is not { Names.Count: > 0 } sense) return text;
        foreach (var name in sense.Names)
        {
            int guard = 0;
            while (guard++ < 40 && FindWord(text, name, IsAscii(name)) is { At: >= 0 } hit)
                text = text[..hit.At] + new string(' ', hit.End - hit.At) + text[hit.End..];
        }
        return text;
    }

    /// <summary>The people of a sentence with the one who DOES it first: somebody named as the one it is done to or
    /// looked at ("বাবাকে দেখে সোনা হাসতে শুরু করল", "राजू को देखकर माँ हँसी") is not the doer.</summary>
    private static List<Entity> SubjectFirst(string bare, List<Entity> mentioned)
    {
        if (mentioned.Count < 2) return mentioned;
        bool Done(Entity en)
        {
            var hit = en.Words.Append(en.Name).Select(w => FindWord(bare, w, en.NeedCapital && IsAscii(w))).Where(p => p.At >= 0).OrderBy(p => p.At).FirstOrDefault((At: -1, End: -1));
            if (hit.At < 0) return false;
            // (… nor somebody named only as the owner: "সোনার বাবা … তৈরি করছেন" - the father makes it)
            return bare[hit.At..hit.End].EndsWith("কে", StringComparison.Ordinal) || Regex.IsMatch(bare[hit.End..], @"^\s+(?:को|से)(?![\p{L}\p{M}])") || OwnerForm(bare, hit.End)
                   || en.Words.Append(en.Name).Any(w => !IsAscii(w) && bare[hit.At..hit.End] == w + "র");      // ("সোনার": সোনা + র)
        }
        var doers = mentioned.Where(m => !Done(m)).ToList();
        return doers.Count == 0 || doers.Count == mentioned.Count ? mentioned : doers.Concat(mentioned.Where(Done)).ToList();
    }

    /// <summary>"I asked / said …" told without the word "I": "দাদুকে জিগ্যেস করলাম", "बोला मैंने" is covered by IRx; Bengali
    /// says the person in the verb (-লাম, -ছি, -ব).</summary>
    private static readonly Regex FirstPersonVerb = new(@"(?:করলাম|বললাম|ডাকলাম|চাইলাম|শুধালাম|জিজ্ঞাসিলাম|বলি|করি)(?![\p{L}\p{M}])", RegexOptions.Compiled);

    /// <summary>The one named stands as the one something is said or done TO: "দাদুকে", "राजू को / से", "to the king".</summary>
    private static bool IsObjectForm(string bare, Entity en)
    {
        var hit = en.Words.Append(en.Name).Select(w => FindWord(bare, w, en.NeedCapital && IsAscii(w))).Where(p => p.At >= 0).OrderBy(p => p.At).FirstOrDefault((At: -1, End: -1));
        if (hit.At < 0) return false;
        return bare[hit.At..hit.End].EndsWith("কে", StringComparison.Ordinal) || Regex.IsMatch(bare[hit.End..], @"^\s+(?:को|से)(?![\p{L}\p{M}])")
               || Regex.IsMatch(bare[..hit.At], @"\b(?:to|asked|told)\s+(?:the\s+|his\s+|her\s+|my\s+)?$", RegexOptions.IgnoreCase);
    }

    private static readonly Regex ReportedRx = new(
        @"(?<head>(?<![\p{L}\p{M}])(?:বলেছেন|বলেছে|বলেছিলেন|বলেছিল|বলল|বললেন|বলে|জানাল|জানালেন|জানিয়েছেন)\s+যে\s|(?:कहा|बताया|कहते हैं|बोला|बोली)\s+कि\s|\b(?:said|says|told (?:me|us|him|her|them)|explained) that\s)(?<x>[^।॥.!?\n]*)",
        RegexOptions.IgnoreCase | RegexOptions.Compiled);

    private static readonly string[] OwnedThings =
    {
        "canal", "ghat", "house", "home", "field", "shop", "garden", "pond", "hut", "temple", "palace", "land", "farm", "village", "name",
        "खाल", "घाट", "घर", "खेत", "दुकान", "बाग", "बाग़", "तालाब", "मंदिर", "महल", "ज़मीन", "जमीन", "गाँव", "गांव", "नाम", "नहर",
        "খাল", "ঘাট", "বাড়ি", "ঘর", "জমি", "মাঠ", "পুকুর", "দোকান", "বাগান", "দিঘি", "ভিটে", "মন্দির", "প্রাসাদ", "গ্রাম", "নাম", "চর",
    };

    /// <summary>The role word at [at, end) is a possessive ("মায়ের", "king's", "राजा का") and one of the next three
    /// words is a place / thing: it names that place, the person is not there.</summary>
    private static readonly string[] Realms =
    {
        "court", "kingdom", "reign", "empire", "time", "times", "era", "days", "army",
        "রাজসভা", "দরবার", "রাজ্য", "রাজত্ব", "আমল", "যুগ", "সাম্রাজ্য", "दरबार", "राज्य", "राज", "ज़माने", "जमाने", "साम्राज्य", "शासन",
    };

    private static bool OwnsAPlace(string text, int at, int len, int end, string[]? things = null)
    {
        things ??= OwnedThings;
        var ending = text[Math.Min(text.Length, at + len)..Math.Min(text.Length, end)];
        var rest = text[Math.Min(text.Length, end)..];
        bool possessive = ending is "র" or "ের" or "এর" or "য়ের" or "দের"
                          || Regex.IsMatch(rest, @"^\s*(?:का|की|के)(?![\p{L}\p{M}])") || Regex.IsMatch(rest, @"^['’]s(?![\p{L}])");
        if (!possessive) return false;
        var next = TokenRx.Matches(rest).Select(m => m.Value).Where(t => t is not ("का" or "की" or "के" or "s")).Take(3);
        return next.Any(t => things.Any(w => IsAscii(w) ? string.Equals(t, w, StringComparison.OrdinalIgnoreCase)
                                                             : t.StartsWith(w, StringComparison.Ordinal)));
    }

    // a village's own name: "নাডুগ্রাম", "হরিহরডাঙা", "ভ্যালাইগাছি", "रामपुर", "Rampur" - the story is in a village
    private static readonly Regex VillageNameRx = new(
        @"[\p{L}\p{M}]{2,}(?:গ্রাম|পুর|ডাঙা|ডাঙ্গা|গাছি|গঞ্জ|পাড়া|হাটি|পুর|गाँव|गांव|पुर|गढ़|खेड़ा)(?:র|ের|য়|তে|ে|ার)?(?![\p{L}\p{M}])" +
        @"|\b[A-Z][a-z]{2,}(?:pur|gram|ganj|danga|gachhi|gaon|garh)\b", RegexOptions.Compiled);

    private static readonly string[] DesolateWords =
    {
        "deserted", "desolate", "abandoned", "lonely", "dead canal", "dead river", "silent", "eerie",
        "सुनसान", "वीरान", "निर्जन", "सूना", "मरा",
        "মরা", "নির্জন", "শুনশান", "সুনসান", "জনশূন্য", "নিস্তব্ধ", "খাঁ খাঁ",
    };

    /// <summary>How many: "two oxen", "दो बैल", "দুটো বলদ", a plural ("oxen", "बैलों", "বলদগুলো") = 2.</summary>
    private static int CountAt(string text, string[] words)
    {
        int best = 1;
        var tokens = TokenRx.Matches(text).Select(m => m.Value).ToList();
        for (int i = 0; i < tokens.Count; i++)
        {
            var t = tokens[i];
            var w = words.FirstOrDefault(w => !w.Contains(' ') && (IsAscii(w) ? string.Equals(t, w, StringComparison.OrdinalIgnoreCase)
                || string.Equals(t, w + "s", StringComparison.OrdinalIgnoreCase) || string.Equals(t, w + "es", StringComparison.OrdinalIgnoreCase)
                : t.StartsWith(w, StringComparison.Ordinal) && t.Length - w.Length <= 4));
            if (w is null) continue;
            int n = 1;
            for (int j = Math.Max(0, i - 2); j < i; j++)
                if (Numbers.TryGetValue(tokens[j], out var k)) n = k;
            bool plural = IsAscii(w)
                ? (t.Length > w.Length && !w.EndsWith('s')) || w is "oxen" or "bullocks" or "villagers" or "wolves"
                // ("ছানাগুলোকে", "ছানাদেরকে": the ending of "many" may carry another ending behind it)
                : t.EndsWith("ों") || t.EndsWith("गुलो") || t.Contains("গুলো") || t.Contains("গুলি") || t.EndsWith("রা") || t.Contains("দের");
            if (plural && n == 1) n = 2;
            best = Math.Max(best, n);
        }
        return Math.Min(best, 3);
    }

    private static bool HePronounOrThey(string text, string[] pronouns) =>
        TokenRx.Matches(text).Any(m => pronouns.Contains(m.Value.ToLowerInvariant()));

    // places whose words take endings (বনের, জঙ্গলে, गाँव में → गाँव) – checked with the ending-aware matcher first
    private static readonly (string Bg, string[] Words)[] PlaceWords =
    {
        ("jungle", new[] { "dense forest", "thick forest", "deep forest", "dense jungle", "thick jungle", "deep jungle",
                           "घना जंगल", "घने जंगल", "গভীর জঙ্গল", "গভীর বন", "ঘন জঙ্গল", "ঘন বন" }),
        ("haunted", new[] { "graveyard", "cemetery", "cremation ground", "burning ground", "श्मशान", "कब्रिस्तान", "শ্মশান", "কবরস্থান", "গোরস্থান" }),
        ("field", new[] { "farm", "paddy field", "crop field", "open field", "empty field", "field", "fields", "meadow", "खेत", "मैदान", "ক্ষেত", "খেত",
                          "ধানক্ষেত", "মাঠ", "মাঠে", "মাঠের", "ফাঁকা মাঠ", "ময়দান", "প্রান্তর" }),
        ("forest", new[] { "forest", "jungle", "woods", "जंगल", "वन", "বন", "জঙ্গল", "অরণ্য" }),
        ("village", new[] { "village", "गाँव", "गांव", "ग्राम", "গ্রাম", "গাঁ" }),
        // (চর = the sandbank / the low land a river leaves; ওপার = the far bank - both are river country)
        ("river", new[] { "river", "riverbank", "river bank", "sandbank", "far bank", "other bank", "नदी", "किनारे", "उस पार", "নদী", "চর", "চরে", "চরের",
                          "নদীর চর", "ওপার", "ওপারে", "ওপারের", "এপার", "এপারে", "নদীর পাড়", "নদীর ধার", "খালের ধার", "খালের ওপারে" }),
        ("palace", new[] { "palace", "court", "royal court", "throne room", "महल", "राजमहल", "दरबार", "राजदरबार", "রাজপ্রাসাদ", "প্রাসাদ", "প্রাসাদে", "রাজবাড়ি", "দরবার", "রাজসভায়", "রাজদরবারে", "রাজপুরী", "অন্দরমহল" }),
    };

    /// <summary>✨ the place / time of day the words of a scene name (the planner's auto choice), or null</summary>
    public static string? PlaceFromWords(string text) => string.IsNullOrWhiteSpace(text) ? null : BackgroundOf(text, expand: true);
    public static string? TimeFromWords(string text, string bg) => string.IsNullOrWhiteSpace(text) ? null : TimeFromWordsOf(RomanWords.Expand(Literal(text)), bg);
    private static string? TimeFromWordsOf(string text, string bg) =>
        TimeOfJump(text) is { } j && TimeOf(text, bg) is null ? j : TimeOf(text, bg) ?? TimeOfJump(text);

    /// <summary>Somebody says what time it is now ("সন্ধ্যা হয়ে এল", "रात हो गई", "night has fallen") - unlike
    /// "come back before evening", which only talks about a time.</summary>
    public static string? TimeSaidNow(string? text)
    {
        if (string.IsNullOrWhiteSpace(text)) return null;
        string[] evening = { "সন্ধ্যা হয়ে", "সন্ধ্যা হল", "সন্ধ্যা নামল", "সন্ধ্যা নেমে", "সন্ধে হয়ে", "सूरज डूब", "शाम हो गई", "शाम हो गयी", "शाम हो चली",
                             "शाम ढल", "it is evening", "it's evening", "evening has come", "getting dark", "sun is setting", "sun has set" };
        string[] night = { "রাত হয়ে", "রাত হল", "রাত নামল", "রাত নেমে", "रात हो गई", "रात हो गयी", "रात हो चुकी", "it is night", "it's night",
                           "night has fallen", "it is dark", "it's dark" };
        if (night.Any(w => text.Contains(w, StringComparison.OrdinalIgnoreCase))) return "night";
        if (evening.Any(w => text.Contains(w, StringComparison.OrdinalIgnoreCase))) return "evening";
        return null;
    }

    private static readonly Regex BirdWordRx = new(@"(?<![\p{L}\p{M}])(?:bird|পাখি|पक्षी|पंछी|परिंदा)(?<end>[\p{L}\p{M}]*)", RegexOptions.IgnoreCase | RegexOptions.Compiled);
    private static readonly HashSet<string> ManyEnds = new(StringComparer.OrdinalIgnoreCase) { "s", "রা", "দের", "গুলো", "গুলি", "গুলোর", "यों", "ओं" };
    private static readonly HashSet<string> FlockWords = new(StringComparer.OrdinalIgnoreCase)
        { "many", "several", "some", "all", "lots", "flock", "flocks", "few", "two", "three", "অনেক", "কত", "সব", "কিছু", "ঝাঁক", "দল", "দুটো", "দুটি", "কয়েকটা", "কয়েকটি",
          "कई", "बहुत", "सारे", "सब", "कुछ", "झुंड", "दो" };

    /// <summary>Every bird the text speaks of is many birds ("অনেক পাখি", "পাখিরা", "the birds", "कई पक्षी") - none is
    /// one bird of its own.</summary>
    private static bool OnlyAFlock(string text)
    {
        var all = BirdWordRx.Matches(text);
        if (all.Count == 0) return false;
        // (birds in a nest, in a cage, on a branch are THERE, however many: "three small birds inside the nest")
        if (Regex.IsMatch(text, @"\b(?:nests?|nestle|cage|branch|perch)\b|বাসা|খাঁচা|ডালে|घोंसल|पिंजर|डाल\s+पर", RegexOptions.IgnoreCase)) return false;
        foreach (Match m in all)
        {
            if (ManyEnds.Contains(m.Groups["end"].Value)) continue;
            var before = TokenRx.Matches(text[Math.Max(0, m.Index - 60)..m.Index]).Select(t => t.Value).TakeLast(3).ToList();
            if (before.Any(FlockWords.Contains)) continue;
            return false;
        }
        return true;
    }

    // 👑 the roles whose home is the palace
    private static readonly HashSet<string> RulerRoles = new() { "king", "queen", "prince", "princess" };
    private static readonly HashSet<string> RulerWords =
        new(Roles.Where(r => RulerRoles.Contains(r.Key)).SelectMany(r => r.Words), StringComparer.OrdinalIgnoreCase);

    /// <summary>A king, queen, prince or princess: by the role the story gives ("Mahendra the king"), or by the word
    /// the story calls them ("রাজা" played by the library's Raja Mahendra).</summary>
    private static bool IsRuler(Entity e) =>
        !e.Animal && (e.Role is { } role && RulerRoles.Contains(role) || RulerRoles.Contains(e.Key.Split('#')[0]) || e.Words.Any(RulerWords.Contains));

    private static readonly HashSet<string> Interiors = new() { "room", "school", "palace", "temple", "abandoned", "eatinghouse", "boatcabin" };

    private static string? BackgroundOf(string text, bool expand = false)
    {
        // 🗣 word by word: "বাড়ির বাইরে একা একা যাই" / "she stepped out of the house" is out of doors - the yard of a
        // village home (not the room the word "house" used to mean); "walking home from the field" is neither the
        // room nor the field: the scene stays where it is
        var (counted, outdoors) = ForPlace(text);
        // (the word books explain the text only after that: "বাড়ির home বাইরে" would hide what stands together)
        var place = PlaceIn(expand ? RomanWords.Expand(Literal(counted)) : counted);
        // (a house still named apart from it - "the room was dark, outside it rained" - stays the room)
        // ("the sky", "outside", "the garden" name no place of their own: out of doors in a story of this studio is the
        // village - the old park-and-blue-sky set is chosen by hand only)
        return place == "sky" || (outdoors && place is null) ? "village" : place;
    }

    private static string? PlaceIn(string text)
    {
        // the first place named in the text wins ("from the forest to the village" → forest)
        // (দুপুর "noon", নূপুর "anklet" … end like a village's name but are ordinary words)
        var named = VillageNameRx.Matches(text).FirstOrDefault(m =>
            !new[] { "দুপুর", "নূপুর", "নুপুর", "মধুপুর্ণ", "नूपुर", "कपूर" }.Any(w => m.Value.StartsWith(w, StringComparison.Ordinal)));
        // 📋 "হরিহরডাঙার চর", "নাডুগ্রামের খাল", "Rampur ghat": a place word right after a village's name says what is
        // meant - the sandbank / the river bank of that village, not the village itself. (The name used to win because
        // it comes first, so a story told on a river sandbank was drawn among the huts.)
        if (named is not null)
        {
            var next = System.Text.RegularExpressions.Regex.Match(text[(named.Index + named.Length)..], @"^[\s,–-]*([\p{L}\p{M}]+)").Groups[1].Value;
            if (next.Length >= 2)
                foreach (var (bgAfter, wordsAfter) in PlaceWords)
                    if (bgAfter != "village" && wordsAfter.Any(w => IndexOfWord(next, w) == 0)) return bgAfter;
        }
        var first = PlaceWords.Select(p => (p.Bg, At: p.Words.Select(w => IndexOfWord(text, w)).Where(i => i >= 0).DefaultIfEmpty(int.MaxValue).Min()))
            .Append((Bg: "village", At: named is not null ? named.Index : int.MaxValue))    // a village named by its own name
            .Where(p => p.At < int.MaxValue).OrderBy(p => p.At).FirstOrDefault();
        if (first.Bg is not null) return first.Bg;
        var bg = KeywordDetector.Background(text);
        // "at night Ramu returned home": the night is the time, the home is the place
        if (bg == "night" && HasAny(text, new[] { "home", "house", "room", "kitchen", "घर", "कमरा", "कमरे", "ঘর", "বাড়ি", "বাড়িতে" })) return "room";
        // a single tree does not make a forest, and "house" in a village story is still the village
        if (bg == "forest" && !HasAny(text, new[] { "forest", "jungle", "woods", "जंगल", "वन", "বন", "জঙ্গল", "অরণ্য" })) return null;
        return bg;
    }

    private static string? TimeOf(string text, string bg)
    {
        var t = KeywordDetector.Time(text);
        if (t is null)
            foreach (var (time, words) in ExtraTimeWords)
                if (HasAny(text, words)) { t = time; break; }
        if (t is "night" && HasAny(text, GhostWords)) t = "spooky";
        if (t is null && bg == "night") t = "night";
        // a deserted, "dead" place told without a time of day is shown in the fading light of evening
        if (t is null && HasAny(text, DesolateWords)) t = "evening";
        return t;
    }

    private static string? ActionOf(string text)
    {
        text = Literal(text);      // ("the cold has not fallen yet", "night fell": nobody falls)
        // 🗣 word by word: a movement or feeling the words deny is not one ("আমি ভয় পাইনি", "he did not run")
        foreach (var (action, words) in ExtraActions)
            foreach (var w in words)
            {
                var (at, end) = FindWord(text, w);
                if (at >= 0 && !DeniedAt(text, at, end)) return action;
            }
        return KeywordDetector.ActionNotDenied(text);
    }

    /// <summary>Where the word that means this movement stands in the text (-1 = not known).</summary>
    private static int ActionWordAt(string text, string action)
    {
        foreach (var (a, words) in ExtraActions)
            if (a == action)
            {
                int at = words.Select(w => IndexOfWord(text, w)).Where(i => i >= 0).DefaultIfEmpty(-1).Min();
                if (at >= 0) return at;
            }
        // (a movement known from the general word lists: the first word that means it)
        foreach (Match m in TokenRx.Matches(text))
            if (KeywordDetector.Action(m.Value) == action) return m.Index;
        return -1;
    }

    private static string? SpeechAction(string text)
    {
        if (HasAny(text, new[] { "laughed", "laughing", "हँसकर", "हंसकर", "हँसते", "হেসে" })) return "laugh";
        if (HasAny(text, new[] { "cried", "sobbed", "weeping", "रोते", "রোते", "কেঁদে" })) return "cry";
        if (HasAny(text, new[] { "shouted", "yelled", "angrily", "चिल्लाया", "गुस्से", "রেগে", "চেঁচিয়ে" })) return "angry";
        if (HasAny(text, new[] { "screamed", "trembling", "fearfully", "डरते", "काँपते", "ভয়ে" })) return "scared";
        if (HasAny(text, new[] { "asked", "wondered", "thought", "पूछा", "सोचा", "জিজ্ঞেস", "ভাবল" })) return "think";
        return null;
    }

    /// <summary>Text around a quote that tells more than "said the farmer" – read by the narrator.</summary>
    private static string? Narration(string bare, List<Entity> mentioned)
    {
        var words = TokenRx.Matches(bare).Select(m => m.Value).ToList();
        var skip = new HashSet<string>(SpeechVerbs.Concat(new[] { "the", "a", "an", "and", "then", "to", "him", "her", "his", "he", "she", "them", "ने", "से", "को" }),
            StringComparer.OrdinalIgnoreCase);
        foreach (var e in mentioned) foreach (var w in e.Words.Concat(e.Name.Split(' '))) skip.Add(w);
        int meaningful = words.Count(w => !skip.Contains(w));
        // 🗣 every word of the story is read: only a bare "said the farmer" / "he asked" is left out (the character
        // speaking says who it is). It used to need five more words - "shaking his head", "In the morning his
        // mother called him" were never heard.
        if (meaningful < 1) return null;
        var t = Regex.Replace(bare, @"\s+", " ").Trim().Trim(',', ' ', '—', '–', '-');
        return t.Length > 0 ? t : null;
    }

    private static readonly Regex WellThingRx = new(
        @"\b(?:the|a|an|this|that|old|deep|dry|stone|village|our|his|her|their|my|its|into|from|at|by|near|beside|behind|every)\s+(?:\w+\s+)?wells?\b(?!\s+(?:as|known|lit|kept|done|fed|off|made))" +
        @"|\bwells?\s+(?:of\s+water|was|stood|is\s+(?:deep|dry|old))\b|\b(?:kuan|kuo|kua|kuya|indara)\b", RegexOptions.IgnoreCase | RegexOptions.Compiled);

    private static List<string> PropsOf(string text)
    {
        text = WithoutNames(Literal(text));      // ("like a cloud", "a mountain of peanuts", "how sweet": no cloud, no mountain, no sweets; a name is no thing)
        // (a bare "গাড়ি / गाड़ी" can be any cart: a motor car needs a word that only a car has - its tyre, a puncture …)
        var found = KeywordDetector.Props(text, 9).Where(p => p is not ("road" or "car" or "ship") || HasAny(text, new[] { "road", "car", "ship", "सड़क", "कार", "जहाज", "রাস্তা", "জাহাজ",
            "taxi", "ট্যাক্সি", "cars", "tyre", "tire", "tyres", "tires", "puncture", "টায়ার", "পাংচার", "মোটরগাড়ি", "মোটর গাড়ি", "टायर", "पंक्चर", "मोटर" })).ToList();
        // the English word "well" is a well only as a thing ("the old well", "from a well") - not "well, …", "very well"
        if (found.Contains("well") && !WellThingRx.IsMatch(text) && !HasAny(text, ExtraProps.First(p => p.Prop == "well").Words)) found.Remove("well");
        foreach (var (prop, words) in ExtraProps)
            if (HasAny(text, words) && !found.Contains(prop)) found.Add(prop);
        // a bullock cart is a cart, not a car; a banyan tree is the banyan
        if (found.Contains("cart")) found.Remove("car");
        // (a toy cart is not a car or a bullock cart - and once the story has one, "the cart" is that toy)
        if (Sense.Value?.Toy == true && (found.Contains("car") || found.Contains("cart")) && !found.Contains("toycart")) found.Add("toycart");
        if (found.Contains("toycart")) { found.Remove("car"); found.Remove("cart"); found.Remove("road"); }
        if (found.Contains("banyan")) found.Remove("tree");
        return found.Where(p => ScenePlanner.ParseProp(p) is not null).ToList();
    }

    private static bool BackgroundHasProp(string bg, string p) => (bg, p) switch
    {
        ("forest" or "jungle", "tree") => true,
        // (no "well": none of the painted villages has one - a well the story names is drawn as an object)
        ("village" or "forestvillage", "hut" or "tree") => true,
        ("river", "river" or "boat") => true,
        ("mountain", "mountain") => true,
        ("temple", "temple") => true,
        ("palace", "throne" or "palace") => true,
        ("road" or "city", "road") => true,
        _ => false,
    };

    private static string AnimalSafe(Entity e, string action) =>
        e.Animal && action is "wave" or "namaste" or "clap" or "point" or "think" or "bow" or "cry" or "laugh" ? "idle" : action;
}
