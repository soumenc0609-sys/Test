using System.Text.RegularExpressions;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// 🔤 Hindi / Bengali words typed in English letters ("gram", "bot gach", "khal", "nodi", "raja") are story words too.
/// The studio's word lists know them in Devanagari, Bengali and English; this adds the English word right after the
/// typed one ("gram" → "gram village") in the copy of the text the readers look at - never in what is spoken or shown.
/// Whole words only; a word that is an everyday English word as well (math, hat, bat, rat, bon …) is left out.
/// </summary>
public static class RomanWords
{
    private static readonly (string English, string[] Typed)[] Table =
    {
        // ---- places
        ("village", new[] { "gram", "graam", "gaon", "gaanv", "ganv", "gaaon", "palli", "polli", "basti", "gramer", "grame", "gaye" }),
        ("forest", new[] { "jongol", "jangal", "jungal", "boner", "aranya", "oronno", "jongole" }),
        ("farm", new[] { "khet", "kheti", "maath", "dhankhet", "khete", "mathe" }),
        ("river", new[] { "nodi", "nadi", "nodir", "nodite", "nadiya", "dariya" }),
        ("palace", new[] { "rajbari", "rajprasad", "prasad", "mahal", "rajmahal", "darbar", "rajdarbar" }),
        ("temple", new[] { "mandir", "mondir", "dewal", "devalay" }),
        ("cremation ground", new[] { "shoshan", "shmashan", "shamshan", "smashan", "kabristan", "gorosthan" }),
        ("market", new[] { "haat", "bazar", "bazaar", "bajar" }),
        ("school", new[] { "pathshala", "vidyalay", "bidyaloy", "iskul" }),
        ("mountain", new[] { "pahar", "pahad", "parbat", "porbot", "pahare" }),
        ("road", new[] { "rasta", "raasta", "poth", "sadak", "sarak", "rastay", "pothe" }),
        ("home", new[] { "ghar", "bari", "bashay", "ghore", "barite", "bhitor" }),
        // ---- things
        ("banyan", new[] { "bot gach", "botgach", "bat gach", "batgach", "bot gaach", "bargad", "bor gach", "bottola", "bot tola", "botgacher", "bot gacher" }),
        ("tree", new[] { "gach", "gaach", "gacher", "ped", "vriksha", "brikkho" }),
        ("canal", new[] { "khal", "khaal", "khale", "khaler", "nala", "nahar", "nohor" }),
        ("ghat", new[] { "ghate", "ghater", "ghaat" }),
        ("pond", new[] { "pukur", "pukure", "talab", "talaab", "dighi", "pokhar", "sarovar" }),
        ("well", new[] { "kuan", "kuo", "kua", "kuya", "indara" }),
        ("boat", new[] { "nouka", "nauka", "naav", "nouko", "dingi", "noukay" }),
        ("hut", new[] { "kuti", "kutir", "jhopdi", "jhopri", "kurey", "kunreghor", "chala ghor" }),
        ("moon", new[] { "chand", "chaand", "chander", "chandrama", "chandni" }),
        ("sun", new[] { "surjo", "suraj", "surya", "shurjo" }),
        ("campfire", new[] { "agun", "aag", "aagun", "chita", "chitay", "alav" }),
        ("lamp", new[] { "prodip", "pradip", "lonthon", "lanthan", "laltain", "harikein", "diya" }),
        ("fog", new[] { "kuasha", "kuyasha", "kohra", "kuhasha", "dhund" }),
        ("rock", new[] { "pathor", "patthar", "pathar", "shila" }),
        ("flowers", new[] { "phool", "ful", "phul", "fuler", "pushpa" }),
        ("birds", new[] { "pakhi", "panchhi", "panchi", "pakhira", "chiriya" }),
        ("bridge", new[] { "sanko", "shanko", "setu" }),
        ("fence", new[] { "bera", "baar", "bara" }),
        ("cart", new[] { "gorur gari", "garur gari", "bailgadi", "bail gadi", "goru gari" }),
        ("pot", new[] { "kolshi", "kalshi", "handi", "hari", "matka", "ghara", "kolsi" }),
        ("haystack", new[] { "khorer gada", "khorer pala", "puaal" }),
        ("throne", new[] { "singhasan", "shinghashon", "sinhasan", "gaddi" }),
        ("gold", new[] { "sona", "shona", "mohor", "ashrafi", "dhon", "khazana" }),
        ("sweets", new[] { "mishti", "mithai", "laddu", "roshogolla", "rasgulla", "sandesh" }),
        // ---- times of day
        ("night", new[] { "raat", "raate", "ratri", "raatri", "rater", "ratre", "nishi", "raater" }),
        ("midnight", new[] { "majhraat", "majh raat", "modhyorat", "aadhi raat", "adhi raat", "majhrate", "majh rate" }),
        ("evening", new[] { "sondha", "sondhya", "sandhya", "shaam", "sondhe", "bikel", "godhuli", "sanjh" }),
        // ---- people and animals
        ("king", new[] { "raja", "maharaj", "maharaja", "badshah", "samrat", "rajamoshai", "nawab", "sultan" }),
        ("queen", new[] { "rani", "maharani", "begum" }),
        ("farmer", new[] { "kisan", "kisaan", "chashi", "krishok", "krishak", "chasa" }),
        ("ghost", new[] { "bhoot", "bhut", "bhuter", "bhooter", "pret", "petni", "shakchunni", "bhutera" }),
        ("sage", new[] { "sadhu", "sannyasi", "sonnyasi", "rishi", "muni", "fakir", "gunin", "ojha", "tantrik" }),
        ("boatman", new[] { "majhi", "mallah", "maajhi" }),
        ("fisherman", new[] { "jele", "machhua", "machuara" }),
        ("old man", new[] { "buro", "buda", "budha", "briddho", "vriddh", "dadu", "thakurda" }),
        ("old woman", new[] { "buri", "budhiya", "briddha", "thakuma", "didima", "dadi" }),
        ("boy", new[] { "chele", "ladka", "balok", "khoka", "chhele" }),
        ("girl", new[] { "meye", "ladki", "balika", "khuki" }),
        ("villager", new[] { "grambashi", "gramvasi", "gaonwale", "gaonwala", "gramer lok" }),
        ("merchant", new[] { "bonik", "banik", "saudagar", "soudagor", "byapari", "vyapari", "mahajan", "dokandar", "dukandar" }),
        ("thief", new[] { "chor", "chorta" }),
        ("dacoit", new[] { "dakat", "daku", "dakait", "dosyu" }),
        ("soldier", new[] { "sainik", "sipahi", "sepai", "soinik", "paik" }),
        ("minister", new[] { "mantri", "montri", "wazir", "ujir", "dewan" }),
        ("priest", new[] { "pujari", "purohit", "purut", "pandit", "thakurmoshai" }),
        ("beggar", new[] { "bhikhari", "bhikari", "bhikiri", "fokir" }),
        ("tiger", new[] { "bagh", "baagh", "sher", "bagher" }),
        ("elephant", new[] { "hati", "haathi", "hathi" }),
        ("dog", new[] { "kukur", "kutta", "kutto" }),
        ("cat", new[] { "biral", "billi", "beral" }),
        ("cow", new[] { "goru", "gaay", "gabhi" }),
        ("horse", new[] { "ghora", "ghoda" }),
        ("monkey", new[] { "bandor", "bandar", "banor" }),
        ("jackal", new[] { "shiyal", "siyar", "sheyal", "gidar" }),
        ("snake", new[] { "saap", "shaap", "sanp" }),
        ("crow", new[] { "kaak", "kauwa", "kaua", "kowa" }),
    };

