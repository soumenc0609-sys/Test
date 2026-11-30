using System.Text.RegularExpressions;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// Reads your explanation / story text (English, Hindi or Bengali) and guesses the
/// background, action and character from simple keywords.
/// </summary>
public static class KeywordDetector
{
    private static readonly (string Value, string[] Words)[] BackgroundWords =
    {
        // specific places first (the first match wins)
        // (inside a covered country boat - under its mat roof, the ছই - and the village eating house / "rice hotel":
        // both are named with a second place beside them - "the hotel by the station", "the boat on the river")
        ("boatcabin", new[] { "boat cabin", "cabin of the boat", "inside the boat", "inside of the boat", "boat's cabin", "under the boat's roof",
                           "नाव के अंदर", "नाव के भीतर", "नौका के अंदर", "नाव की छत के नीचे",
                           "নৌকার ছই", "ছইয়ের", "ছইয়ে", "ছইয়ের", "ছইয়ে", "ছইএর", "নৌকার ভিতর", "নৌকার ভেতর", "নৌকার মধ্যে" }),
        ("eatinghouse", new[] { "eating house", "hotel", "rice hotel", "eatery", "inn", "dhaba",
                           "ढाबा", "ढाबे", "होटल", "भोजनालय", "ভাতের হোটেল", "হোটেল", "পাইস হোটেল", "সরাইখানা" }),
        ("station", new[] { "railway station", "station", "platform", "train", "rail line", "railway",
                           "स्टेशन", "रेलवे", "ट्रेन", "प्लेटफॉर्म", "प्लेटफार्म", "স্টেশন", "রেলস্টেশন", "ট্রেন", "প্ল্যাটফর্ম", "প্লাটফর্ম", "রেললাইন" }),
        ("abandoned", new[] { "abandoned house", "abandoned", "empty house", "haunted house", "old hospital", "ruined house",
                           "खंडहर", "पुराना अस्पताल", "भूतिया घर", "পোড়োবাড়ি", "পোড়ো বাড়ি", "ভূতের বাড়ি", "পুরনো হাসপাতাল", "পরিত্যক্ত" }),
        ("forestvillage", new[] { "village near the forest", "village beside the forest", "forest village", "jungle village",
                           "जंगल के पास गाँव", "জঙ্গলের পাশে গ্রাম", "বনের ধারে গ্রাম" }),
        // ✨ auto scenery: a burning ground / graveyard is the haunted set, a thick forest the jungle, farm land the fields
        ("haunted", new[] { "graveyard", "cemetery", "cremation ground", "burning ground", "haunted village",
                           "श्मशान", "कब्रिस्तान", "শ্মশান", "কবরস্থান", "গোরস্থান" }),
        ("jungle", new[] { "dense forest", "thick forest", "deep forest", "dense jungle", "thick jungle", "deep jungle",
                           "घना जंगल", "घने जंगल", "গভীর জঙ্গল", "গভীর বন", "ঘন জঙ্গল", "ঘন বন" }),
        ("sea",    new[] { "open sea", "ship", "ships", "deck", "voyage", "sailing", "high seas",
                           "जहाज", "जहाज़", "समुद्री यात्रा", "জাহাজ", "মাঝসমুদ্রে", "মাঝ সমুদ্র" }),
        // India around 1960: the weekly village market, and the small-town street (no cars, no tall buildings).
        // A town, a bazaar, a shop street are this old town - the modern city only when the story says "city".
        ("haat",   new[] { "village market", "weekly market", "haat", "village fair", "mela", "हाट", "मेला", "मेले", "হাট", "হাটে", "মেলা", "মেলায়" }),
        ("oldtown", new[] { "town", "old town", "market", "bazaar", "bazar", "shop street", "kasba", "qasba",
                           "कस्बा", "कस्बे", "बाज़ार", "बाजार", "गंज", "নগর", "বাজার", "বাজারে", "গঞ্জ", "কসবা", "মফস্বল" }),
        ("city",   new[] { "city", "street", "building", "buildings", "traffic", "kolkata", "mumbai", "delhi",
                           "शहर", "नगर", "इमारत", "সড়ক", "শহর", "বিল্ডিং", "দালান" }),
        ("road",   new[] { "road", "highway", "car", "bus", "truck",
                           "सड़क", "गाड़ी", "कार", "बस में", "बस से", "রাস্তা", "গাড়ি", "বাসে", "বাসস্ট্যান্ড" }),
        ("village", new[] { "village", "gaon", "गाँव", "गांव", "ग्राम", "গ্রাম", "গাঁ" }),
        ("river",  new[] { "river", "riverbank", "ghat", "sandbank", "नदी", "घाट", "নদী", "ঘাট", "নদীর", "চর", "চরে", "চরের", "ওপার", "ওপারে", "এপার", "এপারে" }),
        ("mountain", new[] { "mountain", "mountains", "hill", "hills", "पहाड़", "पर्वत", "পাহাড়", "পর্বত" }),
        ("field",  new[] { "farm", "fields", "paddy", "crop", "crops", "harvest", "खेत", "खेतों", "फसल", "ক্ষেত", "খেত", "ধানক্ষেত", "ফসল" }),
        ("palace", new[] { "palace", "court", "darbar", "महल", "दरबार", "রাজপ্রাসাদ", "রাজবাড়ি", "দরবার" }),
        ("temple", new[] { "temple", "मंदिर", "মন্দির" }),
        ("forest", new[] { "forest", "forests", "jungle", "jungles", "tree", "trees", "woods",
                           "जंगल", "वन", "पेड़", "पेड़ों", "বন", "জঙ্গল", "গাছ", "অরণ্য" }),
        ("night",  new[] { "night", "moon", "stars", "midnight",
                           "रात", "रात्रि", "चाँद", "चांद", "तारे", "तारों", "রাত", "রাতে", "চাঁদ", "তারাগুলো", "তারাভরা", "রাত্রি" }),
        ("beach",  new[] { "beach", "sea", "ocean", "seaside", "shore",
                           "समुद्र", "समंदर", "सागर", "समुद्रतट", "সমুদ্র", "সাগর", "সৈকত" }),
        ("school", new[] { "school", "classroom", "teacher", "lesson",
                           "स्कूल", "विद्यालय", "कक्षा", "शिक्षक", "স্কুল", "বিদ্যালয়", "ক্লাস", "শিক্ষক" }),
        ("room",   new[] { "home", "house", "room", "kitchen", "bedroom", "hospital", "अस्पताल", "হাসপাতাল",
                           "घर", "कमरा", "कमरे", "রান্নাঘর", "ঘর", "ঘরে", "বাড়ি", "বাড়িতে" }),
        ("sky",    new[] { "park", "garden", "sky", "field", "playground", "outside",
                           "पार्क", "बगीचा", "बगीचे", "मैदान", "आसमान", "आकाश", "পার্ক", "বাগান", "মাঠ", "আকাশ" }),
    };

    // 🔎 A short word that is far more often something else is not on these lists by itself - only in a form that means
    // the thing: "মার" is "mother's" before it is "beat" (মারল, মারধর); "ছুট" begins ছুটি, a holiday (ছুটে, ছুটল);
    // "হাস" begins হাসপাতাল; "পড়ে" is "reads / studies" and "মনে পড়ে" (পড়ে গেল); "বস" begins বসন্ত; "বাস" is "lives"
    // (বাসে); "তারা" is "they" (তারাগুলো); "fair", "class", "drive" are not places; a hospital is a room, not a ruin.
    /// <summary>
    /// Marks where the LINE-ONLY words of a movement begin: the forms that tell what one person does at one moment of
    /// the story ("হেঁটে … ফিরছেন", "ran away", "sat down", "nodded"). They are played on the line that tells them
    /// (<see cref="Action"/>, <see cref="ActionNotDenied"/>) but never decide what a whole scene does
    /// (<see cref="SceneAction"/>) - else one "walked home" in a scene made everybody walk through all of it.
    /// (The marker itself is no word: it never matches anything.)
    /// </summary>
    private const string LineOnly = "\u0001";

