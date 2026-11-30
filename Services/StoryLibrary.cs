using System.Net;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// 📚 Story library: stories read from story sites on the internet, shown in one list on the Story step. You choose a
/// story, read it, confirm - and it is animated line by line to its end (a long story as several videos, one after
/// the other, because one video holds a limited number of letters).
///
/// The sites are chosen in ⚙ Settings → "📚 Story sites" (App_Data/story-sources.json) and can be removed there at
/// any time. Three kinds of site can be read:
///   • Wikisource, in any language - one book (all its stories / chapters), or the site's first page (the books it
///     shows there, each one checked);
///   • github.com/global-asp/pb-source - the Pratham Books / StoryWeaver stories as text files (CC BY 4.0);
///   • github.com/GutenbergSource/… - one Project Gutenberg book as a TEI file (public domain in the USA).
/// Before a site is added its copyright is checked by rules, no AI: the licence notice, the year the author (and
/// illustrator) died, the year the book was printed. What is not shown to be free is not added.
///   India: free 60 years after the year the author died.
///   United States (YouTube): free when printed more than 95 years ago, or when it was already free in India on
///   1 January 1996 (author died before 1941).
///
/// 🖼 The pictures a story has on its site are kept as REFERENCE pictures only (LinePictures.AddReferencePicture):
/// they are never shown and never redrawn - the scene the studio draws from the words takes its time of day, light and
/// colours from them. The switch is in ⚙ Settings.
/// 📌 Every story says where it was collected from: on the page, in the video's log and in "&lt;video id&gt;.credits.txt".
/// Only the address of the page is sent to the site - nothing about you or your stories.
/// </summary>
public static class StoryLibrary
{
    public sealed class LicenceInfo
    {
        /// <summary>"free" = India and USA · "india" = free in India, not (shown to be) free in the USA · "none" = not shown to be free</summary>
        public string Level { get; set; } = "none";
        public bool India { get; set; }
        public bool Us { get; set; }
        public string Text { get; set; } = "";
        public string Author { get; set; } = "";
        public int? Died { get; set; }
        public int? Published { get; set; }
        /// <summary>the 1st of January of this year the book becomes free in the USA (when it is not yet)</summary>
        public int? UsFreeFrom { get; set; }
        public string Notice { get; set; } = "";
    }

    public sealed class StoryRef
    {
        public string Title { get; set; } = "";
        public string Page { get; set; } = "";
    }

    public sealed class Source
    {
        /// <summary>"wikisource" (a book) · "pratham" (one language of global-asp/pb-source) · "gutenberg" (a GutenbergSource book)</summary>
        public string Kind { get; set; } = "wikisource";
        public string Url { get; set; } = "";
        public string Site { get; set; } = "";
        public string Book { get; set; } = "";
        /// <summary>pratham: the language folder · gutenberg: "owner/repo|branch|file.tei|image folder"</summary>
        public string Where { get; set; } = "";
        public LicenceInfo Licence { get; set; } = new();
        public List<StoryRef> Stories { get; set; } = new();
        public DateTime CheckedUtc { get; set; }
    }

    private sealed class Data
    {
        public bool Seeded { get; set; }
        /// <summary>🖼 use the pictures of a story as reference pictures (never shown)</summary>
        public bool Pictures { get; set; } = true;
        public List<Source> Sources { get; set; } = new();
    }

    /// <summary>Sites that are offered with one click in ⚙ Settings. Each one is still checked when it is added.</summary>
    public sealed record Suggestion(string Title, string Kind, string Url);

    public static readonly Suggestion[] Suggestions =
    {
        new("চাঁদের পাহাড় – বিভূতিভূষণ বন্দ্যোপাধ্যায়", "Bengali · adventure novel, chapter by chapter", "https://bn.wikisource.org/wiki/চাঁদের_পাহাড়"),
        new("টুনটুনির বই – উপেন্দ্রকিশোর রায়চৌধুরী", "Bengali · short folk tales for children (the Thakurmar Jhuli kind)", "https://bn.wikisource.org/wiki/টুনটুনির_বই"),
        new("গল্পগুচ্ছ (প্রথম খণ্ড) – রবীন্দ্রনাথ ঠাকুর", "Bengali · short stories, with the ghost story কঙ্কাল", "https://bn.wikisource.org/wiki/গল্পগুচ্ছ_(প্রথম_খণ্ড)"),
        new("গল্প-দশক – রবীন্দ্রনাথ ঠাকুর", "Bengali · short stories, with the ghost stories ক্ষুধিত পাষাণ and নিশীথে", "https://bn.wikisource.org/wiki/গল্প-দশক"),
        new("ডমরু-চরিত – ত্রৈলোক্যনাথ মুখোপাধ্যায়", "Bengali · tall tales with ghosts and spirits", "https://bn.wikisource.org/wiki/ডমরু-চরিত"),
        new("হ য ব র ল – সুকুমার রায়", "Bengali · funny fantasy story", "https://bn.wikisource.org/wiki/হ_য_ব_র_ল"),
        new("Folk-Tales of Bengal – Lal Behari Day (with its pictures)", "English · 22 Bengal fairy tales, rakshasas and ghosts · the book's 32 paintings as reference pictures", "https://github.com/GutenbergSource/38488-Day-Folk-Tales-of-Bengal"),
        new("Bengal Fairy Tales – F. B. Bradley-Birt", "English · Bengal fairy tales", "https://en.wikisource.org/wiki/Bengal_Fairy_Tales"),
        new("मानसरोवर १ – प्रेमचंद", "Hindi · short stories", "https://hi.wikisource.org/wiki/मानसरोवर_१"),
        new("Pratham Books stories (Bengali, Hindi, English)", "Short picture-book stories for children · CC BY 4.0 – the credit is written for you", "https://github.com/global-asp/pb-source"),
    };

    /// <summary>The sites the studio starts with (the first time the list is opened); each can be removed in ⚙ Settings.</summary>
    private static readonly string[] FirstSources =
    {
        "https://bn.wikisource.org/wiki/চাঁদের_পাহাড়",
        "https://github.com/GutenbergSource/38488-Day-Folk-Tales-of-Bengal",
        "https://en.wikisource.org/wiki/Bengal_Fairy_Tales",
        "https://github.com/global-asp/pb-source",
    };

    private const string PbRepo = "global-asp/pb-source";
    private const string PbImages = "https://raw.githubusercontent.com/global-asp/pb-imagebank/master/medium";
    private static readonly Dictionary<string, string> LangNames = new()
    {
        ["as"] = "Assamese", ["bn"] = "Bengali", ["en"] = "English", ["gu"] = "Gujarati", ["hi"] = "Hindi", ["kn"] = "Kannada",
        ["kok"] = "Konkani", ["kru"] = "Kurukh", ["ml"] = "Malayalam", ["mqu"] = "Mundari", ["mr"] = "Marathi", ["or"] = "Odia",
        ["pa"] = "Punjabi", ["sa"] = "Sanskrit", ["sck"] = "Sadri", ["ta"] = "Tamil", ["te"] = "Telugu",
    };
    /// <summary>The languages the studio's voices speak: what the whole repository adds when no language is named.</summary>
    private static readonly string[] PbUsual = { "bn", "hi", "en" };

    private static readonly JsonSerializerOptions Json = new() { WriteIndented = true, PropertyNameCaseInsensitive = true };
    private static readonly JsonSerializerOptions Web = new(JsonSerializerDefaults.Web);
    private static readonly HttpClient Http = MakeClient();
    private static readonly object Lock = new();
    private static readonly SemaphoreSlim SeedGate = new(1, 1);
    private static string? _file, _cacheDir;
    private static Data _data = new();
    private static DateTime _seedTriedUtc;

    /// <summary>Letters of story text in one part (= one video). The video limit is counted with the speaker names, so this stays well under it.</summary>
    private const int PartChars = 4200;
    private const int PartBlocks = 26;
    private const int BlockChars = 350;
    /// <summary>Reference pictures kept for one story at most.</summary>
    private const int MaxPictures = 12;
    /// <summary>Books taken from the first page of a Wikisource at most.</summary>
    private const int MaxSiteBooks = 25;

    private static HttpClient MakeClient()
    {
        var c = new HttpClient(new HttpClientHandler { AutomaticDecompression = DecompressionMethods.All }) { Timeout = TimeSpan.FromSeconds(90) };
        c.DefaultRequestHeaders.UserAgent.ParseAdd("StoryCartoonStudio/1.0 (story library)");
        return c;
    }

