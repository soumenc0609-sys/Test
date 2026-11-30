using System.Collections.Concurrent;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;
using AnimatedVideoStudio.Models;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// 🌐 Reference pictures from the internet, for every sentence of a story.
///
/// For each scene the studio reads what must be seen - first the 🖼 picture box ("- a dry canal - an old ghat …"),
/// else the spoken sentences one by one - finds the things and places named there (the same word lists that plan
/// the scenes: Bengali, Hindi, English), and searches the open picture collections for each of them, always as an
/// Indian subject ("palanquin India", "banyan tree India"). Of the pictures that come back the best one is chosen -
/// by its title / description (names the thing, is from India, is not a map or a logo), its licence, its shape and
/// what its pixels show (Renderer2D/refpick.py) - and redrawn as a cartoon drawing. While that sentence is spoken the
/// drawing is the place of the scene: the studio's characters stand, move and speak in front of it.
///
/// Where: Wikimedia Commons and Openverse - only pictures that are public domain or free to reuse (CC0, CC BY,
/// CC BY-SA). Google's picture search is not used: it has no free door for programs, and most of what it shows may
/// not be reused. Who made each picture is written to "&lt;video id&gt;.credits.txt" next to the video.
/// Only the search words are sent ("canal India"), never the story. No AI: word lists, a search, arithmetic.
/// Pictures are kept in App_Data/references, so the same thing looks the same in every scene and is fetched once.
/// Switch: ⚙ Settings → "Search the internet for reference pictures" (App_Data/references.json), on by default.
/// </summary>
public static class ReferenceFinder
{
    private sealed record Cand(string Url, string Title, string Text, string Licence, string Author, string Page, string Source, int W, int H)
    {
        public double Score { get; set; }
    }

    public sealed record Found(string File, string Query, string Title, string Author, string Licence, string Page, string Source);

    private static readonly HttpClient Http = MakeClient();
    private static readonly ConcurrentDictionary<string, Found?> Memo = new();
    private static readonly SemaphoreSlim PickGate = new(2);
    private static string? _dir, _switchFile;
    private static bool _on = true;
    private const string Version = "v8";     // (v8: the cartoon redraw is made 3840 wide with hard-edged colour areas - the old ones were smudged)
    public const int MaxPerVideo = 40;

    private static HttpClient MakeClient()
    {
        var c = new HttpClient { Timeout = TimeSpan.FromSeconds(25) };
        c.DefaultRequestHeaders.UserAgent.ParseAdd("StoryCartoonStudio/1.0 (reference picture search)");
        return c;
    }

    /// <summary>
    /// How a story's words reach the picture:
    ///   "photo" (the usual way - the look the user chose on 2026-11-18) - a reference picture from the internet,
    ///           redrawn as a cartoon, is the place behind the characters from the moment its word is spoken
    ///   "draw"  - every scene is the studio's own 2D drawing; the places and things a line names come into the
    ///           drawing at the moment their word is spoken. Nothing is taken from the internet. Also what a scene
    ///           falls back to when no picture is found.
    ///   "off"   - the scene as planned from all its words at once, unchanged from start to end
    /// </summary>
    public static string Mode { get; private set; } = "photo";
    public static bool Enabled => Mode != "off";
    public static bool Photos => Mode == "photo";
    public static string? Folder => _dir;

    public static void Init(string contentRoot)
    {
        _dir = Path.Combine(contentRoot, "App_Data", "references");
        _switchFile = Path.Combine(contentRoot, "App_Data", "references.json");
        try
        {
            Directory.CreateDirectory(_dir);
            if (File.Exists(_switchFile))
            {
                var t = File.ReadAllText(_switchFile);
                Mode = t.Contains("\"draw\"") ? "draw" : t.Contains("\"off\"") ? "off" : "photo";
            }
        }
        catch (Exception) { /* the usual way; the folder is made at the first search */ }
    }

    public static void SetMode(string? mode)
    {
        Mode = mode is "draw" or "off" ? mode : "photo";
        try { if (_switchFile is not null) File.WriteAllText(_switchFile, "{\"mode\":\"" + Mode + "\"}"); }
        catch (Exception) { /* stays for this run */ }
    }

    /// <summary>The studio's name for what a search phrase stands for: (object id, place id) - one of them is null.</summary>
    public static (string? Thing, string? Place) IdOf(string phrase)
    {
        var place = PlacePhrase.FirstOrDefault(p => p.Value.Equals(phrase, StringComparison.OrdinalIgnoreCase)).Key;
        if (place is not null) return (null, place);
        return (ThingPhrase.FirstOrDefault(p => p.Value.Equals(phrase, StringComparison.OrdinalIgnoreCase)).Key, null);
    }

    public static int Kept()
    {
        try { return _dir is not null && Directory.Exists(_dir) ? Directory.GetFiles(_dir, "*.png").Length : 0; }
        catch (Exception) { return 0; }
    }