    private static readonly (string Value, string[] Words)[] ActionWords =
    {
        // 🚲 riding a cycle, 🚗 driving a car (2026-11-22): told in a line, never a whole scene's movement
        ("cross", new[] { LineOnly, "crossed", "crossing", "crosses", "passed by", "walked past", "walking past", "went past", "passing by", "walked across",
                           "পার হয়ে", "পার হল", "পার হলো", "পার হচ্ছ", "পার হলেন", "পেরিয়ে", "পাশ দিয়ে", "পাশ কাটিয়ে", "সামনে দিয়ে চলে গেল",
                           "पार किया", "पार की", "पार कर", "पार करके", "पार करते", "पार करती", "पार करने", "बगल से", "पास से गुज़र", "पास से गुजर", "सामने से गुज़र", "सामने से गुजर", "गुज़र गया",
                           "गुजर गया", "गुज़री", "गुजरी" }),
        ("ride",  new[] { LineOnly, "by cycle", "by bicycle", "by bike", "on a bicycle", "on his bicycle", "on her bicycle", "on a cycle", "on his cycle", "on her cycle",
                           "rode a bicycle", "rode his bicycle", "rode her bicycle", "rode a cycle", "rode his cycle", "riding a bicycle", "riding his bicycle",
                           "riding a cycle", "cycled", "cycling to", "pedalled", "pedaled",
                           "সাইকেলে চড়ে", "সাইকেলে চেপে", "সাইকেলে করে", "সাইকেল চালিয়ে", "সাইকেল চালাচ্ছ", "সাইকেল চালাল", "সাইকেল চালাতে",
                           "সাইকেল নিয়ে বেরো", "সাইকেলে বসে", "সাইকেলে উঠে",
                           "साइकिल चलाकर", "साइकिल चलाते", "साइकिल चला रहा", "साइकिल चला रही", "साइकिल चलाई", "साइकिल चलाया", "साइकिल से", "साइकिल पर",
                           "साइकल से", "साइकल पर", "साइकिल पे" }),
        ("drive", new[] { LineOnly, "by car", "drove to", "drove off", "drove away", "drove home", "driving to", "driving his car", "driving the car", "drove his car", "drove the car", "in his car", "in her car", "in the car to", "by taxi",
                           "গাড়ি চালিয়ে", "গাড়ি চালাচ্ছ", "গাড়ি চালাল", "গাড়ি চালাতে", "গাড়িতে করে", "গাড়িতে চড়ে", "গাড়িতে চেপে", "গাড়ি নিয়ে বেরো",
                           "ট্যাক্সিতে", "মোটরগাড়িতে",
                           "गाड़ी चलाकर", "गाड़ी चलाते", "गाड़ी चला रहा", "गाड़ी चला रही", "गाड़ी चलाई", "गाड़ी से", "कार चलाकर", "कार चला रहा", "कार चलाई",
                           "कार से", "कार में बैठकर", "गाड़ी में बैठकर", "टैक्सी से" }),
        ("handshake", new[] { "handshake", "shake hands", "shakes hands", "shook hands", "shaking hands", "করমর্দন", "হাত মেলাল", "হাত মিলি",
                          "हाथ मिलाया", "हाथ मिलाए", "हाथ मिलाकर" }),
        ("wave",  new[] { "wave", "waves", "waving", "hello", "hi", "bye", "goodbye", "tata",
                          "अलविदा", "हैलो", "হ্যালো", "বিদায়", "টাটা" }),
        ("namaste", new[] { "namaste", "namaskar", "नमस्ते", "नमस्कार", "প্রণাম", "নমস্কার",
                          LineOnly, "পুজো করছ", "পুজো দিতে", "পুজো দিল", "পূজা দিতে", "পূজা করছ", "প্রার্থনা", "पूजा कर", "प्रार्थना", "prayed", "praying", "worshipped" }),
        ("jump",  new[] { "jump", "jumps", "jumping", "hop", "कूद", "कूदो", "उछल", "লাফ", "লাফা",
                          LineOnly, "লাফিয়ে", "jumped", "leapt", "leaped" }),
        ("dance", new[] { "dance", "dances", "dancing", "नाच", "नाचो", "नृत्य", "নাচ", "নাচি", "নৃত্য" }),
        // (not the bare "लड़": लड़का / लड़की - a boy, a girl - begin with it and are no fight)
        ("fight", new[] { "fight", "fighting", "punch", "hit", "attack", "लड़ाई", "लड़ा", "लड़े", "लड़ी", "लड़ो", "लड़ता", "लड़ती", "लड़ते", "लड़ने",
                          "लड़कर", "लड़ूँ", "लड़ें", "मारा", "मारने", "मारपीट", "पीटा", "মারামারি", "লড়াই", "মারল", "মারতে", "মারধর", "মারছ",
                          LineOnly, "ঘুষি", "কুস্তি", "যুদ্ধ করছ", "युद्ध", "लड़ने लगे", "fought", "punched", "kicked", "wrestled" }),
        ("run",   new[] { "run", "runs", "running", "chase", "भागा", "भागी", "भागे", "भागो", "भागने", "भागकर", "दौड़", "দৌড়", "পালা", "ছুটে", "ছুটল", "ছুটছ",
                          LineOnly, "পালিয়ে", "পালাল", "পালালো", "পালালেন", "দৌড়ে", "দৌড়াল", "দৌড়ল", "भाग गया", "भाग गई", "भाग गए", "भाग खड़ा", "भागता", "भागती", "दौड़ा", "दौड़ी", "ran", "ran away", "fled", "rushed" }),
        ("laugh", new[] { "laugh", "laughs", "laughing", "haha", "हँस", "हंस", "হাসল", "হাসতে", "হাসি", "হাসছ", "হেসে" }),
        ("cry",   new[] { "cry", "cries", "crying", "sad", "रो", "रोने", "दुखी", "কাঁদ", "কান্না", "দুঃখ",
                          LineOnly, "কেঁদে", "চোখে জল", "রোয়া", "रोया", "रोई", "आँसू", "wept", "sobbed", "tears" }),
        ("angry", new[] { "angry", "anger", "shout", "गुस्सा", "क्रोध", "রাগ", "রেগে",
                          LineOnly, "ধমক", "ধমকে", "বকা দিল", "বকুনি", "চেঁচিয়ে", "डांटा", "डाँटा", "डांट", "चिल्लाया", "चिल्लाई", "shouted", "yelled", "scolded", "furious" }),
        ("scared", new[] { "scared", "afraid", "fear", "डर", "डरो", "ভয়",
                          LineOnly, "আঁতকে", "চমকে উঠল", "চিৎকার করে উঠল", "ভয় পেল", "ভয় পেলেন", "चीख", "चीखा", "चीखी", "screamed", "shrieked", "gasped", "terrified" }),
        // (not "सोना" alone: it is also GOLD - "सोने का हार", "सोना-चाँदी" made people lie down; its sleeping forms are listed)
        ("sleep", new[] { "sleep", "sleeping", "सो", "सोने चला", "सोने चली", "सोने गया", "सोने गई", "सोने जा", "सोना है", "सो गया", "सो गई", "सो गए",
                          "सोया", "सोई", "सो रहा", "सो रही", "नींद", "ঘুম",
                          LineOnly, "শুয়ে পড়ল", "শুয়ে পড়লেন", "लेट गया", "लेट गई", "slept", "asleep", "lay down" }),
        // 📖 reading / studying (2026-11-23): only in forms that mean it - a bare "পড়ে / পড়ছে" is also falling ("বৃষ্টি
        // পড়ছে"), a bare "read" is also "I have read". Before "sit": "পড়তে বসল" is sitting down to READ.
        ("read",  new[] { "reading", "studying", LineOnly, "read a book", "read the book", "read his book", "read her book", "reads a book", "read the letter", "read a letter", "read the newspaper", "was studying", "did his homework", "did her homework", "doing his homework", "doing her homework", "বই পড়ছে", "বই পড়ছেন", "বই পড়ছিল", "বই পড়ছিলেন", "বই পড়ছি", "বই পড়তে", "বই পড়ত", "বই পড়ল", "বই পড়লেন", "বই পড়ে", "বই পড়ি", "বইটা পড়ছে", "বইটা পড়ছেন", "বইটা পড়ছিল", "বইটা পড়ছিলেন", "বইটা পড়ছি", "বইটা পড়তে", "বইটা পড়ত", "বইটা পড়ল", "বইটা পড়লেন", "বইটা পড়ে", "বইটা পড়ি", "বইটি পড়ছে", "বইটি পড়ছেন", "বইটি পড়ছিল", "বইটি পড়ছিলেন", "বইটি পড়ছি", "বইটি পড়তে", "বইটি পড়ত", "বইটি পড়ল", "বইটি পড়লেন", "বইটি পড়ে", "বইটি পড়ি", "চিঠি পড়ছে", "চিঠি পড়ছেন", "চিঠি পড়ছিল", "চিঠি পড়ছিলেন", "চিঠি পড়ছি", "চিঠি পড়তে", "চিঠি পড়ত", "চিঠি পড়ল", "চিঠি পড়লেন", "চিঠি পড়ে", "চিঠি পড়ি", "চিঠিটা পড়ছে", "চিঠিটা পড়ছেন", "চিঠিটা পড়ছিল", "চিঠিটা পড়ছিলেন", "চিঠিটা পড়ছি", "চিঠিটা পড়তে", "চিঠিটা পড়ত", "চিঠিটা পড়ল", "চিঠিটা পড়লেন", "চিঠিটা পড়ে", "চিঠিটা পড়ি", "কাগজ পড়ছে", "কাগজ পড়ছেন", "কাগজ পড়ছিল", "কাগজ পড়ছিলেন", "কাগজ পড়ছি", "কাগজ পড়তে", "কাগজ পড়ত", "কাগজ পড়ল", "কাগজ পড়লেন", "কাগজ পড়ে", "কাগজ পড়ি", "পুঁথি পড়ছে", "পুঁথি পড়ছেন", "পুঁথি পড়ছিল", "পুঁথি পড়ছিলেন", "পুঁথি পড়ছি", "পুঁথি পড়তে", "পুঁথি পড়ত", "পুঁথি পড়ল", "পুঁথি পড়লেন", "পুঁথি পড়ে", "পুঁথি পড়ি", "পড়তে বসল", "পড়তে বসলেন", "পড়তে বসে", "পড়তে বসেছ", "পড়তে লাগল", "পড়াশোনা কর", "পড়াশুনা কর", "লেখাপড়া কর", "পড়া মুখস্থ", "বই পড়ছে", "বই পড়ছেন", "বই পড়ছিল", "বই পড়ছিলেন", "বই পড়ছি", "বই পড়তে", "বই পড়ত", "বই পড়ল", "বই পড়লেন", "বই পড়ে", "বই পড়ি", "বইটা পড়ছে", "বইটা পড়ছেন", "বইটা পড়ছিল", "বইটা পড়ছিলেন", "বইটা পড়ছি", "বইটা পড়তে", "বইটা পড়ত", "বইটা পড়ল", "বইটা পড়লেন", "বইটা পড়ে", "বইটা পড়ি", "বইটি পড়ছে", "বইটি পড়ছেন", "বইটি পড়ছিল", "বইটি পড়ছিলেন", "বইটি পড়ছি", "বইটি পড়তে", "বইটি পড়ত", "বইটি পড়ল", "বইটি পড়লেন", "বইটি পড়ে", "বইটি পড়ি", "চিঠি পড়ছে", "চিঠি পড়ছেন", "চিঠি পড়ছিল", "চিঠি পড়ছিলেন", "চিঠি পড়ছি", "চিঠি পড়তে", "চিঠি পড়ত", "চিঠি পড়ল", "চিঠি পড়লেন", "চিঠি পড়ে", "চিঠি পড়ি", "চিঠিটা পড়ছে", "চিঠিটা পড়ছেন", "চিঠিটা পড়ছিল", "চিঠিটা পড়ছিলেন", "চিঠিটা পড়ছি", "চিঠিটা পড়তে", "চিঠিটা পড়ত", "চিঠিটা পড়ল", "চিঠিটা পড়লেন", "চিঠিটা পড়ে", "চিঠিটা পড়ি", "কাগজ পড়ছে", "কাগজ পড়ছেন", "কাগজ পড়ছিল", "কাগজ পড়ছিলেন", "কাগজ পড়ছি", "কাগজ পড়তে", "কাগজ পড়ত", "কাগজ পড়ল", "কাগজ পড়লেন", "কাগজ পড়ে", "কাগজ পড়ি", "পুঁথি পড়ছে", "পুঁথি পড়ছেন", "পুঁথি পড়ছিল", "পুঁথি পড়ছিলেন", "পুঁথি পড়ছি", "পুঁথি পড়তে", "পুঁথি পড়ত", "পুঁথি পড়ল", "পুঁথি পড়লেন", "পুঁথি পড়ে", "পুঁথি পড়ি", "পড়তে বসল", "পড়তে বসলেন", "পড়তে বসে", "পড়তে বসেছ", "পড়তে লাগল", "পড়াশোনা কর", "পড়াশুনা কর", "লেখাপড়া কর", "পড়া মুখস্থ", "किताब पढ़ रहा", "किताब पढ़ रही", "किताब पढ़ रहे", "किताब पढ़ता", "किताब पढ़ती", "किताब पढ़ते", "किताब पढ़ने", "किताब पढ़ी", "किताब पढ़कर", "पुस्तक पढ़ रहा", "पुस्तक पढ़ रही", "पुस्तक पढ़ रहे", "पुस्तक पढ़ता", "पुस्तक पढ़ती", "पुस्तक पढ़ते", "पुस्तक पढ़ने", "पुस्तक पढ़ी", "पुस्तक पढ़कर", "चिट्ठी पढ़ रहा", "चिट्ठी पढ़ रही", "चिट्ठी पढ़ रहे", "चिट्ठी पढ़ता", "चिट्ठी पढ़ती", "चिट्ठी पढ़ते", "चिट्ठी पढ़ने", "चिट्ठी पढ़ी", "चिट्ठी पढ़कर", "अखबार पढ़ रहा", "अखबार पढ़ रही", "अखबार पढ़ रहे", "अखबार पढ़ता", "अखबार पढ़ती", "अखबार पढ़ते", "अखबार पढ़ने", "अखबार पढ़ी", "अखबार पढ़कर", "अख़बार पढ़ रहा", "अख़बार पढ़ रही", "अख़बार पढ़ रहे", "अख़बार पढ़ता", "अख़बार पढ़ती", "अख़बार पढ़ते", "अख़बार पढ़ने", "अख़बार पढ़ी", "अख़बार पढ़कर", "पढ़ रहा", "पढ़ रही", "पढ़ रहे", "पढ़ने बैठ", "पढ़ने बैठा", "पढ़ने बैठी", "पढ़ने लगा", "पढ़ने लगी", "पढ़ाई कर", "किताब पढ़ रहा", "किताब पढ़ रही", "किताब पढ़ रहे", "किताब पढ़ता", "किताब पढ़ती", "किताब पढ़ते", "किताब पढ़ने", "किताब पढ़ी", "किताब पढ़कर", "पुस्तक पढ़ रहा", "पुस्तक पढ़ रही", "पुस्तक पढ़ रहे", "पुस्तक पढ़ता", "पुस्तक पढ़ती", "पुस्तक पढ़ते", "पुस्तक पढ़ने", "पुस्तक पढ़ी", "पुस्तक पढ़कर", "चिट्ठी पढ़ रहा", "चिट्ठी पढ़ रही", "चिट्ठी पढ़ रहे", "चिट्ठी पढ़ता", "चिट्ठी पढ़ती", "चिट्ठी पढ़ते", "चिट्ठी पढ़ने", "चिट्ठी पढ़ी", "चिट्ठी पढ़कर", "अखबार पढ़ रहा", "अखबार पढ़ रही", "अखबार पढ़ रहे", "अखबार पढ़ता", "अखबार पढ़ती", "अखबार पढ़ते", "अखबार पढ़ने", "अखबार पढ़ी", "अखबार पढ़कर", "अख़बार पढ़ रहा", "अख़बार पढ़ रही", "अख़बार पढ़ रहे", "अख़बार पढ़ता", "अख़बार पढ़ती", "अख़बार पढ़ते", "अख़बार पढ़ने", "अख़बार पढ़ी", "अख़बार पढ़कर", "पढ़ रहा", "पढ़ रही", "पढ़ रहे", "पढ़ने बैठ", "पढ़ने बैठा", "पढ़ने बैठी", "पढ़ने लगा", "पढ़ने लगी", "पढ़ाई कर" }),
        ("think", new[] { "think", "thinking", "सोच", "ভাবল", "ভাবতে", "ভাবছ", "ভাবনা",
                          LineOnly, "চিন্তা করছ", "চিন্তায় পড়", "सोचने लगा", "सोचने लगी", "wondered", "pondered" }),
        // (🍚 eating stands before "sit": its words used to be read as sitting only - the eater now also eats)
        ("eat",   new[] { "eating", "was eating", "is eating", "were eating", "sat down to eat", "ate his", "ate her", "ate the", "ate their",
                          "খাচ্ছ", "খাচ্ছিল", "খেতে বসল", "খেতে বসে", "খেতে লাগল", "খেয়ে নিল", "ভাত খেল",
                          "खा रहा", "खा रही", "खा रहे", "खाने लगा", "खाने लगी", "खाने बैठ" }),
        ("sit",   new[] { "sit", "sitting", "बैठ", "বসল", "বসে", "বসতে", "বসেছ", "বসা",
                          LineOnly, "sat", "sat down", "seated", "খাচ্ছিল", "খাচ্ছে", "খাচ্ছিলেন", "খাচ্ছেন", "খেতে বসল", "খেতে বসে", "খেতে বসলেন", "ভাত খেল", "খাওয়া দাওয়া", "खा रहा", "खा रही", "खा रहे", "खाना खाया", "खाने लगा", "खाने लगी", "खाने बैठ", "eating", "was eating", "ate", "had dinner", "had lunch", "had breakfast" }),
        ("fall",  new[] { "fall", "falls", "fell", "गिरा", "गिरी", "गिरकर", "गिर गया", "गिर गई", "गिर पड़", "পড়ে গেল", "পড়ে যায়", "পড়ে গিয়ে", "আছাড়",
                          LineOnly, "পড়ে গেলেন", "হোঁচট", "fell down", "tripped", "stumbled" }),
        ("clap",  new[] { "clap", "ताली", "হাততালি" }),
        // (looking for something; handing something over; stroking a head - each only in forms that mean the doing)
        ("search", new[] { "searching", "searched", "looking for", "looked for", "hunting for", "খুঁজতে", "খুঁজছ", "খুঁজল", "খুঁজে বেড়া", "খোঁজাখুঁজি", "ढूँढ", "ढूंढ", "खोजने", "खोज रह", "तलाश",
                          LineOnly, "চারদিকে তাকাল", "এদিক ওদিক", "খুঁজে দেখ", "looked around", "looking around", "searched for", "इधर उधर", "चारों ओर देख" }),
        ("pat",   new[] { "patted", "patting", "stroked", "stroking", "caressed", "ruffled", "হাত বুলি", "আদর কর", "পিঠ চাপড়", "सहलाया", "सहलाते", "सिर पर हाथ फेर", "पीठ थपथपा", "दुलार" }),
        ("give",  new[] { "handed", "hands over", "handing", "gave him", "gave her", "gave them", "gave it", "বের করে দিল", "হাতে দিল", "তুলে দিল", "এগিয়ে দিল", "দিয়ে দিল", "थमा दिय", "थमाया", "पकड़ा दिय", "हाथ में दिय", "दे दिया", "दे दी" }),
        // (making, sawing, hammering, fixing - only in forms that mean the doing: "তৈরি" alone is also "ready")
        // 🍚 (2026-11-29) what the hands do with a thing - the renderer puts the hand ON the plate, the tumbler, the
        // ladle, the door (render2d.py use_pose). Only forms that tell of the doing itself ("was eating", "খাচ্ছিল"),
        // not of liking or wanting to ("খেতে ভালো লাগে"). They stand before "work", which used to take the cooking words.
        ("pull",  new[] { "pulled", "pulling", "pulls", "dragged", "dragging", "tugged", "টানল", "টানছ", "টেনে নিল", "টেনে আন", "টানতে লাগ", "টানাটানি",
                          "खींचा", "खींच रह", "खींचने लग", "घसीट" }),
        ("cook",  new[] { "cooking", "was cooking", "is cooking", "cooked the", "stirring the pot", "রান্না করছ", "রান্না করতে লাগ", "রাঁধছ", "রাঁধতে লাগ",
                          "खाना बना रह", "खाना पका रह", "रसोई बना रह", "पका रही", "पका रहा" }),
        ("drink", new[] { "drinking", "was drinking", "drank", "sipped", "জল খাচ্ছ", "জল খেল", "পান করছ", "পান করল", "চা খাচ্ছ", "চুমুক দি",
                          "पी रहा", "पी रही", "पी रहे", "पीने लगा", "पीने लगी", "पानी पिया", "चाय पी" }),
        ("knock", new[] { "knocked", "knocking", "knocks on", "কড়া নাড়", "দরজায় টোকা", "দরজায় ধাক্কা", "দরজা ধাক্কা",
                          "दस्तक", "खटखटा", "दरवाज़ा खटखट", "दरवाजा खटखट" }),
        ("call",  new[] { "called out", "calling out", "calls out", "called to", "called loudly", "ডাক দিল", "ডাকতে লাগল", "চিৎকার করে ডাক", "হাঁক দিল", "হাঁক দি",
                          "पुकारा", "पुकारने लग", "आवाज़ दी", "आवाज दी", "ज़ोर से बुलाया", "जोर से बुलाया" }),
        ("work",  new[] { "hammering", "hammered", "sawing", "sawed", "carving", "carved", "was making", "is making", "were making", "started making", "began making", "nailing", "nailed",
                          "তৈরি করছ", "তৈরি করতে লাগ", "বানাচ্ছ", "বানাতে লাগ", "চেরাই", "চিরতে", "চিরছ", "ঠুকছ", "ঠুকতে", "লাগাতে শুরু", "লাগাচ্ছ", "গড়ছ", "মেরামত",
                          "बना रहा", "बना रही", "बना रहे", "बनाने लग", "ठोक", "काट रहा", "चीर", "मरम्मत",
                          LineOnly, "রান্না করছ", "রান্না করতে লাগ", "রাঁধছ", "ঝাঁট দিচ্ছ", "ঝাড়ু দিচ্ছ", "কাপড় কাচ", "বাসন মাজ", "চাষ করছ", "লাঙল দিচ্ছ", "মাটি খুঁড়", "জাল ফেলছ", "সেলাই করছ", "खाना बना रहा", "खाना बना रही", "पका रहा", "पका रही", "झाड़ू लगा", "कपड़े धो", "बर्तन मांज", "हल चला", "खेत जोत", "cooking", "sweeping", "washing", "ploughing", "plowing", "digging", "sewing", "fishing" }),
        ("celebrate", new[] { "celebrate", "hooray", "yay", "हुर्रे", "জয়",
                          LineOnly, "খুশিতে", "উল্লাস", "cheered", "rejoiced" }),
        ("walk",  new[] { "walk", "walks", "walking", "चलो", "चलते", "टहल", "घूम", "হাঁট", "চলো", "ঘুর",
                          LineOnly, "হেঁটে", "পায়চারি", "এগিয়ে চলল", "चल पड़ा", "चल पड़ी", "चल दिया", "चलने लगा", "चलने लगी", "पैदल", "walked", "strolled", "wandered" }),
        ("fly",   new[] { "fly", "flying", "उड़", "ওড়", "উড়" }),
        // 🎬 2026-11-21: movements the studio draws but no word brought (each in forms that mean the doing)
        ("enter", new[] { LineOnly, "ঢুকল", "ঢুকলো", "ঢুকলেন", "ঢুকে পড়ল", "প্রবেশ করল", "প্রবেশ করলেন", "अंदर आया", "अंदर आई", "अंदर गया", "अंदर गई", "घुसा", "घुसी", "घुस गया", "entered", "came in", "walked in", "stepped in", "came inside", "went inside" }),
        ("exit", new[] { LineOnly, "বেরিয়ে গেল", "বেরিয়ে পড়ল", "বের হয়ে গেল", "বিদায় নিল", "निकल गया", "निकल गई", "निकल पड़ा", "walked away", "went away", "went out", "left the room" }),
        ("push", new[] { LineOnly, "ধাক্কা", "ঠেলে দিল", "দরজা খুলল", "দরজা খুলে", "धक्का", "धकेल", "दरवाज़ा खोल", "दरवाजा खोल", "pushed", "shoved", "opened the door" }),
        ("point", new[] { LineOnly, "আঙুল দিয়ে দেখাল", "আঙুল তুলে", "ইশারা করল", "ওই দেখো", "ওই দেখ", "ওই যে", "उंगली से", "इशारा", "वो देखो", "वह देखो", "उधर देखो", "pointed", "pointing", "look there", "over there" }),
        ("bow", new[] { LineOnly, "মাথা নত", "মাথা নিচু করে", "পায়ে হাত দিয়ে", "পা ছুঁয়ে", "झुककर", "सिर झुका", "पैर छू", "चरण छू", "bowed", "bowing", "touched his feet", "touched her feet" }),
        ("nod", new[] { LineOnly, "মাথা নাড়ল", "মাথা নেড়ে", "সায় দিল", "হ্যাঁ", "हाँ", "हां", "हाँ में सिर", "nodded", "nodding", "yes" }),
        ("no", new[] { LineOnly, "না না", "নানা না", "মাথা নাড়িয়ে না", "नहीं नहीं", "ना ना", "मना कर दिया", "shook his head", "shook her head", "no no", "refused" }),
        ("pat", new[] { LineOnly, "জড়িয়ে ধরল", "জড়িয়ে ধরলেন", "জড়িয়ে ধরে", "বুকে টেনে", "আলিঙ্গন", "गले लगा", "गले से लगा", "hugged", "hugging", "embraced" }),
    };

