using System.Text;
using System.Text.RegularExpressions;
using AnimatedVideoStudio.Models;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// 🐾 Animal and bird calls in the video: a cat that comes in mews, "শিয়াল ডাকছে" / "सियार हुआ-हुआ" / "the dog
/// barked" is heard at the moment the word is spoken - also when the animal is not in the picture (jackals howling
/// far away in a ghost story).
///
/// Where the sound comes from, best first:
///  1. 🎙 a real recording you put in App_Data/animal-sounds: name the file after the animal - cat.mp3, cat_2.wav,
///     jackal.ogg, owl.wav … (wav, mp3, ogg, flac, m4a). Several files of one animal take turns. Use sounds you may
///     use in monetised videos: CC0 (public domain, e.g. OpenGameArt "CC0" packs, freesound.org filtered by CC0),
///     or a royalty-free library whose licence allows videos (BigSoundBank, Mixkit, ZapSplat with credit).
///  2. ✨ otherwise the studio makes the call itself (pitch line + the animal's mouth resonances + breath noise -
///     plain signal processing, no AI, nobody else's recording). Clearly a cartoon sound, but the right kind of call.
/// </summary>
public static class AnimalSounds
{
    public const string Folder = "animal-sounds";
    private static readonly string[] Exts = { ".wav", ".mp3", ".ogg", ".flac", ".m4a", ".aac" };

    /// <summary>words that are the call of one animal (onomatopoeia and verbs that only that animal does)</summary>
    private static readonly (string Base, string[] Words)[] OwnCalls =
    {
        ("cat", new[] { "meow", "miaow", "mew", "mewed", "mews", "purr", "purred", "মিয়াও", "মিউ", "ম্যাও", "म्याऊं", "म्याऊँ", "म्याऊ" }),
        ("dog", new[] { "bark", "barked", "barks", "barking", "woof", "ঘেউ", "ঘেউঘেউ", "भौंक", "भौंका", "भौंकने", "भौंकता" }),
        ("jackal", new[] { "হুক্কা", "হুক্কাহুয়া", "हुआ-हुआ", "हुआ हुआ" }),
        ("cow", new[] { "moo", "mooed", "lowed", "হাম্বা", "रंभा", "रंभाई", "रंभाने" }),
        ("goat", new[] { "bleat", "bleated", "ব্যা=", "ব্যাঁ", "ম্যা=", "ম্যাঁ", "मिमिया", "मिमियाई", "में-में" }),
        ("tiger", new[] { "roar", "roared", "roaring", "গর্জন", "হালুম", "দহাড়", "दहाड़", "दहाड़ा", "दहाड़ने" }),
        ("horse", new[] { "neigh", "neighed", "whinny", "চিঁহি", "চিহি=", "हिनहिना", "हिनहिनाया", "हिनहिनाने" }),
        ("elephant", new[] { "trumpeted", "বৃংহণ", "बृंहण", "चिंघाड़", "चिंघाड़ा" }),
        ("crow", new[] { "caw", "cawed", "কা-কা", "কা কা", "কা কা কা", "कांव", "काँव", "कांव-कांव", "काँव-काँव" }),
        ("owl", new[] { "hoot", "hooted", "hooting", "হুতুম", "হুম হুম", "घू-घू", "घुघू" }),
        ("hen", new[] { "cluck", "clucked", "কক=", "কঁক", "কুকুরুকু", "কোঁকর", "कुकड़ू", "कुड़कुड़" }),
        ("duck", new[] { "quack", "quacked", "প্যাঁক", "প্যাক=", "क्वैक", "कें-कें" }),
        ("snake", new[] { "hiss", "hissed", "hissing", "ফোঁস", "ফোঁসফোঁস", "फुफकार", "फुफकारा" }),
        ("pigeon", new[] { "coo", "cooed", "বকবকম", "गुटरगूं", "गुटर" }),
        ("sparrow", new[] { "chirp", "chirped", "chirping", "tweet", "কিচিরমিচির", "কিচির", "चहचहा", "चहचहाने", "चीं-चीं" }),
        ("parrot", new[] { "squawk", "squawked", "টে টে", "टें-टें" }),
    };

