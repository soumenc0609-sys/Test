using AnimatedVideoStudio.Models;

namespace AnimatedVideoStudio.Services;

/// <summary>Everything the website can offer: languages, voices, backgrounds, objects, movements, body types.</summary>
public static class Catalog
{
    public static readonly Opt[] Languages =
    {
        new("hi-IN", "Hindi (India)"),
        new("bn-IN", "Bengali (India)"),
        new("bn-BD", "Bengali (Bangladesh)"),
        new("en-IN", "English (India)"),
        new("en-US", "English (US)"),
    };

    public static readonly Opt[] Voices =
    {
        new("auto", "Auto (match the character)"),
        new("female", "Female"),
        new("male", "Male"),
        new("girl", "Child – girl"),
        new("boy", "Child – boy"),
        new("oldwoman", "Elderly woman"),
        new("oldman", "Elderly man"),
        new("ava", "Ava – warm woman (talking voice)"),
        new("emma", "Emma – young woman (talking voice)"),
        new("brian", "Brian – man (talking voice)"),
        new("andrew", "Andrew – deep man (talking voice)"),
    };

    public static readonly string[] VoiceIds = { "female", "male", "girl", "boy", "oldwoman", "oldman", "ava", "emma", "brian", "andrew" };

    /// <summary>🔊 Voices chosen by name (the samples in wwwroot/voice-samples): the Microsoft voice that speaks and the
    /// kind of voice it is - used by the engines that have no such voice, and for the finish of the sound.</summary>
    public static readonly Dictionary<string, (string Edge, string Kind, string File)> NamedVoices = new(StringComparer.OrdinalIgnoreCase)
    {
        ["ava"] = ("en-US-AvaMultilingualNeural", "female", "AvaMultilingual"),
        ["emma"] = ("en-US-EmmaMultilingualNeural", "female", "EmmaMultilingual"),
        ["brian"] = ("en-US-BrianMultilingualNeural", "male", "BrianMultilingual"),
        ["andrew"] = ("en-US-AndrewMultilingualNeural", "male", "AndrewMultilingual"),
    };

    /// <summary>man / woman / child … for any voice id (a named voice → its kind).</summary>
    public static string VoiceKind(string? voice) =>
        voice is not null && NamedVoices.TryGetValue(voice, out var n) ? n.Kind : voice ?? "female";

    /// <summary>Old fixed character types (still accepted in [character=…]); mapped to built-in characters.</summary>
    public static readonly Opt[] Characters =
    {
        new("boy", "Boy"),
        new("girl", "Girl"),
        new("man", "Man (father)"),
        new("woman", "Woman (mother)"),
        new("grandfather", "Grandfather"),
        new("grandmother", "Grandmother"),
    };

    public static readonly Opt[] Backgrounds =
    {
        new("village", "Village (huts, palms, well)"),
        new("sky", "Park / blue sky"),
        new("forest", "Forest"),
        new("jungle", "Thick jungle"),
        new("river", "River bank with boat"),
        new("field", "Farm fields"),
        new("mountain", "Mountains"),
        new("beach", "Beach / sea"),
        new("palace", "King's palace (court)"),
        new("temple", "Temple"),
        new("room", "Home / room"),
        new("school", "School classroom"),
        new("night", "Night (village at night)"),
        new("haunted", "Haunted village (ghost story)"),
        new("station", "Small-town railway station, 1960s India (platform, track, station house, lamps)"),
        new("eatinghouse", "Village eating house / small hotel, inside (counter, pots, table and bench, lantern)"),
        new("boatcabin", "Inside a covered country boat (mat roof, deck, the river beyond)"),
        new("abandoned", "Abandoned house / old hospital (ghost story)"),
        new("forestvillage", "Village beside a forest"),
        new("sea", "Open sea (waves, ship on the horizon)"),
        new("city", "City street (tall buildings, cars)"),
        new("road", "Country road"),
        new("oldtown", "Old town street, 1960s India (tiled houses, shops with awnings, rickshaw)"),
        new("haat", "Village market / haat, 1960s India (cloth stalls, baskets, sacks, a cart)"),
        new("plain", "Plain colour"),
        new("image", "My uploaded image"),
    };

    public static readonly Opt[] Times =
    {
        new("day", "Day"),
        new("evening", "Evening"),
        new("night", "Night"),
        new("spooky", "Spooky night (ghost story)"),
    };