    private static readonly (string Value, string[] Words)[] TimeWords =
    {
        ("night",   new[] { "night", "midnight", "रात", "रात्रि", "आधी रात", "रातों", "রাত", "রাতে", "রাত্রি", "রাত্রিবেলা", "রাত্রিবেলায়", "রাত্রে",
                            "রাতের", "মাঝরাত", "মাঝরাতে", "গভীর রাত", "নিশুতি", "নিশীথ" }),
        ("evening", new[] { "evening", "sunset", "dusk", "twilight", "शाम", "संध्या", "साँझ", "सूर्यास्त", "সন্ধ্যা", "সন্ধে", "বিকেল", "সন্ধ্যাবেলা",
                            "সন্ধ্যায়", "সন্ধ্যার", "সন্ধেবেলা", "বিকেলে", "গোধূলি", "সূর্যাস্ত" }),
    };

    private static readonly (string Value, string[] Words)[] PropWords =
    {
        ("river",    new[] { "river", "नदी", "নদী" }),
        ("boat",     new[] { "boat", "नाव", "নৌকা" }),
        // (every usual spelling: কুঁয়ো / কুয়ো / কুয়া / কূপ / ইঁদারা, कुआँ / कुआं / कुँआ / कुएँ - with both ways of writing য়)
        ("well",     new[] { "well", "कुआँ", "कुआं", "कुँआ", "कुंआ", "कुएँ", "कुएं", "कुँए", "कूप", "কুয়ো", "কূপ", "ইঁদারা", "ইন্দারা",
                             "কুয়ো", "কুয়ো", "কুঁয়ো", "কুঁয়ো",
                             "কুয়া", "কুয়া", "কুঁয়া", "কুঁয়া",
                             "পাতকুয়ো", "পাতকুয়ো" }),
        ("temple",   new[] { "temple", "मंदिर", "মন্দির" }),
        ("mountain", new[] { "mountain", "mountains", "पहाड़", "पर्वत", "পাহাড়", "পর্বত" }),
        ("cave",     new[] { "cave", "गुफा", "গুহা" }),
        ("chest",    new[] { "treasure", "खजाना", "ख़ज़ाना", "গুপ্তধন" }),
        ("campfire", new[] { "fire", "campfire", "आग", "আগুন" }),
        ("hut",      new[] { "hut", "झोपड़ी", "কুঁড়েঘর" }),
        // 🏚 the haunted mansion before the zamindar's (a "ভূতের বাড়ি" is often an old zamindar's house)
        ("bhuterbari", new[] { "haunted house", "haunted mansion", "ভূতের বাড়ি", "ভূতের বাড়ি", "ভুতের বাড়ি", "ভুতের বাড়ি", "ভূতুড়ে বাড়ি", "ভূতুড়ে বাড়ি", "ভুতুড়ে বাড়ি", "ভুতুড়ে বাড়ি", "পোড়োবাড়ি", "পোড়োবাড়ি", "পোড়ো বাড়ি", "পোড়ো বাড়ি", "भूतिया घर", "भूतिया हवेली", "भूत बंगला", "भूतिया बंगला" }),
        ("zamindarbari", new[] { "zamindar house", "zamindar s house", "zamindar bari", "zamindar mansion", "landlord s mansion", "haveli", "জমিদার বাড়ি", "জমিদার বাড়ি", "জমিদারবাড়ি", "জমিদারবাড়ি", "জমিদারের বাড়ি", "জমিদারের বাড়ি", "জমিদারের প্রাসাদ", "হাভেলি", "हवेली", "जमींदार की हवेली", "ज़मींदार की हवेली", "जमींदार का घर" }),
        ("pond",     new[] { "pond", "lake", "तालाब", "পুকুর" }),
        ("sweets",   new[] { "sweets", "laddu", "मिठाई", "लड्डू", "মিষ্টি", "রসগোল্লা" }),
        ("throne",   new[] { "throne", "सिंहासन", "সিংহাসন" }),
        ("rainbow",  new[] { "rainbow", "इंद्रधनुष", "রামধনু" }),
        ("ship",     new[] { "ship", "steamer", "जहाज", "जहाज़", "জাহাজ", "স্টিমার" }),
        ("car",      new[] { "car", "taxi", "कार", "गाड़ी", "গাড়ি", "ট্যাক্সি", "cars", "tyre", "tire", "tyres", "tires", "puncture", "টায়ার", "পাংচার", "মোটরগাড়ি", "মোটর গাড়ি", "टायर", "पंक्चर", "मोटर" }),
        ("busstop",  new[] { "bus stop", "bus stand", "bus shelter", "বাসস্ট্যান্ড", "বাস স্ট্যান্ড", "বাসস্টপ", "বাস স্টপ", "बस स्टॉप", "बस स्टैंड", "बस अड्डा", "बस अड्डे" }),
        ("bicycle",  new[] { "bicycle", "cycle", "bike", "cycling", "সাইকেল", "साइकिल", "साइकल" }),
        ("building", new[] { "building", "apartment", "tower", "इमारत", "बिल्डिंग", "বিল্ডিং", "দালান", "ফ্ল্যাট" }),
        ("road",     new[] { "road", "street", "सड़क", "রাস্তা" }),
        // ✨ more things the auto choice knows (all drawn by the studio)
        ("lamp",     new[] { "lamp", "lantern", "diya", "दीया", "दीये", "दिया", "दीपक", "लालटेन", "প্রদীপ", "লণ্ঠন", "হারিকেন", "বাতি" }),
        ("banyan",   new[] { "banyan", "बरगद", "বটগাছ", "বট" }),
        ("tree",     new[] { "tree", "trees", "पेड़", "गाछ", "গাছ", "গাছের" }),
        ("cart",     new[] { "cart", "bullock cart", "बैलगाड़ी", "गाड़ीवान", "গরুর গাড়ি", "গোরুর গাড়ি" }),
        ("pot",      new[] { "pot", "pitcher", "घड़ा", "मटका", "कलश", "কলসি", "হাঁড়ি", "কলস" }),
        ("basket",   new[] { "basket", "टोकरी", "ঝুড়ি" }),
        ("bed",      new[] { "bed", "cot", "खाट", "चारपाई", "बिस्तर", "খাট", "বিছানা" }),
        ("table",    new[] { "table", "मेज़", "मेज", "টেবিল" }),
        ("bench",    new[] { "bench", "बेंच", "বেঞ্চ" }),
        ("grave",    new[] { "grave", "graveyard", "cemetery", "कब्र", "श्मशान", "কবর", "শ্মশান" }),
        ("haystack", new[] { "haystack", "hay", "पुआल", "খড়ের গাদা" }),
        ("flowers",  new[] { "flowers", "flower", "फूल", "ফুল" }),
        ("rock",     new[] { "rock", "stone", "पत्थर", "चट्टान", "পাথর" }),
        ("kite",     new[] { "kite", "पतंग", "ঘুড়ি" }),
        ("ball",     new[] { "ball", "गेंद", "বল" }),
        ("moon",     new[] { "moon", "चाँद", "चांद", "চাঁদ" }),
        // (the flock in the sky: birds in the plural - one bird is somebody of the story, see the role "bird")
        ("birds",    new[] { "birds", "flock of birds", "पक्षियों", "चिड़ियाँ", "कई पक्षी", "बहुत से पक्षी", "पक्षियाँ", "পাখিরা", "পাখির ঝাঁক", "পাখিদের", "পাখিগুলো", "অনেক পাখি", "কত পাখি", "সব পাখি" }),
        ("fence",    new[] { "fence", "बाड़" }),   // (not বেড়া: বেড়াতে = going for a walk)
        ("palm",     new[] { "palm", "coconut tree", "नारियल", "ताड़", "নারকেল", "তালগাছ" }),
        ("bush",     new[] { "bush", "bushes", "झाड़ी", "झाड़ियों", "ঝোপ", "ঝোপঝাড়" }),
        ("sun",      new[] { "sun", "sunrise", "सूरज", "सूर्य", "সূর্য", "সূর্যি" }),
        ("clouds",   new[] { "cloud", "clouds", "cloudy", "बादल", "মেঘ" }),
        ("fog",      new[] { "fog", "mist", "misty", "foggy", "कोहरा", "कोहरे", "धुंध", "কুয়াশা" }),
        ("streetlight", new[] { "streetlight", "street light", "street lamp", "lamp post", "ল্যাম্পপোস্ট" }),
        // ✨ objects the studio draws for a story (2D cartoon types)
        ("axe",      new[] { "axe", "कुल्हाड़ी", "कुल्हाड़ा", "কুড়াল", "কুঠার" }),
        ("sack",     new[] { "sack", "sacks", "बोरी", "बोरा", "बोरे", "বস্তা" }),
        ("bucket",   new[] { "bucket", "बाल्टी", "বালতি" }),
        ("ladder",   new[] { "ladder", "सीढ़ी", "মইটা", "মই" }),
        ("drum",     new[] { "drum", "drums", "dhol", "ढोल", "नगाड़ा", "ঢোল" }),
        ("bell",     new[] { "bell", "bells", "घंटी", "ঘণ্টি", "ঘন্টি" }),
        ("flag",     new[] { "flag", "flags", "झंडा", "झंडे", "ध्वज", "পতাকা" }),
        ("tent",     new[] { "tent", "tents", "तंबू", "तम्बू", "তাঁবু" }),
        ("bridge",   new[] { "bridge", "ब्रिज", "सेतु", "সেতু", "সাঁকো", "ব্রিজ" }),
        ("chair",    new[] { "chair", "कुर्सी", "চেয়ার", "কেদারা" }),
        ("stove",    new[] { "stove", "oven", "chulha", "चूल्हा", "चूल्हे", "উনুন", "চুলা", "চুলো" }),
        ("plough",   new[] { "plough", "plow", "ploughing", "লাঙল", "লাঙ্গল" }),
        ("net",      new[] { "net", "fishing net", "जाल", "জাল" }),
        ("books",    new[] { "book", "books", "किताब", "किताबें", "पुस्तक", "বইপত্র", "বইটা", "বই", "পুস্তক" }),
        ("cage",     new[] { "cage", "पिंजरा", "पिंजरे", "খাঁচা" }),
        ("swing",    new[] { "swing", "झूला", "झूले", "দোলনা" }),
        ("stall",    new[] { "shop", "stall", "दुकान", "দোকান" }),
        ("gate",     new[] { "gate", "फाटक", "গেট", "ফটক" }),
        ("gold",     new[] { "gold", "coins", "gold coins", "मोहरें", "अशर्फी", "अशर्फियाँ", "सिक्के", "মোহর", "স্বর্ণমুদ্রা" }),
        ("umbrella", new[] { "umbrella", "छाता", "छतरी", "ছাতা" }),
        ("canal",    new[] { "canal", "khal", "creek", "नहर", "नाला", "নালা", "খাল", "খালের", "খালে" }),
        ("ghat",     new[] { "ghat", "घाट", "ঘাট", "ঘাটে", "ঘাটের", "শ্মশানঘাট", "শ্মশানঘাটে" }),
        ("palanquin", new[] { "palanquin", "palki", "palkee", "doli", "पालकी", "डोली", "পালকি", "পালকির", "পালকিতে", "পাল্কি", "শিবিকা" }),
        ("train",    new[] { "train", "steam engine", "railgari", "rail gari", "rail gadi", "rail gaadi", "rel gari", "rel gadi", "relgari", "railgadi", "railgaadi", "railway train",
                              "रेल गाड़ी", "रेल की गाड़ी", "रेल", "রেল গাড়ি", "রেলের গাড়ি", "রেল গাড়ির", "রেল গাড়িতে", "রেলগাড়িতে", "রেল", "रेलगाड़ी", "ट्रेन", "ট্রেন", "ট্রেনের", "ট্রেনে", "রেলগাড়ি", "রেলগাড়ির" }),
        ("toycart",  new[] { "toy cart", "toy car", "wooden cart", "wooden car", "toy", "toys", "खिलौना", "खिलौने", "लकड़ी की गाड़ी", "খেলনা", "কাঠের গাড়ি", "খেলনা গাড়ি" }),
        ("hammer",   new[] { "hammer", "nail", "nails", "हथौड़ा", "हथौड़ी", "कील", "हथौड़े", "হাতুড়ি", "পেরেক" }),
        ("wood",     new[] { "plank", "planks", "timber", "piece of wood", "sawdust", "लकड़ी", "तख्ता", "आरी", "কাঠ", "কাঠের", "তক্তা", "করাত", "চেরাই" }),
        ("wheel",    new[] { "wheel", "wheels", "पहिया", "पहिये", "पहिए", "চাকা" }),
        ("pencil",   new[] { "pencil", "पेंसिल", "পেন্সিল", "পেনসিল" }),
        ("thread",   new[] { "thread", "string", "twine", "धागा", "धागे", "डोर", "डोरी", "সুতো", "সুতা", "সুতলি" }),
        ("searchlight", new[] { "searchlight", "search light", "सर्चलाइट", "সার্চলাইট", "সার্চলাইটের" }),
        // 📚 a bookcase (rows of books) - before "shelves", which is the grocer's rack of jars and tins
        ("bookshelf", new[] { "bookshelf", "bookshelves", "book shelf", "book shelves", "bookcase", "book case", "library", "bookshop",
                              "book shop", "bookstore", "book store", "book stall", "किताबों की अलमारी", "किताबों की दुकान", "पुस्तकालय", "लाइब्रेरी",
                              "বইয়ের তাক", "বইয়ের আলমারি", "বইয়ের দোকান", "বইয়ের দোকানে", "গ্রন্থাগার", "লাইব্রেরি", "লাইব্রেরিতে" }),
        ("shelves",  new[] { "shelf", "shelves", "शेल्फ", "শেলফ", "তাকগুলো" }),
        ("counter",  new[] { "counter", "काउंटर", "কাউন্টার", "কাউন্টারে", "কাউন্টারের" }),
        ("hospitalbed", new[] { "hospital bed", "stretcher", "saline", "अस्पताल का बिस्तर", "स्ट्रेचर", "হাসপাতালের বেড", "হাসপাতালের বিছানা", "স্ট্রেচার", "স্যালাইন" }),
    };