    /// <summary>words for "called / cried / howled / growled": the animal named in the same sentence calls
    /// (alone they are no animal sound - "মা ডাকল" is a mother calling)</summary>
    private static readonly string[] CallWords =
    {
        "ডাক=", "ডাকল", "ডাকলো", "ডাকছে", "ডাকছিল", "ডাকে", "ডেকে", "ডেকেই", "ডাকতে", "ডাকাডাকি", "ডাকবে", "ডাকছিলো",
        "চেঁচাচ্ছে", "গরগর", "গর্জে",
        "आवाज", "आवाज़", "चिल्लाया", "चिल्लाई", "गुर्राया", "गुर्राने", "रोने",
        "howl", "howled", "howling", "howls", "growl", "growled", "growling", "cry", "cried", "crying",
        "screech", "screeched", "sound", "noise",
    };

    /// <summary>📍 the animals a sentence names, with where (letters) each name stands</summary>
    private static List<(string Base, int At)> Named(string text)
    {
        var list = new List<(string, int)>();
        foreach (var b in Catalog.AnimalBases.Select(o => o.Id).Concat(Catalog.BirdBases.Select(o => o.Id)))
            foreach (var w in StoryToScenes.AnimalWords(b))
            {
                int at = FindWord(text, w.Normalize(NormalizationForm.FormC));
                if (at >= 0) { list.Add((b, at)); break; }
            }
        return list.OrderBy(x => x.Item2).ToList();
    }

    /// <summary>where a word stands as a whole word (Bengali / Hindi endings allowed after it); -1 = not there</summary>
    private static int FindWord(string text, string word)
    {
        // "ডাক=": the word alone, nothing after it (ডাকাত is a robber, ব্যাপার a matter)
        bool whole = word.EndsWith('=');
        if (whole) word = word[..^1];
        int from = 0;
        while (true)
        {
            int at = text.IndexOf(word, from, StringComparison.OrdinalIgnoreCase);
            if (at < 0) return -1;
            bool startOk = at == 0 || !char.IsLetterOrDigit(text[at - 1]) && !IsMark(text[at - 1]);
            int end = at + word.Length;
            bool latin = word.All(c => c < 128);
            bool endOk = end >= text.Length || !char.IsLetterOrDigit(text[end]) && !IsMark(text[end])
                         || !latin                                   // (শিয়ালের, कुत्ते ने: an ending follows)
                         || text.AsSpan(end).StartsWith("s") || text.AsSpan(end).StartsWith("ed") || text.AsSpan(end).StartsWith("ing");
            if (whole) endOk = end >= text.Length || !char.IsLetterOrDigit(text[end]) && !IsMark(text[end]);
            if (startOk && endOk) return at;
            from = at + 1;
        }
    }

    private static bool IsMark(char c) => System.Globalization.CharUnicodeInfo.GetUnicodeCategory(c) is
        System.Globalization.UnicodeCategory.NonSpacingMark or System.Globalization.UnicodeCategory.SpacingCombiningMark;