    /// <summary>Movements. Animals and birds use the ones that make sense for them (others become "idle").</summary>
    public static readonly Opt[] Actions =
    {
        new("idle", "Stand & talk"),
        new("walk", "Walk (to the right)"),
        new("run", "Run"),
        new("enter", "Walk in"),
        new("exit", "Walk out"),
        new("wave", "Wave hello"),
        new("namaste", "Namaste"),
        new("handshake", "Shake hands"),
        new("jump", "Jump"),
        new("celebrate", "Celebrate (arms up)"),
        new("dance", "Dance"),
        new("fight", "Fight / punch"),
        new("push", "Push"),
        new("pull", "Pull (somebody or something)"),
        new("fall", "Fall down"),
        new("sit", "Sit"),
        new("read", "Read a book (sitting)"),
        new("sleep", "Sleep"),
        new("laugh", "Laugh"),
        new("cry", "Cry"),
        new("angry", "Angry"),
        new("scared", "Scared / shiver"),
        new("think", "Think"),
        new("point", "Point"),
        new("clap", "Clap"),
        new("work", "Work with the hands (make, hammer, saw)"),
        new("search", "Look for something"),
        new("give", "Give / hand over"),
        new("pat", "Stroke the head / pat"),
        new("bow", "Bow"),
        new("nod", "Nod yes"),
        new("no", "Shake head no"),
        new("fly", "Fly (birds)"),
        new("cross", "Cross / pass by (sideways)"),
        new("ride", "Ride a cycle"),
        new("drive", "Drive a car"),
        // 🍚 (2026-11-29) the hand on the thing it uses - Renderer2D/render2d.py use_pose
        new("eat", "Eat (hand to mouth, bowl or plate)"),
        new("drink", "Drink (tumbler to the lips)"),
        new("cook", "Cook (stir the pot on the stove)"),
        new("call", "Call out to somebody"),
        new("knock", "Knock at the door"),
    };

    public static readonly Opt[] Props =
    {
        new("tree", "Tree"), new("banyan", "Banyan tree"), new("palm", "Coconut palm"), new("banana", "Banana plant"),
        new("pine", "Pine tree"), new("bush", "Bush"), new("flowers", "Flowers"), new("rock", "Rock"),
        new("mountain", "Mountain"), new("hill", "Hill"), new("river", "River"), new("pond", "Pond with lotus"),
        new("hut", "Village mud house (thatched)"), new("house", "Town house (2 storeys)"), new("palace", "King's palace (rajbari)"), new("temple", "Temple"),
        new("zamindarbari", "Zamindar's mansion (jomidar bari)"), new("bhuterbari", "Haunted mansion (bhuter bari)"),
        new("well", "Well"), new("boat", "Boat"), new("fence", "Fence"), new("cart", "Bullock cart"),
        new("haystack", "Haystack"), new("cave", "Cave"), new("campfire", "Campfire"), new("chest", "Treasure chest"),
        new("throne", "Throne"), new("pillar", "Pillar"), new("lamp", "Lamp (diya)"), new("pot", "Clay pot"),
        new("basket", "Fruit basket"), new("sweets", "Sweets (laddu)"), new("table", "Table"), new("bench", "Bench"),
        new("bed", "Bed"), new("ball", "Ball"), new("kite", "Kite"), new("rainbow", "Rainbow"), new("birds", "Flock of birds"),
        new("sun", "Sun"), new("moon", "Moon"), new("clouds", "Clouds"),
        new("baretree", "Bare spooky tree"), new("grave", "Grave stone"), new("ruin", "Broken old hut"), new("fog", "Fog"),
        new("ship", "Ship"), new("car", "Car"), new("bicycle", "Bicycle"), new("busstop", "Bus stop (shelter + sign)"), new("building", "Multi-storey building"), new("road", "Road"),
        new("streetlight", "Street light"),
        // ✨ story objects drawn by the 2D cartoon types (the Blender 3D types leave them out)
        new("axe", "Axe in a log"), new("sack", "Sacks of grain"), new("bucket", "Bucket"), new("ladder", "Ladder"),
        new("drum", "Drum (dhol)"), new("bell", "Bell on a post"), new("flag", "Flag"), new("tent", "Tent"),
        new("bridge", "Bamboo bridge"), new("chair", "Chair"), new("stove", "Clay stove (chulha)"), new("plough", "Plough"),
        new("net", "Fishing net"), new("books", "Pile of books"), new("cage", "Bird cage"), new("swing", "Swing"),
        new("stall", "Shop stall"), new("gate", "Gate"), new("gold", "Pile of gold coins"), new("umbrella", "Umbrella"),
        new("canal", "Village canal (khal)"), new("ghat", "Ghat – old steps down to the water"),
        new("palanquin", "Palanquin (palki / doli)"),
        new("train", "Steam train (engine, tender, coach)"), new("searchlight", "Searchlight on a tripod"),
        new("shelves", "Shop shelves (jars, tins, cloth)"), new("bookshelf", "Bookshelf / bookcase (rows of books)"), new("counter", "Shop counter (scales, cash box)"),
        new("hospitalbed", "Hospital bed with drip stand"),
        // 🔨 things people make and work with (2026-11-21: "কাঠের গাড়ি", হাতুড়ি, পেরেক, সুতো, পেন্সিল were not drawn at all)
        new("toycart", "Wooden toy cart on a string"), new("hammer", "Hammer and nails"), new("wood", "Planks of wood with a saw"),
        new("wheel", "Wooden wheel"), new("pencil", "Pencil"), new("thread", "Reel of thread"),
    };