    public static void Init(string contentRoot)
    {
        var dir = Path.Combine(contentRoot, "App_Data");
        _file = Path.Combine(dir, "story-sources.json");
        _cacheDir = Path.Combine(dir, "story-cache");
        try
        {
            Directory.CreateDirectory(_cacheDir);
            if (File.Exists(_file)) _data = JsonSerializer.Deserialize<Data>(File.ReadAllText(_file), Json) ?? new Data();
        }
        catch (Exception) { _data = new Data(); }   // a broken file: start with an empty list
    }

    private static void Save()
    {
        if (_file is null) return;
        try
        {
            var tmp = _file + ".tmp";
            File.WriteAllText(tmp, JsonSerializer.Serialize(_data, Json));
            File.Move(tmp, _file, true);
        }
        catch (Exception) { /* the list still works until the website stops */ }
    }

    // ------------------------------------------------------------------------------------------ addresses
    private sealed record Address(string Host, string Page)
    {
        public string Root => Page.Split('/')[0].Trim();
        public string Api => $"https://{Host}/w/api.php";
        public string UrlOf(string page) => $"https://{Host}/wiki/{Uri.EscapeDataString(page.Replace(' ', '_')).Replace("%2F", "/").Replace("%3A", ":")}";
    }

    private const string WhatWorks =
        "The studio can read and check these story sites: a book on Wikisource (an address like https://bn.wikisource.org/wiki/… – " +
        "Bengali bn, Hindi hi, English en and every other language), the Pratham Books stories (https://github.com/global-asp/pb-source) " +
        "and a Project Gutenberg book on https://github.com/GutenbergSource/…. Other sites do not say in a way a program can read " +
        "whether a story is free, so they are not added. A story from another site that you know is free can be pasted under “📝 Paste a whole story”.";

    private static Uri Link(string? url)
    {
        var raw = (url ?? "").Trim();
        if (raw.Length is 0 or > 600) throw new ArgumentException("Paste the address of the book page first.");
        if (!raw.Contains("://")) raw = "https://" + raw;
        if (!Uri.TryCreate(raw, UriKind.Absolute, out var u) || u.Scheme is not ("http" or "https")) throw new ArgumentException("This is not an internet address.");
        return u;
    }

    private static string HostOf(Uri u)
    {
        var host = u.Host.ToLowerInvariant();
        return host.StartsWith("www.") ? host[4..] : host;
    }

    private static Address Parse(string? url)
    {
        var u = Link(url);
        var host = Regex.Replace(HostOf(u), @"^([a-z-]+)\.m\.", "$1.");   // the phone address of the same page
        if (!Regex.IsMatch(host, @"^([a-z]{2,3}(-[a-z0-9-]{1,12})?\.)?wikisource\.org$")) throw new ArgumentException(WhatWorks);
        string page = "";
        if (u.AbsolutePath.StartsWith("/wiki/", StringComparison.Ordinal)) page = Uri.UnescapeDataString(u.AbsolutePath["/wiki/".Length..]);
        else if (Regex.Match(u.Query, @"[?&]title=([^&]+)") is { Success: true } m) page = Uri.UnescapeDataString(m.Groups[1].Value.Replace('+', ' '));
        page = Regex.Replace(page.Replace('_', ' '), @"\s+", " ").Trim().Trim('/');
        if (page.Length == 0 || page.Contains(':') && Regex.IsMatch(page, @"^(Special|বিশেষ|विशेष|File|চিত্র|चित्र|Category|বিষয়শ্রেণী|श्रेणी)\s*:", RegexOptions.IgnoreCase))
            throw new ArgumentException("Paste the address of a book or story page (the page you read the story on).");
        return new Address(host, page);
    }

    /// <summary>"owner/repo" and what follows it ("tree/master/bn") of a github.com address, or null.</summary>
    private static (string Repo, string Tail)? GitHub(Uri u)
    {
        if (HostOf(u) != "github.com") return null;
        var bits = u.AbsolutePath.Trim('/').Split('/');
        if (bits.Length < 2 || bits[0].Length == 0 || bits[1].Length == 0) throw new ArgumentException("Paste the address of the repository (https://github.com/owner/name).");
        var name = bits[1].EndsWith(".git", StringComparison.OrdinalIgnoreCase) ? bits[1][..^4] : bits[1];
        return ($"{bits[0]}/{name}", string.Join("/", bits.Skip(2)));
    }

    private static async Task<HttpResponseMessage> SendAsync(string url, CancellationToken ct)
    {
        // "too many requests" (429) / "busy" (503): the site asks to wait a little - wait and ask again, up to 4 times
        for (int attempt = 0; ; attempt++)
        {
            var r = await Http.GetAsync(url, ct);
            if ((int)r.StatusCode is 429 or 503 && attempt < 3)
            {
                var wait = r.Headers.RetryAfter?.Delta ?? TimeSpan.FromSeconds(3 * (attempt + 1));
                r.Dispose();
                await Task.Delay(wait > TimeSpan.FromSeconds(20) ? TimeSpan.FromSeconds(20) : wait < TimeSpan.FromSeconds(1) ? TimeSpan.FromSeconds(1) : wait, ct);
                continue;
            }
            return r;
        }
    }

    private static async Task<string> GetTextAsync(string url, CancellationToken ct)
    {
        using var r = await SendAsync(url, ct);
        if ((int)r.StatusCode == 429) throw new IOException("The story site is busy and asks to wait – try again in a minute.");
        if ((int)r.StatusCode == 403 && url.Contains("api.github.com")) throw new IOException("GitHub lets a PC ask only 60 times an hour – try again in an hour.");
        if ((int)r.StatusCode == 404) throw new ArgumentException("The site has no such page (error 404) – check the address.");
        if (!r.IsSuccessStatusCode) throw new IOException($"The story site answered with error {(int)r.StatusCode}.");
        return await r.Content.ReadAsStringAsync(ct);
    }

    private static async Task<JsonElement> GetAsync(string url, CancellationToken ct)
    {
        using var doc = JsonDocument.Parse(await GetTextAsync(url, ct));
        return doc.RootElement.Clone();
    }

    private static string Q(string s) => Uri.EscapeDataString(s);

    private static async Task<JsonElement> ParsePageAsync(Address a, string page, string props, CancellationToken ct)
    {
        var d = await GetAsync($"{a.Api}?action=parse&page={Q(page)}&prop={props}&redirects=1&disableeditsection=1&disablelimitreport=1&disabletoc=1&format=json&formatversion=2", ct);
        if (d.TryGetProperty("error", out var err))
        {
            var code = err.TryGetProperty("code", out var c) ? c.GetString() : "";
            throw new ArgumentException(code == "missingtitle" ? $"The site has no page called “{page}”." : "The story site could not give this page: " + (err.TryGetProperty("info", out var i) ? i.GetString() : code));
        }
        return d.GetProperty("parse");
    }

    // ------------------------------------------------------------------------------------------ copyright check
    private static string Digits(string s)
    {
        var sb = new StringBuilder(s.Length);
        foreach (var ch in s)
            sb.Append(ch is >= '০' and <= '৯' ? (char)('0' + (ch - '০')) : ch is >= '०' and <= '९' ? (char)('0' + (ch - '०')) : ch);
        return sb.ToString();
    }

    private static readonly Regex IndiaTpl = new(@"PD[-_ ]?India|PD[-_ ]?IN\b|পাবলিক[ _]ডোমেইন[ _]ভারত|सार्वजनिक[ _]डोमेन[ _]भारत", RegexOptions.IgnoreCase);
    private static readonly Regex UsTpl = new(@"PD[-_ ]?US|PD[-_ /]?1996|PD/US|PD[-_ ]?old|PD[-_ ]?anon|PD[-_ ]?1923|পাবলিক[ _]ডোমেইন[ _](মার্কিন|যুক্তরাষ্ট্র)", RegexOptions.IgnoreCase);
    private static readonly Regex CcTpl = new(@"^(CC[-_ ]?(BY|zero|0)|Cc[-_ ]by|CC0)", RegexOptions.IgnoreCase);
    private static readonly Regex NotUsTpl = new(@"Not[-_ ]?PD[-_ ]?US|PD[-_ ]?India[-_ ]?URAA|URAA", RegexOptions.IgnoreCase);
    private static readonly Regex LifeWords = new(@"মৃত্যু|জন্ম|মৃত|deaths?|births?|निधन|जन्म|मृत्यु", RegexOptions.IgnoreCase);

    private static string Bare(string title) => title.Contains(':') ? title[(title.IndexOf(':') + 1)..] : title;