    /// <summary>
    /// The animal calls of the story: one when an animal first comes into a scene, and one at every word in a line
    /// that says an animal calls. At most one call of the same animal every 2.5 seconds.
    /// </summary>
    public static List<SfxService.Event> Events(StoryPlan story, IEnumerable<Scene> scenes)
    {
        var list = new List<SfxService.Event>();
        Scene? before = null;
        foreach (var s in scenes)
        {
            if (s.Music) { before = s; continue; }
            // 1. an animal that comes in calls once (not when it was already there in the scene before)
            foreach (var c in s.Cast)
            {
                if (!story.Characters.TryGetValue(c.Id, out var ch) || !Catalog.IsAnimal(ch.Base)) continue;
                if (before is not null && before.Background == s.Background && before.Cast.Any(x => x.Id == c.Id)) continue;
                double t = VideoPipeline.AppearTime(story, s, c);
                t = t > 0 ? t + 0.9 : s.Start + 0.7;
                if (t < s.End - 0.5 && !SpeaksAt(s, t)) list.Add(new SfxService.Event(t, "animal:" + ch.Base));
            }
            // 2. the words of every line
            var castAnimals = s.Cast.Select(c => story.Characters.TryGetValue(c.Id, out var ch) ? ch.Base : "").Where(Catalog.IsAnimal).ToList();
            foreach (var l in s.Lines)
                foreach (var (b, at) in CallsIn(l.Text, castAnimals))
                    list.Add(new SfxService.Event(l.TimeAt(at) + 0.15, "animal:" + b));
            before = s;
        }
        // not the same animal twice within 2.5 s
        var last = new Dictionary<string, double>();
        return list.OrderBy(e => e.T).Where(e =>
        {
            if (last.TryGetValue(e.Kind, out var t) && e.T - t < 2.5) return false;
            last[e.Kind] = e.T;
            return true;
        }).ToList();
    }

    /// <summary>is somebody speaking at that moment (a call is put between the lines, not on top of a word)</summary>
    private static bool SpeaksAt(Scene s, double t) => s.Lines.Any(l => l.SpeakerId is not null && t > l.Start + 0.2 && t < l.End - 0.2);

    /// <summary>🔎 the animal calls a sentence speaks of: (animal, the letter where the call word stands)</summary>
    public static List<(string Base, int At)> CallsIn(string? text, IReadOnlyList<string>? castAnimals = null)
    {
        var found = new List<(string, int)>();
        if (string.IsNullOrWhiteSpace(text)) return found;
        text = text.Normalize(NormalizationForm.FormC);
        // one sentence at a time (the animal and its call word must be in the same one)
        int start = 0;
        foreach (Match m in Regex.Matches(text + "।", @"[^।॥.!?\n]+[।॥.!?\n]"))
        {
            var sentence = m.Value;
            start = m.Index;
            var named = Named(sentence);
            foreach (var (b, words) in OwnCalls)
                foreach (var w in words)
                {
                    int at = FindWord(sentence, w.Normalize(NormalizationForm.FormC));  // ("=" survives NFC)
                    if (at < 0) continue;
                    // the call of a named animal of the same family wins ("the lion roared": lion, not tiger)
                    var who = named.FirstOrDefault(n => Family(n.Base) == Family(b)).Base
                              ?? castAnimals?.FirstOrDefault(c => Family(c) == Family(b))
                              ?? b;
                    found.Add((who, start + at));
                    break;
                }
            if (named.Count > 0)
                foreach (var w in CallWords)
                {
                    int at = FindWord(sentence, w);
                    if (at < 0) continue;
                    // the animal named nearest before the word (else the first one named)
                    var who = named.LastOrDefault(n => n.At < at).Base ?? named[0].Base;
                    if (!found.Any(f => f.Item1 == who && Math.Abs(f.Item2 - (start + at)) < 40)) found.Add((who, start + at));
                    break;
                }
        }
        return found;
    }

    /// <summary>animals whose calls are alike (a roar, a howl, a bark)</summary>
    private static string Family(string b) => b switch
    {
        "tiger" or "lion" or "bear" or "crocodile" => "roar",
        "dog" or "fox" => "bark",
        "jackal" or "wolf" => "howl",
        "cow" or "buffalo" or "camel" => "moo",
        "goat" or "sheep" => "bleat",
        "sparrow" or "myna" or "kingfisher" => "chirp",
        "fish" or "rohu" or "catla" or "hilsa" or "punti" => "bloop",
        "parrot" or "peacock" or "eagle" or "crane" or "vulture" => "squawk",
        _ => b,
    };

    // ------------------------------------------------------------------------------------------------ the sound