    private static readonly (string Value, string[] Words)[] CharacterWords =
    {
        ("grandfather", new[] { "grandfather", "grandpa", "grandad", "dadu", "dadaji", "nana",
                                "दादा", "दादाजी", "नाना", "नानाजी", "দাদু", "ঠাকুরদা", "দাদামশাই" }),
        ("grandmother", new[] { "grandmother", "grandma", "granny", "dadi", "nani", "thakuma",
                                "दादी", "दादीमाँ", "नानी", "ঠাকুমা", "দিদিমা", "ঠাকুরমা", "দাদি", "দিদা", "দিদুন", "ঠাম্মা", "ঠাম্মি", "নানি" }),
        ("girl",        new[] { "girl", "girls", "daughter", "लड़की", "बेटी", "बच्ची", "মেয়ে", "খুকি" }),
        ("boy",         new[] { "boy", "boys", "son", "kid", "child", "लड़का", "बेटा", "बच्चा", "ছেলে", "খোকা" }),
        ("woman",       new[] { "woman", "women", "mother", "mom", "mummy", "lady", "aunty", "aunt",
                                "माँ", "मां", "माता", "मम्मी", "औरत", "महिला", "मा", "মা", "মহিলা", "মাসি", "কাকিমা" }),
        ("man",         new[] { "man", "men", "father", "dad", "papa", "uncle",
                                "पिता", "पापा", "आदमी", "चाचा", "बाबा", "বাবা", "লোক", "কাকা", "মামা" }),
    };