    public static readonly Opt[] PropPositions =
    {
        new("auto", "Auto"), new("left", "Left"), new("right", "Right"), new("center", "Behind the middle"),
        new("front", "Front"), new("back", "Back"), new("far", "Far away"),
    };

    // ------------------------------------------------------------------ character builder
    public static readonly Opt[] PeopleBases =
    {
        new("baby", "Baby (6–12 months)"), new("toddler", "Toddler (2–4 years)"),
        new("boy", "Boy (6–10 years)"), new("girl", "Girl (6–10 years)"),
        new("teenboy", "Teenage boy (13–17)"), new("teengirl", "Teenage girl (13–17)"),
        new("man", "Man"), new("woman", "Woman"),
        new("oldman", "Old man"), new("oldwoman", "Old woman"), new("fatman", "Round man (pot belly)"),
        new("fatwoman", "Round woman"), new("tallman", "Tall thin man"), new("monkey", "Monkey"),
        new("ghost", "Ghost (bhoot)"),
    };

    public static readonly Opt[] AnimalBases =
    {
        new("dog", "Dog"), new("cat", "Cat"), new("cow", "Cow"), new("goat", "Goat"), new("tiger", "Tiger"),
        new("lion", "Lion"), new("elephant", "Elephant"), new("horse", "Horse"), new("deer", "Deer"),
        new("rabbit", "Rabbit"), new("fox", "Fox"), new("jackal", "Jackal"), new("bear", "Bear"),
        new("crocodile", "Crocodile"), new("snake", "Snake (cobra)"), new("buffalo", "Buffalo"), new("sheep", "Sheep"),
        new("pig", "Pig"), new("wolf", "Wolf"), new("camel", "Camel"),
        // 🐟 the fishes of river and pond (Renderer2D/fish2d.py, 2026-11-23): shown in the water of the place
        new("fish", "Fish (machh)"), new("rohu", "Rohu fish (rui)"), new("catla", "Catla fish (katla)"),
        new("hilsa", "Hilsa fish (ilish)"), new("punti", "Punti fish (small barb)"),
    };

    public static readonly Opt[] BirdBases =
    {
        new("crow", "Crow"), new("parrot", "Parrot"), new("sparrow", "Sparrow"), new("peacock", "Peacock"),
        new("owl", "Owl"), new("hen", "Hen"), new("duck", "Duck"), new("eagle", "Eagle"), new("pigeon", "Pigeon"),
        new("kingfisher", "Kingfisher"), new("crane", "Crane / stork (bok)"), new("vulture", "Vulture"), new("myna", "Myna"),
    };