    /// <summary>🎙 your recordings, made ready once: App_Data/animal-sounds/*.(mp3|wav|…) → .ready/&lt;name&gt;.wav (mono, 16 bit, the
    /// video's rate). Returns how many there are.</summary>
    public static async Task<int> PrepareAsync(string appData, string? ffmpeg, int rate, ToolRunner run, CancellationToken ct)
    {
        var dir = Path.Combine(appData, Folder);
        Directory.CreateDirectory(dir);
        WriteReadme(dir);
        var ready = Path.Combine(dir, ".ready");
        int n = 0;
        foreach (var f in Directory.GetFiles(dir).Where(f => Exts.Contains(Path.GetExtension(f).ToLowerInvariant())))
        {
            var outWav = Path.Combine(ready, Path.GetFileNameWithoutExtension(f).ToLowerInvariant() + $".{rate}.wav");
            if (File.Exists(outWav) && File.GetLastWriteTimeUtc(outWav) >= File.GetLastWriteTimeUtc(f)) { n++; continue; }
            if (ffmpeg is null) continue;
            Directory.CreateDirectory(ready);
            // the quiet start / end cut off, the loudness made even, at most 4 seconds
            var r = await run.RunAsync(ffmpeg, new[] { "-y", "-hide_banner", "-loglevel", "error", "-i", f, "-t", "6",
                "-af", "silenceremove=start_periods=1:start_threshold=-45dB,areverse,silenceremove=start_periods=1:start_threshold=-45dB,areverse," +
                       "atrim=0:4,afade=t=out:st=3.8:d=0.2,loudnorm=I=-20:TP=-3",
                "-ar", rate.ToString(), "-ac", "1", "-c:a", "pcm_s16le", outWav }, dir, null, TimeSpan.FromMinutes(1), ct);
            if (r.ExitCode == 0 && File.Exists(outWav)) n++;
        }
        return n;
    }

    private static void WriteReadme(string dir)
    {
        var readme = Path.Combine(dir, "README.txt");
        if (File.Exists(readme)) return;
        try
        {
            File.WriteAllText(readme,
                "Put real animal and bird recordings here: the file name is the animal - cat.mp3, cat_2.wav, dog.wav, jackal.ogg,\r\n" +
                "owl.wav, crow.mp3, cow.wav, goat.wav, tiger.wav, lion.wav, horse.wav, elephant.wav, hen.wav, duck.wav, snake.wav ...\r\n" +
                "(the names of the studio's animals: " + string.Join(", ", Catalog.AnimalBases.Select(o => o.Id).Concat(Catalog.BirdBases.Select(o => o.Id))) + ")\r\n\r\n" +
                "Only sounds you may use in monetised videos: CC0 / public domain (OpenGameArt CC0 packs, freesound.org with the\r\n" +
                "CC0 filter), or royalty-free libraries whose licence allows videos (BigSoundBank, Mixkit, ZapSplat - credit them\r\n" +
                "if they ask). Animals without a file here get the studio's own made call.\r\n", Encoding.UTF8);
        }
        catch (IOException) { }
    }

    /// <summary>One call: a recording of that animal (taking turns by seed) or the made one. Amplitude ≤ 0.5.</summary>
    public static float[] Make(string animal, int rate, int seed, string? appData)
    {
        if (appData is not null)
        {
            var ready = Path.Combine(appData, Folder, ".ready");
            if (Directory.Exists(ready))
            {
                var files = Directory.GetFiles(ready, $"*.{rate}.wav")
                    .Where(f => Regex.IsMatch(Path.GetFileName(f), "^" + Regex.Escape(animal) + @"([ _\-]?\d+)?\." + rate + @"\.wav$"))
                    .OrderBy(f => f, StringComparer.Ordinal).ToList();
                if (files.Count > 0)
                {
                    try
                    {
                        var pcm = WavUtil.Read(files[seed % files.Count]);
                        if (pcm.Bits == 16 && pcm.Channels == 1)
                        {
                            var o = new float[pcm.Data.Length / 2];
                            for (int i = 0; i < o.Length; i++) o[i] = (short)(pcm.Data[2 * i] | pcm.Data[2 * i + 1] << 8) / 32768f * 0.55f;
                            return o;
                        }
                    }
                    catch (Exception ex) when (ex is IOException or InvalidDataException) { }
                }
            }
        }
        return Synth(animal, rate, seed);
    }