    public static string? Background(string? text) => Find(text, BackgroundWords);
    /// <summary>Every word the story readers know for one object ("boat" → boat, नाव, নৌকা …) - the tags an asset of
    /// that thing gets, so the same words bring the asset in.</summary>
    public static IReadOnlyList<string> WordsForProp(string prop) =>
        PropWords.Where(e => e.Value == prop).SelectMany(e => e.Words).Distinct().ToList();

    public static string? Action(string? text) => Find(text, ActionWords);

    // the movements a whole scene can be given: the words before the LineOnly marker
    private static readonly (string Value, string[] Words)[] SceneActionWords =
        ActionWords.Select(e => (e.Value, Words: e.Words.TakeWhile(w => w != LineOnly).ToArray())).Where(e => e.Words.Length > 0).ToArray();

    /// <summary>The movement of a whole scene (everybody, all through it), not denied by the words round it - from the
    /// general words only; what one line tells one person does is read line by line (<see cref="ActionNotDenied"/>).</summary>
    public static string? SceneAction(string? text) => ActionNotDenied(text, SceneActionWords);

    private static readonly Regex ClauseSplit = new(@"[,;:।॥!?.\n—–]+", RegexOptions.Compiled);
    private static readonly HashSet<string> NotBefore = new(StringComparer.OrdinalIgnoreCase)
        { "not", "no", "never", "without", "nor", "neither", "cannot", "नहीं", "मत", "न", "ना", "बिना", "না" };
    private static readonly HashSet<string> NotAfter = new(StringComparer.Ordinal)
        { "না", "নি", "নয়", "নয়", "নেই", "নাই", "नहीं", "मत", "न" };