    /// <summary>The people (author, translator …) the book page links to, with the year each one died - from Wikidata.</summary>
    private static async Task<List<(string Name, int? Died)>> PeopleAsync(Address a, JsonElement parse, CancellationToken ct)
    {
        var people = new List<(string, int?)>();
        var titles = new List<string>();
        if (parse.TryGetProperty("links", out var links))
            foreach (var l in links.EnumerateArray())
                if (l.TryGetProperty("ns", out var ns) && ns.GetInt32() >= 100 && l.TryGetProperty("title", out var t) && !t.GetString()!.Contains('/'))
                    titles.Add(t.GetString()!);
        if (titles.Count == 0) return people;
        var q = await GetAsync($"{a.Api}?action=query&prop=pageprops&ppprop=wikibase_item&titles={Q(string.Join("|", titles.Take(40)))}&format=json&formatversion=2", ct);
        var items = new Dictionary<string, string>();
        if (q.TryGetProperty("query", out var qq) && qq.TryGetProperty("pages", out var pages))
            foreach (var p in pages.EnumerateArray())
                if (p.TryGetProperty("pageprops", out var pp) && pp.TryGetProperty("wikibase_item", out var wi))
                    items[wi.GetString()!] = Bare(p.GetProperty("title").GetString()!);
        if (items.Count == 0) return people;
        var w = await GetAsync($"https://www.wikidata.org/w/api.php?action=wbgetentities&ids={Q(string.Join("|", items.Keys))}&props=claims&format=json", ct);
        if (!w.TryGetProperty("entities", out var ents)) return people;
        foreach (var e in ents.EnumerateObject())
        {
            if (!e.Value.TryGetProperty("claims", out var claims)) continue;
            bool human = claims.TryGetProperty("P31", out var kinds) && kinds.EnumerateArray().Any(k =>
                k.TryGetProperty("mainsnak", out var ms) && ms.TryGetProperty("datavalue", out var dv) &&
                dv.GetProperty("value").TryGetProperty("id", out var id) && id.GetString() == "Q5");
            if (!human) continue;
            int? died = null;
            if (claims.TryGetProperty("P570", out var deaths))
                foreach (var dth in deaths.EnumerateArray())
                    if (dth.TryGetProperty("mainsnak", out var ms) && ms.TryGetProperty("datavalue", out var dv) &&
                        dv.GetProperty("value").TryGetProperty("time", out var time) &&
                        Regex.Match(time.GetString() ?? "", @"^\+(\d{4})-") is { Success: true } m)
                        died = Math.Max(died ?? 0, int.Parse(m.Groups[1].Value));
            // no year of death in Wikidata, but a year of birth: nobody lives longer than 110 years (a careful guess that
            // only ever makes the answer stricter, never looser)
            if (died is null && claims.TryGetProperty("P569", out var births))
                foreach (var bth in births.EnumerateArray())
                    if (bth.TryGetProperty("mainsnak", out var ms) && ms.TryGetProperty("datavalue", out var dv) &&
                        dv.GetProperty("value").TryGetProperty("time", out var time) &&
                        Regex.Match(time.GetString() ?? "", @"^\+(\d{4})-") is { Success: true } m && int.Parse(m.Groups[1].Value) + 110 < DateTime.UtcNow.Year)
                        died = Math.Max(died ?? 0, int.Parse(m.Groups[1].Value) + 110);
            people.Add((items[e.Name], died));
        }
        return people;
    }

    private const string IndiaOnlyTail =
        "YouTube follows American law too: a video of it can be made, but it could get a copyright claim on a channel that earns money – use it at your own risk.";

    private static async Task<LicenceInfo> CheckAsync(Address a, JsonElement parse, CancellationToken ct)
    {
        int now = DateTime.UtcNow.Year;
        var lic = new LicenceInfo();
        var templates = parse.TryGetProperty("templates", out var tp) ? tp.EnumerateArray().Select(t => Bare(t.GetProperty("title").GetString()!)).ToList() : new();
        var cats = parse.TryGetProperty("categories", out var cp) ? cp.EnumerateArray().Select(c => c.GetProperty("category").GetString()!.Replace('_', ' ')).ToList() : new();
        bool indiaNotice = templates.Any(IndiaTpl.IsMatch) || cats.Any(IndiaTpl.IsMatch);
        bool notUsNotice = templates.Any(NotUsTpl.IsMatch) || cats.Any(NotUsTpl.IsMatch);
        bool usNotice = !notUsNotice && (templates.Any(t => UsTpl.IsMatch(t) && !IndiaTpl.IsMatch(t)) || cats.Any(c => UsTpl.IsMatch(c) && !IndiaTpl.IsMatch(c)));
        bool cc = templates.Any(CcTpl.IsMatch);
        lic.Notice = indiaNotice && usNotice ? "public domain in India and in the USA" : indiaNotice ? "public domain in India" : usNotice ? "public domain in the USA"
            : cc ? "a free Creative Commons licence" : "";

        // the year it was printed: a category that starts with a year ("১৯৪৫ খ্রিস্টাব্দে প্রকাশিত", "1907 works")
        foreach (var c in cats.Select(Digits))
            if (!LifeWords.IsMatch(c) && Regex.Match(c, @"^(1[5-9]\d\d|20\d\d)(?!\d)") is { Success: true } m)
                lic.Published = Math.Max(lic.Published ?? 0, int.Parse(m.Groups[1].Value));

        List<(string Name, int? Died)> people = new();
        try { people = await PeopleAsync(a, parse, ct); } catch (Exception ex) when (ex is not OperationCanceledException) { /* decided by the notice alone */ }
        // (a person without any date on a book printed more than 120 years ago - "Aesop" - is not a living author)
        bool veryOld = lic.Published is { } printedYear && printedYear < now - 120;
        if (veryOld) people = people.Where(p => p.Died is not null).ToList();
        bool someoneAlive = people.Any(p => p.Died is null);
        if (people.Count > 0)
        {
            lic.Author = string.Join(", ", people.Select(p => p.Name).Take(3));
            if (!someoneAlive) lic.Died = people.Max(p => p.Died);
        }

        // (a book printed more than 120 years ago: its author died more than 60 years ago, also when the page names no author)
        bool indiaByYear = lic.Died is { } d && d + 60 < now || !someoneAlive && lic.Died is null && lic.Published is { } old && old < now - 120;
        lic.India = cc || indiaNotice || usNotice && a.Host == "en.wikisource.org" && (lic.Died is null || indiaByYear) || indiaByYear;
        if (someoneAlive && !cc && !indiaNotice) lic.India = false;
        lic.Us = cc || usNotice || lic.Published is { } y && y < now - 95 || lic.Died is { } dd && dd < 1941;
        if (notUsNotice && !(lic.Published is { } y2 && y2 < now - 95)) lic.Us = false;
        if (!lic.Us && lic.Published is { } y3) lic.UsFreeFrom = y3 + 96;
        lic.Level = lic.India && lic.Us ? "free" : lic.India ? "india" : "none";

        var who = lic.Author.Length > 0 ? lic.Author + (lic.Died is { } dy ? $" (died {dy})" : someoneAlive ? " (no year of death known)" : "") : "author not found on the page";
        var printed = lic.Published is { } py ? $", printed {py}" : "";
        var notice = lic.Notice.Length > 0 ? $" The page's own notice says: {lic.Notice}." : " The page carries no licence notice the studio knows.";
        lic.Text = lic.Level switch
        {
            "free" => $"✅ Free to use – in India and in the USA (YouTube). {who}{printed}.{notice}",
            "india" => $"⚠ Free in India, but not shown to be free in the USA. {who}{printed}.{notice} " +
                       (lic.UsFreeFrom is { } f ? $"By the American rule (95 years after the first printing) it becomes free there on 1 January {f} at the latest – earlier if this is a later edition of an older book. " : "") +
                       IndiaOnlyTail,
            _ => $"⛔ Not shown to be free. {who}{printed}.{notice} In India a book is free 60 years after the year its author died.",
        };
        return lic;
    }

    // ------------------------------------------------------------------------------------------ Wikisource: a book
    private static async Task<List<StoryRef>> StoriesAsync(Address a, string root, JsonElement parse, CancellationToken ct)
    {
        var list = new List<StoryRef>();
        var seen = new HashSet<string>(StringComparer.Ordinal);
        void Add(string page)
        {
            page = Regex.Replace(page.Replace('_', ' '), @"\s+", " ").Trim();
            if (list.Count >= 400 || !page.StartsWith(root + "/", StringComparison.Ordinal) || !seen.Add(page)) return;
            list.Add(new StoryRef { Page = page, Title = page[(root.Length + 1)..].Replace("/", " › ") });
        }
        // in the order of the book's own contents list
        var html = parse.TryGetProperty("text", out var t) ? t.GetString() ?? "" : "";
        foreach (Match m in Regex.Matches(html, "href=\"/wiki/([^\"#?]+)\""))
        {
            try { Add(Uri.UnescapeDataString(m.Groups[1].Value)); } catch (UriFormatException) { /* skip a broken link */ }
        }
        // + the pages under the book that its first page does not link to (stories inside a section)
        try
        {
            var q = await GetAsync($"{a.Api}?action=query&list=allpages&apprefix={Q(root + "/")}&apnamespace=0&apfilterredir=nonredirects&aplimit=300&format=json&formatversion=2", ct);
            if (q.TryGetProperty("query", out var qq) && qq.TryGetProperty("allpages", out var pages))
                foreach (var p in pages.EnumerateArray()) Add(p.GetProperty("title").GetString()!);
        }
        catch (Exception ex) when (ex is not OperationCanceledException) { /* the linked chapters are enough */ }
        if (list.Count == 0) list.Add(new StoryRef { Page = root, Title = root });
        return list;
    }

