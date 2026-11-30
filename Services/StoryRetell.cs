using System.Text;
using System.Text.RegularExpressions;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// ✍ "Retell in our own words" for the lines of a copied video (rule-based, offline - no AI service): the same
/// meaning said differently. Bengali, Hindi and English:
///  • words swapped for words that mean the same (খুব → ভীষণ, अचानक → एकाएक, suddenly → all of a sudden …)
///  • a spoken opener in some lines (আরে, / सुनो, / Listen,) and a tag question at the end of some statements
///    (…, তাই না? / …, है ना? / …, right?)
///  • two short sentences of one line joined into one
/// Every choice depends only on the text, so the same video gives the same retelling every time. It changes how
/// the lines are worded, not the story - read them and put the rest into your own words where you like.
/// </summary>
public static class StoryRetell
{
    // word → the word used instead (whole words only; the first spelling of a pair is replaced)
    private static readonly (string From, string To)[] Bn =
    {
        ("খুব", "ভীষণ"), ("অনেক", "বহু"), ("তাড়াতাড়ি", "জলদি"), ("সুন্দর", "চমৎকার"), ("রাস্তা", "পথ"),
        ("রাস্তায়", "পথে"), ("মানুষ", "লোক"), ("বাড়ি", "ঘর"), ("বাড়িতে", "ঘরে"), ("গল্প", "কাহিনি"),
        ("টাকা", "পয়সা"), ("জঙ্গল", "বন"), ("জঙ্গলে", "বনে"), ("গ্রাম", "গাঁ"), ("গ্রামে", "গাঁয়ে"),
        ("রাজা", "মহারাজ"), ("সাহায্য", "সহায়তা"), ("হঠাৎ", "আচমকা"), ("আবার", "ফের"), ("শুধু", "কেবল"),
        ("সব", "সমস্ত"), ("কিন্তু", "তবে"), ("তারপর", "এরপর"), ("অবশ্যই", "নিশ্চয়ই"),
        ("ভয়", "আতঙ্ক"), ("ভূত", "অশরীরী"), ("বন্ধু", "সাথী"), ("এখনই", "এক্ষুনি"), ("সত্যি", "সত্যিই"),
        ("বড়", "মস্ত"), ("চুপ", "নিশ্চুপ"), ("দরজা", "দোর"), ("রাতে", "রাত্তিরে"), ("ঠিক আছে", "আচ্ছা বেশ"),
        ("কী হয়েছে", "কী ব্যাপার"), ("কেন", "কী কারণে"), ("দেখো", "তাকিয়ে দেখো"), ("চলো", "চলো তবে"),
        ("বলো", "বলো তো"), ("শুনেছি", "শুনতে পেলাম"), ("চালাক", "বুদ্ধিমান"), ("বোকা", "বুদ্ধু"), ("কোথায়", "কোনখানে"),
        ("এখানে", "এইখানে"), ("ওখানে", "সেইখানে"), ("পালাও", "ছুটে পালাও"), ("মজা", "আনন্দ"), ("দেখা গেল", "চোখে পড়ল"),
        ("পুরস্কার", "ইনাম"), ("অবাক", "আশ্চর্য"), ("তাড়াতাড়ি", "চটপট"), ("ধন্যবাদ", "অনেক ধন্যবাদ"), ("আজ", "আজকে"),
    };

    private static readonly (string From, string To)[] Hi =
    {
        ("बहुत", "काफ़ी"), ("जल्दी", "फ़ौरन"), ("सुंदर", "खूबसूरत"), ("रास्ता", "राह"), ("रास्ते", "राह"),
        ("आदमी", "इंसान"), ("अच्छा", "बढ़िया"), ("दोस्त", "यार"), ("पैसा", "रुपया"), ("पैसे", "रुपये"),
        ("भूत", "प्रेत"), ("जंगल", "वन"), ("राजा", "महाराज"), ("मदद", "सहायता"), ("अचानक", "एकाएक"),
        ("सिर्फ़", "केवल"), ("सिर्फ", "केवल"), ("सब", "सारे"), ("लेकिन", "पर"), ("इसलिए", "इसी वजह से"),
        ("ज़रूर", "बेशक"), ("जरूर", "बेशक"), ("डर", "ख़ौफ़"), ("कहानी", "किस्सा"), ("अभी", "इसी वक़्त"),
        ("ठीक है", "चलो ठीक"), ("क्या हुआ", "क्या बात है"), ("क्यों", "किस वजह से"), ("दरवाज़ा", "द्वार"),
        ("रात", "रात्रि"), ("चुप", "ख़ामोश"), ("देखो", "ज़रा देखो"), ("चलो", "चलो फिर"),
        ("बताओ", "ज़रा बताओ"), ("सुना है", "सुनने में आया है"), ("चतुर", "होशियार"), ("आसमान", "आकाश"), ("तारे", "सितारे"),
        ("मूर्ख", "बेवकूफ़"), ("इनाम", "पुरस्कार"), ("सच में", "वाकई"), ("यह लो", "ये रखो"), ("कहाँ", "किधर"), ("यहाँ", "इधर"),
        ("वहाँ", "उधर"), ("भागो", "दौड़ो"), ("डर गए", "घबरा गए"), ("मज़ा", "आनंद"), ("खाना", "भोजन"), ("पानी", "जल"),
        ("हमें", "हम सबको"), ("आज", "आज के दिन"), ("धन्यवाद", "शुक्रिया"),
    };