    /// <summary>
    /// The word of a movement / feeling is denied by the words round it (in the same part of the sentence):
    /// "not afraid", "wasn't scared", "never ran" · "डर नहीं लगता", "नहीं डरा" · "ভয় পাই না", "ভয় পাইনি".
    /// <paramref name="before"/> / <paramref name="after"/>: the words of that part before and after it.
    /// </summary>
    public static bool Denied(IReadOnlyList<string> before, IReadOnlyList<string> after)
    {
        for (int i = Math.Max(0, before.Count - 3); i < before.Count; i++)
        {
            var t = before[i];
            if (NotBefore.Contains(t) || t.EndsWith("n't", StringComparison.OrdinalIgnoreCase) || t.EndsWith("n’t", StringComparison.OrdinalIgnoreCase)) return true;
            // ("wasn't" cut at its apostrophe: "wasn" + "t")
            if (t.Equals("t", StringComparison.OrdinalIgnoreCase) && i > 0 && (before[i - 1].EndsWith("n", StringComparison.OrdinalIgnoreCase))) return true;
        }
        for (int i = 0; i < Math.Min(3, after.Count); i++)
        {
            var t = after[i];
            if (NotAfter.Contains(t)) return true;
            // Bengali "did not": the verb with -নি (পাইনি, যাইনি, করিনি)
            if ((t.Length >= 4 || i == 0 && t.Length >= 2) && t.EndsWith("নি", StringComparison.Ordinal) && t[0] is >= 'ঀ' and <= '৿') return true;
        }
        return false;
    }

