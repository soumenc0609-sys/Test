using System.Net.Http.Headers;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// 📖 My words (⚙ Settings): the user's own stock of Bengali / Hindi words (in their own letters or typed in English
/// letters). Each word has
///   • what it MEANS in English ("banyan tree", "old boatman", "village market", "evening") - wherever the word stands
///     in a dialogue line or a picture box, the studio reads the English meaning with it, so its word lists (and the
///     optional AI) know which place, person, animal or thing to draw; and
///   • optionally how it is SPOKEN - the spelling the voice should read instead (for a word the voice says wrongly).
/// Kept in App_Data/my-words.json. The subtitles keep the word as you wrote it.
/// "🌐 Look it up" asks Wikidata for the word (only that one word is sent) and proposes the English meaning.
/// </summary>
public static class MyWords
{
    public sealed class Entry
    {
        public string Word { get; set; } = "";
        public string Means { get; set; } = "";
        public string Say { get; set; } = "";
    }

    private static string? _file;
    private static List<Entry> _all = new();
    private static List<(Regex Rx, Entry E)> _rules = new();
    private static readonly object Lock = new();
    private static readonly HttpClient Http = new() { Timeout = TimeSpan.FromSeconds(12) };
    private static int _version;

    public static void Init(string contentRoot)
    {
        _file = Path.Combine(contentRoot, "App_Data", "my-words.json");
        try
        {
            if (File.Exists(_file)) Use(JsonSerializer.Deserialize<List<Entry>>(File.ReadAllText(_file)) ?? new());
        }
        catch (Exception) { /* an unreadable list: start empty */ }
    }

    public static IReadOnlyList<Entry> All() { lock (Lock) return _all.ToList(); }
    public static bool Any => _rules.Count > 0;
    /// <summary>Changes whenever the list is saved (readers that remember their answers start again).</summary>
    public static int Version => _version;

    private static string Tidy(string? s, int max)
    {
        var t = Regex.Replace(Regex.Replace(s ?? "", @"[\[\]{}:\r\n]", " "), @"\s+", " ").Trim();
        return t.Length > max ? t[..max] : t;
    }

    private static void Use(List<Entry> list)
    {
        var clean = new List<Entry>();
        foreach (var e in list)
        {
            var w = Tidy(e.Word, 40);
            if (w.Length < 2 || clean.Any(x => x.Word.Equals(w, StringComparison.OrdinalIgnoreCase))) continue;
            clean.Add(new Entry { Word = w, Means = Tidy(e.Means, 80), Say = Tidy(e.Say, 60) });
            if (clean.Count >= 500) break;
        }
        var rules = clean.OrderByDescending(e => e.Word.Length).Select(e =>
        {
            bool ascii = e.Word.All(c => c < 128);
            // a word in its own letters may carry an ending (খালের, गाँव में written together): up to three more
            // letters / signs; one typed in English letters the usual endings (-er, -e, -te, -ke …)
            var tail = ascii ? (e.Word.Length >= 4 ? "(?:er|e|te|ke|ra|r|ta|ti|tay|y|gulo|der|ko|se|me|mein|on)?" : "") : @"[\p{L}\p{M}]{0,3}";
            var rx = new Regex($@"(?<![\p{{L}}\p{{M}}]){Regex.Escape(e.Word).Replace(@"\ ", @"[\s-]+")}{tail}(?![\p{{L}}\p{{M}}])",
                RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);
            return (rx, e);
        }).ToList();
        lock (Lock)
        {
            _all = clean;
            _rules = rules;
            _version++;
        }
    }

    public static string? Save(List<Entry>? list)
    {
        Use(list ?? new());
        try
        {
            if (_file is not null)
                File.WriteAllText(_file, JsonSerializer.Serialize(All(), new JsonSerializerOptions
                {
                    WriteIndented = true, Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping,
                }));
            return null;
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            return "The words could not be saved: " + ex.Message;
        }
    }

    /// <summary>The text as the studio READS it: after each of the user's words its English meaning is added.</summary>
    public static string Explain(string text)
    {
        var rules = _rules;
        if (rules.Count == 0 || string.IsNullOrEmpty(text)) return text;
        foreach (var (rx, e) in rules)
        {
            if (e.Means.Length == 0) continue;
            var now = text;
            text = rx.Replace(now, m =>
                now.AsSpan(m.Index + m.Length).StartsWith(" " + e.Means, StringComparison.OrdinalIgnoreCase) ? m.Value : m.Value + " " + e.Means);
        }
        return text;
    }

    /// <summary>The text as the voice SPEAKS it: a word with a "say it as" spelling is replaced by that spelling.</summary>
    public static string Spoken(string text)
    {
        var rules = _rules;
        if (rules.Count == 0 || string.IsNullOrEmpty(text)) return text;
        foreach (var (rx, e) in rules)
            if (e.Say.Length > 0) text = rx.Replace(text, m => e.Say + m.Value[Math.Min(m.Value.Length, MatchLength(e.Word, m.Value))..]);
        return text;
    }