    private static readonly (string From, string To)[] En =
    {
        ("very", "really"), ("quickly", "fast"), ("beautiful", "lovely"), ("road", "path"), ("big", "huge"),
        ("friend", "pal"), ("money", "cash"), ("ghost", "spirit"), ("forest", "woods"), ("suddenly", "all of a sudden"),
        ("only", "just"), ("of course", "surely"), ("okay", "alright"), ("ok", "alright"), ("what happened", "what's going on"),
        ("scared", "afraid"), ("let's go", "come on"), ("I think", "I believe"), ("don't", "do not"), ("can't", "cannot"),
        ("it's", "it is"), ("story", "tale"), ("king", "ruler"), ("quiet", "silent"), ("right now", "this very moment"),
        ("house", "home"), ("terrible", "awful"), ("angry", "furious"), ("tired", "worn out"), ("hurry", "rush"),
        ("I heard", "word is"), ("tell me", "so tell me"), ("clever", "smart"), ("sky", "heavens"), ("reward", "prize"),
        ("run", "dash"), ("thank you", "thanks a lot"), ("today", "this day"), ("fool", "silly one"), ("wonderful", "marvellous"),
    };

    // (neutral openers only: "ugh" in every third line gave the wrong feeling to happy lines)
    private static readonly string[] BnOpen = { "আরে, ", "শোনো, ", "দেখো, " };
    private static readonly string[] HiOpen = { "अरे, ", "सुनो, ", "देखो, " };
    private static readonly string[] EnOpen = { "Hey, ", "Listen, ", "Look, " };

    public sealed record Result(string Text, bool Changed, double WordShare);

    /// <summary>"bn" / "hi" / "en" from the letters of the line (the video's language as a fallback)</summary>
    public static string LanguageOf(string text, string fallback)
    {
        int bn = text.Count(c => c >= 'ঀ' && c <= '৿'), hi = text.Count(c => c >= 'ऀ' && c <= 'ॿ'),
            en = text.Count(c => c is >= 'a' and <= 'z' or >= 'A' and <= 'Z');
        if (bn == 0 && hi == 0 && en == 0) return fallback;
        return bn >= hi && bn >= en ? "bn" : hi >= en ? "hi" : "en";
    }

