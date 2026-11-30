using System.Collections.Concurrent;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// 🌐 Words the studio's own lists do not know ("Sultan:", "Wizard:", [bg=fort]) are looked up on the open internet -
/// Wikidata's and Wikipedia's public search, one word at a time - and the short description that comes back ("noble
/// title", "fortified building") is matched against keyword lists to pick what the studio can draw: a king, a
/// soldier, a palace … No AI: a dictionary lookup plus word lists. Only the single word is sent (never the story),
/// with a neutral program name. Answers are kept in App_Data/lookup-cache.json, so a word is asked once.
/// Switch: ⚙ Settings → "Look up unknown words on the internet" (App_Data/lookup.json), on by default.
/// </summary>
public static class WordLookup
{
    public sealed record Found(string Word, string Description, string? Role, string? Place, string Source);

    private static readonly ConcurrentDictionary<string, Found> Cache = new(StringComparer.OrdinalIgnoreCase);
    private static readonly ConcurrentDictionary<string, DateTime> Missed = new(StringComparer.OrdinalIgnoreCase);
    private static readonly HttpClient Http = MakeClient();
    private static readonly object FileLock = new();
    private static string? _cacheFile, _switchFile;
    private static bool _on = true;

    private static HttpClient MakeClient()
    {
        var c = new HttpClient { Timeout = TimeSpan.FromSeconds(5) };
        c.DefaultRequestHeaders.UserAgent.ParseAdd("StoryCartoonStudio/1.0 (word lookup)");
        return c;
    }

