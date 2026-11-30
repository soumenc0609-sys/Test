using System.Globalization;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;
using AnimatedVideoStudio.Models;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// The character library: built-in characters + characters you create, saved in App_Data/characters.json.
/// A character keeps its look and voice in every video. Scripts refer to characters by name ("Raju: …").
/// </summary>
public sealed class CharacterStore
{
    private static readonly JsonSerializerOptions Json = new() { WriteIndented = true, PropertyNamingPolicy = JsonNamingPolicy.CamelCase };
    private readonly object _lock = new();
    private readonly string _file;
    private readonly string _previewDir;
    private readonly ILogger<CharacterStore> _log;
    private Dictionary<string, CharacterProfile> _user = new(StringComparer.OrdinalIgnoreCase);

    public string PreviewDir => _previewDir;
    public string PhotoDir { get; }
    public string ModelDir { get; }
    public const long MaxModelBytes = 150L * 1024 * 1024;

    public CharacterStore(StudioPaths paths, ILogger<CharacterStore> log)
    {
        _log = log;
        var data = Path.GetDirectoryName(paths.OutputDir) ?? paths.OutputDir;
        _file = Path.Combine(data, "characters.json");
        _previewDir = Path.Combine(data, "previews");
        Directory.CreateDirectory(_previewDir);
        PhotoDir = Path.Combine(data, "charphotos");
        Directory.CreateDirectory(PhotoDir);
        ModelDir = Path.Combine(data, "charmodels");
        Directory.CreateDirectory(ModelDir);
        LoadHidden();
        Load();
    }