    /// <summary>
    /// Like <see cref="Action"/>, but a movement or feeling the words deny is not one: "আমি ভয় পাইনি" / "I am not
    /// afraid" / "मैं नहीं डरती" frighten nobody. Read part by part (between commas and full stops).
    /// </summary>
    public static string? ActionNotDenied(string? text) => ActionNotDenied(text, ActionWords);

    private static string? ActionNotDenied(string? text, (string Value, string[] Words)[] table)
    {
        if (string.IsNullOrWhiteSpace(text)) return null;
        var clauses = ClauseSplit.Split(text).Select(Read).Where(r => r.Tokens.Count > 0).ToList();
        foreach (var (value, words) in table)
            foreach (var read in clauses)
            {
                var tokens = read.Tokens;
                int at = WordAt(read, words);
                if (at < 0) continue;
                // (Bengali "did not" sits on the verb itself: "পড়েনি", "দৌড়ায়নি")
                if (tokens[at].Length >= 4 && tokens[at].EndsWith("নি", StringComparison.Ordinal)) continue;
                if (!Denied(tokens.Take(at).ToList(), tokens.Skip(at + 1).ToList())) return value;
            }
        return null;
    }

    public static string? Character(string? text) => Find(text, CharacterWords);
    public static string? Time(string? text) => Find(text, TimeWords);