    private static async Task<Source> ReadBookAsync(Address a, string root, CancellationToken ct)
    {
        var parse = await ParsePageAsync(a, root, "text|categories|templates|links", ct);
        root = parse.TryGetProperty("title", out var real) ? real.GetString() ?? root : root;   // (after a redirect)
        return new Source
        {
            Kind = "wikisource", Url = a.UrlOf(root), Site = a.Host, Book = root, CheckedUtc = DateTime.UtcNow,
            Licence = await CheckAsync(a, parse, ct),
            Stories = await StoriesAsync(a, root, parse, ct),
        };
    }

    /// <summary>The first page of a Wikisource: the books it shows (their own pages, not chapters), in the page's order.</summary>
    private static async Task<List<string>?> SiteBooksAsync(Address a, CancellationToken ct)
    {
        if (a.Page.Contains('/')) return null;
        var info = await GetAsync($"{a.Api}?action=query&meta=siteinfo&siprop=general&format=json&formatversion=2", ct);
        var main = info.TryGetProperty("query", out var q) && q.TryGetProperty("general", out var g) && g.TryGetProperty("mainpage", out var mp) ? mp.GetString() ?? "" : "";
        if (!string.Equals(main.Replace('_', ' '), a.Page, StringComparison.OrdinalIgnoreCase)) return null;
        var parse = await ParsePageAsync(a, a.Page, "text|links", ct);
        var plain = new HashSet<string>(StringComparer.Ordinal);       // pages of the story namespace (not authors, help pages …)
        if (parse.TryGetProperty("links", out var links))
            foreach (var l in links.EnumerateArray())
                if (l.TryGetProperty("ns", out var ns) && ns.GetInt32() == 0 && (!l.TryGetProperty("exists", out var ex) || ex.ValueKind != JsonValueKind.False))
                    plain.Add(l.GetProperty("title").GetString()!.Split('/')[0]);
        var books = new List<string>();
        foreach (Match m in Regex.Matches(parse.GetProperty("text").GetString() ?? "", "href=\"/wiki/([^\"#?]+)\""))
        {
            string title;
            try { title = Uri.UnescapeDataString(m.Groups[1].Value).Replace('_', ' ').Split('/')[0]; } catch (UriFormatException) { continue; }
            if (plain.Contains(title) && !books.Contains(title)) books.Add(title);
        }
        foreach (var t in plain) if (!books.Contains(t)) books.Add(t);
        return books;
    }

    // ------------------------------------------------------------------------------------------ Pratham Books (pb-source)
    private static async Task<List<Source>> ReadPrathamAsync(string rest, CancellationToken ct)
    {
        // ".../tree/master/bn" = that language only; the repository itself = the languages the studio's voices speak
        var one = Regex.Match(rest, @"^(?:tree|blob)/[^/]+/([a-z]{2,3})(?:/|$)") is { Success: true } m ? m.Groups[1].Value : null;
        if (one is not null && !LangNames.ContainsKey(one)) throw new ArgumentException($"The repository has no language folder “{one}”.");
        var tree = await GetAsync($"https://api.github.com/repos/{PbRepo}/git/trees/master?recursive=1", ct);
        var files = tree.GetProperty("tree").EnumerateArray().Select(x => x.GetProperty("path").GetString() ?? "").ToList();
        var result = new List<Source>();
        foreach (var lang in one is not null ? new[] { one } : PbUsual)
        {
            var readme = await GetTextAsync($"https://raw.githubusercontent.com/{PbRepo}/master/{lang}/README.md", ct);
            var byId = files.Select(f => Regex.Match(f, $@"^{lang}/(\d{{4}})_[^/]+\.md$")).Where(x => x.Success)
                .GroupBy(x => x.Groups[1].Value).ToDictionary(x => x.Key, x => x.First().Value);
            var src = new Source
            {
                Kind = "pratham", Where = lang, Site = "github.com/" + PbRepo, CheckedUtc = DateTime.UtcNow,
                Url = $"https://github.com/{PbRepo}/tree/master/{lang}",
                Book = $"Pratham Books stories – {LangNames[lang]}",
            };
            int other = 0;
            // "0102 | [title](link on StoryWeaver) | [CC-BY](…)": only the free licences are taken
            foreach (Match row in Regex.Matches(readme, @"(?m)^(\d{4})\s*\|\s*\[(.+?)\]\([^)]*\)\s*\|\s*\[?([^\]|\r\n]+)"))
            {
                var licence = row.Groups[3].Value.Trim();
                if (!byId.TryGetValue(row.Groups[1].Value, out var path)) continue;
                if (!Regex.IsMatch(licence, @"^(CC[- ]?BY|CC0|Public Domain|PD)$", RegexOptions.IgnoreCase)) { other++; continue; }
                src.Stories.Add(new StoryRef { Page = path, Title = row.Groups[2].Value.Trim() });
            }
            if (src.Stories.Count == 0) continue;
            src.Licence = new LicenceInfo
            {
                Level = "free", India = true, Us = true, Author = "Pratham Books (StoryWeaver)", Notice = "Creative Commons Attribution 4.0 (CC BY 4.0)",
                Text = "✅ Free to use everywhere, also in videos that earn money – on one condition: the writer, the illustrator, the translator and " +
                       "Pratham Books must be named (licence CC BY 4.0). The studio writes that credit for every story; put it into the description of the video." +
                       (other > 0 ? $" {other} stories with another licence were left out." : ""),
            };
            result.Add(src);
        }
        if (result.Count == 0) throw new ArgumentException("No free story was found in this repository.");
        return result;
    }

    private sealed record Content(string Text, List<Pic> Pics, string Title, string Credit);
    public sealed record Pic(string Start, string Url);

    private static async Task<Content> PrathamStoryAsync(Source src, string page, CancellationToken ct)
    {
        var md = (await GetTextAsync($"https://raw.githubusercontent.com/{PbRepo}/master/{page}", ct)).Replace("\r", "");
        var id = Regex.Match(page, @"/(\d{4})_").Groups[1].Value;
        var pages = Regex.Split(md, @"(?m)^##[ \t]*$").ToList();
        var title = Regex.Match(pages[0], @"(?m)^#\s+(.+)$") is { Success: true } t ? t.Groups[1].Value.Trim() : page;
        string meta = pages.Count > 1 && pages[^1].Contains("License", StringComparison.OrdinalIgnoreCase) ? pages[^1] : "";
        if (meta.Length > 0) pages.RemoveAt(pages.Count - 1);
        string Field(string name) => Regex.Match(meta, $@"(?m)^\*\s*{name}\s*:\s*(.+)$") is { Success: true } f ? Regex.Replace(f.Groups[1].Value, @"[\[\]]", "").Trim() : "";
        // page 1 of the book = picture 01 of the picture bank, also when a page has no words
        var raw = new List<string>();
        var urls = new List<string>();
        for (int i = 1; i < pages.Count; i++)
        {
            urls.Add($"{PbImages}/{id}/{i:00}.jpg");
            raw.Add($"⟦PIC{urls.Count - 1}⟧ " + pages[i]);
        }
        var (text, pics) = Assemble(raw, urls);
        var licence = Field("License") is { Length: > 0 } l ? l.Replace("CC-BY", "CC BY 4.0") : "CC BY 4.0";
        var credit = $"Text: {(Field("Text") is { Length: > 0 } w ? w : "unknown")}" +
                     (Field("Illustration") is { Length: > 0 } il ? $" · Illustration: {il}" : "") +
                     (Field("Translation") is { Length: > 0 } tr ? $" · Translation: {tr}" : "") +
                     $" · Published by Pratham Books on StoryWeaver (storyweaver.org.in) · Licence: {licence}";
        return new Content(text, pics, title, credit);
    }