    // ------------------------------------------------------------------ built-in characters
    private static CharacterProfile P(string id, string name, string b, string skin, string top, string bottom, string accent,
        string hairColor, string outfit, string hair, string extras, string desc, string voice = "auto", int pitch = 0, int rate = 0,
        double size = 1.0) => new()
    {
        Id = id, Name = name, Base = b, Skin = skin, Top = top, Bottom = bottom, Accent = accent, HairColor = hairColor,
        Outfit = outfit, Hair = hair, Extras = extras.Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries).ToList(),
        Description = desc, Voice = voice == "auto" ? Catalog.VoiceForBase(b) : voice, Pitch = pitch, Rate = rate, Size = size,
        Builtin = true,
    };

    private static CharacterProfile A(string id, string name, string b, string desc, string color = "", string accent = "",
        int pitch = 0, double size = 1.0, string voice = "auto") => new()
    {
        Id = id, Name = name, Base = b, Top = color, Accent = accent, Description = desc, Size = size,
        Voice = voice == "auto" ? Catalog.VoiceForBase(b) : voice, Pitch = pitch, Builtin = true,
    };

    private const string Brown = "#c98a55", Wheat = "#d9a066", Dark = "#9a6236", Black = "#15100d", Grey = "#e6e3dc";

    public static readonly IReadOnlyList<CharacterProfile> Builtins = new List<CharacterProfile>
    {
        // people
        P("raju", "Raju", "boy", Brown, "#3a8ee6", "#2b3a55", "#f2c14e", Black, "shorts", "short", "", "Curious village boy", pitch: 4),
        P("tuni", "Tuni", "girl", Wheat, "#f25c8a", "#f25c8a", "#ffd23f", Black, "frock", "pigtails", "flower", "Cheerful little girl"),
        P("baba", "Baba", "man", Brown, "#f29f3d", "#f4f1e8", "#c0392b", Black, "kurta", "short", "mustache", "Father in kurta pajama"),
        P("maa", "Maa", "woman", Wheat, "#2a7fbf", "#e84a5f", "#f6c343", Black, "saree", "bun", "bindi,earrings", "Mother in a saree"),
        P("dadu", "Dadu", "oldman", Brown, "#f4f1e8", "#f4f1e8", "#8e6b3e", Grey, "dhoti", "bald", "glasses,mustache,stick,shawl",
            "Grandfather with glasses and stick", pitch: -4),
        P("thakuma", "Thakuma", "oldwoman", Wheat, "#fbf8f0", "#fbf8f0", "#d0312d", Grey, "saree", "bun", "glasses",
            "Grandmother storyteller in a white saree with red border"),
        P("bholu", "Bholu", "fatman", Brown, "#f2c14e", "#f7f3e8", "#d6402f", Black, "dhoti", "tiki", "gamchha,tilak",
            "Clever round village jester", pitch: 6, rate: 4),
        P("raja", "Raja Mahendra", "fatman", Wheat, "#8e2a8a", "#f2e6c8", "#e2b23a", Black, "royal", "short", "crown,mustache,necklace",
            "The king", pitch: -10, rate: -6),
        P("rani", "Rani", "woman", Wheat, "#b0103a", "#b0103a", "#f2c14e", Black, "saree", "long", "crown,necklace,earrings,bindi",
            "The queen"),
        P("mantri", "Mantri", "tallman", Brown, "#2e6b4f", "#f4f1e8", "#f2c14e", Black, "kurta", "short", "turban,beard",
            "Sly minister with turban", pitch: 10, rate: -4),
        P("sipahi", "Sipahi", "man", Dark, "#c0392b", "#f4f1e8", "#f2c14e", Black, "kurta", "short", "turban,mustache,sword",
            "Palace guard", pitch: -14),
        P("sadhu", "Sadhu Baba", "oldman", Brown, "#f0832b", "#f0832b", "#f2c14e", Grey, "robe", "tiki", "longbeard,tilak,stick",
            "Wise holy man", pitch: -8, rate: -8),
        P("chor", "Chor", "tallman", Dark, "#3b3b4f", "#3b3b4f", "#e74c3c", Black, "shirt", "spiky", "cap,bag", "Sneaky thief",
            pitch: 14, rate: 8),
        P("masterji", "Masterji", "man", Wheat, "#f4f1e8", "#5d6d7e", "#2c3e50", Black, "shirt", "short", "glasses,mustache",
            "School teacher"),
        P("moni", "Moni", "girl", Brown, "#f4f1e8", "#2a5caa", "#2a5caa", Black, "uniform", "braid", "", "School girl", pitch: 6),
        P("gopi", "Gopi", "boy", Dark, "#f4f1e8", "#f4f1e8", "#e74c3c", Black, "dhoti", "curly", "gamchha,flute", "Cow-herd boy with flute",
            pitch: -2),
        P("rakshas", "Rakshas", "fatman", "#5b8c5a", "#6a1b1b", "#3b1d1d", "#f2c14e", Black, "loincloth", "spiky", "horns,necklace",
            "Funny demon", pitch: -30, rate: -10, size: 1.2),
        P("petni", "Petni", "woman", "#c9d3cc", "#f4f4f0", "#f4f4f0", "#e8e8e0", "#0d0b0a", "saree", "long", "float",
            "Ghost woman in a white saree, floating", "female", -14, -10),
        P("brahmodoitto", "Brahmodoitto", "oldman", "#c4cdd0", "#f4f4f0", "#f4f4f0", "#e0d8c0", "#e6e3dc", "dhoti", "tiki",
            "janeu,float,tilak", "Old brahmin ghost of the bel tree", "oldman", -20, -12),
        P("bandar", "Bandar", "monkey", "#8a5a33", "", "", "#f2c14e", "#5a3a20", "none", "none", "", "Naughty monkey", "boy", 20, 10),
        // 👻 the ghost of a story is a ghost in a person's shape, like Petni: a pale, see-through, glowing figure with
        // long loose hair that hovers and glides - not the sheet / death's-head body ("very basic", the user, 19 Nov
        // 2026: never to be used in a story again). The old body stays in the renderer only for videos made before.
        P("bhoot", "Bhoot", "tallman", "#8ea69c", "#55595c", "#55595c", "#7a1f1f", "#0d0b0a", "lungi", "long", "float",
            "Ghost of a man: pale, long loose hair, white clothes, floating", "male", -25, -8, 1.08),
        // more ages
        P("khoka", "Khoka", "baby", Wheat, "#fff3c4", "#fff3c4", "#f2a7b3", Black, "shorts", "short", "", "Baby (about 8 months)",
            pitch: 30, rate: -10),
        P("bubai", "Bubai", "toddler", Brown, "#7fc8f8", "#f4f1e8", "#ffd23f", Black, "shorts", "curly", "", "Toddler, 3 years old",
            pitch: 20),
        P("rohan", "Rohan", "teenboy", Brown, "#2e86de", "#34495e", "#f2c14e", Black, "shirt", "spiky", "", "Teenage boy, 16"),
        P("priya", "Priya", "teengirl", Wheat, "#e84393", "#f8f1ff", "#ffd23f", Black, "salwar", "braid", "earrings",
            "Teenage girl, 15"),
        // a comedy duo (original characters): the round, food-loving hero and his thin, quick-thinking friend
        P("laddu", "Laddu", "fatman", Wheat, "#2fa85a", "#7a4a2a", "#e63946", Black, "kurta", "curly", "gamchha,mustache",
            "Round, jolly and always hungry – would do anything for a plate of jalebi. Comedy duo with Tinku.", pitch: -4, rate: -2,
            size: 1.05),
        P("tinku", "Tinku", "tallman", Brown, "#7b4fc9", "#2b2d42", "#f2c14e", Black, "shirt", "spiky", "mustache",
            "Thin, quick-thinking and full of plans (that go wrong). Comedy duo with Laddu.", pitch: 8, rate: 6),
        // more roles
        P("purohit", "Purohit Moshai", "man", Wheat, "#f8f1dd", "#f8f1dd", "#e67e22", Black, "dhoti", "tiki", "janeu,tilak,shawl",
            "Brahman priest in dhoti with the sacred thread", pitch: -4, rate: -4),
        P("gunda", "Gunda", "fatman", Dark, "#2d3436", "#636e72", "#d63031", Black, "shirt", "short", "mustache,bandana",
            "Rowdy goon of the market", pitch: -12),
        P("dakat", "Dakat Sardar", "man", Dark, "#1e272e", "#1e272e", "#c0392b", Black, "dhoti", "long", "turban,mustache,gun,bandana",
            "Dacoit chief (lootera) of the forest", pitch: -18, rate: -4),
        P("majhi", "Majhi", "man", Dark, "#f4f1e8", "#2d6a8f", "#e1b12c", Black, "lungi", "short", "gamchha,oar",
            "Boatman with his oar", pitch: -6),
        P("captain", "Captain", "man", Wheat, "#f5f6fa", "#f5f6fa", "#1e3799", Black, "uniform", "short", "cap,mustache",
            "Ship captain in white uniform", pitch: -8),
        P("driver", "Driver", "man", Brown, "#74b9ff", "#2d3436", "#2d3436", Black, "shirt", "short", "cap,steering",
            "Car / bus driver"),
        // more animals and birds
        A("saap", "Kala Saap", "snake", "Hissing black cobra", "#1e272e", "#c8b77a", pitch: 15, voice: "male"),
        A("mohish", "Mohish", "buffalo", "Big black buffalo", pitch: -20),
        A("bhera", "Bhera", "sheep", "Woolly sheep", pitch: 18),
        A("shuor", "Shuor", "pig", "Pink pig", pitch: 10),
        A("nekre", "Nekre", "wolf", "Grey wolf", pitch: -10, voice: "male"),
        A("ut", "Ut", "camel", "Desert camel", pitch: -12),
        A("eagle", "Garud", "eagle", "Mighty eagle", pitch: -6, voice: "male"),
        A("payra", "Payra", "pigeon", "Grey pigeon", pitch: 15),
        A("machranga", "Machranga", "kingfisher", "Blue kingfisher", pitch: 25),
        A("bok", "Bok", "crane", "White crane of the pond", pitch: 5, voice: "female"),
        A("shokun", "Shokun", "vulture", "Old vulture", pitch: -14),
        A("shalik", "Shalik", "myna", "Chatty myna bird", pitch: 22),
        // 🐟 fishes (2026-11-23)
        A("machh", "Machh", "fish", "River fish", pitch: 20),
        A("rui", "Rui", "rohu", "Rohu, the big river carp", pitch: 8),
        A("katla", "Katla", "catla", "Catla, the big-headed carp", pitch: -4),
        A("ilish", "Ilish", "hilsa", "Silver hilsa of the Padma", pitch: 14),
        A("punti", "Punti", "punti", "Little punti fish of the pond", pitch: 28),
        // animals
        A("kalu", "Kalu", "dog", "Loyal brown dog", pitch: 10),
        A("mini", "Mini", "cat", "Orange cat", pitch: 20),
        A("gauri", "Gauri", "cow", "Gentle white cow"),
        A("bakri", "Bakri", "goat", "Little goat", pitch: 15),
        A("bagha", "Bagha", "tiger", "Big tiger of the jungle", pitch: -20),
        A("sher", "Sher Singh", "lion", "King of the jungle", pitch: -25),
        A("hathi", "Hathi Dada", "elephant", "Wise old elephant", pitch: -15),
        A("ghoda", "Ghoda", "horse", "Brown horse"),
        A("harin", "Harin", "deer", "Spotted deer"),
        A("khargosh", "Khargosh", "rabbit", "Fast rabbit", pitch: 15),
        A("lomri", "Lomri", "fox", "Clever fox", pitch: 8),
        A("shiyal", "Shiyal Pandit", "jackal", "Cunning jackal of the folk tales", pitch: 12, voice: "male"),
        A("bhalu", "Bhalu", "bear", "Sleepy bear", pitch: -10),
        A("kumir", "Kumir", "crocodile", "Greedy river crocodile", pitch: -18, voice: "male"),
        // birds
        A("kaka", "Kaka", "crow", "Clever crow", pitch: 18, voice: "male"),
        A("mitthu", "Mitthu", "parrot", "Talking parrot", pitch: 25),
        A("chiri", "Chiri", "sparrow", "Little sparrow", pitch: 30),
        A("mor", "Mor", "peacock", "Proud peacock"),
        A("pencha", "Pencha", "owl", "Wise owl", pitch: -6),
        A("murgi", "Murgi", "hen", "Busy hen", pitch: 10),
        A("hans", "Hans", "duck", "White duck", pitch: 12),
    };

    /// <summary>Old type ids, English/Hindi/Bengali words → built-in character id.</summary>
    private static readonly Dictionary<string, string> Aliases = new(StringComparer.OrdinalIgnoreCase)
    {
        ["boy"] = "raju", ["girl"] = "tuni", ["man"] = "baba", ["woman"] = "maa", ["grandfather"] = "dadu",
        ["grandmother"] = "thakuma", ["king"] = "raja", ["queen"] = "rani", ["minister"] = "mantri", ["guard"] = "sipahi",
        ["soldier"] = "sipahi", ["sage"] = "sadhu", ["thief"] = "chor", ["teacher"] = "masterji", ["jester"] = "bholu",
        ["demon"] = "rakshas", ["monkey"] = "bandar", ["dog"] = "kalu", ["cat"] = "mini", ["cow"] = "gauri", ["goat"] = "bakri",
        ["tiger"] = "bagha", ["lion"] = "sher", ["elephant"] = "hathi", ["horse"] = "ghoda", ["deer"] = "harin",
        ["rabbit"] = "khargosh", ["fox"] = "lomri", ["jackal"] = "shiyal", ["bear"] = "bhalu", ["crocodile"] = "kumir",
        ["crow"] = "kaka", ["parrot"] = "mitthu", ["sparrow"] = "chiri", ["peacock"] = "mor", ["owl"] = "pencha",
        ["hen"] = "murgi", ["duck"] = "hans", ["ghost"] = "bhoot", ["bhoot"] = "bhoot", ["भूत"] = "bhoot", ["ভূত"] = "bhoot",
        ["petni"] = "petni", ["पेत्नी"] = "petni", ["পেত্নী"] = "petni", ["ব্রহ্মদৈত্য"] = "brahmodoitto",
        // Hindi / Bengali words written in English letters (as people type them in a script)
        ["bagh"] = "bagha", ["baagh"] = "bagha", ["haathi"] = "hathi", ["hati"] = "hathi", ["ghora"] = "ghoda",
        ["singh"] = "sher", ["simha"] = "sher", ["bandor"] = "bandar", ["kutta"] = "kalu", ["kukur"] = "kalu",
        ["billi"] = "mini", ["biral"] = "mini", ["gai"] = "gauri", ["goru"] = "gauri", ["chagol"] = "bakri",
        ["bhaluk"] = "bhalu", ["shiyal"] = "shiyal", ["siyar"] = "shiyal", ["kumir"] = "kumir", ["magarmach"] = "kumir",
        ["kauwa"] = "kaka", ["kak"] = "kaka", ["tota"] = "mitthu", ["tiya"] = "mitthu", ["ullu"] = "pencha", ["pecha"] = "pencha",
        ["murga"] = "murgi", ["batakh"] = "hans", ["haans"] = "hans", ["sanp"] = "saap", ["saanp"] = "saap", ["shap"] = "saap",
        ["bhains"] = "mohish", ["mosh"] = "mohish", ["daku"] = "dakat", ["dakait"] = "dakat", ["dakat"] = "dakat",
        ["rakshasa"] = "rakshas", ["mantriji"] = "mantri", ["raja ji"] = "raja", ["maharaja"] = "raja", ["maharani"] = "rani",
        // Hindi
        ["राजा"] = "raja", ["रानी"] = "rani", ["मंत्री"] = "mantri", ["सिपाही"] = "sipahi", ["साधु"] = "sadhu", ["चोर"] = "chor",
        ["राक्षस"] = "rakshas", ["बंदर"] = "bandar", ["कुत्ता"] = "kalu", ["बिल्ली"] = "mini", ["गाय"] = "gauri", ["बकरी"] = "bakri",
        ["शेर"] = "sher", ["बाघ"] = "bagha", ["हाथी"] = "hathi", ["घोड़ा"] = "ghoda", ["हिरण"] = "harin", ["खरगोश"] = "khargosh",
        ["लोमड़ी"] = "lomri", ["सियार"] = "shiyal", ["भालू"] = "bhalu", ["मगरमच्छ"] = "kumir", ["कौआ"] = "kaka", ["तोता"] = "mitthu",
        ["चिड़िया"] = "chiri", ["मोर"] = "mor", ["उल्लू"] = "pencha", ["मुर्गी"] = "murgi", ["बत्तख"] = "hans",
        ["दादाजी"] = "dadu", ["दादा"] = "dadu", ["दादी"] = "thakuma", ["माँ"] = "maa", ["पापा"] = "baba", ["पिताजी"] = "baba",
        // Bengali
        ["রাজা"] = "raja", ["রানী"] = "rani", ["রাণী"] = "rani", ["মন্ত্রী"] = "mantri", ["সেপাই"] = "sipahi", ["সাধু"] = "sadhu",
        ["চোর"] = "chor", ["রাক্ষস"] = "rakshas", ["বাঁদর"] = "bandar", ["কুকুর"] = "kalu", ["বিড়াল"] = "mini", ["গরু"] = "gauri",
        ["ছাগল"] = "bakri", ["বাঘ"] = "bagha", ["সিংহ"] = "sher", ["হাতি"] = "hathi", ["ঘোড়া"] = "ghoda", ["হরিণ"] = "harin",
        ["খরগোশ"] = "khargosh", ["শিয়াল"] = "shiyal", ["ভালুক"] = "bhalu", ["কুমির"] = "kumir", ["কাক"] = "kaka", ["টিয়া"] = "mitthu",
        ["চড়ুই"] = "chiri", ["ময়ূর"] = "mor", ["পেঁচা"] = "pencha", ["মুরগি"] = "murgi", ["হাঁস"] = "hans",
        ["দাদু"] = "dadu", ["ঠাকুমা"] = "thakuma", ["ঠাকুরমা"] = "thakuma", ["মা"] = "maa", ["বাবা"] = "baba",
        // new ages, roles, animals and birds (English / Hindi / Bengali)
        ["baby"] = "khoka", ["infant"] = "khoka", ["बच्चा"] = "khoka", ["শিশু"] = "khoka", ["খোকা"] = "khoka", ["toddler"] = "bubai",
        ["teenager"] = "rohan", ["teen boy"] = "rohan", ["teen girl"] = "priya", ["किशोर"] = "rohan", ["কিশোর"] = "rohan",
        ["কিশোরী"] = "priya", ["किशोरी"] = "priya",
        ["brahman"] = "purohit", ["brahmin"] = "purohit", ["priest"] = "purohit", ["pandit"] = "purohit", ["purohit"] = "purohit",
        ["पंडित"] = "purohit", ["पुजारी"] = "purohit", ["ব্রাহ্মণ"] = "purohit", ["পুরোহিত"] = "purohit", ["ঠাকুরমশাই"] = "purohit",
        ["rowdy"] = "gunda", ["goon"] = "gunda", ["gunda"] = "gunda", ["गुंडा"] = "gunda", ["গুন্ডা"] = "gunda", ["মস্তান"] = "gunda",
        ["dacoit"] = "dakat", ["bandit"] = "dakat", ["lootera"] = "dakat", ["robber"] = "dakat", ["डाकू"] = "dakat",
        ["लुटेरा"] = "dakat", ["ডাকাত"] = "dakat", ["ডাকু"] = "dakat",
        ["boatman"] = "majhi", ["majhi"] = "majhi", ["मांझी"] = "majhi", ["नाविक"] = "majhi", ["মাঝি"] = "majhi",
        ["captain"] = "captain", ["ship captain"] = "captain", ["कप्तान"] = "captain", ["ক্যাপ্টেন"] = "captain", ["সারেং"] = "captain",
        ["driver"] = "driver", ["car driver"] = "driver", ["ड्राइवर"] = "driver", ["চালক"] = "driver", ["ড্রাইভার"] = "driver",
        ["snake"] = "saap", ["cobra"] = "saap", ["साँप"] = "saap", ["सांप"] = "saap", ["সাপ"] = "saap", ["গোখরো"] = "saap",
        ["buffalo"] = "mohish", ["भैंस"] = "mohish", ["মোষ"] = "mohish", ["sheep"] = "bhera", ["भेड़"] = "bhera", ["ভেড়া"] = "bhera",
        ["pig"] = "shuor", ["सूअर"] = "shuor", ["শুয়োর"] = "shuor", ["wolf"] = "nekre", ["भेड़िया"] = "nekre", ["নেকড়ে"] = "nekre",
        ["camel"] = "ut", ["ऊँट"] = "ut", ["উট"] = "ut",
        ["eagle"] = "eagle", ["बाज"] = "eagle", ["ঈগল"] = "eagle", ["pigeon"] = "payra", ["कबूतर"] = "payra", ["পায়রা"] = "payra",
        ["kingfisher"] = "machranga", ["মাছরাঙা"] = "machranga", ["crane"] = "bok", ["stork"] = "bok", ["बगुला"] = "bok",
        ["বক"] = "bok", ["vulture"] = "shokun", ["गिद्ध"] = "shokun", ["শকুন"] = "shokun", ["myna"] = "shalik", ["मैना"] = "shalik",
        ["শালিক"] = "shalik",
        ["fish"] = "machh", ["মাছ"] = "machh", ["मछली"] = "machh", ["rohu"] = "rui", ["rui"] = "rui", ["রুই"] = "rui", ["रोहू"] = "rui",
        ["catla"] = "katla", ["katla"] = "katla", ["কাতলা"] = "katla", ["hilsa"] = "ilish", ["ilish"] = "ilish", ["ইলিশ"] = "ilish",
        ["हिलसा"] = "ilish", ["punti"] = "punti", ["পুঁটি"] = "punti",
    };

    // ------------------------------------------------------------------ queries
    public IReadOnlyList<CharacterProfile> All()
    {
        lock (_lock)
        {
            var list = new List<CharacterProfile>();
            foreach (var b in Builtins)
            {
                if (_hidden.Contains(b.Id) && !_user.ContainsKey(b.Id)) continue;     // 🗑 removed from the gallery
                var c = _user.TryGetValue(b.Id, out var over) ? over.Clone() : b.Clone();
                c.Builtin = true;
                c.Modified = over is not null;
                list.Add(c);
            }
            list.AddRange(_user.Values.Where(u => !Builtins.Any(b => b.Id.Equals(u.Id, StringComparison.OrdinalIgnoreCase)))
                .OrderBy(u => u.Name, StringComparer.CurrentCultureIgnoreCase).Select(u => u.Clone()));
            foreach (var c in list)
            {
                c.PreviewUrl = PreviewExists(c) ? PreviewUrlFor(c) : null;
                c.PhotoUrl = c.Photo.Length > 0 ? $"charphotos/{c.Photo}.png" : null;
                c.BodyUrl = HasBody(c.Photo) ? $"charphotos/{c.Photo}.body.png" : null;
            }
            return list;
        }
    }

    public CharacterProfile? Get(string id) =>
        All().FirstOrDefault(c => c.Id.Equals(id, StringComparison.OrdinalIgnoreCase));

    /// <summary>Finds a character by name, id, or a word like "king", "राजा", "দাদু", "boy".</summary>
    public CharacterProfile? Find(string nameOrId)
    {
        var key = Normalize(nameOrId);
        if (key.Length == 0) return null;
        var all = All();
        var hit = all.FirstOrDefault(c => Normalize(c.Name) == key) ?? all.FirstOrDefault(c => c.Id.Equals(key, StringComparison.OrdinalIgnoreCase));
        if (hit is not null) return hit;
        // "Raja" finds "Raja Mahendra", "Hathi" finds "Hathi Dada"
        hit = all.FirstOrDefault(c => Normalize(c.Name).Split(' ').Contains(key));
        if (hit is not null) return hit;
        if (Aliases.TryGetValue(key, out var id)) return all.FirstOrDefault(c => c.Id == id);
        var guess = KeywordDetector.Character(key);
        return guess is not null && Aliases.TryGetValue(guess, out id) ? all.FirstOrDefault(c => c.Id == id) : null;
    }

    public static string Normalize(string? s) => Regex.Replace((s ?? "").Trim().ToLowerInvariant(), @"\s+", " ");

    // ------------------------------------------------------------------ changes
    public CharacterProfile Save(CharacterProfile input)
    {
        var c = Sanitize(input);
        lock (_lock)
        {
            var all = All();
            if (string.IsNullOrEmpty(c.Id) || (!_user.ContainsKey(c.Id) && !Builtins.Any(b => b.Id == c.Id)))
                c.Id = NewId(c.Name, all);
            var clash = all.FirstOrDefault(o => !o.Id.Equals(c.Id, StringComparison.OrdinalIgnoreCase) && Normalize(o.Name) == Normalize(c.Name));
            if (clash is not null)
                throw new ArgumentException($"There is already a character called \"{clash.Name}\". Please choose another name.");
            c.Builtin = Builtins.Any(b => b.Id == c.Id);
            c.PreviewUrl = null;
            _user[c.Id] = c;
            Persist();
        }
        return Get(c.Id)!;
    }

    /// <summary>
    /// "↺ Undo" after a delete: puts the character back exactly as it was – with its OLD id (scenes, stories and
    /// looks refer to it) and its photos (a delete only removes the record, the photo files stay).
    /// </summary>
    public CharacterProfile Restore(CharacterProfile input)
    {
        var c = Sanitize(input);
        if (string.IsNullOrWhiteSpace(input.Id)) throw new ArgumentException("Nothing to restore.");
        c.Id = input.Id.Trim();
        lock (_lock)
        {
            var clash = All().FirstOrDefault(o => !o.Id.Equals(c.Id, StringComparison.OrdinalIgnoreCase) && Normalize(o.Name) == Normalize(c.Name));
            if (clash is not null)
                throw new ArgumentException($"There is now another character called \"{clash.Name}\" – rename it first, then undo.");
            c.Builtin = Builtins.Any(b => b.Id == c.Id);
            c.PreviewUrl = null;
            _user[c.Id] = c;
            Persist();
        }
        return Get(c.Id)!;
    }

    /// <summary>Deletes your character, or resets a built-in one to its original look.</summary>
    public bool Delete(string id)
    {
        lock (_lock)
        {
            if (_user.Remove(id))
            {
                Persist();
                return true;
            }
            // 🗑 a built-in character that was never changed: taken out of the gallery (hidden). It is not offered,
            // not found by name and not put into stories any more, until "bring back" in ⚙ Settings → Clean up.
            var b = Builtins.FirstOrDefault(x => x.Id.Equals(id, StringComparison.OrdinalIgnoreCase));
            if (b is null || !_hidden.Add(b.Id)) return false;
            PersistHidden();
            return true;
        }
    }

    // ---- built-in characters the user removed from the gallery (App_Data/hidden-characters.json)
    private readonly HashSet<string> _hidden = new(StringComparer.OrdinalIgnoreCase);
    private string HiddenFile => Path.Combine(Path.GetDirectoryName(_file)!, "hidden-characters.json");

    private void LoadHidden()
    {
        try
        {
            if (File.Exists(HiddenFile))
                foreach (var id in JsonSerializer.Deserialize<List<string>>(File.ReadAllText(HiddenFile)) ?? new()) _hidden.Add(id);
        }
        catch (Exception) { /* nothing hidden */ }
    }

    private void PersistHidden()
    {
        try { File.WriteAllText(HiddenFile, JsonSerializer.Serialize(_hidden.OrderBy(x => x).ToList())); }
        catch (IOException) { /* hidden for this run */ }
    }

    /// <summary>The built-in characters taken out of the gallery (names), for the "bring back" button.</summary>
    public IReadOnlyList<string> HiddenBuiltins()
    {
        lock (_lock) return Builtins.Where(b => _hidden.Contains(b.Id)).Select(b => b.Name).ToList();
    }

    public int BringBackBuiltins()
    {
        lock (_lock)
        {
            int n = _hidden.Count;
            _hidden.Clear();
            PersistHidden();
            return n;
        }
    }

    public static CharacterProfile Sanitize(CharacterProfile input)
    {
        var c = input.Clone();
        c.Name = Regex.Replace((c.Name ?? "").Trim(), @"[\[\]:,()=\r\n]", " ");
        c.Name = Regex.Replace(c.Name, @"\s+", " ").Trim();
        if (c.Name.Length == 0) throw new ArgumentException("Please give the character a name.");
        if (c.Name.Length > 40) c.Name = c.Name[..40];
        if (!Catalog.IsBase(c.Base)) c.Base = "boy";
        if (!Catalog.VoiceIds.Contains(c.Voice)) c.Voice = Catalog.VoiceForBase(c.Base);
        c.Pitch = Math.Clamp(c.Pitch, -40, 40);
        c.Rate = Math.Clamp(c.Rate, -30, 30);
        c.Size = Math.Round(Math.Clamp(double.IsFinite(c.Size) && c.Size > 0 ? c.Size : 1, 0.6, 1.5), 2);
        c.Skin = Color(c.Skin);
        c.Top = Color(c.Top);
        c.Bottom = Color(c.Bottom);
        c.Accent = Color(c.Accent);
        c.HairColor = Color(c.HairColor);
        c.Outfit = Catalog.Has(Catalog.Outfits, c.Outfit ?? "") ? c.Outfit! : "";
        c.Hair = Catalog.Has(Catalog.Hairs, c.Hair ?? "") ? c.Hair! : "";
        c.Extras = (c.Extras ?? new()).Where(e => Catalog.Has(Catalog.Extras, e)).Distinct().Take(12).ToList();
        c.Proportion = c.Proportion == "realistic" ? "realistic" : "cartoon";
        c.Photo = Regex.IsMatch(c.Photo ?? "", "^[a-f0-9]{16}$") ? c.Photo! : "";
        if (c.Photo.Length > 0 && Catalog.IsAnimal(c.Base)) c.Photo = "";
        if (c.Photo.Length == 0) c.BodyPhoto = false;
        c.Model = Regex.IsMatch(c.Model ?? "", @"^[a-f0-9]{16}\.(glb|gltf|fbx)$") ? c.Model! : "";
        c.Description = (c.Description ?? "").Trim();
        if (c.Description.Length > 400) c.Description = c.Description[..400];
        c.Mood = Catalog.Has(Catalog.Moods, c.Mood ?? "") ? c.Mood! : "";
        c.Id = Regex.Replace((c.Id ?? "").ToLowerInvariant(), "[^a-z0-9_-]", "");
        return c;
    }

    private static string Color(string? v) => v is not null && Regex.IsMatch(v, "^#[0-9a-fA-F]{6}$") ? v.ToLowerInvariant() : "";

    private static string NewId(string name, IReadOnlyList<CharacterProfile> all)
    {
        var ascii = new string(name.Normalize(NormalizationForm.FormD).Where(ch => ch < 128 && char.IsLetterOrDigit(ch)).ToArray()).ToLowerInvariant();
        if (ascii.Length < 2) ascii = "char";
        if (ascii.Length > 20) ascii = ascii[..20];
        var id = ascii;
        int i = 2;
        while (all.Any(c => c.Id.Equals(id, StringComparison.OrdinalIgnoreCase))) id = ascii + i++;
        return id;
    }

    // ------------------------------------------------------------------ previews (rendered pictures)
    /// <summary>A hash of everything that changes the look, so a picture is re-rendered only when needed.</summary>
    public static string LookHash(CharacterProfile c, string style = "toon")
    {
        var s = string.Join("|", c.Base, c.Skin, c.Top, c.Bottom, c.Accent, c.HairColor, c.Outfit, c.Hair,
            string.Join(",", c.Extras), c.Size.ToString(CultureInfo.InvariantCulture), c.Photo, c.Proportion, style, c.Mood,
            c.BodyPhoto ? "body" : "", c.Model, "v6");
        return Convert.ToHexString(SHA1.HashData(Encoding.UTF8.GetBytes(s)))[..16].ToLowerInvariant();
    }

    public string PreviewPath(CharacterProfile c, string style = "toon") => Path.Combine(_previewDir, LookHash(c, style) + ".png");
    public static string PreviewUrlFor(CharacterProfile c, string style = "toon") => $"previews/{LookHash(c, style)}.png";
    public bool PreviewExists(CharacterProfile c) => File.Exists(PreviewPath(c));

    /// <summary>Saves an uploaded face photo (PNG, made round by the page) and returns its id.</summary>
    public string SavePhoto(byte[] png)
    {
        bool isPng = png.Length > 8 && png[0] == 0x89 && png[1] == 0x50 && png[2] == 0x4E && png[3] == 0x47;
        if (!isPng) throw new ArgumentException("The photo must be a PNG made by the page's photo tool.");
        if (png.Length > 6 * 1024 * 1024) throw new ArgumentException("The photo is too big (max 6 MB).");
        var id = Convert.ToHexString(SHA1.HashData(png))[..16].ToLowerInvariant();
        var path = Path.Combine(PhotoDir, id + ".png");
        if (!File.Exists(path)) File.WriteAllBytes(path, png);
        return id;
    }

    /// <summary>
    /// Keeps what the photo analysis made for the realistic 3D head: a square face texture and the eye / mouth
    /// positions in it (next to the round face photo, same id).
    /// </summary>
    public void SaveFaceTexture(string id, byte[] png, string infoJson)
    {
        if (!Regex.IsMatch(id, "^[a-f0-9]{16}$")) throw new ArgumentException("Bad photo id.");
        File.WriteAllBytes(Path.Combine(PhotoDir, id + ".face.png"), png);
        File.WriteAllText(Path.Combine(PhotoDir, id + ".face.json"), infoJson);
    }

    /// <summary>The whole person cut out of a whole-body photo + the joint points (2D style animates the real person).</summary>
    public void SaveBody(string id, byte[] png, string infoJson, byte[]? torsoPng = null)
    {
        if (!Regex.IsMatch(id, "^[a-f0-9]{16}$")) throw new ArgumentException("Bad photo id.");
        File.WriteAllBytes(Path.Combine(PhotoDir, id + ".body.png"), png);
        File.WriteAllText(Path.Combine(PhotoDir, id + ".body.json"), infoJson);
        // the body with the photo's arms taken off: the 3D realistic type paints the 3D torso from it
        if (torsoPng != null) File.WriteAllBytes(Path.Combine(PhotoDir, id + ".body_torso.png"), torsoPng);
    }

    /// <summary>The cut-out puppet pieces (bp_*.png + bp.json) for the 3D cartoon types: saved as &lt;id&gt;.bp_*.png.</summary>
    public void SaveBodyParts(string id, IEnumerable<(string Name, byte[] Data)> files)
    {
        if (!Regex.IsMatch(id, "^[a-f0-9]{16}$")) throw new ArgumentException("Bad photo id.");
        foreach (var (name, data) in files)
        {
            if (!Regex.IsMatch(name, @"^bp(_[a-zA-Z]+)?\.(png|json)$")) continue;
            File.WriteAllBytes(Path.Combine(PhotoDir, id + "." + name), data);
        }
    }

    /// <summary>Saves an uploaded 3D model (.glb, .gltf with everything embedded, or .fbx) and returns its file name.</summary>
    public string SaveModel(byte[] data, string fileName)
    {
        var ext = Path.GetExtension(fileName ?? "").ToLowerInvariant().TrimStart('.');
        if (ext is not ("glb" or "gltf" or "fbx"))
            throw new ArgumentException("The 3D model must be a .glb, .gltf or .fbx file (Mixamo: Download → FBX Binary).");
        if (data.Length < 64) throw new ArgumentException("The 3D model file is empty.");
        if (data.Length > MaxModelBytes) throw new ArgumentException("The 3D model is too big (max 150 MB).");
        bool ok = ext switch
        {
            "glb" => data[0] == (byte)'g' && data[1] == (byte)'l' && data[2] == (byte)'T' && data[3] == (byte)'F',
            "fbx" => Encoding.ASCII.GetString(data, 0, 18) == "Kaydara FBX Binary" || Encoding.ASCII.GetString(data, 0, 64).Contains("FBX"),
            _ => Encoding.UTF8.GetString(data, 0, Math.Min(data.Length, 4096)).Contains("\"asset\""),
        };
        if (!ok) throw new ArgumentException($"This does not look like a real .{ext} file.");
        var name = Convert.ToHexString(SHA1.HashData(data))[..16].ToLowerInvariant() + "." + ext;
        var path = Path.Combine(ModelDir, name);
        if (!File.Exists(path)) File.WriteAllBytes(path, data);
        return name;
    }

    private string? ModelFile(CharacterProfile c)
    {
        if (string.IsNullOrEmpty(c.Model)) return null;
        var p = Path.Combine(ModelDir, c.Model);
        return File.Exists(p) ? p : null;
    }

    public bool HasBody(string photoId) =>
        Regex.IsMatch(photoId ?? "", "^[a-f0-9]{16}$") && File.Exists(Path.Combine(PhotoDir, photoId + ".body.png"));

    /// <summary>
    /// 🛡 A character made from a person in an uploaded video ("Copy a video") never brings a picture of that person
    /// into a video: no face, no cut-out body – the studio draws it from its measured build and colours only. (The copy
    /// no longer keeps those photos at all; this also covers characters copied before that.)
    /// </summary>
    public static bool FromCopiedVideo(CharacterProfile c) =>
        (c.Description ?? "").StartsWith("From the uploaded video", StringComparison.OrdinalIgnoreCase);

    private string? PhotoFile(CharacterProfile c, string suffix)
    {
        if (c.Photo.Length == 0 || FromCopiedVideo(c)) return null;
        var p = Path.Combine(PhotoDir, c.Photo + suffix);
        return File.Exists(p) ? p : null;
    }

    /// <summary>The settings the Blender script needs to draw this character.</summary>
    public object ToSpec(CharacterProfile c) => new
    {
        name = c.Name, @base = c.Base, skin = c.Skin, top = c.Top, bottom = c.Bottom, accent = c.Accent,
        hairColor = c.HairColor, outfit = c.Outfit, hair = c.Hair, extras = c.Extras, size = c.Size, proportion = c.Proportion,
        mood = c.Mood,
        photo = PhotoFile(c, ".png"),
        // realistic people: the face from the photo, projected onto the 3D head
        photoFace = PhotoFile(c, ".face.png"),
        photoInfo = PhotoFile(c, ".face.json"),
        // 2D style: the whole person from the photo
        bodyImage = c.BodyPhoto ? PhotoFile(c, ".body.png") : null,
        bodyInfo = c.BodyPhoto ? PhotoFile(c, ".body.json") : null,
        bodyTorso = c.BodyPhoto ? PhotoFile(c, ".body_torso.png") : null,
        // 3D cartoon types: the cut-out puppet pieces
        bodyParts = c.BodyPhoto ? PhotoFile(c, ".bp.json") : null,
        // your own 3D model (3D types): used instead of the drawn body
        model = ModelFile(c),
    };

    // ------------------------------------------------------------------ file
    private void Load()
    {
        try
        {
            if (!File.Exists(_file)) return;
            var list = JsonSerializer.Deserialize<List<CharacterProfile>>(File.ReadAllText(_file), Json) ?? new();
            foreach (var c in list)
            {
                try
                {
                    var s = Sanitize(c);
                    if (s.Id.Length > 0) _user[s.Id] = s;
                }
                catch (ArgumentException)
                {
                    // nameless entry – skip
                }
            }
        }
        catch (Exception ex)
        {
            _log.LogWarning(ex, "Could not read {File}", _file);
        }
    }

    private void Persist()
    {
        var tmp = _file + ".tmp";
        File.WriteAllText(tmp, JsonSerializer.Serialize(_user.Values.ToList(), Json));
        File.Move(tmp, _file, true);
    }
}