    // ------------------------------------------------------------------ what to search for
    // the studio's names for places and things → the words a picture collection understands
    private static readonly Dictionary<string, string> PlacePhrase = new(StringComparer.OrdinalIgnoreCase)
    {
        ["village"] = "village huts", ["forestvillage"] = "village forest huts", ["haunted"] = "cremation ground",
        ["abandoned"] = "abandoned old house", ["jungle"] = "dense forest", ["forest"] = "forest trees", ["sea"] = "sea boat",
        ["haat"] = "village market", ["oldtown"] = "old bazaar street", ["city"] = "old city street", ["road"] = "village road",
        ["river"] = "river bank", ["mountain"] = "hills landscape", ["field"] = "paddy field", ["palace"] = "palace courtyard",
        ["temple"] = "old temple", ["beach"] = "sea beach", ["school"] = "village school", ["room"] = "village house interior",
        ["station"] = "railway station platform", ["eatinghouse"] = "village eating house interior", ["boatcabin"] = "country boat interior",
    };

    // The things that are scenery - big enough to be the picture behind a scene. Only these are searched for; a
    // palanquin, a cart, a lamp, a pot … stay the studio's own drawings, standing in front of the picture (the
    // people sit in them, carry them, and a photo of one would fill the screen with it).
    private static readonly Dictionary<string, string> ThingPhrase = new(StringComparer.OrdinalIgnoreCase)
    {
        ["canal"] = "canal village", ["ghat"] = "ghat river", ["grave"] = "cremation ground", ["banyan"] = "banyan tree",
        ["hut"] = "thatched hut village", ["well"] = "village well", ["tree"] = "tree village", ["pond"] = "village pond",
        ["bridge"] = "bamboo bridge", ["bamboo"] = "bamboo grove", ["palm"] = "palm trees village", ["haystack"] = "haystack village",
        ["river"] = "river bank", ["temple"] = "old temple", ["mountain"] = "hills landscape", ["road"] = "village road",
    };

    /// <summary>True for an object that a reference picture shows as part of the place (not drawn on top of it again).</summary>
    public static bool IsScenery(string prop) => ThingPhrase.ContainsKey(prop) || prop is "fog" or "grass" or "bush" or "fence" or "streetlamp";

    private static readonly HashSet<string> NotAPicture = new(StringComparer.OrdinalIgnoreCase) { "image", "plain", "studio", "night" };

    private static readonly Regex Sentence = new(@"(?<=[।॥!?.])\s+", RegexOptions.Compiled);
    private static readonly Regex Bullet = new(@"\s+[-–•]\s+|[\r\n]+|(?<=[।॥!?.])\s+", RegexOptions.Compiled);

    /// <summary>The search words for what a piece of text names (things first, then the place) - without the country.</summary>
    public static List<string> Phrases(string? text)
    {
        var list = new List<string>();
        if (string.IsNullOrWhiteSpace(text)) return list;
        try
        {
            foreach (var thing in StoryToScenes.ObjectsIn(text))
                if (ThingPhrase.TryGetValue(thing, out var p)) list.Add(p);
            var place = StoryToScenes.PlaceFromWords(text);
            if (place is not null && !NotAPicture.Contains(place) && PlacePhrase.TryGetValue(place, out var pp)) list.Add(pp);
        }
        catch (Exception) { /* a text the word lists cannot read names nothing */ }
        return list.Distinct(StringComparer.OrdinalIgnoreCase).ToList();
    }

    /// <summary>Line = the spoken line that names it (From = where in that line the word stands, 0..1) - the picture
    /// comes when the word is said. Line -1 = only the picture box asks for it: it fills time no spoken word claims.</summary>
    private sealed record Unit(int Line, double From, string Text, string Phrase);

    private static readonly Regex Word = new(@"\S+", RegexOptions.Compiled);

    /// <summary>
    /// The things and the place a spoken line names, each with the letter position of the word that names it - found
    /// by reading the line word by word: the first word after which the word lists know the thing is its word.
    /// </summary>
    public static List<(string Phrase, int At)> Located(string? line)
    {
        var found = new List<(string Phrase, int At)>();
        var all = Phrases(line);
        if (all.Count == 0) return found;
        foreach (Match w in Word.Matches(line!))
        {
            if (found.Count == all.Count) break;
            foreach (var p in Phrases(line![..(w.Index + w.Length)]))
                if (all.Contains(p, StringComparer.OrdinalIgnoreCase) && !found.Any(f => f.Phrase.Equals(p, StringComparison.OrdinalIgnoreCase)))
                    found.Add((p, w.Index));
        }
        return found;
    }