    // how much of the match is the word itself (the rest is its ending, which stays)
    private static int MatchLength(string word, string match) => Math.Min(word.Length, match.Length);

    /// <summary>The English meaning saved for exactly this word ("Jola" → "weaver"), or null.</summary>
    public static string? MeaningOf(string? word)
    {
        var w = (word ?? "").Trim();
        if (w.Length == 0) return null;
        lock (Lock) return _all.FirstOrDefault(e => e.Means.Length > 0 && e.Word.Equals(w, StringComparison.OrdinalIgnoreCase))?.Means;
    }

    private static readonly Regex PartOfSpeech = new(@"^=+\s*(Noun|Proper noun|Adjective|Verb|Adverb|Pronoun|Numeral|Interjection)\s*=+$", RegexOptions.IgnoreCase);

    /// <summary>The first meaning the English Wiktionary gives for a Bengali / Hindi word, or null.</summary>
    private static async Task<(string Label, string Description)?> DictionaryAsync(string word, CancellationToken ct)
    {
        using var req = new HttpRequestMessage(HttpMethod.Get,
            "https://en.wiktionary.org/w/api.php?action=query&prop=extracts&explaintext=1&redirects=1&format=json&titles=" + Uri.EscapeDataString(word));
        req.Headers.UserAgent.Add(new ProductInfoHeaderValue("cartoon-studio", "1.0"));
        using var res = await Http.SendAsync(req, ct);
        if (!res.IsSuccessStatusCode) return null;
        using var doc = JsonDocument.Parse(await res.Content.ReadAsStringAsync(ct));
        if (!doc.RootElement.TryGetProperty("query", out var q) || !q.TryGetProperty("pages", out var pages)) return null;
        foreach (var page in pages.EnumerateObject())
        {
            if (!page.Value.TryGetProperty("extract", out var ex) || ex.GetString() is not { Length: > 0 } text) continue;
            var lines = text.Split('\n').Select(l => l.Trim()).ToList();
            // the Bengali / Hindi part of the page first (a page can hold the same spelling in several languages)
            int start = lines.FindIndex(l => Regex.IsMatch(l, @"^==\s*(Bengali|Hindi|Assamese|Urdu|Sanskrit)\s*==$", RegexOptions.IgnoreCase));
            for (int i = Math.Max(0, start); i < lines.Count; i++)
            {
                if (!PartOfSpeech.IsMatch(lines[i])) continue;
                // after the heading: the word with its reading ("বটগাছ • (boṭgach)"), then the meanings, one per line
                var meaning = lines.Skip(i + 1).TakeWhile(l => !l.StartsWith("=")).Where(l => l.Length > 0 && !l.Contains('•') && !l.Contains(word))
                    .FirstOrDefault(l => l.Any(c => c is >= 'a' and <= 'z'));
                if (meaning is null) continue;
                // "banyan tree (Ficus benghalensis)" → "banyan tree"; "(botany) a tree" → "a tree"
                var label = Regex.Replace(Regex.Replace(meaning, @"\([^)]*\)", " "), @"\s+", " ").Trim().TrimEnd('.', ';', ':', ',');
                label = label.Split(new[] { ';', ',' }, 2)[0].Trim();
                if (label.Length is < 2 or > 60) continue;
                return (label, "Wiktionary: " + (meaning.Length > 140 ? meaning[..140] + "…" : meaning));
            }
        }
        return null;
    }

    /// <summary>🌐 What the word means in English: the dictionary (Wiktionary) first, then what Wikidata calls it.</summary>
    public static async Task<(string Label, string Description)?> LookUpAsync(string word, CancellationToken ct)
    {
        word = Tidy(word, 40);
        if (word.Length < 2) return null;
        try { if (await DictionaryAsync(word, ct) is { } dict) return dict; }
        catch (Exception ex) when (ex is HttpRequestException or JsonException) { /* the other source is tried */ }
        bool ascii = word.All(c => c < 128);
        var langs = ascii ? new[] { "bn", "hi", "en" } : word.Any(c => c is >= 'ঀ' and <= '৿') ? new[] { "bn" } : new[] { "hi" };
        foreach (var lang in langs)
        {
            using var req = new HttpRequestMessage(HttpMethod.Get,
                $"https://www.wikidata.org/w/api.php?action=wbsearchentities&format=json&limit=5&uselang=en&language={lang}&search={Uri.EscapeDataString(word)}");
            req.Headers.UserAgent.Add(new ProductInfoHeaderValue("cartoon-studio", "1.0"));
            using var res = await Http.SendAsync(req, ct);
            if (!res.IsSuccessStatusCode) continue;
            using var doc = JsonDocument.Parse(await res.Content.ReadAsStringAsync(ct));
            if (!doc.RootElement.TryGetProperty("search", out var hits)) continue;
            foreach (var h in hits.EnumerateArray())
            {
                var desc = h.TryGetProperty("description", out var d) ? d.GetString() ?? "" : "";
                // the English name of the thing (display.label is in the page language we asked for: English)
                var label = h.TryGetProperty("display", out var disp) && disp.TryGetProperty("label", out var dl) && dl.TryGetProperty("value", out var dv)
                    ? dv.GetString() ?? "" : h.TryGetProperty("label", out var l) ? l.GetString() ?? "" : "";
                if (label.Length == 0 || label.Any(c => c > 0x24F)) continue;        // no English name
                if (Regex.IsMatch(desc, "given name|family name|surname|disambiguation|film|album|song|novel|company|scientific article|Wikimedia", RegexOptions.IgnoreCase)) continue;
                // (one particular place, building or person somewhere - "church building in Pennsylvania",
                // "watercourse in Cameroon" - is not what a story word means)
                if (desc.Length == 0 || Regex.IsMatch(desc, @"\b(in|of|from|near) [A-Z]|\b(born|died)\b|\d{4}")) continue;
                return (label, desc);
            }
        }
        return null;
    }