    // description keywords (English: Wikidata is asked for English descriptions whatever letters the word is in)
    private static readonly (string Role, string[] Words)[] RoleWords =
    {
        ("queen", new[] { "queen", "empress", "female monarch", "female ruler" }),
        ("princess", new[] { "princess" }),
        ("prince", new[] { "prince" }),
        ("king", new[] { "monarch", "king", "emperor", "sultan", "sovereign", "ruler", "royal title", "noble title", "head of state", "caliph", "pharaoh", "chieftain" }),
        ("minister", new[] { "minister", "vizier", "advisor", "adviser", "courtier", "chancellor" }),
        ("guard", new[] { "soldier", "warrior", "guard", "military", "knight", "army", "fighter", "samurai", "sentry" }),
        ("sage", new[] { "ascetic", "hermit", "sage", "monk", "saint", "holy man", "mendicant", "yogi", "mystic", "wizard", "magician", "sorcerer" }),
        ("priest", new[] { "priest", "clergy", "cleric", "imam", "pastor", "religious leader" }),
        ("witch", new[] { "witch", "sorceress", "enchantress" }),
        ("ghost", new[] { "ghost", "apparition", "spirit of a dead", "undead", "phantom" }),
        ("demon", new[] { "demon", "monster", "ogre", "giant", "evil spirit", "mythical creature", "legendary creature", "dragon" }),
        ("dacoit", new[] { "bandit", "pirate", "outlaw", "dacoit", "brigand" }),
        ("thief", new[] { "thief", "robber", "burglar", "pickpocket" }),
        ("police", new[] { "police", "constable", "detective", "law enforcement" }),
        ("teacher", new[] { "teacher", "professor", "educator", "tutor", "schoolmaster" }),
        ("student", new[] { "student", "pupil" }),
        ("doctor", new[] { "physician", "doctor", "healer", "surgeon", "medical practitioner" }),
        ("merchant", new[] { "merchant", "trader", "shopkeeper", "businessman", "seller", "vendor", "dealer" }),
        ("landlord", new[] { "landlord", "landowner", "feudal", "zamindar", "aristocrat", "nobleman" }),
        ("moneylender", new[] { "moneylender", "banker" }),
        ("fisherman", new[] { "fisherman", "fisher" }),
        ("hunter", new[] { "hunter", "huntsman" }),
        ("shepherd", new[] { "shepherd", "herder", "cowherd", "herdsman" }),
        ("woodcutter", new[] { "woodcutter", "lumberjack", "logger" }),
        ("boatman", new[] { "boatman", "ferryman", "sailor", "mariner", "oarsman" }),
        ("blacksmith", new[] { "blacksmith", "smith", "metalworker" }),
        ("weaver", new[] { "weaver" }),
        ("tailor", new[] { "tailor", "dressmaker" }),
        ("barber", new[] { "barber", "hairdresser" }),
        ("potter", new[] { "potter" }),
        ("washerman", new[] { "washerman", "launderer" }),
        ("milkman", new[] { "milkman", "dairy" }),
        ("servant", new[] { "servant", "butler", "attendant", "slave" }),
        ("maid", new[] { "maid", "maidservant", "handmaid" }),
        ("beggar", new[] { "beggar" }),
        ("traveller", new[] { "traveller", "traveler", "pilgrim", "wanderer", "explorer" }),
        ("farmer", new[] { "farmer", "peasant", "cultivator", "agriculture", "agricultural" }),
        // any other trade: a working man in village clothes (better than a default stand-in)
        ("villager", new[] { "villager", "craftsman", "craftsperson", "artisan", "shoemaker", "cobbler", "carpenter", "mason", "labourer",
                             "laborer", "worker", "tradesman", "occupation", "profession", "cook", "baker", "gardener", "porter" }),
        // animals the library has
        ("tiger", new[] { "tiger" }), ("lion", new[] { "lion" }), ("elephant", new[] { "elephant" }), ("horse", new[] { "horse", "stallion", "mare" }),
        ("cow", new[] { "cow", "cattle" }), ("ox", new[] { "ox", "bullock", "bull" }), ("buffalo", new[] { "buffalo" }), ("goat", new[] { "goat" }),
        ("sheep", new[] { "sheep", "lamb" }), ("dog", new[] { "dog", "hound", "puppy" }), ("cat", new[] { "cat", "kitten" }), ("deer", new[] { "deer", "antelope", "stag" }),
        ("rabbit", new[] { "rabbit", "hare" }), ("fox", new[] { "fox" }), ("jackal", new[] { "jackal" }), ("bear", new[] { "bear" }),
        ("monkey", new[] { "monkey", "ape", "primate" }), ("snake", new[] { "snake", "serpent", "cobra", "python" }), ("crocodile", new[] { "crocodile", "alligator" }),
        ("wolf", new[] { "wolf" }), ("camel", new[] { "camel" }), ("pig", new[] { "pig", "boar", "swine" }), ("crow", new[] { "crow", "raven" }),
        ("parrot", new[] { "parrot", "parakeet" }), ("sparrow", new[] { "sparrow", "songbird", "small bird" }), ("peacock", new[] { "peacock", "peafowl" }),
        ("owl", new[] { "owl" }), ("hen", new[] { "hen", "chicken", "rooster" }), ("duck", new[] { "duck", "goose", "swan" }), ("eagle", new[] { "eagle", "hawk", "falcon", "bird of prey" }),
        ("pigeon", new[] { "pigeon", "dove" }), ("crane", new[] { "crane", "stork", "heron" }), ("vulture", new[] { "vulture" }),
    };

    private static readonly (string Place, string[] Words)[] PlaceWords =
    {
        ("palace", new[] { "palace", "castle", "fortress", "fort", "royal residence", "citadel", "royal court", "throne",
                           "fortification", "military construction", "stronghold", "defensive structure" }),
        ("temple", new[] { "temple", "shrine", "mosque", "church", "place of worship", "monastery" }),
        ("station", new[] { "railway station", "train station", "railway" }),
        ("school", new[] { "school", "classroom", "university", "college" }),
        ("haunted", new[] { "cemetery", "graveyard", "burial ground", "cremation" }),
        ("city", new[] { "city", "town", "market", "marketplace", "bazaar", "street", "metropolis", "shopping" }),
        ("village", new[] { "village", "hamlet", "rural settlement" }),
        ("jungle", new[] { "rainforest", "jungle" }),
        ("forest", new[] { "forest", "woodland", "woods" }),
        ("river", new[] { "river", "stream", "lake", "pond", "canal" }),
        ("mountain", new[] { "mountain", "hill", "peak", "cliff" }),
        ("beach", new[] { "beach", "coast", "seashore", "shore" }),
        ("sea", new[] { "sea", "ocean" }),
        ("field", new[] { "farm", "farmland", "paddy", "pasture", "meadow" }),
        ("road", new[] { "road", "highway", "path" }),
        ("room", new[] { "house", "home", "dwelling", "hut", "cottage", "room", "kitchen", "building" }),
    };