    /// <summary>one line in our own words</summary>
    public static Result Retell(string line, string language = "bn")
    {
        var text = Regex.Replace(line ?? "", @"\s+", " ").Trim();
        if (text.Length == 0) return new Result(text, false, 0);
        var lang = LanguageOf(text, language is "hi" or "en" ? language : "bn");
        uint h = Hash(text);
        var words = lang switch { "hi" => Hi, "en" => En, _ => Bn };
        var outText = text;

        // 1. words that mean the same (longest first so "what happened" wins over "what")
        foreach (var (from, to) in words.OrderByDescending(w => w.From.Length))
        {
            var rx = lang == "en"
                ? new Regex($@"(?<![\p{{L}}'])({Regex.Escape(from)})(?![\p{{L}}'])", RegexOptions.IgnoreCase)
                : new Regex($@"(?<![\p{{L}}\p{{M}}])({Regex.Escape(from)})(?![\p{{L}}\p{{M}}])");
            outText = rx.Replace(outText, m => KeepCase(m.Value, to), 1);
        }

        // 1b. a name called at the start goes to the end of the first sentence ("Bholu! I heard you are clever." →
        // "I heard you are clever, Bholu.")
        var call = Regex.Match(outText, @"^(\p{L}[\p{L}\p{M}]{0,14})[!,]\s+([^।.!?]{6,}?)([।.!?])(.*)$");
        if (call.Success && WordCount(call.Groups[2].Value) >= 3 && (lang != "en" || char.IsUpper(call.Groups[1].Value[0])))
        {
            var rest = call.Groups[2].Value;
            if (lang == "en" && rest.Length > 1 && !rest.StartsWith("I ") && char.IsUpper(rest[0])) rest = char.ToLowerInvariant(rest[0]) + rest[1..];
            outText = rest + ", " + call.Groups[1].Value + call.Groups[3].Value + call.Groups[4].Value;
            if (lang == "en" && outText.Length > 1) outText = char.ToUpperInvariant(outText[0]) + outText[1..];
        }

        // 2. two short sentences joined (with the language's "and")
        var parts = Regex.Split(outText, @"(?<=[।.!])\s+").Where(p => p.Length > 0).ToList();
        if (parts.Count >= 2 && (h & 3) == 1)
        {
            for (int i = 0; i + 1 < parts.Count; i++)
            {
                if (WordCount(parts[i]) <= 5 && WordCount(parts[i + 1]) <= 5 && Regex.IsMatch(parts[i], @"[।.]$") && !parts[i + 1].EndsWith('?'))
                {
                    var and = lang switch { "hi" => " और ", "en" => " and ", _ => " আর " };
                    var second = parts[i + 1];
                    if (lang == "en" && second.Length > 1 && !second.StartsWith("I ") && char.IsUpper(second[0]))
                        second = char.ToLowerInvariant(second[0]) + second[1..];
                    parts[i] = parts[i][..^1] + and + second;
                    parts.RemoveAt(i + 1);
                    break;
                }
            }
            outText = string.Join(" ", parts);
        }

        // 3. a spoken opener (about one line in three) - not when the line already starts with one
        var opens = lang switch { "hi" => HiOpen, "en" => EnOpen, _ => BnOpen };
        bool hasOpener = opens.Any(o => outText.StartsWith(o.TrimEnd(), StringComparison.OrdinalIgnoreCase))
                         || Regex.IsMatch(outText, @"^\S{1,6}[,!]");
        if (!hasOpener && h % 2 == 0 && WordCount(outText) >= 3)
        {
            var o = opens[(h >> 3) % (uint)opens.Length];
            outText = o + (lang == "en" && outText.Length > 1 && !outText.StartsWith("I ") ? char.ToLowerInvariant(outText[0]) + outText[1..] : outText);
        }

        // 4. a statement becomes a tag question now and then
        if ((h >> 5) % 2 == 0 && WordCount(outText) >= 4 && Regex.IsMatch(outText, @"[।.]$"))
            outText = outText[..^1] + lang switch { "hi" => ", है ना?", "en" => ", right?", _ => ", তাই না?" };

        double share = ChangedShare(text, outText);
        return new Result(outText, outText != text, share);
    }

    /// <summary>the script of a copied video with every spoken line ("Name: text") retold; tags and blank lines stay</summary>
    public static (string Script, int Changed, int Lines, double Share) RetellScript(string script, string language)
    {
        var sb = new StringBuilder();
        int changed = 0, lines = 0;
        double share = 0;
        foreach (var raw in (script ?? "").Replace("\r", "").Split('\n'))
        {
            var m = Regex.Match(raw, @"^([^\[\]:\n]{1,60}?):\s(.+)$");
            if (m.Success && !raw.StartsWith('['))
            {
                var r = Retell(m.Groups[2].Value, language);
                lines++;
                if (r.Changed) changed++;
                share += r.WordShare;
                sb.Append(m.Groups[1].Value).Append(": ").Append(r.Text).Append('\n');
            }
            else sb.Append(raw).Append('\n');
        }
        return (sb.ToString().TrimEnd('\n') + "\n", changed, lines, lines > 0 ? share / lines : 0);
    }

    // ------------------------------------------------------------------ helpers
    private static int WordCount(string s) => s.Split(' ', StringSplitOptions.RemoveEmptyEntries).Length;

    /// <summary>share of the original's words that are no longer in the line (how differently it is worded)</summary>
    public static double ChangedShare(string before, string after)
    {
        static string[] W(string s) => Regex.Matches(s.ToLowerInvariant(), @"[\p{L}\p{M}']+").Select(m => m.Value).ToArray();
        var a = W(before);
        if (a.Length == 0) return 0;
        var b = W(after).GroupBy(x => x).ToDictionary(g => g.Key, g => g.Count());
        int kept = 0;
        foreach (var w in a)
            if (b.TryGetValue(w, out var n) && n > 0) { kept++; b[w] = n - 1; }
        return 1.0 - (double)kept / a.Length;
    }

    private static string KeepCase(string found, string to) =>
        found.Length > 0 && char.IsUpper(found[0]) && to.Length > 0 ? char.ToUpperInvariant(to[0]) + to[1..] : to;

    /// <summary>FNV-1a (the same every run - string.GetHashCode changes from run to run)</summary>
    private static uint Hash(string s)
    {
        uint h = 2166136261;
        foreach (var ch in s) { h ^= ch; h *= 16777619; }
        return h;
    }
}