    // ------------------------------------------------------------------------------------------ a Project Gutenberg book (GutenbergSource)
    private static async Task<string> TeiAsync(string repo, string branch, string file, bool fresh, CancellationToken ct)
    {
        var cache = CacheFile("tei", repo + "|" + file, ".tei");
        if (!fresh && File.Exists(cache)) return await File.ReadAllTextAsync(cache, ct);
        var tei = await GetTextAsync($"https://raw.githubusercontent.com/{repo}/{branch}/{Uri.EscapeDataString(file)}", ct);
        try { await File.WriteAllTextAsync(cache, tei, new UTF8Encoding(false), ct); } catch (IOException) { /* read again next time */ }
        return tei;
    }

    private static string TeiPlain(string s) =>
        Regex.Replace(Regex.Replace(WebUtility.HtmlDecode(Regex.Replace(s, "<[^>]+>", " ")), @"&[a-zA-Z0-9]+;", " "), @"\s+", " ").Trim();

    private static string Attr(string attrs, string name) =>
        Regex.Match(attrs, $@"\b{name}\s*=\s*(?:""([^""]*)""|'([^']*)'|([^\s>]+))", RegexOptions.IgnoreCase) is { Success: true } m
            ? (m.Groups[1].Success ? m.Groups[1].Value : m.Groups[2].Success ? m.Groups[2].Value : m.Groups[3].Value) : "";

    /// <summary>The chapters of a TEI book: (title, the chapter as TEI).</summary>
    private static List<(string Title, string Body)> TeiChapters(string tei)
    {
        int body = tei.IndexOf("<body", StringComparison.OrdinalIgnoreCase);
        int back = tei.IndexOf("<back", StringComparison.OrdinalIgnoreCase);
        var main = tei[(body < 0 ? 0 : body)..(back > body ? back : tei.Length)];
        var starts = Regex.Matches(main, @"<div1\b([^>]*)>", RegexOptions.IgnoreCase).ToList();
        var all = new List<(string Type, string Title, string Body)>();
        for (int i = 0; i < starts.Count; i++)
        {
            var block = main[(starts[i].Index + starts[i].Length)..(i + 1 < starts.Count ? starts[i + 1].Index : main.Length)];
            // the heads before the first paragraph (or the first part inside the chapter): "I" + "Life's Secret" - without footnotes
            int firstP = Regex.Match(block, @"<p\b|<div2\b", RegexOptions.IgnoreCase) is { Success: true } p ? p.Index : Math.Min(block.Length, 600);
            var top = Regex.Replace(block[..firstP], @"<note\b[\s\S]*?</note>", " ", RegexOptions.IgnoreCase);
            var heads = Regex.Matches(top, @"<head\b[^>]*>([\s\S]*?)</head>", RegexOptions.IgnoreCase).Select(h => TeiPlain(h.Groups[1].Value)).Where(h => h.Length > 0).Take(2).ToList();
            var title = heads.Count == 0 ? Attr(starts[i].Groups[1].Value, "n") : string.Join(". ", heads);
            all.Add((Attr(starts[i].Groups[1].Value, "type").ToLowerInvariant(), title.Length > 0 ? title : $"Part {i + 1}", block));
        }
        // (only the first chapter of such a file says type=Chapter; the ones after it carry no type and are chapters too)
        var chapters = all.Where(c => c.Type is "" or "chapter" or "story" or "tale" && c.Body.Length > 400).ToList();
        if (chapters.Count == 0)      // a book that does not name its chapters: every long part that is not the contents list
            chapters = all.Where(c => c.Body.Length > 3000 && !Regex.IsMatch(c.Title, @"^(contents|illustrations|preface|index|notes?)\b", RegexOptions.IgnoreCase)).ToList();
        return chapters.Select(c => (c.Title, c.Body)).ToList();
    }

    private static async Task<Source> ReadGutenbergAsync(string repo, CancellationToken ct)
    {
        JsonElement tree = default;
        string branch = "";
        foreach (var b in new[] { "main", "master" })
        {
            try { tree = await GetAsync($"https://api.github.com/repos/{repo}/git/trees/{b}?recursive=1", ct); branch = b; break; }
            catch (ArgumentException) { /* the other branch name */ }
        }
        if (branch.Length == 0) throw new ArgumentException($"GitHub has no repository “{repo}”.");
        var paths = tree.GetProperty("tree").EnumerateArray().Select(x => (Path: x.GetProperty("path").GetString() ?? "", Dir: x.GetProperty("type").GetString() == "tree")).ToList();
        var file = paths.FirstOrDefault(x => !x.Dir && !x.Path.Contains('/') && x.Path.EndsWith(".tei", StringComparison.OrdinalIgnoreCase)).Path;
        if (string.IsNullOrEmpty(file)) throw new ArgumentException("This repository has no book file the studio can read (a .tei file).");
        var dirs = paths.Where(x => x.Dir && Regex.IsMatch(x.Path, @"(^|/)images(@\d)?$")).Select(x => x.Path).ToList();
        var imageDir = dirs.FirstOrDefault(d => d.EndsWith("@1")) ?? dirs.FirstOrDefault() ?? "";

        // README.adoc: "|Author |Lal Behari Day (1826–1894)", "|Illustrator |Warwick Goble (1862–1943)", "free from copyright in the U.S."
        var readme = await GetTextAsync($"https://raw.githubusercontent.com/{repo}/{branch}/README.adoc", ct);
        string Row(string name) => Regex.Match(readme, $@"(?m)^\|{name}\s*\|(.+)$") is { Success: true } r ? r.Groups[1].Value.Trim() : "";
        var title = Row("Title") is { Length: > 0 } tt ? tt : repo.Split('/')[1];
        var people = new List<(string Role, string Name, int? Died)>();
        foreach (var role in new[] { "Author", "Illustrator", "Translator", "Editor" })
            foreach (Match r in Regex.Matches(readme, $@"(?m)^\|{role}\s*\|(.+)$"))
            {
                var v = r.Groups[1].Value.Trim();
                var years = Regex.Match(v, @"\((?:[^)]*?)(\d{4})?\s*[–-]\s*(\d{4})\)");
                people.Add((role, Regex.Replace(v, @"\s*\([^)]*\)\s*$", ""), years.Groups[2].Success ? int.Parse(years.Groups[2].Value) : null));
            }
        int now = DateTime.UtcNow.Year;
        var lic = new LicenceInfo
        {
            Us = Regex.IsMatch(readme, @"free from copyright in the U\.?S", RegexOptions.IgnoreCase),
            Author = string.Join(", ", people.Select(p => $"{p.Name}{(p.Role == "Author" ? "" : " (" + p.Role.ToLowerInvariant() + ")")}")),
            Notice = "free from copyright in the USA (Project Gutenberg)",
        };
        if (people.Count > 0 && people.All(p => p.Died is not null)) lic.Died = people.Max(p => p.Died);
        lic.India = lic.Died is { } d && d + 60 < now;
        lic.Level = lic.India && lic.Us ? "free" : "none";
        var who = people.Count == 0 ? "author not found in the repository" : string.Join(", ", people.Select(p => $"{p.Name}{(p.Died is { } y ? $" (died {y})" : " (no year of death given)")}"));
        lic.Text = lic.Level == "free"
            ? $"✅ Free to use – in India and in the USA (YouTube). {who}. The repository says: free from copyright in the USA; in India a book is free 60 years after its author and illustrator died."
            : $"⛔ Not shown to be free in India. {who}. {(lic.Us ? "It is free in the USA, but in" : "In")} India a book is free only 60 years after the year its author and illustrator died.";

        var chapters = TeiChapters(await TeiAsync(repo, branch, file, true, ct));
        return new Source
        {
            Kind = "gutenberg", Url = "https://github.com/" + repo, Site = "github.com/" + repo, Book = title, CheckedUtc = DateTime.UtcNow,
            Where = $"{repo}|{branch}|{file}|{imageDir}", Licence = lic,
            Stories = chapters.Select((c, i) => new StoryRef { Page = (i + 1).ToString(), Title = c.Title }).ToList(),
        };
    }