    /// <summary>how the studio makes a call: length, pitch line (time 0..1, Hz), two mouth resonances over time
    /// (time, F1, F2), their width, how fast the overtones fade, breath noise 0..1, vibrato (rate, depth), the
    /// trembling of a bleat (rate, depth), calls in a row and the gap, attack seconds, roughness 0..1</summary>
    private sealed record Spec(double Dur, (double T, double F)[] Pitch, (double T, double F1, double F2)[] Mouth, double Bw, double Roll,
        double Noise, (double Rate, double Depth) Vib, (double Rate, double Depth) Trem, int Repeat, double Gap, double Attack, double Rough);

    private static Spec Sp(double dur, double[] pitch, double[] mouth, double bw, double roll, double noise, double vr, double vd,
        double tr, double td, int rep, double gap, double att, double rough)
    {
        var p = new (double, double)[pitch.Length / 2];
        for (int i = 0; i < p.Length; i++) p[i] = (pitch[2 * i], pitch[2 * i + 1]);
        var m = new (double, double, double)[mouth.Length / 3];
        for (int i = 0; i < m.Length; i++) m[i] = (mouth[3 * i], mouth[3 * i + 1], mouth[3 * i + 2]);
        return new Spec(dur, p, m, bw, roll, noise, (vr, vd), (tr, td), rep, gap, att, rough);
    }

    private static readonly Spec Bloop = Sp(0.11, new[] { 0, 320, 1, 760.0 }, new[] { 0, 500, 1100.0 }, 220, 2.6, 0.03, 0, 0, 0, 0, 2, 0.16, 0.012, 0);