    public static bool Enabled => _on;

    public static void Init(string contentRoot)
    {
        var dir = Path.Combine(contentRoot, "App_Data");
        _cacheFile = Path.Combine(dir, "lookup-cache.json");
        _switchFile = Path.Combine(dir, "lookup.json");
        try
        {
            if (File.Exists(_switchFile)) _on = !File.ReadAllText(_switchFile).Contains("false", StringComparison.OrdinalIgnoreCase);
            if (File.Exists(_cacheFile))
                foreach (var f in JsonSerializer.Deserialize<List<Found>>(File.ReadAllText(_cacheFile)) ?? new())
                    Cache[f.Word] = f;
        }
        catch (Exception) { /* a broken cache only means asking again */ }
    }

    public static void SetEnabled(bool on)
    {
        _on = on;
        try { if (_switchFile is not null) File.WriteAllText(_switchFile, on ? "{\"on\":true}" : "{\"on\":false}"); }
        catch (Exception) { /* stays for this run */ }
    }

    public static IReadOnlyCollection<Found> All() => Cache.Values.OrderBy(f => f.Word).ToList();

    private static string Key(string word) => Regex.Replace(word.Trim(), @"\s+\d+$", "").Trim();

    /// <summary>What an earlier lookup found for this word (null = not looked up / nothing usable).</summary>
    public static Found? Get(string word) => _on && Cache.TryGetValue(Key(word), out var f) ? f : null;

    public static string? RoleFor(string word) => Get(word)?.Role;
    public static string? PlaceFor(string word) => Get(word)?.Place;

    /// <summary>The first keyword of a table that the description names (the one named earliest wins).</summary>
    private static string? Match((string Key, string[] Words)[] table, string text)
    {
        string? best = null;
        int at = int.MaxValue;
        foreach (var (key, words) in table)
            foreach (var w in words)
            {
                // whole words only ("cat" is not in "catalog"); a plural counts
                var m = Regex.Match(text, $@"(?<![a-z]){Regex.Escape(w)}(?:s|es)?(?![a-z])", RegexOptions.IgnoreCase);
                if (m.Success && m.Index < at) { at = m.Index; best = key; }
            }
        return best;
    }

    /// <summary>The words of a script the studio should ask about: speakers, [cast=…] / [character=…] names and
    /// [bg=…] places that <paramref name="known"/> does not recognise.</summary>
    public static List<(string Word, bool Place)> Candidates(string? script, Func<string, bool> known)
    {
        var list = new List<(string Word, bool Place)>();
        void Add(string? w, bool place)
        {
            w = Key(w ?? "");
            if (w.Length is < 3 or > 30 || w.Any(char.IsDigit) || w.Split(' ').Length > 2) return;
            if (w.Equals("auto", StringComparison.OrdinalIgnoreCase) || w.Equals("none", StringComparison.OrdinalIgnoreCase)) return;
            if (known(w) || list.Any(x => x.Word.Equals(w, StringComparison.OrdinalIgnoreCase))) return;
            list.Add((w, place));
        }
        var text = script ?? "";
        foreach (Match m in Regex.Matches(text, @"\[\s*(cast|characters|character|bg|background|place)\s*[:=]\s*([^\]]*)\]", RegexOptions.IgnoreCase))
            foreach (var part in m.Groups[2].Value.Split(',', '،', ';'))
                Add(part.Split(':', '=')[0], m.Groups[1].Value.ToLowerInvariant() is "bg" or "background" or "place");
        foreach (Match m in Regex.Matches(text, @"^[ \t]*(?:\[[^\]]*\][ \t]*)*([^:：\[\]()\r\n।!?.""“”]{1,30}?)[ \t]*(?:\([^)]*\))?[ \t]*[:：]", RegexOptions.Multiline))
            Add(m.Groups[1].Value, false);
        return list.Take(12).ToList();
    }