    private static async Task<Content> GutenbergStoryAsync(Source src, string page, bool fresh, CancellationToken ct)
    {
        var w = src.Where.Split('|');
        var chapters = TeiChapters(await TeiAsync(w[0], w[1], w[2], fresh, ct));
        if (!int.TryParse(page, out var n) || n < 1 || n > chapters.Count) throw new ArgumentException("This book has no such chapter any more – press ↻ Check again in ⚙ Settings → 📚 Story sites.");
        var (title, body) = chapters[n - 1];
        var urls = new List<string>();
        body = Regex.Replace(body, @"<note\b[\s\S]*?</note>", " ", RegexOptions.IgnoreCase);
        body = Regex.Replace(body, @"<figure\b([^>]*)>[\s\S]*?</figure>", m =>
        {
            // <figure id=p001> = images/p001.jpg · <figure rend="image(images/x.png)"> = that file
            var named = Regex.Match(Attr(m.Groups[1].Value, "rend"), @"image\(([^)]+)\)");
            var name = named.Success ? Path.GetFileName(named.Groups[1].Value) : Attr(m.Groups[1].Value, "id") is { Length: > 0 } id ? id + ".jpg" : "";
            if (name.Length == 0 || w[3].Length == 0) return " ";
            urls.Add($"https://raw.githubusercontent.com/{w[0]}/{w[1]}/{string.Join("/", w[3].Split('/').Select(Uri.EscapeDataString))}/{Uri.EscapeDataString(name)}");
            return $" ⟦PIC{urls.Count - 1}⟧ ";
        }, RegexOptions.IgnoreCase);
        body = Regex.Replace(body, @"<head\b[\s\S]*?</head>", " ", RegexOptions.IgnoreCase);
        var paragraphs = Regex.Split(body, @"<p\b[^>]*>|</p>|<div\d\b[^>]*>|</div\d>|<lg\b[^>]*>|</lg>", RegexOptions.IgnoreCase).Select(TeiPlain);
        var (text, pics) = Assemble(paragraphs, urls);
        return new Content(text, pics, title, $"From the book “{src.Book}” by {src.Licence.Author} – public domain. Text from the Project Gutenberg edition.");
    }

    // ------------------------------------------------------------------------------------------ adding and removing sites
    public sealed record AddResult(List<Source> Added, List<string> Skipped);

    /// <summary>
    /// Checks the copyright of the site at this address and puts it on the list (or refreshes it). Throws
    /// ArgumentException with the reason when nothing of it is free. One address can add several entries: a language
    /// each for the Pratham Books repository, a book each for the first page of a Wikisource.
    /// </summary>
    public static async Task<AddResult> AddAsync(string? url, CancellationToken ct)
    {
        var added = new List<Source>();
        var skipped = new List<string>();
        void Keep(Source s)
        {
            lock (Lock)
            {
                int at = _data.Sources.FindIndex(x => x.Url == s.Url);
                if (at >= 0) _data.Sources[at] = s; else _data.Sources.Add(s);
                _data.Seeded = true;
                Save();
            }
            added.Add(s);
        }

        var u = Link(url);
        if (GitHub(u) is { } gh)
        {
            if (gh.Repo.Equals(PbRepo, StringComparison.OrdinalIgnoreCase))
                foreach (var s in await ReadPrathamAsync(gh.Tail, ct)) Keep(s);
            else if (gh.Repo.StartsWith("GutenbergSource/", StringComparison.OrdinalIgnoreCase))
            {
                var s = await ReadGutenbergAsync(gh.Repo, ct);
                if (s.Licence.Level == "none") throw new ArgumentException($"“{s.Book}” was not added. {s.Licence.Text}");
                if (s.Stories.Count == 0) throw new ArgumentException($"“{s.Book}” was not added: the studio found no chapters in its book file.");
                Keep(s);
            }
            else throw new ArgumentException("This GitHub repository is not a story collection the studio knows. " + WhatWorks);
            return new AddResult(added, skipped);
        }

        var a = Parse(url);
        if (await SiteBooksAsync(a, ct) is { } books)
        {
            // the first page of the site: every book it shows, each one checked on its own (a short wait between them,
            // so the site does not turn the studio away)
            foreach (var book in books.Take(MaxSiteBooks))
            {
                try
                {
                    var s = await ReadBookAsync(a, book, ct);
                    if (s.Licence.Level == "none") skipped.Add($"{book} (not shown to be free)");
                    else Keep(s);
                }
                catch (Exception ex) when (ex is ArgumentException or IOException or HttpRequestException or JsonException) { skipped.Add($"{book} (could not be read)"); }
                await Task.Delay(1200, ct);
            }
            if (added.Count == 0) throw new ArgumentException("No free book was found on the first page of this site." + (skipped.Count > 0 ? " Looked at: " + string.Join(", ", skipped) + "." : ""));
            return new AddResult(added, skipped);
        }

        var one = await ReadBookAsync(a, a.Root, ct);
        if (one.Licence.Level == "none") throw new ArgumentException($"“{one.Book}” was not added. {one.Licence.Text}");
        Keep(one);
        return new AddResult(added, skipped);
    }

    public static bool Remove(string? url)
    {
        lock (Lock)
        {
            int n = _data.Sources.RemoveAll(x => x.Url == url);
            _data.Seeded = true;      // an emptied list stays empty
            Save();
            return n > 0;
        }
    }

    /// <summary>The first time: the list starts with the studio's first story site.</summary>
    private static async Task SeedAsync(CancellationToken ct)
    {
        if (_data.Seeded || DateTime.UtcNow - _seedTriedUtc < TimeSpan.FromMinutes(5)) return;
        await SeedGate.WaitAsync(ct);
        try
        {
            if (_data.Seeded || DateTime.UtcNow - _seedTriedUtc < TimeSpan.FromMinutes(5)) return;
            _seedTriedUtc = DateTime.UtcNow;
            using var limit = CancellationTokenSource.CreateLinkedTokenSource(ct);
            limit.CancelAfter(TimeSpan.FromSeconds(60));
            foreach (var first in FirstSources)
            {
                try { await AddAsync(first, limit.Token); }
                catch (Exception) when (!limit.IsCancellationRequested) { /* this one could not be read or is not free: the others are still tried */ }
            }
        }
        catch (Exception) { /* no internet now: tried again later */ }
        finally { SeedGate.Release(); }
    }

    /// <summary>The address as the list keeps it (to see which suggestions are on the list already).</summary>
    private static string Canon(string url)
    {
        try
        {
            var u = Link(url);
            if (GitHub(u) is { } gh) return "https://github.com/" + gh.Repo;
            var a = Parse(url);
            return a.UrlOf(a.Root);
        }
        catch (ArgumentException) { return url; }
    }

    private static object View()
    {
        lock (Lock)
            return new
            {
                sources = _data.Sources.Select(s => new
                {
                    url = s.Url, site = s.Site, book = s.Book, kind = s.Kind, licence = s.Licence, checkedUtc = s.CheckedUtc,
                    stories = s.Stories.Select(x => new { title = x.Title, page = x.Page }),
                }).ToList(),
                suggestions = Suggestions.Where(g => _data.Sources.All(s => !s.Url.Equals(Canon(g.Url), StringComparison.OrdinalIgnoreCase)
                                                                            && !(s.Kind == "pratham" && Canon(g.Url).EndsWith(PbRepo, StringComparison.OrdinalIgnoreCase))))
                    .Select(g => new { title = g.Title, kind = g.Kind, url = g.Url }).ToList(),
                partChars = PartChars,
                pictures = _data.Pictures,
            };
    }

    // ------------------------------------------------------------------------------------------ the text of a story
    /// <summary>Takes an element with one of these classes (or tags) out of the page, with everything inside it (the picture marks in it stay).</summary>
    private static string RemoveElements(string html, Regex open, Func<string, bool>? onlyIf = null)
    {
        int from = 0;
        while (from < html.Length)
        {
            var m = open.Match(html, from);
            if (!m.Success) break;
            var tag = m.Groups["tag"].Value;
            var inner = new Regex($@"<(/?){Regex.Escape(tag)}\b[^>]*>", RegexOptions.IgnoreCase);
            int depth = 1, at = m.Index + m.Length, end = -1;
            while (depth > 0)
            {
                var n = inner.Match(html, at);
                if (!n.Success) break;
                at = n.Index + n.Length;
                if (n.Groups[1].Value == "/") depth--;
                else if (!n.Value.EndsWith("/>")) depth++;
                if (depth == 0) end = at;
            }
            if (end < 0) { from = m.Index + m.Length; continue; }      // a tag that is never closed: left alone
            var block = html[m.Index..end];
            if (onlyIf is not null && !onlyIf(block)) { from = m.Index + m.Length; continue; }
            var marks = string.Concat(PicMark.Matches(block).Select(x => x.Value));
            html = html[..m.Index] + (marks.Length > 0 ? $"<p>{marks}</p>" : " ") + html[end..];
            from = m.Index;
        }
        return html;
    }

    private static readonly Regex PicMark = new(@"⟦PIC(\d+)⟧");

    private static string PlainOf(string html) =>
        Regex.Replace(WebUtility.HtmlDecode(Regex.Replace(html, "<[^>]+>", " ")), @"\s+", " ").Trim();