    private static readonly Dictionary<string, Spec> Specs = new()
    {
        ["cat"] = Sp(0.80, new[] { 0, 520, 0.35, 760, 1, 430.0 }, new[] { 0, 600, 1500, 0.4, 1000, 2200, 1, 700, 1100.0 }, 260, 1.1, 0.04, 6, 0.02, 0, 0, 1, 0, 0.06, 0),
        ["dog"] = Sp(0.20, new[] { 0, 430, 0.25, 560, 1, 300.0 }, new[] { 0, 800, 1700, 1, 650, 1400.0 }, 300, 0.8, 0.25, 0, 0, 0, 0, 2, 0.17, 0.008, 0.15),
        ["jackal"] = Sp(1.30, new[] { 0, 600, 0.2, 950, 0.7, 880, 1, 520.0 }, new[] { 0, 900, 2000, 1, 800, 1800.0 }, 200, 1.3, 0.06, 6, 0.03, 0, 0, 2, 0.25, 0.08, 0),
        ["wolf"] = Sp(2.30, new[] { 0, 380, 0.25, 620, 0.8, 580, 1, 360.0 }, new[] { 0, 700, 1600, 1, 600, 1300.0 }, 180, 1.4, 0.05, 5, 0.015, 0, 0, 1, 0, 0.25, 0),
        ["fox"] = Sp(0.35, new[] { 0, 900, 0.3, 1300, 1, 700.0 }, new[] { 0, 1200, 2600.0 }, 300, 1.0, 0.20, 0, 0, 0, 0, 3, 0.20, 0.01, 0.2),
        ["cow"] = Sp(1.70, new[] { 0, 105, 0.3, 150, 0.85, 135, 1, 110.0 }, new[] { 0, 300, 900, 0.4, 650, 1100, 1, 500, 950.0 }, 150, 0.9, 0.06, 4, 0.01, 0, 0, 1, 0, 0.15, 0.1),
        ["buffalo"] = Sp(1.60, new[] { 0, 85, 0.3, 115, 1, 90.0 }, new[] { 0, 280, 800, 0.4, 560, 1000, 1, 450, 900.0 }, 150, 0.9, 0.10, 4, 0.01, 0, 0, 1, 0, 0.15, 0.2),
        ["goat"] = Sp(0.85, new[] { 0, 340, 0.5, 360, 1, 300.0 }, new[] { 0, 700, 1700, 1, 650, 1500.0 }, 220, 1.0, 0.08, 0, 0, 21, 0.65, 1, 0, 0.03, 0.05),
        ["sheep"] = Sp(0.95, new[] { 0, 230, 0.5, 250, 1, 210.0 }, new[] { 0, 650, 1500, 1, 600, 1300.0 }, 220, 1.0, 0.08, 0, 0, 13, 0.55, 1, 0, 0.05, 0.05),
        ["tiger"] = Sp(1.80, new[] { 0, 85, 0.22, 150, 1, 65.0 }, new[] { 0, 380, 900, 0.3, 550, 1100, 1, 350, 800.0 }, 260, 0.9, 0.55, 0, 0, 0, 0, 1, 0, 0.10, 0.6),
        ["lion"] = Sp(2.00, new[] { 0, 75, 0.25, 135, 1, 60.0 }, new[] { 0, 350, 850, 0.3, 500, 1000, 1, 330, 750.0 }, 260, 0.9, 0.55, 0, 0, 0, 0, 1, 0, 0.12, 0.6),
        ["bear"] = Sp(1.20, new[] { 0, 75, 0.4, 95, 1, 70.0 }, new[] { 0, 330, 800.0 }, 250, 0.9, 0.55, 0, 0, 9, 0.35, 1, 0, 0.10, 0.7),
        ["horse"] = Sp(1.40, new[] { 0, 850, 0.12, 1150, 0.5, 800, 1, 450.0 }, new[] { 0, 1000, 2100, 1, 800, 1600.0 }, 280, 1.1, 0.12, 0, 0, 11, 0.55, 1, 0, 0.03, 0.1),
        ["elephant"] = Sp(1.30, new[] { 0, 380, 0.18, 560, 0.8, 520, 1, 430.0 }, new[] { 0, 1300, 2600, 1, 1100, 2300.0 }, 500, 0.45, 0.18, 7, 0.02, 0, 0, 1, 0, 0.05, 0.3),
        ["deer"] = Sp(0.28, new[] { 0, 720, 0.3, 800, 1, 480.0 }, new[] { 0, 900, 1900.0 }, 300, 1.0, 0.25, 0, 0, 0, 0, 1, 0, 0.01, 0.2),
        ["rabbit"] = Sp(0.12, new[] { 0, 1400, 1, 1200.0 }, new[] { 0, 1800, 3500.0 }, 500, 1.6, 0.6, 0, 0, 0, 0, 2, 0.12, 0.01, 0.2),
        ["pig"] = Sp(0.28, new[] { 0, 115, 1, 100.0 }, new[] { 0, 400, 1100.0 }, 250, 0.9, 0.45, 0, 0, 30, 0.5, 3, 0.14, 0.02, 0.5),
        ["camel"] = Sp(1.10, new[] { 0, 140, 0.4, 170, 1, 120.0 }, new[] { 0, 450, 1000.0 }, 250, 0.9, 0.35, 0, 0, 16, 0.3, 1, 0, 0.08, 0.5),
        ["crocodile"] = Sp(1.20, new[] { 0, 55, 1, 50.0 }, new[] { 0, 300, 700.0 }, 300, 0.9, 0.75, 0, 0, 7, 0.4, 1, 0, 0.10, 0.8),
        ["snake"] = Sp(1.10, new[] { 0, 100, 1, 100.0 }, new[] { 0, 5200, 7200.0 }, 1800, 3.0, 1.0, 0, 0, 0, 0, 1, 0, 0.12, 0),
        ["crow"] = Sp(0.33, new[] { 0, 560, 0.3, 600, 1, 450.0 }, new[] { 0, 1300, 2100.0 }, 350, 0.9, 0.40, 0, 0, 0, 0, 3, 0.22, 0.015, 0.4),
        ["owl"] = Sp(0.42, new[] { 0, 380, 0.4, 410, 1, 340.0 }, new[] { 0, 420, 900.0 }, 120, 2.6, 0.03, 0, 0, 0, 0, 2, 0.30, 0.06, 0),
        ["hen"] = Sp(0.09, new[] { 0, 420, 1, 360.0 }, new[] { 0, 900, 2000.0 }, 300, 1.0, 0.25, 0, 0, 0, 0, 5, 0.11, 0.008, 0.2),
        ["duck"] = Sp(0.22, new[] { 0, 320, 1, 250.0 }, new[] { 0, 1100, 2400.0 }, 250, 0.7, 0.25, 0, 0, 0, 0, 3, 0.13, 0.01, 0.3),
        ["parrot"] = Sp(0.38, new[] { 0, 1200, 0.35, 1700, 1, 1050.0 }, new[] { 0, 2000, 3300.0 }, 500, 0.9, 0.30, 0, 0, 0, 0, 2, 0.18, 0.01, 0.3),
        ["sparrow"] = Sp(0.07, new[] { 0, 3600, 1, 5000.0 }, new[] { 0, 4300, 7000.0 }, 900, 2.5, 0.02, 0, 0, 0, 0, 5, 0.07, 0.005, 0),
        ["myna"] = Sp(0.16, new[] { 0, 1900, 0.5, 2900, 1, 2300.0 }, new[] { 0, 2500, 5000.0 }, 700, 2.2, 0.03, 0, 0, 0, 0, 3, 0.10, 0.01, 0),
        ["peacock"] = Sp(0.65, new[] { 0, 850, 0.3, 1300, 1, 780.0 }, new[] { 0, 1300, 2600.0 }, 500, 1.0, 0.15, 0, 0, 0, 0, 2, 0.35, 0.02, 0.2),
        ["pigeon"] = Sp(0.75, new[] { 0, 290, 0.3, 370, 1, 250.0 }, new[] { 0, 380, 800.0 }, 140, 2.4, 0.03, 0, 0, 0, 0, 2, 0.25, 0.08, 0),
        ["kingfisher"] = Sp(0.05, new[] { 0, 3800, 1, 4200.0 }, new[] { 0, 4000, 6500.0 }, 900, 2.5, 0.05, 0, 0, 0, 0, 9, 0.035, 0.004, 0),
        ["crane"] = Sp(0.45, new[] { 0, 700, 0.3, 760, 1, 620.0 }, new[] { 0, 1100, 2300.0 }, 400, 0.8, 0.20, 0, 0, 0, 0, 2, 0.20, 0.02, 0.3),
        ["vulture"] = Sp(0.80, new[] { 0, 140, 1, 120.0 }, new[] { 0, 2500, 4500.0 }, 1200, 2.0, 0.85, 0, 0, 0, 0, 1, 0, 0.10, 0.5),
        ["eagle"] = Sp(0.85, new[] { 0, 2500, 0.15, 3200, 1, 2200.0 }, new[] { 0, 3000, 5200.0 }, 700, 1.6, 0.10, 0, 0, 17, 0.45, 1, 0, 0.02, 0.1),
        // 🐟 a fish has no call: a soft "bloop" of water, twice, for when a story makes one heard (2026-11-23)
        ["fish"] = Bloop, ["rohu"] = Bloop, ["catla"] = Bloop, ["hilsa"] = Bloop, ["punti"] = Bloop,
    };