    public static readonly Opt[] Outfits =
    {
        new("kurta", "Kurta pajama"), new("dhoti", "Dhoti + vest"), new("shirt", "Shirt & trousers"),
        new("shorts", "Shirt & shorts"), new("uniform", "School uniform"), new("saree", "Saree"),
        new("salwar", "Salwar kameez"), new("frock", "Frock"), new("royal", "Royal robe"), new("lungi", "Lungi + vest"),
        new("robe", "Sadhu robe"), new("loincloth", "Cloth wrap"),
        new("vest", "Vest over T-shirt (top = vest, accent = T-shirt)"),
        // India around 1960 (drawn their own way by the 2D types; the 3D types use the nearest garment)
        new("rags", "Beggar's rags (patched, faded)"), new("ghagra", "Ghagra-choli (girl / young woman)"),
        new("plainsaree", "Plain cotton saree (everyday / widow)"),
        new("none", "Nothing (animal-like)"),
    };

    public static readonly Opt[] Hairs =
    {
        new("short", "Short"), new("bald", "Bald"), new("tiki", "Bald with tiki"), new("bun", "Bun"),
        new("pigtails", "Pigtails"), new("braid", "Long braid"), new("long", "Long open"), new("curly", "Curly"),
        new("spiky", "Spiky"), new("none", "None"),
    };

    public static readonly Opt[] Extras =
    {
        new("mustache", "Mustache"), new("beard", "Beard"), new("longbeard", "Long beard"), new("glasses", "Glasses"),
        new("turban", "Turban / pagri"), new("crown", "Crown"), new("cap", "Cap"), new("tilak", "Tilak"),
        new("bindi", "Bindi"), new("earrings", "Earrings"), new("necklace", "Necklace"), new("gamchha", "Gamchha (scarf)"),
        new("shawl", "Shawl"), new("janeu", "Sacred thread"), new("stick", "Walking stick"), new("sword", "Sword"),
        new("flute", "Flute"), new("bag", "Bag"), new("pot", "Pot on head"), new("flower", "Flower in hair"),
        new("horns", "Horns (demon)"), new("float", "Floats in the air (ghost)"),
        // 👻 which ghost a "ghost" character is (Renderer2D/animals2d.py): none of them = the skeletal bhoot
        new("shadow", "Ghost: dark shadow, no face, burning eyes"), new("wraith", "Ghost: tall thin wraith, over-long arms"),
        new("veiled", "Ghost: hair hides the face like a veil"),
        new("oar", "Oar (boatman)"), new("bandana", "Cloth over the face (dacoit)"), new("gun", "Old gun (dacoit)"),
        new("steering", "Steering wheel (driver)"),
        new("handbag", "Bag in the hand"), new("handi", "Clay pot in the hand"), new("torch", "Torch in the hand (lights the way at night)"),
        new("lantern", "Lantern in the hand"),
    };

    /// <summary>Cartoon types (how everything is drawn).</summary>
    public static readonly Opt[] Styles =
    {
        new("realistic", "Realistic people – real-looking humans that walk, gesture and talk like real people (Blender + MPFB, slowest)"),
        new("bangla2d", "Bengali 2D story cartoon – drawn characters like the YouTube story channels (no Blender needed)"),
        new("folktale2d", "Bright 2D folk tale – the same drawn characters with vivid sky, lush green fields and bright colours (no Blender needed)"),
        new("comic2d", "2D comic caricature – big heads, big noses, big round eyes, thick ink lines, bright colours (no Blender needed)"),
        new("toon", "2D TV cartoon – flat colours with outlines"),
        new("soft3d", "3D animated movie – realistic light & soft shadows"),
        new("comic", "Comic / anime – bold lines, bright colours"),
        new("storybook", "Storybook – soft pastel picture book"),
        new("clay", "Clay animation – claymation look"),
    };

    public static readonly Opt[] Proportions =
    {
        new("cartoon", "Cartoon (big head)"),
        new("realistic", "Realistic (normal head)"),
    };

    /// <summary>The character's usual face (realistic people keep it while standing / listening).</summary>
    public static readonly Opt[] Moods =
    {
        new("", "Normal"), new("happy", "Happy / smiling"), new("sad", "Sad"), new("angry", "Angry"),
        new("serious", "Serious"), new("scared", "Scared / worried"),
    };

    public static readonly string[] Qualities = { "draft", "hd", "fullhd", "cinema", "uhd" };
    public static readonly string[] Aspects = { "landscape", "portrait", "square" };
    public static readonly int[] FrameRates = { 24, 25, 30, 60 };
    public static readonly string[] Codecs = { "h264", "h265" };
    public static readonly string[] AnimationSteps = { "auto", "ones", "twos" };
    public static readonly string[] OnOffAuto = { "auto", "on", "off" };
    public static readonly string[] LogoCorners = { "auto", "top-left", "top-right", "bottom-left", "bottom-right", "off" };