    private static readonly Regex SiteBoxes = new(
        @"<(?<tag>div|span|table|sup|ol|ul|section|dl)\b[^>]*\bclass=""[^""]*(?<![\w-])(wikisource-header-template|headertemplate|footertemplate|ws-noexport|licenseContainer|licensetpl|catlinks|sister-project|navbox|toc|noprint)(?![\w-])[^""]*""[^>]*>",
        RegexOptions.IgnoreCase);
    private static readonly Regex Clutter = new(
        @"<(?<tag>div|span|table|sup|ol|ul|figure|section|dl)\b[^>]*\bclass=""[^""]*(?<![\w-])(pagenum|reference|references|mw-references-wrap|mw-editsection|img-center|img-left|img-right|img-float|floatleft|floatright|floatnone|thumb|thumbinner|mw-empty-elt)(?![\w-])[^""]*""[^>]*>",
        RegexOptions.IgnoreCase);
    private static readonly Regex WholeTags = new(@"<(?<tag>table|figure|h[1-6]|sup|script|noscript)\b[^>]*>", RegexOptions.IgnoreCase);
    private static readonly Regex Centred = new(@"<(?<tag>div|center|p)\b[^>]*(\bclass=""[^""]*(wst-center|center|wst-right|wst-c\b)[^""]*""|text-align:\s*(center|right))[^>]*>|<(?<tag>center)\b[^>]*>", RegexOptions.IgnoreCase);

    /// <summary>
    /// Paragraphs that may carry "⟦PICn⟧" marks → the story text (blank line between paragraphs) and, for every mark,
    /// the words the paragraph it belongs to starts with (a picture between two paragraphs belongs to the next one).
    /// </summary>
    private static (string Text, List<Pic> Pics) Assemble(IEnumerable<string> rawParagraphs, IReadOnlyList<string> urls)
    {
        var paragraphs = new List<string>();
        var at = new List<(int Para, string Url)>();
        var waiting = new List<string>();
        foreach (var raw in rawParagraphs)
        {
            foreach (Match m in PicMark.Matches(raw))
                if (int.TryParse(m.Groups[1].Value, out var n) && n < urls.Count) waiting.Add(urls[n]);
            var p = Regex.Replace(PicMark.Replace(raw, " "), @"\s+", " ").Trim();
            if (!p.Any(char.IsLetter)) continue;
            paragraphs.Add(p);
            at.AddRange(waiting.Select(u => (paragraphs.Count - 1, u)));
            waiting.Clear();
        }
        if (paragraphs.Count > 0) at.AddRange(waiting.Select(u => (paragraphs.Count - 1, u)));
        var pics = new List<Pic>();
        foreach (var (para, url) in at)
        {
            // the first words of the paragraph, without an opening quote and up to the first closing one
            var start = paragraphs[para].TrimStart('"', '“', '‘', '\'', '—', '–', '-', ' ', '«');
            int cut = start.IndexOfAny(new[] { '"', '”', '’', '»', '“', '‘' }, Math.Min(8, start.Length));
            start = start[..Math.Min(start.Length, cut >= 8 ? Math.Min(cut, 28) : 28)].Trim();
            if (start.Length >= 6 && pics.All(x => x.Start != start)) pics.Add(new Pic(start, url));
        }
        return (string.Join("\n\n", paragraphs), pics);
    }

    /// <summary>The story of a Wikisource page as plain paragraphs: no page numbers, headings or site boxes; its pictures as marks.</summary>
    internal static (string Text, List<Pic> Pics) TextOf(string html)
    {
        html = Regex.Replace(html, @"<!--[\s\S]*?-->|<style\b[\s\S]*?</style>|<link\b[^>]*>", "");
        html = RemoveElements(html, SiteBoxes);        // (the author's photo in the header is not a picture of the story)
        // every real picture of the story (not an icon) leaves a mark where it stands
        var urls = new List<string>();
        html = Regex.Replace(html, @"<img\b[^>]*>", m =>
        {
            var src = WebUtility.HtmlDecode(Attr(m.Value, "src"));
            if (!int.TryParse(Attr(m.Value, "width"), out var w) || w < 150 || src.Length == 0) return " ";
            if (src.StartsWith("//")) src = "https:" + src;
            if (!src.StartsWith("https://", StringComparison.OrdinalIgnoreCase) || !Regex.IsMatch(src, @"^https://[a-z.]*(wikimedia|wikisource)\.org/", RegexOptions.IgnoreCase)) return " ";
            urls.Add(src.Split('?')[0]);
            return $" ⟦PIC{urls.Count - 1}⟧ ";
        }, RegexOptions.IgnoreCase);
        html = RemoveElements(html, Clutter);
        html = RemoveElements(html, WholeTags);
        // a short centred or right-hand block is a heading / chapter number / signature, not story text
        html = RemoveElements(html, Centred, block => PlainOf(PicMark.Replace(block, "")).Length <= 60);
        html = Regex.Replace(html, @"<br\s*/?>", "\n", RegexOptions.IgnoreCase);
        html = Regex.Replace(html, @"</(p|div|li|dd|dt|blockquote|tr)\s*>|<(p|div|blockquote)\b[^>]*>", "\n\n", RegexOptions.IgnoreCase);
        var text = WebUtility.HtmlDecode(Regex.Replace(html, "<[^>]+>", ""));
        text = text.Replace("​", "").Replace("﻿", "").Replace("­", "").Replace(' ', ' ').Replace("\r", "");
        return Assemble(Regex.Split(text, @"\n[ \t]*\n"), urls);
    }

    /// <summary>
    /// The story cut into parts, each short enough for one video: whole paragraphs, short ones joined (a scene is not
    /// made of one small sentence), a very long paragraph cut between sentences. Nothing is left out or reworded.
    /// </summary>
    internal static List<string> Parts(string text)
    {
        var blocks = new List<string>();
        var cur = new StringBuilder();
        void Flush() { if (cur.Length > 0) { blocks.Add(cur.ToString()); cur.Clear(); } }
        foreach (var para in text.Split("\n\n", StringSplitOptions.RemoveEmptyEntries))
        {
            if (para.Length > BlockChars * 4)
            {
                Flush();
                foreach (var s in StoryToScenes.Sentences(para))
                {
                    if (cur.Length > 0 && cur.Length + s.Length + 1 > BlockChars * 3) Flush();
                    cur.Append(cur.Length > 0 ? " " : "").Append(s);
                }
                Flush();
                continue;
            }
            if (cur.Length > 0 && cur.Length + para.Length > BlockChars * 3) Flush();
            cur.Append(cur.Length > 0 ? " " : "").Append(para);
            if (cur.Length >= BlockChars) Flush();
        }
        Flush();

        // parts of about the same length (not three full ones and a tiny last one)
        int total = blocks.Sum(b => b.Length);
        int want = Math.Max(1, (int)Math.Ceiling(total / (PartChars * 0.88)));
        int target = total / want;
        var parts = new List<string>();
        var part = new List<string>();
        int chars = 0;
        foreach (var b in blocks)
        {
            if (part.Count > 0 && (chars + b.Length > PartChars || part.Count >= PartBlocks || chars + b.Length / 2 > target && parts.Count < want - 1))
            {
                parts.Add(string.Join("\n\n", part));
                part.Clear();
                chars = 0;
            }
            part.Add(b);
            chars += b.Length;
        }
        if (part.Count > 0) parts.Add(string.Join("\n\n", part));
        return parts;
    }

    private static string CacheFile(string host, string page, string ext = ".json") =>
        Path.Combine(_cacheDir ?? Path.GetTempPath(), Convert.ToHexString(SHA1.HashData(Encoding.UTF8.GetBytes(host + "|" + page)))[..24] + ext);

    private static async Task<Content> ContentAsync(Source src, string page, bool fresh, CancellationToken ct)
    {
        var file = CacheFile(src.Url, page);
        if (!fresh && File.Exists(file))
        {
            try
            {
                if (JsonSerializer.Deserialize<Content>(await File.ReadAllTextAsync(file, ct), Json) is { Text.Length: > 0 } kept) return kept;
            }
            catch (JsonException) { /* read from the site again */ }
        }
        Content c;
        if (src.Kind == "pratham") c = await PrathamStoryAsync(src, page, ct);
        else if (src.Kind == "gutenberg") c = await GutenbergStoryAsync(src, page, fresh, ct);
        else
        {
            var a = Parse(src.Url);
            var parse = await ParsePageAsync(a, page, "text", ct);
            var (text, pics) = TextOf(parse.GetProperty("text").GetString() ?? "");
            var title = page == src.Book ? src.Book : $"{src.Book} – {page[(src.Book.Length + 1)..].Replace("/", " – ")}";
            c = new Content(text, pics, title, src.Licence.Author.Length > 0 ? $"By {src.Licence.Author}." : "");
        }
        try { await File.WriteAllTextAsync(file, JsonSerializer.Serialize(c, Json), new UTF8Encoding(false), ct); } catch (IOException) { /* read again next time */ }
        return c;
    }