    /// <summary>What a scene must show and when: the spoken words first (each at its word), then what only the
    /// picture box names.</summary>
    private static List<Unit> UnitsOf(Scene s)
    {
        var units = new List<Unit>();
        // 1. the spoken lines: every place / thing at the word that names it
        for (int li = 0; li < s.Lines.Count; li++)
        {
            var text = s.Lines[li].Text;
            foreach (var (phrase, at) in Located(text))
            {
                // (the words around it, for the log)
                int a = Math.Max(0, text.LastIndexOfAny(new[] { '।', '.', '!', '?', ',' }, Math.Max(0, at - 1)) + 1);
                int b = text.IndexOfAny(new[] { '।', '.', '!', '?', ',' }, at);
                units.Add(new Unit(li, at / (double)Math.Max(1, text.Length), text[a..(b < 0 ? text.Length : b)].Trim(), phrase));
            }
        }
        // 2. the picture box: each "- …" that names something the spoken words do not
        var box = Bullet.Split(s.Picture ?? "").Select(b => b.Trim()).Where(b => b.Length > 2)
            .Select(b => (Text: b, Phrase: Phrases(b).FirstOrDefault())).Where(b => b.Phrase is not null).ToList();
        // (the picture box says what this scene shows: a place the voice only mentions in passing - the name of a
        // village, "the whole district" - does not take the screen from it. A thing the voice names - a canal, a
        // ghat - always gets its picture at its word.)
        if (box.Count > 0)
            units.RemoveAll(u => IdOf(u.Phrase).Place is not null && !box.Any(b => b.Phrase!.Equals(u.Phrase, StringComparison.OrdinalIgnoreCase)));
        foreach (var (text, p) in box)
            if (!units.Any(u => u.Phrase.Equals(p, StringComparison.OrdinalIgnoreCase))) units.Add(new Unit(-1, 0, text, p!));
        if (units.Count > 0) return units.Take(12).ToList();
        // 3. nothing named: the place of the scene (or its first big object)
        var basic = s.Props.Select(p => p.Name).Where(ThingPhrase.ContainsKey).Select(n => ThingPhrase[n]).FirstOrDefault()
                    ?? (PlacePhrase.TryGetValue(s.Background, out var bp) ? bp : null);
        if (basic is not null) units.Add(new Unit(-1, 0, s.Text, basic));
        return units;
    }

