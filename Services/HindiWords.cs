using System.Collections.Concurrent;
using System.Text;
using System.Text.RegularExpressions;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// 🇮🇳 The Hindi word list of the hindi-hunspell project (Data/hindi/hi_IN.dic, about 229,000 base words; by
/// Shreedevi Kumar, GNU GPL - see Data/hindi/README.txt). It is a spelling list: it knows which words are Hindi
/// words, not what they mean. The studio uses it for two things:
///   1. the base form of a word in a story: "खेतों" → "खेत", "नदियाँ" → "नदी", "लड़के" → "लड़का" - an ending is taken
///      off only when what is left is a word of the list; the base form is read with the word, so the studio's own
///      lists (and 📖 My words) recognise it in every form;
///   2. "which Hindi words of my story does the studio not know?" (⚙ Settings → My words) - only real words are
///      proposed, not names or typing slips.
/// The file is optional: without it the studio works as before.
/// </summary>
public static class HindiWords
{
    private static HashSet<string>? _words;
    private static readonly object Lock = new();
    private static readonly Regex Deva = new(@"[ऀ-ॿ]+", RegexOptions.Compiled);
    private static readonly ConcurrentDictionary<string, string?> Bases = new();
    [ThreadStatic] private static bool _busy;

    // ending → what stands in its place in the base form (tried in this order)
    private static readonly (string End, string[] Base)[] Endings =
    {
        ("ियों", new[] { "ी", "ि" }), ("ियाँ", new[] { "ी" }), ("ियां", new[] { "ी" }),
        ("ुओं", new[] { "ुआँ", "ुआं", "ुआ", "ू", "ु" }), ("ुएँ", new[] { "ुआँ", "ुआं", "ुआ" }), ("ुएं", new[] { "ुआँ", "ुआं", "ुआ" }),   // कुओं, कुएँ → कुआँ
        ("ाओं", new[] { "ा" }), ("ाएँ", new[] { "ा" }), ("ाएं", new[] { "ा" }), ("ओं", new[] { "" }), ("एँ", new[] { "" }), ("एं", new[] { "" }),
        ("ों", new[] { "", "ा" }), ("ें", new[] { "" }), ("े", new[] { "ा" }),
    };

    private static HashSet<string> Words()
    {
        if (_words is not null) return _words;
        lock (Lock)
        {
            if (_words is not null) return _words;
            var set = new HashSet<string>(StringComparer.Ordinal);
            try
            {
                var file = Path.Combine(AppContext.BaseDirectory, "Data", "hindi", "hi_IN.dic");
                if (File.Exists(file))
                    foreach (var line in File.ReadLines(file, Encoding.UTF8))
                    {
                        int slash = line.IndexOf('/');
                        var w = (slash >= 0 ? line[..slash] : line).Trim();
                        if (w.Length >= 2 && w[0] >= 'ऀ' && w[0] <= 'ॿ') set.Add(w.Normalize(NormalizationForm.FormC));
                    }
            }
            catch (Exception) { /* no list: nothing is changed */ }
            _words = set;
            return set;
        }
    }

    public static int Count => Words().Count;
    public static bool IsWord(string token) => Words().Contains(token.Normalize(NormalizationForm.FormC));

    /// <summary>The base form of an inflected Hindi word, when the list has it ("खेतों" → "खेत"); else null.</summary>
    public static string? BaseOf(string token)
    {
        if (token.Length < 3) return null;
        return Bases.GetOrAdd(token, t =>
        {
            var words = Words();
            if (words.Count == 0) return null;
            foreach (var (end, bases) in Endings)
            {
                if (!t.EndsWith(end, StringComparison.Ordinal) || t.Length - end.Length < 1) continue;
                foreach (var b in bases)
                {
                    var stem = t[..^end.Length] + b;
                    // (what is left must be a word of three signs or more: "कुओं" is not "कु")
                    if (stem != t && stem.Length >= 3 && words.Contains(stem)) return stem;
                }
            }
            return null;
        });
    }

    /// <summary>The text as the studio READS it: an inflected Hindi word is followed by its base form.</summary>
    public static string Explain(string text)
    {
        if (_busy || string.IsNullOrEmpty(text) || !Deva.IsMatch(text)) return text;
        _busy = true;
        try
        {
            text = text.Normalize(NormalizationForm.FormC);
            return Deva.Replace(text, m =>
            {
                var stem = BaseOf(m.Value);
                if (stem is null) return m.Value;
                // (not twice, and not when the next word is that base form already)
                var after = text.AsSpan(m.Index + m.Length);
                return after.StartsWith(" " + stem, StringComparison.Ordinal) ? m.Value : m.Value + " " + stem;
            });
        }
        finally { _busy = false; }
    }

    // the little words of every sentence, and the usual verb endings: never "a word the studio should learn"
    private static readonly HashSet<string> Small = new(StringComparer.Ordinal)
    {
        "और", "है", "हैं", "था", "थी", "थे", "का", "की", "के", "को", "में", "से", "पर", "ने", "यह", "वह", "ये", "वे", "एक", "तो", "भी", "ही", "कि",
        "जो", "क्या", "नहीं", "हो", "हुआ", "हुई", "हुए", "कर", "करके", "लिए", "साथ", "बहुत", "अब", "तब", "जब", "फिर", "यहाँ", "वहाँ", "कुछ", "कोई",
        "सब", "अपने", "अपना", "अपनी", "उस", "इस", "उसने", "उसके", "उसकी", "उसका", "उन", "इन", "मैं", "हम", "तुम", "आप", "मेरा", "मेरी", "मेरे",
        "बोला", "बोली", "कहा", "गया", "गई", "गए", "आया", "आई", "आए", "रहा", "रही", "रहे", "दिया", "लिया", "किया", "देखा", "एक दिन", "दिन", "बात",
        "लगा", "लगी", "पास", "बाद", "पहले", "ऊपर", "नीचे", "अंदर", "बाहर", "सामने", "पीछे", "तरफ", "ओर", "बार", "समय", "लोग", "मन",
    };
    private static readonly Regex VerbLike = new("(ता|ती|ते|ना|ने|नी|या|यी|ये|गा|गी|गे|कर|ओ|ूँ|ूं|एगा|एगी|ेंगे)$", RegexOptions.Compiled);

    /// <summary>The Hindi words of a text that are real words (the list has them) - most frequent first - which
    /// <paramref name="understood"/> does not accept and which are not small words or verb forms.</summary>
    public static List<string> Unknown(string text, Func<string, bool> understood, int max = 40)
    {
        var count = new Dictionary<string, int>(StringComparer.Ordinal);
        foreach (Match m in Deva.Matches((text ?? "").Normalize(NormalizationForm.FormC)))
        {
            var w = BaseOf(m.Value) ?? m.Value;
            if (w.Length < 3 || Small.Contains(w) || Small.Contains(m.Value) || VerbLike.IsMatch(w) || !IsWord(w)) continue;
            count[w] = count.TryGetValue(w, out var n) ? n + 1 : 1;
        }
        return count.OrderByDescending(c => c.Value).Select(c => c.Key).Where(w => !understood(w)).Take(max).ToList();
    }
}