    /// <summary>Where the story is on its site (the address a reader opens).</summary>
    private static string LinkOf(Source src, string page) => src.Kind switch
    {
        "pratham" => $"https://github.com/{PbRepo}/blob/master/{page}",
        "gutenberg" => src.Url,
        _ => Parse(src.Url).UrlOf(page),
    };

    /// <summary>🖼 A picture of the story, kept as a reference-only picture: its id, or null when it could not be fetched.</summary>
    private static async Task<string?> ReferenceAsync(string url, string from, CancellationToken ct)
    {
        var id = Convert.ToHexString(SHA1.HashData(Encoding.UTF8.GetBytes(url)))[..16].ToLowerInvariant();
        if (LinePictures.PathOf(id) is not null) return id;
        try
        {
            using var r = await SendAsync(url, ct);
            if (!r.IsSuccessStatusCode || r.Content.Headers.ContentLength > 12 << 20) return null;
            return LinePictures.AddReferencePicture(id, await r.Content.ReadAsByteArrayAsync(ct), from) ? id : null;
        }
        catch (Exception ex) when (ex is HttpRequestException or IOException or TaskCanceledException && !ct.IsCancellationRequested) { return null; }
    }

    // ------------------------------------------------------------------------------------------ endpoints
    private static bool Local(HttpContext http)
    {
        var ip = http.Connection.RemoteIpAddress;
        return ip is null || IPAddress.IsLoopback(ip) || ip.Equals(http.Connection.LocalIpAddress);
    }

    public sealed record SourceRequest(string? Url, string? Replace = null);
    public sealed record SettingsRequest(bool? Pictures);

    public static void Map(WebApplication app)
    {
        // the story sites with their stories (the list on the Story step and in ⚙ Settings)
        app.MapGet("/api/storylib", async (CancellationToken ct) =>
        {
            await SeedAsync(ct);
            return Results.Json(View(), Web);
        });

        // ⚙ Settings: a story site is checked for copyright and added (this PC only)
        app.MapPost("/api/storylib/sources", async (SourceRequest body, HttpContext http, CancellationToken ct) =>
        {
            if (!Local(http)) return Results.StatusCode(403);
            try
            {
                var r = await AddAsync(body?.Url, ct);
                // ✏ "change the address": the new one was checked and added - only now the old one is taken off the list
                // (a new address that is not free or cannot be read throws above, and the old one stays)
                if (!string.IsNullOrWhiteSpace(body?.Replace) && r.Added.All(s => s.Url != body!.Replace)) Remove(body!.Replace);
                return Results.Json(new
                {
                    added = r.Added.Select(s => new { url = s.Url, book = s.Book, licence = s.Licence, stories = s.Stories.Count }),
                    skipped = r.Skipped, list = View(),
                }, Web);
            }
            catch (ArgumentException ex) { return Results.BadRequest(new { error = ex.Message, list = View() }); }
            catch (Exception ex) when (ex is HttpRequestException or IOException or TaskCanceledException or JsonException)
            {
                return Results.BadRequest(new { error = "The story site could not be reached – check the internet connection and try again. (" + ex.Message + ")", list = View() });
            }
        });

        app.MapDelete("/api/storylib/sources", (string url, HttpContext http) =>
        {
            if (!Local(http)) return Results.StatusCode(403);
            Remove(url);
            return Results.Json(View(), Web);
        });

        // ⚙ Settings: 🔎 find a book anywhere on a Wikisource by words of its title (each result is checked when it is added)
        app.MapGet("/api/storylib/search", async (string site, string q, CancellationToken ct) =>
        {
            var words = (q ?? "").Trim();
            if (words.Length is < 2 or > 80) return Results.BadRequest(new { error = "Type a word of the book's or the story's name first." });
            if (!Regex.IsMatch(site ?? "", "^[a-z]{2,3}$")) return Results.BadRequest(new { error = "Choose the language of the site first." });
            try
            {
                var a = new Address($"{site}.wikisource.org", "");
                var d = await GetAsync($"{a.Api}?action=query&list=search&srnamespace=0&srlimit=50&srprop=&srsearch={Q(words)}&format=json&formatversion=2", ct);
                var books = new List<string>();
                if (d.TryGetProperty("query", out var qq) && qq.TryGetProperty("search", out var hits))
                    foreach (var h in hits.EnumerateArray())
                    {
                        var root = (h.GetProperty("title").GetString() ?? "").Split('/')[0];
                        if (root.Length > 0 && !books.Contains(root) && books.Count < 24) books.Add(root);
                    }
                return Results.Json(new { books = books.Select(b => new { title = b, url = a.UrlOf(b) }) }, Web);
            }
            catch (Exception ex) when (ex is HttpRequestException or IOException or TaskCanceledException or JsonException or ArgumentException)
            {
                return Results.BadRequest(new { error = "The site could not be searched – check the internet connection and try again. (" + ex.Message + ")" });
            }
        });

        // ⚙ Settings: 🖼 use the pictures of a story as reference pictures - on / off
        app.MapPost("/api/storylib/settings", (SettingsRequest body, HttpContext http) =>
        {
            if (!Local(http)) return Results.StatusCode(403);
            lock (Lock)
            {
                if (body?.Pictures is { } on) _data.Pictures = on;
                Save();
            }
            return Results.Json(View(), Web);
        });

        // one story: its whole text, the parts it is animated in, where it was collected from, its reference pictures
        app.MapGet("/api/storylib/story", async (string url, string page, bool? fresh, CancellationToken ct) =>
        {
            Source? src;
            bool usePictures;
            lock (Lock) { src = _data.Sources.FirstOrDefault(s => s.Url == url); usePictures = _data.Pictures; }
            if (src is null) return Results.NotFound(new { error = "This story site is not on the list any more (⚙ Settings → 📚 Story sites)." });
            bool known = src.Kind == "wikisource" ? page == src.Book || page.StartsWith(src.Book + "/", StringComparison.Ordinal) : src.Stories.Any(s => s.Page == page);
            if (!known) return Results.BadRequest(new { error = "This story does not belong to that site." });
            try
            {
                var c = await ContentAsync(src, page, fresh == true, ct);
                if (c.Text.Length < 40)
                    return Results.BadRequest(new { error = "This page has no story text – it is a list of other pages. Choose one of the stories below it in the list." });
                var parts = Parts(c.Text);
                var link = LinkOf(src, page);
                var title = src.Kind == "gutenberg" ? $"{src.Book} – {c.Title}" : c.Title;

                // 🖼 the story's own pictures → reference pictures (never shown), each with the words its paragraph starts with
                var refs = new List<(Pic Pic, string Id)>();
                if (usePictures && c.Pics.Count > 0)
                {
                    // (a story with more pictures than are kept: evenly from the beginning to the end)
                    var chosen = c.Pics.Count <= MaxPictures ? c.Pics
                        : Enumerable.Range(0, MaxPictures).Select(i => c.Pics[i * c.Pics.Count / MaxPictures]).ToList();
                    foreach (var p in chosen)
                        if (await ReferenceAsync(p.Url, link, ct) is { } id) refs.Add((p, id));
                }
                var partPics = parts.Select(part => refs.Where(r => part.Contains(r.Pic.Start, StringComparison.Ordinal))
                    .Select(r => new { start = r.Pic.Start, id = r.Id }).ToList()).ToList();
                int used = partPics.Sum(x => x.Count);

                // 📌 where the story was collected from: shown with the story, written into the video's log and credits file
                var licenceShort = src.Kind == "pratham" ? "" : src.Licence.Level == "free" ? " Public domain in India and in the USA."
                    : src.Licence.Level == "india" ? " Public domain in India (not shown to be free in the USA)." : "";
                var credit = c.Credit.Length == 0 ? "" : " " + c.Credit.TrimEnd('.') + ".";
                var source = $"Story: “{title}”. Collected from {src.Site} – {Uri.UnescapeDataString(link)} .{licenceShort}{credit}" +
                             (used > 0 ? $" {used} picture(s) of the story on that site were looked at as a reference for the light and colours only – they are not shown and not redrawn; every drawing is the studio's own." : "");
                return Results.Json(new
                {
                    title, book = src.Book, page, link, site = src.Site, licence = src.Licence, credit = c.Credit, source,
                    chars = c.Text.Length, text = c.Text, parts, partPics,
                    pictures = new { found = c.Pics.Count, used, on = usePictures },
                }, Web);
            }
            catch (ArgumentException ex) { return Results.BadRequest(new { error = ex.Message }); }
            catch (Exception ex) when (ex is HttpRequestException or IOException or TaskCanceledException or JsonException)
            {
                return Results.BadRequest(new { error = "The story could not be read from the site – check the internet connection and try again. (" + ex.Message + ")" });
            }
        });
    }
}