    // ------------------------------------------------------------------ the whole story
    /// <summary>
    /// Finds and redraws the reference pictures of a planned story and writes them into its scenes (Scene.Shots).
    /// Scenes that already have a picture of the user's (📎 attached, an imported place) are left alone.
    /// </summary>
    public static async Task PrepareAsync(StoryPlan story, string language, Action<string> log, CancellationToken ct = default)
    {
        if (!Enabled || _dir is null) return;
        bool bengali = (language ?? "").StartsWith("bn", StringComparison.OrdinalIgnoreCase);
        var wanted = new List<(Scene Scene, Unit Unit, string Time)>();
        foreach (var s in story.Scenes)
        {
            s.Shots = new();
            if (s.Music || s.BackgroundImage is not null || s.Background is "image" or "plain" or "studio"
                || s.Lines.Any(l => l.Images.Count > 0)) continue;
            var time = s.Time is "night" or "spooky" or "evening" ? s.Time : "day";
            foreach (var u in UnitsOf(s)) wanted.Add((s, u, time));
        }
        if (!Photos)
        {
            // ✏ the usual way: the studio's own 2D drawing. What each spoken line names is noted with the place of
            // its word - the drawing brings it in when the word is said (VideoPipeline.SetTimes). No internet.
            foreach (var (s, u, _) in wanted.Where(w => w.Unit.Line >= 0))
            {
                var (thing, place) = IdOf(u.Phrase);
                s.Shots.Add(new RefShot { Line = u.Line, From = u.From, Query = u.Phrase, Thing = thing ?? "", Place = place ?? "",
                    Text = u.Text.Length > 90 ? u.Text[..90] + "…" : u.Text });
            }
            return;
        }
        if (wanted.Count == 0)
        {
            log("🌐 Reference pictures: the words of this story name no place or thing to search for – the studio draws the scenes itself.");
            return;
        }
        var keys = wanted.Select(w => (w.Unit.Phrase.ToLowerInvariant(), w.Time)).Distinct().Take(MaxPerVideo).ToList();
        log($"🌐 Searching the internet for reference pictures (Indian subjects only): {keys.Count} search(es) – " +
            string.Join(", ", keys.Select(k => "“" + k.Item1 + "”").Distinct().Take(12)) + (keys.Count > 12 ? " …" : "") + ".");
        var results = new ConcurrentDictionary<(string, string), Found?>();
        var said = new ConcurrentQueue<string>();
        await Parallel.ForEachAsync(keys, new ParallelOptions { MaxDegreeOfParallelism = 3, CancellationToken = ct }, async (k, token) =>
        {
            try { results[k] = await FindAsync(k.Item1, k.Item2, bengali, said.Enqueue, token); }
            catch (Exception ex) when (!token.IsCancellationRequested)
            {
                results[k] = null;
                said.Enqueue($"   “{k.Item1}”: the search did not work ({ex.GetType().Name}: {ex.Message}).");
            }
        });
        foreach (var line in said) log(line);
        int scenesWith = 0, shots = 0;
        foreach (var s in story.Scenes)
        {
            foreach (var (_, u, time) in wanted.Where(w => ReferenceEquals(w.Scene, s)))
            {
                if (!results.TryGetValue((u.Phrase.ToLowerInvariant(), time), out var f) || f is null)
                {
                    // no picture for it: noted all the same - a scene that gets no picture at all is the studio's
                    // own drawing, and that brings the thing in when its word is spoken (VideoPipeline.SetTimes)
                    if (u.Line >= 0)
                        s.Shots.Add(new RefShot { Line = u.Line, From = u.From, Query = u.Phrase, Text = u.Text.Length > 90 ? u.Text[..90] + "…" : u.Text,
                            Thing = IdOf(u.Phrase).Thing ?? "", Place = IdOf(u.Phrase).Place ?? "" });
                    continue;
                }
                if (u.Line < 0 && s.Shots.Any(x => x.File == f.File)) continue;
                s.Shots.Add(new RefShot
                {
                    Thing = IdOf(u.Phrase).Thing ?? "", Place = IdOf(u.Phrase).Place ?? "",
                    Line = u.Line, From = u.From, File = f.File, Query = f.Query, Text = u.Text.Length > 90 ? u.Text[..90] + "…" : u.Text,
                    Title = f.Title, Author = f.Author, Licence = f.Licence, Page = f.Page, Source = f.Source,
                });
            }
            var got = s.Shots.Where(x => x.File.Length > 0).ToList();
            if (got.Count == 0) continue;
            scenesWith++;
            shots += got.Count;
            // 📐 The pictures are LOOKED AT, not shown: the studio draws the place itself, in the same hand as the
            // characters. From each picture it takes what a picture can tell without AI: on which side the things
            // the story names are (a canal on the left, the huts on the right), and trees where the picture has them.
            // What colour alone cannot tell apart is not taken: a grey road reads like water, a red signboard like a
            // lamp - so nothing the story does not name is added, except trees.
            var took = new List<string>();
            foreach (var file in got.Select(x => x.File).Distinct())
            {
                var seen = LinePictures.ReadingOfFile(file);
                if (seen is null) continue;
                foreach (var (name, pos) in seen.Props.Where(p => Catalog.Has(Catalog.Props, p.Name)))
                {
                    var had = s.Props.FirstOrDefault(x => x.Name == name);
                    if (had is not null)
                    {
                        if (pos != "auto" && had.Pos is "auto" or "" or null && had.Image is null)
                        {
                            had.Pos = pos;
                            took.Add($"{name} on the {pos.Replace("center", "middle")}");
                        }
                    }
                    else if (name == "tree" && s.Props.Count < 8 && !ScenePlanner.BackgroundHas(s.Background, name)
                             && !ScenePlanner.SkyHas(s.Time, s.Background, name))
                    {
                        s.Props.Add(new PropRef { Name = name, Pos = pos });
                        s.AutoProps.Add(name);
                        took.Add($"a tree on the {pos.Replace("center", "middle")}");
                    }
                }
            }
            log($"🌐 Scene {s.Index + 1}: {got.Count} reference picture(s) looked at – the place is DRAWN BY THE STUDIO, not the picture: " +
                string.Join("; ", got.Select(x => $"“{x.Text}” → searched “{x.Query}” → {x.Title} ({x.Source})")) +
                (took.Count > 0 ? ". Taken from them: " + string.Join(", ", took.Distinct()) + "." : ". (They only confirmed the place; nothing in them had to be moved.)"));
        }
        var none = story.Scenes.Where(s => !s.Shots.Any(x => x.File.Length > 0)).Select(s => s.Index + 1).ToList();
        log(shots == 0
            ? "🌐 Reference pictures: nothing usable was found (no internet, or no free picture fits) – the studio draws every scene itself."
            : $"🌐 Reference pictures: {shots} picture(s) in {scenesWith} of {story.Scenes.Count} scene(s)." +
              (none.Count > 0 ? $" Drawn by the studio itself (no fitting picture, or your own picture is there): scene {string.Join(", ", none)}." : ""));
    }

    /// <summary>The credits of a video's reference pictures (who made each, licence, where it is) - null when it has none.</summary>
    public static string? Credits(StoryPlan story)
    {
        var all = story.Scenes.SelectMany(s => s.Shots).Where(x => x.File.Length > 0).GroupBy(x => x.Page.Length > 0 ? x.Page : x.File).Select(g => g.First()).ToList();
        if (all.Count == 0) return null;
        var sb = new StringBuilder();
        sb.AppendLine("Reference pictures the studio looked at while drawing this video (nothing of them is shown: the places are the studio's own drawings).");
        sb.AppendLine("No credit is needed for looking at a picture; the list is kept so you can see where the ideas came from.");
        sb.AppendLine();
        foreach (var x in all)
            sb.AppendLine($"“{x.Title}” by {(x.Author.Length > 0 ? x.Author : "unknown")} – {x.Licence} – {x.Page} ({x.Source}; looked at only)");
        return sb.ToString();
    }

    // ------------------------------------------------------------------ one search
    private static string KeyOf(string phrase, string time) =>
        Convert.ToHexString(SHA1.HashData(Encoding.UTF8.GetBytes($"{Version}|{phrase.ToLowerInvariant()}|{time}")))[..20].ToLowerInvariant();

