using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// 📚 The studio's built-in Bangla stock: an English → Bangla dictionary of about 13,500 words
/// (Data/bangla-dictionary.json, from github.com/zakariahossen/English-Bangla-Dictionary, MIT licence - the notice is
/// in Data/bangla-dictionary.LICENSE.txt), read the other way round: a Bangla word in a dialogue line or a picture box
/// → its English word.
///
/// Used with care: only words whose English meaning is something the studio can draw or stage (a place, a thing, a
/// person, an animal, a time of day) are taken, and only where the Bangla word is the first or second meaning the
/// dictionary gives - so "নৌকা" brings a boat, but an everyday verb or adjective changes nothing. The user's own
/// 📖 My words always come first. Off / on: ⚙ Settings → My words (App_Data/dictionary.json).
/// </summary>
public static class StockDictionary
{
    private static string? _switchFile;
    private static bool _on = true;
    private static volatile bool _building;
    private static Dictionary<string, string>? _map;          // Bangla word → English word the studio understands
    private static readonly object Lock = new();
    private static readonly Regex Bangla = new(@"[ঀ-৿]+", RegexOptions.Compiled);
    // the endings a Bangla noun takes (longest first): the tree's, to the boat, the boats …
    private static readonly string[] Endings =
    {
        "গুলোকে", "গুলোর", "গুলোতে", "গুলো", "গুলি", "দেরকে", "দের", "েরা", "টিকে", "টাকে", "টির", "টার", "টিতে", "টাতে", "টি", "টা",
        "খানা", "খানি", "য়ের", "ের", "কে", "তে", "য়ে", "রা", "য়", "র", "ে",
    };

    // Bangla words that are usually a pronoun, a verb form or a time word in a story, not the thing the dictionary names
    private static readonly HashSet<string> NotThings = new(StringComparer.Ordinal)
    {
        "তারা", "তাঁরা", "চাল", "কাল", "হার", "পড়া", "করা", "মনে", "দিন", "বার", "পরে", "ধরা", "চলা", "বলা", "দেখা", "হাত", "মাথা", "কথা",
        "আলো", "ছায়া", "পথে", "শেষ", "মধ্যে", "উপর", "নিচে", "পাশে", "সামনে", "পিছনে", "ভিতর", "বাইরে",
    };

    public static void Init(string contentRoot)
    {
        _switchFile = Path.Combine(contentRoot, "App_Data", "dictionary.json");
        try { if (File.Exists(_switchFile)) _on = !File.ReadAllText(_switchFile).Contains("false", StringComparison.OrdinalIgnoreCase); }
        catch (Exception) { /* on */ }
    }

    public static bool On => _on;
    public static int Words => Map().Count;
    private static int _version;
    public static int Version => _version;

    public static void SetOn(bool on)
    {
        _on = on;
        _version++;
        try { if (_switchFile is not null) File.WriteAllText(_switchFile, on ? "{\"on\":true}" : "{\"on\":false}"); }
        catch (Exception) { /* for this run */ }
    }

    private static Dictionary<string, string> Map()
    {
        if (_map is not null) return _map;
        lock (Lock)
        {
            if (_map is not null) return _map;
            var map = new Dictionary<string, string>(StringComparer.Ordinal);
            var rank = new Dictionary<string, int>(StringComparer.Ordinal);
            _building = true;                    // (the readers asked below must not come back here)
            try
            {
                var file = Path.Combine(AppContext.BaseDirectory, "Data", "bangla-dictionary.json");
                if (File.Exists(file))
                {
                    using var doc = JsonDocument.Parse(File.ReadAllText(file, Encoding.UTF8));
                    foreach (var entry in doc.RootElement.EnumerateObject())
                    {
                        var english = entry.Name.Trim().ToLowerInvariant();
                        if (english.Length is < 3 or > 20 || !english.All(c => c is >= 'a' and <= 'z') || entry.Value.ValueKind != JsonValueKind.Array) continue;
                        if (!Drawable(english)) continue;
                        int i = 0;
                        foreach (var b in entry.Value.EnumerateArray())
                        {
                            if (i >= 2) break;                                   // the first two meanings only
                            var word = (b.GetString() ?? "").Trim().Normalize(NormalizationForm.FormC);
                            int place = i++;
                            // (words of one or two signs are left to the studio's own lists: "বল" is a ball, but
                            // "বলে" is "says"; and a few words that are far more often something else)
                            if (word.Length is < 3 or > 24 || word.Split(' ').Length > 2 || !word.All(c => c == ' ' || c is >= 'ঀ' and <= '৿')) continue;
                            if (NotThings.Contains(word)) continue;
                            // (a Bangla word with several English words: the one that names it first wins)
                            if (rank.TryGetValue(word, out var had) && had <= place) continue;
                            map[word] = english;
                            rank[word] = place;
                        }
                    }
                }
            }
            catch (Exception) { /* no stock: the studio's own lists and My words still work */ }
            finally { _building = false; }
            _map = map;
            _version++;
            return map;
        }
    }

    // an English word the studio's own lists know how to show: a thing, a place, a person or animal, a time of day
    private static bool Drawable(string english) =>
        KeywordDetector.Props(english, 1).Count > 0 || KeywordDetector.Background(english) is not null
        || KeywordDetector.Character(english) is not null || KeywordDetector.Time(english) is not null
        || StoryToScenes.IsRoleWord(english) || StoryToScenes.ObjectsIn(english).Count > 0 || StoryToScenes.PlaceFromWords(english) is not null;

    private static string? Find(Dictionary<string, string> map, string token)
    {
        if (map.TryGetValue(token, out var e)) return e;
        foreach (var end in Endings)
            if (token.Length - end.Length >= 3 && token.EndsWith(end, StringComparison.Ordinal) && map.TryGetValue(token[..^end.Length], out e))
                return e;
        return null;
    }

    /// <summary>The text as the studio READS it: after a Bangla word of the stock its English word is added.</summary>
    public static string Explain(string text)
    {
        if (!_on || _building || string.IsNullOrEmpty(text) || !Bangla.IsMatch(text)) return text;
        var map = Map();
        if (map.Count == 0) return text;
        text = text.Normalize(NormalizationForm.FormC);
        var matches = Bangla.Matches(text);
        var sb = new StringBuilder(text.Length + 64);
        int at = 0;
        for (int i = 0; i < matches.Count; i++)
        {
            var m = matches[i];
            string? english = null;
            int end = m.Index + m.Length;
            // two words that are one thing ("গরুর গাড়ি")
            if (i + 1 < matches.Count && text.AsSpan(end, matches[i + 1].Index - end).ToString() == " "
                && Find(map, m.Value + " " + matches[i + 1].Value) is { } two)
            {
                english = two;
                end = matches[i + 1].Index + matches[i + 1].Length;
                i++;
            }
            english ??= Find(map, m.Value);
            sb.Append(text, at, end - at);
            at = end;
            if (english is not null && !text.AsSpan(end).StartsWith(" " + english, StringComparison.OrdinalIgnoreCase))
                sb.Append(' ').Append(english);
        }
        sb.Append(text, at, text.Length - at);
        return sb.ToString();
    }

    /// <summary>The English word the stock has for one Bangla word (for the "Try it" box), or null.</summary>
    public static string? Meaning(string word) => _building ? null : Find(Map(), (word ?? "").Trim().Normalize(NormalizationForm.FormC));
}