    public static bool CanMake(string animal) => Specs.ContainsKey(animal);

    private static double Along((double T, double F)[] pts, double x)
    {
        for (int i = 1; i < pts.Length; i++)
            if (x <= pts[i].T) return pts[i - 1].F + (pts[i].F - pts[i - 1].F) * (x - pts[i - 1].T) / Math.Max(1e-6, pts[i].T - pts[i - 1].T);
        return pts[^1].F;
    }

    private static (double, double) MouthAt((double T, double F1, double F2)[] pts, double x)
    {
        if (pts.Length == 1) return (pts[0].F1, pts[0].F2);
        for (int i = 1; i < pts.Length; i++)
            if (x <= pts[i].T)
            {
                double k = (x - pts[i - 1].T) / Math.Max(1e-6, pts[i].T - pts[i - 1].T);
                return (pts[i - 1].F1 + (pts[i].F1 - pts[i - 1].F1) * k, pts[i - 1].F2 + (pts[i].F2 - pts[i - 1].F2) * k);
            }
        return (pts[^1].F1, pts[^1].F2);
    }

    /// <summary>✨ the studio's own call: overtones of the pitch line shaped by the two mouth resonances, plus breath
    /// noise through the same resonances (prototype checked by spectrogram: Renderer2D has none of this)</summary>
    public static float[] Synth(string animal, int rate, int seed)
    {
        if (!Specs.TryGetValue(animal, out var sp)) return Array.Empty<float>();
        var rnd = new Random(seed);
        int n = (int)(sp.Dur * rate), gap = (int)(sp.Gap * rate);
        var outp = new float[sp.Repeat * n + Math.Max(0, sp.Repeat - 1) * gap];
        double nyq = rate * 0.45;
        for (int r = 0; r < sp.Repeat; r++)
        {
            double pr = 1 + (rnd.NextDouble() - 0.5) * 0.06;          // each call a little different
            double ph = 0, jit = 0, F1 = 0, F2 = 0;
            var a1 = new double[2]; var a2 = new double[2]; var g = new double[2];
            double y10 = 0, y11 = 0, y20 = 0, y21 = 0;
            int off = r * (n + gap);
            for (int i = 0; i < n; i++)
            {
                double x = (double)i / n, t = (double)i / rate;
                if (i % 64 == 0)
                {
                    jit = (rnd.NextDouble() - 0.5) * 2 * sp.Rough * 0.08;
                    (F1, F2) = MouthAt(sp.Mouth, x);
                    double rr = Math.Exp(-Math.PI * sp.Bw / rate);
                    for (int j = 0; j < 2; j++)
                    {
                        double th = 2 * Math.PI * Math.Min(j == 0 ? F1 : F2, nyq) / rate;
                        a1[j] = 2 * rr * Math.Cos(th); a2[j] = -rr * rr; g[j] = 1 - rr;
                    }
                }
                double f = Along(sp.Pitch, x) * pr * (1 + sp.Vib.Depth * Math.Sin(2 * Math.PI * sp.Vib.Rate * t)) * (1 + jit);
                ph += 2 * Math.PI * f / rate;
                double s = 0;
                for (int k = 1; k <= 60 && k * f < nyq; k++)
                {
                    double hf = k * f;
                    double gain = Math.Exp(-Math.Pow((hf - F1) / sp.Bw, 2)) + Math.Exp(-Math.Pow((hf - F2) / sp.Bw, 2)) + 0.012;
                    s += gain / Math.Pow(k, sp.Roll) * Math.Sin(k * ph);
                }
                // white noise (Box–Muller) through the two resonators
                double v = Math.Sqrt(-2 * Math.Log(1 - rnd.NextDouble())) * Math.Cos(2 * Math.PI * rnd.NextDouble());
                double o1 = g[0] * v + a1[0] * y10 + a2[0] * y11; y11 = y10; y10 = o1;
                double o2 = g[1] * v + a1[1] * y20 + a2[1] * y21; y21 = y20; y20 = o2;
                double env = Math.Min(1.0, x * sp.Dur / sp.Attack) * Math.Pow(1 - x, 0.6);
                if (sp.Trem.Rate > 0) env *= 1 - sp.Trem.Depth * 0.5 * (1 + Math.Cos(2 * Math.PI * sp.Trem.Rate * t));
                outp[off + i] = (float)(env * ((1 - sp.Noise) * s * 0.35 + sp.Noise * (o1 + o2) * 0.9));
            }
        }
        float peak = outp.Length == 0 ? 0 : outp.Max(v => Math.Abs(v));
        if (peak > 0) for (int i = 0; i < outp.Length; i++) outp[i] = outp[i] / peak * 0.42f;
        return outp;
    }
}