    /// <summary>The cartoon drawing of the best free picture for this phrase (kept from earlier, or searched now).</summary>
    public static async Task<Found?> FindAsync(string phrase, string time, bool bengali, Action<string> log, CancellationToken ct)
    {
        if (_dir is null) return null;
        var key = KeyOf(phrase, time);
        if (Memo.TryGetValue(key, out var memo) && (memo is null || File.Exists(memo.File))) return memo;
        var png = Path.Combine(_dir, key + ".png");
        var info = Path.Combine(_dir, key + ".json");
        var miss = Path.Combine(_dir, key + ".none");
        if (File.Exists(png) && File.Exists(info))
        {
            try
            {
                var f = JsonSerializer.Deserialize<Found>(await File.ReadAllTextAsync(info, ct));
                if (f is not null) return Memo[key] = f with { File = png };
            }
            catch (Exception) { /* searched again */ }
        }
        if (File.Exists(miss) && DateTime.UtcNow - File.GetLastWriteTimeUtc(miss) < TimeSpan.FromHours(24)) return Memo[key] = null;

        // always an Indian subject: a Bengali story looks in West Bengal first, then in all of India
        var regions = bengali ? new[] { "West Bengal", "India" } : new[] { "India" };
        var cands = new List<Cand>();
        foreach (var region in regions)
        {
            var q = phrase + " " + region;
            var both = await Task.WhenAll(Safe(() => CommonsAsync(q, ct)), Safe(() => OpenverseAsync(q, ct)));
            foreach (var c in both.SelectMany(x => x))
                if (!cands.Any(o => o.Url == c.Url)) cands.Add(c);
            if (cands.Count(c => Grade(c, phrase) >= 4) >= 4) break;
        }
        // (a phrase of several words that found nothing: its main word alone - "dry canal village" → "canal")
        if (cands.Count < 3 && phrase.Contains(' '))
        {
            var main = MainWord(phrase);
            var both = await Task.WhenAll(Safe(() => CommonsAsync(main + " India", ct)), Safe(() => OpenverseAsync(main + " India", ct)));
            foreach (var c in both.SelectMany(x => x))
                if (!cands.Any(o => o.Url == c.Url)) cands.Add(c);
        }
        foreach (var c in cands) c.Score = Grade(c, phrase);
        // (the best of each series only - "Giant banyan tree 03 / 06 / 07 …" are one tree: five different pictures
        // are compared, not five takes of the same one)
        var best = cands.Where(c => c.Score >= 2.0).OrderByDescending(c => c.Score)
            .GroupBy(c => Regex.Replace(c.Title.ToLowerInvariant(), @"[\d\W_]+", " ").Trim()).Select(g => g.First())
            .Take(6).ToList();
        if (best.Count == 0)
        {
            log($"   “{phrase}”: {cands.Count} picture(s) came back, none fits (not from India, not free to use, or not a picture of it).");
            try { await File.WriteAllTextAsync(miss, phrase, ct); } catch (IOException) { /* asked again next time */ }
            return Memo[key] = null;
        }
        // download the best few and let the picture reader choose among them
        var tmp = Path.Combine(_dir, "tmp");
        Directory.CreateDirectory(tmp);
        var files = new List<(Cand C, string Path)>();
        await Task.WhenAll(best.Select(async (c, i) =>
        {
            var p = Path.Combine(tmp, $"{key}_{i}{(c.Url.Contains(".png", StringComparison.OrdinalIgnoreCase) ? ".png" : ".jpg")}");
            try
            {
                using var resp = await Http.GetAsync(c.Url, HttpCompletionOption.ResponseHeadersRead, ct);
                if (!resp.IsSuccessStatusCode || resp.Content.Headers.ContentLength > 30L << 20) return;
                await using (var fs = File.Create(p)) await resp.Content.CopyToAsync(fs, ct);
                lock (files) files.Add((c, p));
            }
            catch (Exception) when (!ct.IsCancellationRequested) { /* that one is left out */ }
        }));
        files = files.OrderByDescending(f => f.C.Score).ToList();
        Found? found = null;
        try
        {
            if (files.Count > 0)
            {
                var pick = await PickAsync(png, time, files.Select(f => (f.Path, f.C.Score)).ToList(), ct);
                log($"   “{phrase}”: {cands.Count} picture(s) came back; looked at the best {files.Count}: " +
                    string.Join(" | ", files.Select((f, i) => $"{(i == pick.Best ? "✔ " : "")}{f.C.Title} ({f.C.Score:0.0}{(i < pick.Why.Count ? "; " + pick.Why[i] : "")})")));
                if (pick.Best >= 0 && pick.Total < 6.0)
                {
                    // nothing good enough: better the studio's own drawing than a picture that does not fit
                    try { File.Delete(png); } catch (IOException) { /* overwritten next time */ }
                    pick = (-1, pick.Total, pick.Why);
                }
                int won = pick.Best;
                if (won >= 0 && File.Exists(png))
                {
                    var c = files[won].C;
                    found = new Found(png, phrase + " " + regions[^1], c.Title, c.Author, c.Licence, c.Page, c.Source);
                    await File.WriteAllTextAsync(info, JsonSerializer.Serialize(found), ct);
                }
            }
        }
        finally
        {
            foreach (var (_, p) in files) try { File.Delete(p); } catch (IOException) { /* cleared with the folder */ }
        }
        if (found is null)
        {
            log($"   “{phrase}”: the pictures found could not be used (too small, a scan / map, or the download failed).");
            try { await File.WriteAllTextAsync(miss, phrase, ct); } catch (IOException) { /* asked again next time */ }
        }
        return Memo[key] = found;
    }