    private static readonly List<(Regex Rx, string English)> Rules = Table
        .SelectMany(e => e.Typed.Select(t => (
            // (a Bengali / Hindi ending may follow a word of four letters or more: pukur-er, nodi-te, gach-ta, raja-ke)
            Rx: new Regex($@"(?<![\p{{L}}\p{{M}}]){Regex.Escape(t).Replace(@"\ ", @"[\s-]+")}{(t.Length >= 4 ? "(?:er|e|te|ke|ra|r|ta|ti|tay|y|gulo|der|ko|se|me|mein|on)?" : "")}(?![\p{{L}}\p{{M}}])(?!\s+{Regex.Escape(e.English)}(?![\p{{L}}]))",
                RegexOptions.IgnoreCase | RegexOptions.Compiled | RegexOptions.CultureInvariant),
            e.English)))
        // (the longest typed words first: "bot gach" is a banyan before "gach" is a tree)
        .OrderByDescending(r => r.Rx.ToString().Length).ToList();

    private static readonly System.Collections.Concurrent.ConcurrentDictionary<string, string> Done = new();
    private static int _myWords = -1;
    private static readonly Regex AnyLatin = new("[A-Za-z]{3}", RegexOptions.Compiled);

    /// <summary>The text with the English word added after each Hindi / Bengali word typed in English letters.</summary>
    public static string Expand(string? text)
    {
        if (string.IsNullOrEmpty(text)) return text ?? "";
        // 📖 the user's own words first (⚙ Settings → My words): their English meaning is read with them
        if (_myWords != MyWords.Version + StockDictionary.Version * 100000) { Done.Clear(); _myWords = MyWords.Version + StockDictionary.Version * 100000; }
        if (!AnyLatin.IsMatch(text) && !MyWords.Any && !StockDictionary.On && !text.Any(c => c is >= 'ऀ' and <= 'ॿ')) return text;
        if (Done.TryGetValue(text, out var was)) return was;
        // … then the built-in Bangla stock (📚 StockDictionary): a Bangla word the studio can draw gets its English word
        // … and a Hindi word in another form is read with its base form (🇮🇳 HindiWords: "खेतों" → "खेतों खेत")
        var t = StockDictionary.Explain(MyWords.Explain(HindiWords.Explain(text)));
        if (!AnyLatin.IsMatch(t)) { Done[text] = t; return t; }
        foreach (var (rx, english) in Rules)
        {
            if (!rx.IsMatch(t)) continue;
            // (not inside a word that was already explained: "bot gach banyan" keeps its "gach")
            var now = t;
            t = rx.Replace(now, m => Explained(now, m) ? m.Value : m.Value + " " + english);
        }
        if (Done.Count > 4000) Done.Clear();
        Done[text] = t;
        return t;
    }

    // "bot gach" was turned into "bot gach banyan": the "gach" inside it is not a tree of its own
    private static bool Explained(string text, Match m)
    {
        int end = m.Index + m.Length;
        var after = text.AsSpan(end);
        foreach (var (_, english) in Rules)
            if (after.StartsWith(" " + english, StringComparison.OrdinalIgnoreCase)) return true;
        return false;
    }
}