    /// <summary>🎞 The frame rate of the reference videos of each 2D type (measured): the night stories (reference,
    /// reference1) are 30 fps, the bright folk tales (reference3, reference5) and the comic king's-court cartoons
    /// (reference4, reference6) 25 fps. Other types: 24.</summary>
    public static int ReferenceFps(string style) => style switch
    {
        "bangla2d" => 30,
        "folktale2d" or "comic2d" => 25,
        _ => 24,
    };

    /// <summary>🎞 The frame rate of a new video from what the page (or an API caller) sent: one of
    /// <see cref="FrameRates"/> when it names one; "auto", "0", nothing at all or anything else = the frame rate of the
    /// reference videos of the chosen type (<see cref="ReferenceFps"/>: 30 for the night story, 25 folk tale / comic).
    /// (Before 2026-11-29 a request without "fps" fell back to 24 whatever the type.)</summary>
    public static int ResolveFps(string? asked, string style) =>
        int.TryParse((asked ?? "").Trim(), out var f) && FrameRates.Contains(f) ? f : ReferenceFps(style);

    /// <summary>"twos" when the characters of this type get a new drawing every 2nd frame (reference4 / reference6:
    /// 5-12 new drawings a second), else "ones".</summary>
    public static string ReferenceStep(string style) => style == "comic2d" ? "twos" : "ones";

    public static bool Has(Opt[] list, string id) => list.Any(o => o.Id == id);

    public static bool IsAnimal(string b) => Has(AnimalBases, b) || Has(BirdBases, b);
    public static bool IsBase(string b) => Has(PeopleBases, b) || IsAnimal(b);

    /// <summary>Default voice for a body type.</summary>
    public static string VoiceForBase(string b) => b switch
    {
        "boy" or "toddler" or "monkey" or "rabbit" or "sparrow" or "cat" or "teenboy" or "myna" or "pig" => "boy",
        "girl" or "baby" or "parrot" or "hen" or "duck" or "deer" or "teengirl" or "pigeon" or "kingfisher" or "sheep" => "girl",
        "woman" or "fatwoman" or "peacock" or "cow" or "goat" or "crane" => "female",
        "oldman" or "elephant" or "owl" or "bear" or "vulture" or "camel" or "buffalo" => "oldman",
        "oldwoman" => "oldwoman",
        _ => "male",
    };

    /// <summary>Old character type → voice (kept for [character=boy] style scripts).</summary>
    public static string VoiceForCharacter(string character) => character switch
    {
        "boy" => "boy",
        "girl" => "girl",
        "man" => "male",
        "woman" => "female",
        "grandfather" => "oldman",
        "grandmother" => "oldwoman",
        _ => "female",
    };

    /// <summary>(width, height, fps, eeveeSamples, cyclesSamples) with the frame rate asked for (24 when not one of
    /// <see cref="FrameRates"/>)</summary>
    public static (int W, int H, int Fps, int Eevee, int Cycles) Render(string quality, string aspect, int fps)
    {
        var r = Render(quality, aspect);
        return (r.W, r.H, FrameRates.Contains(fps) ? fps : 24, r.Eevee, r.Cycles);
    }

    /// <summary>(width, height, fps, eeveeSamples, cyclesSamples)</summary>
    public static (int W, int H, int Fps, int Eevee, int Cycles) Render(string quality, string aspect)
    {
        var (w, h, fps, ee, cy) = quality switch
        {
            "draft" => (854, 480, 24, 16, 12),
            "hd" => (1280, 720, 24, 32, 24),
            "uhd" => (3840, 2160, 24, 64, 48),   // 4K (YouTube). Very slow to render – about 4× Full HD.
            // 🌟 Cinema: Full HD with motion blur, more light passes / samples and a film finish – about 2× Full HD
            "cinema" => (1920, 1080, 24, 96, 64),
            _ => (1920, 1080, 24, 48, 32),   // Full HD is the default
        };
        return aspect switch
        {
            "portrait" => (h, w, fps, ee, cy),
            "square" => (h, h, fps, ee, cy),
            _ => (w, h, fps, ee, cy),
        };
    }
}