    private static async Task<List<Cand>> Safe(Func<Task<List<Cand>>> search)
    {
        try { return await search(); }
        catch (Exception) { return new(); }          // that collection does not answer: the other one may
    }

    private static string MainWord(string phrase)
    {
        var skip = new[] { "village", "old", "dry", "big", "night", "rural", "thatched", "bamboo", "cremation", "paddy", "dense", "open", "sea" };
        var words = phrase.Split(' ', StringSplitOptions.RemoveEmptyEntries);
        return words.FirstOrDefault(w => !skip.Contains(w.ToLowerInvariant())) ?? words[0];
    }

    /// <summary>Runs Renderer2D/refpick.py: looks at the downloaded pictures, redraws the best one. Returns its index.</summary>
    private static async Task<(int Best, double Total, List<string> Why)> PickAsync(string outPng, string time, List<(string Path, double Score)> files, CancellationToken ct)
    {
        var none = (-1, 0.0, new List<string>());
        var py = LinePictures.Python?.Invoke();
        var script = LinePictures.ReaderScript is null ? null : Path.Combine(Path.GetDirectoryName(LinePictures.ReaderScript)!, "refpick.py");
        if (py is null || script is null || !File.Exists(script)) return none;
        await PickGate.WaitAsync(ct);
        try
        {
            var psi = new System.Diagnostics.ProcessStartInfo(py)
            {
                RedirectStandardOutput = true, RedirectStandardError = true, UseShellExecute = false, CreateNoWindow = true,
            };
            foreach (var a in new[] { script, "pick", outPng, time }) psi.ArgumentList.Add(a);
            foreach (var (p, sc) in files) psi.ArgumentList.Add(p + "|" + sc.ToString("0.00", System.Globalization.CultureInfo.InvariantCulture));
            using var proc = System.Diagnostics.Process.Start(psi)!;
            var err = proc.StandardError.ReadToEndAsync(ct);
            var said = await proc.StandardOutput.ReadToEndAsync(ct);
            using var limit = CancellationTokenSource.CreateLinkedTokenSource(ct);
            limit.CancelAfter(TimeSpan.FromMinutes(3));
            try { await proc.WaitForExitAsync(limit.Token); }
            catch (OperationCanceledException) { try { proc.Kill(true); } catch (Exception) { /* gone */ } throw; }
            var json = said.Split('\n').Select(x => x.Trim()).LastOrDefault(x => x.StartsWith('{'));
            if (json is null) return none;
            using var doc = JsonDocument.Parse(json);
            int best = doc.RootElement.GetProperty("best").GetInt32();
            var why = doc.RootElement.GetProperty("why").EnumerateArray().Select(x => x.GetString() ?? "").ToList();
            var scores = doc.RootElement.GetProperty("scores").EnumerateArray().Select(x => x.ValueKind == JsonValueKind.Number ? x.GetDouble() : -99).ToList();
            return (best, best >= 0 && best < scores.Count ? scores[best] : 0, why);
        }
        catch (Exception) when (!ct.IsCancellationRequested) { return none; }
        finally { PickGate.Release(); }
    }

    // ------------------------------------------------------------------ how well a picture fits (its words)
    private static readonly string[] IndiaWords =
    {
        "india", "indian", "bengal", "bengali", "kolkata", "calcutta", "bihar", "odisha", "orissa", "assam", "jharkhand", "tripura",
        "uttar pradesh", "madhya pradesh", "rajasthan", "gujarat", "maharashtra", "punjab", "haryana", "kerala", "tamil", "karnataka",
        "andhra", "telangana", "goa", "delhi", "mumbai", "varanasi", "sundarban", "murshidabad", "bardhaman", "burdwan", "birbhum",
        "bankura", "purulia", "hooghly", "howrah", "nadia", "midnapore", "medinipur", "santiniketan", "bishnupur", "hindu",
    };

    private static readonly string[] Elsewhere =
    {
        "japan", "china", "chinese", "korea", "thailand", "vietnam", "indonesia", "bali", "cambodia", "myanmar", "burma", "sri lanka",
        "pakistan", "nepal", "tibet", "africa", "kenya", "egypt", "europe", "england", "london", "france", "germany", "italy", "spain",
        "netherlands", "amsterdam", "venice", "america", "usa", "united states", "california", "new york", "canada", "mexico", "brazil",
        "australia", "russia", "turkey", "iran", "indiana", "west indies", "indian ocean", "native american", "american indian",
    };