    /// <summary>Objects mentioned in the text (e.g. "नदी" → river), at most <paramref name="max"/>.</summary>
    public static List<string> Props(string? text, int max = 3)
    {
        var found = new List<string>();
        if (string.IsNullOrWhiteSpace(text)) return found;
        var tokens = Read(text);
        // in the order the story names them (the first things a scene talks about are the ones to show)
        foreach (var (value, _) in PropWords.Select(e => (e.Value, At: WordAt(tokens, e.Words))).Where(e => e.At >= 0).OrderBy(e => e.At))
        {
            if (!found.Contains(value)) found.Add(value);
            if (found.Count >= max) break;
        }
        // 🚂 (2026-11-29, the user: "it says rail gari and a car is drawn") "রেল গাড়ি / रेल गाड़ी / rail gari" is a
        // TRAIN: the word "গাড়ি / गाड़ी" inside it is not also a motor car (or a cart) standing beside it
        if (WordAt(tokens, PropWords.First(e => e.Value == "train").Words) >= 0)
        {
            found.Remove("car");
            found.Remove("cart");
            if (!found.Contains("train")) { if (found.Count >= max && found.Count > 0) found.RemoveAt(found.Count - 1); found.Add("train"); }
        }
        // 🏚 "भूतिया हवेली" names the haunted mansion, not a second, lived-in one
        if (found.Contains("bhuterbari")) found.Remove("zamindarbari");
        return found;
    }

    private static readonly Regex Splitter = new(@"[\s\p{P}\p{S}]+", RegexOptions.Compiled);

    // (🔤 Hindi / Bengali words typed in English letters count too: "gram" is read as "gram village")
    private static List<string> Tokens(string text) => Splitter.Split(RomanWords.Expand(text).ToLowerInvariant()).Where(t => t.Length > 0).ToList();

    /// <summary>
    /// A text as its words, twice: with the helper words the dictionaries add (<see cref="RomanWords.Expand"/>:
    /// "ভূতের বাড়ির" → "ভূতের ghost বাড়ির home", "गले लगाया" → "गले गला लगाया") and as written. The added words stand
    /// BETWEEN the words of the text, so a phrase of two or more words ("ভূতের বাড়ি", "गले लगा", "দরজা খুলল") is only
    /// found in the text as written. RawAt: where each written word stands among the words with the helpers.
    /// </summary>
    private static (List<string> Tokens, List<string> Raw, int[] RawAt) Read(string text)
    {
        var tokens = Tokens(text);
        var raw = Splitter.Split(text.ToLowerInvariant()).Where(t => t.Length > 0).ToList();
        var rawAt = new int[raw.Count];
        int next = 0;
        for (int j = 0; j < raw.Count; j++)
        {
            int k = next;
            while (k < tokens.Count && tokens[k] != raw[j]) k++;
            if (k < tokens.Count) { rawAt[j] = k; next = k + 1; }
            else rawAt[j] = Math.Clamp(next, 0, Math.Max(0, tokens.Count - 1));
        }
        return (tokens, raw, rawAt);
    }

    /// <summary>The first place one of the words stands at - in the text with its helper words or as written (as an
    /// index into the words with the helpers); -1 = none.</summary>
    private static int WordAt((List<string> Tokens, List<string> Raw, int[] RawAt) read, string[] words)
    {
        int a = WordAt(read.Tokens, words);
        if (read.Raw.Count == read.Tokens.Count) return a;          // (nothing was added: the same words)
        int b = WordAt(read.Raw, words);
        if (b >= 0) b = read.RawAt[b];
        return a < 0 ? b : b < 0 ? a : Math.Min(a, b);
    }

    /// <summary>The index of the first word of the text that is one of <paramref name="words"/> (-1 = none). A word
    /// list entry of several words ("street lamp", "গভীর জঙ্গল") must follow each other in the text.</summary>
    private static int WordAt(List<string> tokens, string[] words)
    {
        int best = -1;
        foreach (var w in words)
        {
            bool ascii = w.All(ch => ch < 128);
            var parts = w.Split(' ');
            for (int i = 0; i + parts.Length <= tokens.Count && (best < 0 || i < best); i++)
            {
                bool ok = true;
                for (int k = 0; k < parts.Length && ok; k++)
                {
                    var t = tokens[i + k];
                    var part = parts[k];
                    // Indian-language words get suffixes (घर → घरमें, বাড়ি → বাড়িতে) so the last word may "start with"
                    ok = t == part || (!ascii && k == parts.Length - 1 && part.Length >= 3 && t.StartsWith(part, StringComparison.Ordinal))
                         // (🔤 English plural: "cars", "trees", "boats", "buses" are the thing too - only words of 3+ letters: "his" is not "hi" + s)
                         || (ascii && k == parts.Length - 1 && part.Length >= 3 && (t == part + "s" || (t == part + "es" && Regex.IsMatch(part, "(?:s|x|z|ch|sh)$"))));
                }
                if (ok) { best = i; break; }
            }
        }
        return best;
    }

    private static string? Find(string? text, (string Value, string[] Words)[] table)
    {
        if (string.IsNullOrWhiteSpace(text)) return null;
        var tokens = Read(text);
        foreach (var (value, words) in table)
            if (WordAt(tokens, words) >= 0) return value;
        return null;
    }
}