    // the studio's readers find a place, a time, somebody or a thing in this text
    private static bool Understood(string text) =>
        StoryToScenes.PlaceFromWords(text) is not null || KeywordDetector.Time(text) is not null
        || KeywordDetector.Character(text) is not null || StoryToScenes.ObjectsIn(text).Count > 0 || StoryToScenes.IsRoleWord(text);

    public static void Map(WebApplication app)
    {
        app.MapGet("/api/words", () => Results.Ok(All()));
        app.MapPost("/api/words", (List<Entry> body) =>
            Save(body) is { } error ? Results.BadRequest(new { error }) : Results.Ok(All()));
        app.MapGet("/api/words/lookup", async (string word, CancellationToken ct) =>
        {
            try
            {
                var hit = await LookUpAsync(word, ct);
                return hit is null ? Results.Ok(new { found = false })
                    : Results.Ok(new { found = true, label = hit.Value.Label, description = hit.Value.Description });
            }
            catch (Exception ex) when (ex is HttpRequestException or TaskCanceledException or JsonException)
            {
                return Results.Ok(new { found = false, error = "The internet could not be reached." });
            }
        });
        // 🌐 a whole list of words at once (pasted by the user): each is looked up in turn - gently, one after the
        // other - and comes back with its English meaning and whether the studio can draw that meaning
        app.MapPost("/api/words/lookup-many", async (List<string> body, CancellationToken ct) =>
        {
            var words = (body ?? new()).Select(w => Tidy(w, 40)).Where(w => w.Length >= 2).Distinct(StringComparer.OrdinalIgnoreCase).Take(40).ToList();
            var found = new List<object>();
            foreach (var w in words)
            {
                (string Label, string Description)? hit = null;
                try { hit = await LookUpAsync(w, ct); }
                catch (Exception ex) when (ex is HttpRequestException or TaskCanceledException or JsonException) { /* not found */ }
                bool known = !string.Equals(RomanWords.Expand(w), w, StringComparison.Ordinal) || Understood(w);
                found.Add(new
                {
                    word = w, found = hit is not null, means = hit?.Label ?? "", description = hit?.Description ?? "",
                    known,                                          // the studio understands this word already
                    drawable = hit is not null && Understood(hit.Value.Label),   // … and can show what it means
                });
                await Task.Delay(250, ct);
            }
            return Results.Ok(found);
        });
        // 🔎 the Hindi words of a story that are real words (🇮🇳 HindiWords) but that the studio does not understand yet
        app.MapPost("/api/words/unknown", (Dictionary<string, string> body) =>
        {
            var text = body is not null && body.TryGetValue("text", out var t) ? t : "";
            // (only what is spoken or described: no tags, no ids)
            text = Regex.Replace(Regex.Replace(text ?? "", Storyboard.LineTags, " "), @"\[\s*(?!show|picture)[a-zA-Z]+\s*(?:[:=][^\]]*)?\]", " ");
            var words = HindiWords.Unknown(text, w => Understood(w) || MeaningOf(w) is not null);
            return Results.Ok(new { listed = HindiWords.Count, words });
        });
        // 📚 the built-in Bangla stock dictionary: on / off and how many words it gives the studio
        app.MapGet("/api/words/stock", () => Results.Ok(new { on = StockDictionary.On, words = StockDictionary.Words }));
        app.MapPost("/api/words/stock", (Dictionary<string, bool> body) =>
        {
            if (body is not null && body.TryGetValue("on", out var on)) StockDictionary.SetOn(on);
            return Results.Ok(new { on = StockDictionary.On, words = StockDictionary.Words });
        });
        // what the studio understands of a word or sentence right now (for the "Try it" box)
        app.MapGet("/api/words/try", (string text) =>
        {
            var read = RomanWords.Expand(text);
            return Results.Ok(new
            {
                read,
                place = StoryToScenes.PlaceFromWords(text),
                time = KeywordDetector.Time(text),
                objects = StoryToScenes.ObjectsIn(text),
                who = KeywordDetector.Character(text),
                spoken = Spoken(text),
            });
        });
    }
}