    private static readonly string[] NotAScene =
    {
        "map", "diagram", "logo", "chart", "graph", "plan of", "floor plan", "stamp", "coin", "banknote", "poster", "book cover",
        "title page", "screenshot", "signboard", "sign board", "plaque", "inscription", "manuscript", "newspaper", "document",
        "icon", "symbol", "coat of arms", "flag of", "painting of", "engraving", "lithograph", "illustration", "sketch", "cartoon",
        "miniature", "model of", "museum", "exhibit", "statue", "sculpture", "selfie", "portrait", "headshot", "microscop", "x-ray",
        "satellite", "aerial", "panorama 360", "wedding", "politician", "minister", "election", "protest", "rally", "cricket",
        "football", "film", "actor", "actress", "concert",
        // a photo of an animal / plant / dish that only happens to be taken near the place
        "upperside", "underside", "specimen", "species", "larva", "butterfly", "moth", "insect", "beetle", "spider", "bird",
        "pratincole", "kingfisher", "egret", "heron", "flower", "fungus", "mushroom", "fish fry", "recipe", "dish", "close-up",
        "closeup", "macro",
        // offices and works that carry the word in their name
        "department", "water works", "waterworks", "engineering", "office", "factory", "pump house", "project", "scheme",
        "inauguration", "signage",
        // old paintings and prints (faded, brown, a frame round them) - the studio wants the place itself
        "painting", "watercolour", "watercolor", "oil on canvas", "aquatint", "etching", "print by", "center for british art",
        "art gallery", "drawing by", "british library",
    };

    // a picture of people (a crowd, a festival, a seller) is not an empty place for the studio's characters
    private static readonly string[] PeopleWords =
    {
        "people", "crowd", "pilgrim", "devotee", "festival", "puja", "procession", "ceremony", "vendor", "seller", "selling",
        "women", "woman", "men ", "children", "child", "boy", "girl", "villagers", "farmer", "fisherman", "bathing", "tourist",
        "worker", "family", "bride", "dancer", "sadhu", "priest",
    };

    private static double Grade(Cand c, string phrase)
    {
        var title = c.Title.ToLowerInvariant();
        var all = (c.Title + " " + c.Text).ToLowerInvariant();
        double score = 0;
        var words = phrase.ToLowerInvariant().Split(' ', StringSplitOptions.RemoveEmptyEntries).Where(w => w.Length >= 3).ToList();
        int hit = 0;
        // whole words only ("palanquin" is not in "palanquined windows"); a plural counts
        static bool Has(string text, string w)
        {
            var stem = w.Length > 4 && w.EndsWith('s') ? w[..^1] : w;
            return Regex.IsMatch(text, $@"(?<![a-z]){Regex.Escape(stem)}(?:s|es)?(?![a-z])");
        }
        foreach (var w in words)
        {
            if (Has(title, w)) { score += 2.0; hit++; }
            else if (Has(all, w)) { score += 1.0; hit++; }
        }
        // the thing itself must be named ("canal" of "canal village"), not only the word beside it
        var main = MainWord(phrase).ToLowerInvariant();
        if (hit == 0 || !Has(all, main)) return -9;
        if (!Has(title, main)) score -= 2.0;                       // only its description mentions it: often something else
        if (hit == words.Count) score += 1.0;
        // "Ceriagrion coromandelianum, Burdwan": a plant / animal record named in Latin
        if (Regex.IsMatch(c.Title, @"^[A-Z][a-z]+ [a-z]{4,}(um|us|is|a|ae|ii|ens|ata|ana)\b")) score -= 4.0;
        // always India: a picture that says it is Indian comes first, by a wide margin
        if (all.Contains("bangladesh") || all.Contains("dhaka")) score -= 2.5;
        else if (IndiaWords.Any(all.Contains)) score += 3.0;
        else score -= 2.0;                                         // nothing says where it is
        foreach (var e in Elsewhere) if (all.Contains(e)) { score -= 5.0; break; }
        foreach (var b in NotAScene) if (title.Contains(b)) { score -= 3.0; break; }
        foreach (var b in NotAScene) if (!title.Contains(b) && all.Contains(b)) { score -= 0.8; break; }
        if (PeopleWords.Any(title.Contains)) score -= 2.0;
        else if (PeopleWords.Any(all.Contains)) score -= 0.8;
        var lic = c.Licence.ToLowerInvariant();
        if (lic.Contains("cc0") || lic.Contains("public domain") || lic.StartsWith("pd")) score += 1.5;     // nothing to credit
        else if (!lic.Contains("sa")) score += 0.4;
        if (c.W > 0 && c.H > 0)
        {
            double r = c.W / (double)c.H;
            if (r < 0.95) score -= 2.5; else if (r >= 1.25 && r <= 2.4) score += 1.0;
            if (c.W < 800) score -= 2.0; else if (c.W >= 1400) score += 0.5;
        }
        return score;
    }