    /// <summary>Asks the internet about the words not asked before (at most 8 new ones, a few seconds in all).</summary>
    public static async Task PrepareAsync(string? script, Func<string, bool> known, CancellationToken ct = default)
    {
        if (!_on) return;
        var ask = Candidates(script, known)
            .Where(w => !Cache.ContainsKey(w.Word) && !(Missed.TryGetValue(w.Word, out var t) && DateTime.UtcNow - t < TimeSpan.FromHours(12)))
            .Take(8).ToList();
        if (ask.Count == 0) return;
        using var limit = CancellationTokenSource.CreateLinkedTokenSource(ct);
        limit.CancelAfter(TimeSpan.FromSeconds(12));
        await Task.WhenAll(ask.Select(w => LookUpAsync(w.Word, w.Place, limit.Token)));
        Save();
    }

    private static async Task LookUpAsync(string word, bool wantPlace, CancellationToken ct)
    {
        try
        {
            bool ascii = word.All(c => c < 128);
            string lang = ascii ? "en" : word.Any(c => c is >= 'ঀ' and <= '৿') ? "bn" : "hi";
            var texts = new List<(string Text, string Source)>();
            // 1. Wikidata: the things called this in the word's own language, described in English
            var wd = $"https://www.wikidata.org/w/api.php?action=wbsearchentities&format=json&limit=4&uselang=en&language={lang}&search={Uri.EscapeDataString(word)}";
            using (var doc = JsonDocument.Parse(await Http.GetStringAsync(wd, ct)))
                if (doc.RootElement.TryGetProperty("search", out var hits))
                    foreach (var h in hits.EnumerateArray())
                        if (h.TryGetProperty("description", out var d) && d.GetString() is { Length: > 0 } ds
                            && !Regex.IsMatch(ds, "given name|family name|surname|disambiguation|film|album|song|novel|company|village in|town in|city in|district|human settlement|scientific article", RegexOptions.IgnoreCase))
                            texts.Add((ds, "Wikidata"));
            // 2. English words: the first sentences of the Wikipedia article
            if (ascii)
            {
                try
                {
                    var wp = "https://en.wikipedia.org/api/rest_v1/page/summary/" + Uri.EscapeDataString(char.ToUpperInvariant(word[0]) + word[1..].ToLowerInvariant().Replace(' ', '_'));
                    using var doc = JsonDocument.Parse(await Http.GetStringAsync(wp, ct));
                    if (doc.RootElement.TryGetProperty("type", out var ty) && ty.GetString() == "standard"
                        && doc.RootElement.TryGetProperty("extract", out var ex) && ex.GetString() is { Length: > 0 } es)
                        texts.Add((es.Length > 300 ? es[..300] : es, "Wikipedia"));
                }
                catch (HttpRequestException) { /* no such article */ }
            }
            foreach (var (text, source) in texts)
            {
                var role = Match(RoleWords.Select(r => (r.Role, r.Words)).ToArray(), text);
                var place = Match(PlaceWords.Select(p => (p.Place, p.Words)).ToArray(), text);
                // a [bg=…] word must turn out to be a place, a speaker / cast word a character
                if (wantPlace ? place is null : role is null) continue;
                // (a description can name both - "military construction" is a soldier's word and a fort: both are
                // kept; a speaker asks for the role, a [bg=…] for the place)
                Cache[word] = new Found(word, text, role, place, source);
                return;
            }
            Missed[word] = DateTime.UtcNow;
        }
        catch (Exception) when (!ct.IsCancellationRequested)
        {
            Missed[word] = DateTime.UtcNow;      // no internet / blocked: the studio's own rules decide, as before
        }
        catch (OperationCanceledException) { /* too slow: asked again next time */ }
    }

    private static void Save()
    {
        if (_cacheFile is null) return;
        try
        {
            lock (FileLock)
                File.WriteAllText(_cacheFile, JsonSerializer.Serialize(Cache.Values.OrderBy(f => f.Word).ToList(), new JsonSerializerOptions
                {
                    WriteIndented = true, Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping,
                }));
        }
        catch (Exception) { /* kept in memory for this run */ }
    }
}