    private static bool FreeLicence(string licence)
    {
        var l = licence.ToLowerInvariant();
        if (l.Contains("nc") || l.Contains("nd") || l.Contains("fair use") || l.Contains("copyrighted")) return false;
        return l.Contains("cc0") || l.Contains("public domain") || l.StartsWith("pd") || l.StartsWith("cc by") || l.StartsWith("cc-by")
               || l == "by" || l == "by-sa" || l == "pdm";
    }

    private static string Plain(string? html) =>
        Regex.Replace(System.Net.WebUtility.HtmlDecode(Regex.Replace(html ?? "", "<[^>]+>", " ")), @"\s+", " ").Trim();

    // ------------------------------------------------------------------ Wikimedia Commons
    private static async Task<List<Cand>> CommonsAsync(string query, CancellationToken ct)
    {
        var url = "https://commons.wikimedia.org/w/api.php?action=query&format=json&generator=search&gsrnamespace=6&gsrlimit=30"
                  + "&gsrsearch=" + Uri.EscapeDataString(query + " filetype:bitmap")
                  + "&prop=imageinfo&iiprop=url%7Csize%7Cmime%7Cextmetadata&iiurlwidth=1600"
                  + "&iiextmetadatafilter=LicenseShortName%7CArtist%7CImageDescription%7CCategories%7CObjectName";
        var list = new List<Cand>();
        using var doc = JsonDocument.Parse(await Http.GetStringAsync(url, ct));
        if (!doc.RootElement.TryGetProperty("query", out var qy) || !qy.TryGetProperty("pages", out var pages)) return list;
        foreach (var page in pages.EnumerateObject())
        {
            try
            {
                var p = page.Value;
                var ii = p.GetProperty("imageinfo")[0];
                var mime = ii.TryGetProperty("mime", out var mm) ? mm.GetString() ?? "" : "";
                if (mime is not ("image/jpeg" or "image/png")) continue;
                string Meta(string name) => ii.TryGetProperty("extmetadata", out var em) && em.TryGetProperty(name, out var v)
                                            && v.TryGetProperty("value", out var val) ? Plain(val.ToString()) : "";
                var licence = Meta("LicenseShortName");
                if (!FreeLicence(licence)) continue;
                var title = Regex.Replace(p.GetProperty("title").GetString() ?? "", @"^File:|\.\w{3,4}$", "").Replace('_', ' ').Trim();
                var pic = ii.TryGetProperty("thumburl", out var tu) ? tu.GetString() : ii.GetProperty("url").GetString();
                if (string.IsNullOrEmpty(pic)) continue;
                var author = Meta("Artist");
                list.Add(new Cand(pic, title, Meta("ImageDescription") + " " + Meta("Categories"), licence,
                    author.Length > 80 ? author[..80] : author,
                    ii.TryGetProperty("descriptionurl", out var du) ? du.GetString() ?? "" : "", "Wikimedia Commons",
                    ii.TryGetProperty("width", out var w) ? w.GetInt32() : 0, ii.TryGetProperty("height", out var h) ? h.GetInt32() : 0));
            }
            catch (Exception) { /* an entry without a picture */ }
        }
        return list;
    }

    // ------------------------------------------------------------------ Openverse (Flickr and other open collections)
    private static async Task<List<Cand>> OpenverseAsync(string query, CancellationToken ct)
    {
        var url = "https://api.openverse.org/v1/images/?page_size=20&mature=false&license=cc0,pdm,by,by-sa&q=" + Uri.EscapeDataString(query);
        var list = new List<Cand>();
        using var doc = JsonDocument.Parse(await Http.GetStringAsync(url, ct));
        if (!doc.RootElement.TryGetProperty("results", out var results)) return list;
        foreach (var r in results.EnumerateArray())
        {
            try
            {
                string S(string name) => r.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.String ? v.GetString() ?? "" : "";
                var pic = S("url");
                if (pic.Length == 0 || S("source") == "wikimedia") continue;        // (Commons is asked itself)
                var lic = S("license");
                var licence = lic is "cc0" ? "CC0" : lic is "pdm" ? "Public domain" : $"CC {lic.ToUpperInvariant()} {S("license_version")}".Trim();
                if (!FreeLicence(licence)) continue;
                var tags = r.TryGetProperty("tags", out var tg) && tg.ValueKind == JsonValueKind.Array
                    ? string.Join(" ", tg.EnumerateArray().Select(t => t.TryGetProperty("name", out var n) ? n.GetString() : "")) : "";
                list.Add(new Cand(pic, S("title"), tags, licence, S("creator"), S("foreign_landing_url"), "Openverse / " + S("source"),
                    r.TryGetProperty("width", out var w) && w.ValueKind == JsonValueKind.Number ? w.GetInt32() : 0,
                    r.TryGetProperty("height", out var h) && h.ValueKind == JsonValueKind.Number ? h.GetInt32() : 0));
            }
            catch (Exception) { /* an entry without a picture */ }
        }
        return list;
    }
}
