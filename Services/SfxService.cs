using System.Text.Json;
using AnimatedVideoStudio.Models;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// 🔊 Cartoon sound effects, made by the website itself (no sound files to download, no accounts):
/// boing (a spring on take-off), thud (landing), bonk (a fall), whoosh, punch, take (the rising "whoop!" of a fright)
/// and zip (dashing off). The 3D renderer writes sfx.json with the exact moment of every movement; for the other
/// renderers the moments are estimated from the scene actions. The result is one quiet track, mixed under the voices.
/// </summary>
public static class SfxService
{
    public sealed record Event(double T, string Kind);

    /// <summary>🔊 The kinds of sound the user can tick off one by one (🔊 Sound effects on the Make-a-video page): which
    /// kind each effect belongs to. An effect of no kind listed here (the murmur of a gathering) is always kept.</summary>
    public static string? KindGroup(string effect) => effect switch
    {
        "step" or "step_in" or "run_step" or "run_step_in" => "steps",
        "hit" or "punch" => "fight",
        "heartbeat" or "eerie" or "take" => "scary",
        "snore" => "sleep",
        _ when effect.StartsWith("animal:", StringComparison.Ordinal) => "animals",
        "swish" or "land" or "body" or "sit" or "clap" or "boing" or "thud" or "thud_heavy" or "bonk" or "whoosh" or "zip" => "moves",
        _ => null,
    };
    public static readonly string[] Groups = { "steps", "moves", "fight", "scary", "sleep", "animals" };

    /// <summary>🔔 The sounds a dialogue line can carry ("{snd:…}", chosen beside the line). Every = 0: played once,
    /// right after the line is spoken (the line gets a pause of Seconds so it is heard). Every > 0: played all through
    /// the line, again every that many seconds - footsteps while somebody walks, the breath of a sleeper.</summary>
    public static readonly (string Id, string Effect, double Seconds, double Every, string Label)[] LineSounds =
    {
        // all through the line
        ("walk", "step", 0, 0.52, "Walking steps"), ("run", "run_step", 0, 0.30, "Running steps"),
        ("sleep", "snore", 0, 3.2, "Sleeping breath"), ("heartbeat", "heartbeat", 0, 2.4, "Heartbeat"),
        ("crowd", "murmur", 0, 2.0, "People murmur"), ("eerie", "eerie", 0, 3.0, "Eerie swell"),
        ("laughing", "laugh", 0, 1.5, "Laughing"), ("crying", "sob", 0, 1.4, "Crying"),
        // once, right after the line
        ("jump", "boing", 0.6, 0, "Jump"), ("land", "thud", 0.6, 0, "Landing / thud"), ("heavy", "thud_heavy", 0.8, 0, "Heavy thud"),
        ("laugh", "laugh", 1.3, 0, "A laugh"), ("clap", "clap", 0.5, 0, "Clap"), ("whoosh", "whoosh", 0.6, 0, "Whoosh"),
        ("bonk", "bonk", 0.6, 0, "Bonk"), ("punch", "punch", 0.5, 0, "Punch"), ("hit", "hit", 0.5, 0, "Slap / hit"),
        ("fright", "take", 0.8, 0, "Fright"), ("zip", "zip", 0.5, 0, "Zip"), ("sit", "sit", 0.5, 0, "Sitting down"),
        // (the ids of the first version, still read)
        ("laughs", "murmur", 0, 2.0, ""), ("thud", "thud", 0.6, 0, ""), ("boing", "boing", 0.6, 0, ""), ("steps", "step", 0, 0.52, ""),
        ("snore", "snore", 0, 3.2, ""),
    };

    /// <summary>The effect of a line's chosen sound, the pause it needs after the line (0 for a sound played during the
    /// line) and how often it is played again during the line (0 = once, after it); null = none / unknown.</summary>
    public static (string Effect, double Seconds, double Every)? LineSound(string? id)
    {
        var key = (id ?? "").Trim().ToLowerInvariant();
        foreach (var s in LineSounds)
            if (s.Id == key) return (s.Effect, s.Seconds, s.Every);
        return null;
    }

    // 📝 the words a written sound direction may use for each sound (English, Bengali, Hindi): the first one found wins
    private static readonly (string Id, string[] Words)[] PlanWords =
    {
        ("run", new[] { "running", "run", "দৌড়", "दौड़", "भाग" }),
        ("walk", new[] { "walking", "walk", "footstep", "steps", "step", "হাঁট", "হাটা", "পায়ের", "চলার", "चलने", "चलना", "कदम", "पैरों" }),
        ("sleep", new[] { "sleeping", "sleep", "snore", "snoring", "ঘুম", "নাক ডাক", "नींद", "सोने", "खर्राट" }),
        ("laughing", new[] { "laughing", "laugh", "smile", "smiling", "giggle", "হাসি", "হাস", "हँस", "हंस", "मुस्कु" }),
        ("crying", new[] { "crying", "cry", "sob", "weep", "কান্না", "কাঁদ", "रोना", "रोने", "रो रह" }),
        ("heartbeat", new[] { "heartbeat", "heart", "বুক ধড়", "হৃদ", "धड़कन", "दिल" }),
        ("crowd", new[] { "crowd", "murmur", "people", "ভিড়", "লোকজন", "भीड़", "लोग" }),
        ("eerie", new[] { "eerie", "scary", "ghost", "spooky", "ভূত", "ভয়ের", "डरावन", "भूत" }),
        ("jump", new[] { "jumping", "jump", "লাফ", "कूद", "उछल" }),
        ("heavy", new[] { "heavy thud", "crash", "ধপাস", "धड़ाम" }),
        ("land", new[] { "thud", "fall", "falls", "landing", "পড়ে", "গির", "गिर" }),
        ("clap", new[] { "clapping", "clap", "তালি", "ताली" }),
        ("whoosh", new[] { "whoosh", "wind", "swish", "হাওয়া", "हवा" }),
        ("punch", new[] { "punch", "ঘুষি", "घूंसा", "मुक्का" }),
        ("hit", new[] { "slap", "hit", "চড়", "थप्पड़", "मार" }),
        ("fright", new[] { "fright", "shock", "gasp", "চমক", "चौंक" }),
        ("zip", new[] { "zip", "dash" }),
        ("sit", new[] { "sitting", "sit", "বসা", "বসে", "बैठ" }),
        ("bonk", new[] { "bonk", "bump" }),
    };

    private static readonly System.Text.RegularExpressions.Regex QuotedRx =
        new("[\"“”„«»‘’']([^\"“”„«»‘’']{1,80})[\"“”„«»‘’']", System.Text.RegularExpressions.RegexOptions.Compiled);
    private static readonly System.Text.RegularExpressions.Regex FromToRx = new(
        @"\bfrom\s+(\S+)\s+(?:to|till|until|upto|up\s+to)\s+(\S+)|(\S+)\s+থেকে\s+(\S+)\s+(?:পর্যন্ত|অবধি)|(\S+)\s+से\s+(\S+)\s+तक",
        System.Text.RegularExpressions.RegexOptions.Compiled | System.Text.RegularExpressions.RegexOptions.IgnoreCase);
    private static readonly System.Text.RegularExpressions.Regex AfterRx = new(
        @"\b(?:after|at|on|when)\s+(\S+)|(\S+)\s*(?:-?এর|র)?\s+(?:পর|পরে)\b|(\S+)\s+के\s+बाद|\bfrom\s+(\S+)|(\S+)\s+থেকে|(\S+)\s+से\b",
        System.Text.RegularExpressions.RegexOptions.Compiled | System.Text.RegularExpressions.RegexOptions.IgnoreCase);
    private static readonly string[] RestWords = { "rest", "remaining", "then", "বাকি", "তারপর", "बाकी", "फिर" };

    /// <summary>
    /// 📝 Reads the sounds of a line as you wrote them ("walking from "আমি" to "যাই"; rest laughing", "jump after
    /// গেল", "sleeping") and gives each its moments in the line. One direction per part (parts divided by ";" or a new
    /// line): the sound's own word (English / Bengali / Hindi), and - when given - from which word to which word of the
    /// line (best in quotes), "after" a word, or "rest" = from where the part before ended to the end of the line.
    /// A word that is not in the line, or a sound the studio does not have, leaves that part out (returned in
    /// <paramref name="notRead"/>). The times come from the voice's own word times when it gave them, else from the
    /// place of the word in the line.
    /// </summary>
    public static List<Event> PlanEvents(Line l, List<string>? notRead = null)
    {
        var list = new List<Event>();
        var plan = (l.SoundPlan ?? "").Trim();
        if (plan.Length == 0 || l.End <= l.Start) return list;
        var text = l.Text ?? "";
        double TimeAt(int at)
        {
            if (at <= 0) return l.Start;
            if (at >= text.Length) return l.End;
            if (l.Words.Count > 0)
            {
                // (between the word before and the word after: where this place lies between them)
                var before = l.Words.LastOrDefault(w => w.At <= at);
                var after = l.Words.FirstOrDefault(w => w.At > at);
                double t0 = before?.T ?? l.Start, t1 = after?.T ?? l.End;
                int a0 = before?.At ?? 0, a1 = after?.At ?? text.Length;
                return a1 > a0 ? t0 + (t1 - t0) * (at - a0) / (double)(a1 - a0) : t0;
            }
            return l.Start + (l.End - l.Start) * at / (double)text.Length;
        }
        int Find(string word, int from)
        {
            word = word.Trim().Trim('.', ',', '।', '!', '?', ':', ';');
            if (word.Length == 0) return -1;
            int i = text.IndexOf(word, Math.Clamp(from, 0, text.Length), StringComparison.OrdinalIgnoreCase);
            return i >= 0 ? i : text.IndexOf(word, StringComparison.OrdinalIgnoreCase);
        }
        double prevEnd = l.Start;
        foreach (var raw in plan.Split(new[] { ';', '\n', '|' }, StringSplitOptions.RemoveEmptyEntries))
        {
            var part = raw.Trim();
            if (part.Length == 0) continue;
            // (the words of the LINE that the part quotes are not searched for a sound's name)
            var quoted = QuotedRx.Matches(part).Select(m => m.Groups[1].Value.Trim()).Where(q => q.Length > 0).ToList();
            var bare = QuotedRx.Replace(part, " ").ToLowerInvariant();
            string? id = null;
            int best = int.MaxValue;
            foreach (var (sid, words) in PlanWords)
                foreach (var w in words)
                {
                    int at = bare.IndexOf(w, StringComparison.OrdinalIgnoreCase);
                    if (at >= 0 && at < best) { best = at; id = sid; }
                }
            if (id is null || LineSound(id) is not { } snd) { notRead?.Add(part); continue; }
            double a = l.Start, b = l.End;
            bool placed = false, point = false;
            if (quoted.Count >= 2 && Find(quoted[0], 0) is >= 0 and var q0 && Find(quoted[1], q0 + quoted[0].Length) is >= 0 and var q1)
            {
                a = TimeAt(Math.Min(q0, q1)); b = TimeAt(Math.Max(q0 + quoted[0].Length, q1 + quoted[1].Length)); placed = true;
            }
            else if (quoted.Count == 1 && Find(quoted[0], 0) is >= 0 and var q)
            {
                bool afterIt = System.Text.RegularExpressions.Regex.IsMatch(bare, @"\bafter\b|পর|बाद");
                a = TimeAt(afterIt ? q + quoted[0].Length : q); b = l.End; placed = true; point = afterIt;
            }
            else if (quoted.Count == 0 && FromToRx.Match(part) is { Success: true } ft)
            {
                var w0 = ft.Groups[1].Success ? ft.Groups[1].Value : ft.Groups[3].Success ? ft.Groups[3].Value : ft.Groups[5].Value;
                var w1 = ft.Groups[2].Success ? ft.Groups[2].Value : ft.Groups[4].Success ? ft.Groups[4].Value : ft.Groups[6].Value;
                int i0 = Find(w0, 0), i1 = i0 >= 0 ? Find(w1, i0 + w0.Length) : -1;
                if (i0 >= 0 && i1 >= 0) { a = TimeAt(Math.Min(i0, i1)); b = TimeAt(Math.Max(i0 + w0.Length, i1 + w1.Length)); placed = true; }
                else { notRead?.Add(part); continue; }
            }
            else if (quoted.Count == 0 && AfterRx.Match(part) is { Success: true } af)
            {
                var w0 = af.Groups.Cast<System.Text.RegularExpressions.Group>().Skip(1).First(g => g.Success).Value;
                int i0 = Find(w0, 0);
                if (i0 >= 0)
                {
                    bool afterIt = af.Groups[1].Success || af.Groups[2].Success || af.Groups[3].Success;
                    a = TimeAt(afterIt ? i0 + w0.Trim().Length : i0); b = l.End; placed = true; point = afterIt;
                }
            }
            // (words were quoted but are not in the line: said in the log, no sound guessed)
            if (!placed && quoted.Count > 0) { notRead?.Add(part); continue; }
            if (!placed && RestWords.Any(w => bare.Contains(w, StringComparison.OrdinalIgnoreCase))) { a = prevEnd; b = l.End; placed = a > l.Start + 0.05; }
            a = Math.Clamp(a, l.Start, l.End);
            b = Math.Clamp(b, a, l.End);
            if (snd.Every > 0)
            {
                // all through its stretch (a stretch too short for one still gets one)
                double t = a + 0.08;
                do { list.Add(new Event(Math.Round(t, 3), snd.Effect)); t += snd.Every; } while (t < b - 0.1);
            }
            else
                // once: at its word when one was named, else right after the line (as "🔔 Sound for this line")
                list.Add(new Event(Math.Round(placed ? (point ? a + 0.03 : a) : l.End + 0.08, 3), snd.Effect));
            prevEnd = snd.Every > 0 ? b : Math.Max(prevEnd, a);
        }
        return list;
    }

    /// <summary>🔔 The moments of the sounds chosen on the lines: once right after the line, or again and again all
    /// through it - and 📝 the sounds written for a line in words.</summary>
    public static List<Event> LineEvents(IEnumerable<Scene> scenes)
    {
        var list = new List<Event>();
        foreach (var l in scenes.SelectMany(s => s.Lines))
        {
            list.AddRange(PlanEvents(l));
            if (LineSound(l.SoundAfter) is not { } snd || l.End <= l.Start) continue;
            if (snd.Every <= 0) { list.Add(new Event(Math.Round(l.End + 0.08, 3), snd.Effect)); continue; }
            double t = l.Start + 0.12;
            do { list.Add(new Event(Math.Round(t, 3), snd.Effect)); t += snd.Every; } while (t < l.End - 0.15);
        }
        return list;
    }

    /// <summary>The effect moments: sfx.json from the 3D renderer, else estimated from the scenes.</summary>
    public static List<Event> Events(string work, IEnumerable<Scene> scenes)
    {
        var path = Path.Combine(work, "sfx.json");
        if (File.Exists(path))
        {
            try
            {
                using var doc = JsonDocument.Parse(File.ReadAllText(path));
                return doc.RootElement.EnumerateArray()
                    .Select(e => new Event(e.GetProperty("t").GetDouble(), e.GetProperty("kind").GetString() ?? ""))
                    .ToList();
            }
            catch (Exception)
            {
                // fall through to the estimate
            }
        }
        var list = new List<Event>();
        foreach (var s in scenes)
        {
            foreach (var c in s.Cast)
            {
                switch ((c.Action ?? "").ToLowerInvariant())
                {
                    case "jump":
                    case "celebrate":
                        for (double t = s.Start; t + 1.0 <= Math.Min(s.End, s.Start + 4.0); t += 1.0)
                        {
                            list.Add(new Event(t + 0.28, "boing"));
                            list.Add(new Event(t + 0.84, "thud"));
                        }
                        break;
                    case "fall":
                        list.Add(new Event(s.Start + 0.12, "whoosh"));
                        list.Add(new Event(s.Start + 0.55, "bonk"));
                        break;
                    case "scared":
                        list.Add(new Event(s.Start + 0.02, "take"));
                        break;
                    case "run":
                    case "chase":
                        list.Add(new Event(s.Start, "zip"));
                        break;
                    case "fight":
                        for (double t = s.Start + 0.46; t + 0.5 < s.End; t += 0.5) list.Add(new Event(t, "punch"));
                        break;
                }
            }
        }
        return list.OrderBy(e => e.T).ToList();
    }

    /// <summary>👥 The murmur of a gathering: overlapping 3-second pieces over every scene whose people stand round talking.</summary>
    public static List<Event> Murmur(IEnumerable<Scene> scenes)
    {
        var list = new List<Event>();
        foreach (var s in scenes.Where(s => s.Formation == "circle" && s.End - s.Start > 1.5))
            for (double t = s.Start; t < s.End - 0.6; t += 1.5)
                list.Add(new Event(t, "murmur"));
        return list;
    }

    /// <summary>Writes the effects track (mono, 16 bit) as long as the video. Returns how many effects it holds.</summary>
    public static int WriteTrack(IReadOnlyList<Event> events, double totalSeconds, int rate, string outWav, string? appData = null)
    {
        int n = (int)Math.Ceiling(totalSeconds * rate);
        var mix = new float[n];
        int count = 0;
        double lastPunch = -1;
        foreach (var e in events)
        {
            // several fighters punching together would be a racket: at most one punch every 0.2 s
            if (e.Kind == "punch")
            {
                if (e.T - lastPunch < 0.2) continue;
                lastPunch = e.T;
            }
            // 🐾 an animal's call: your recording of it, else the studio's own (Services/AnimalSounds.cs)
            var snd = e.Kind.StartsWith("animal:", StringComparison.Ordinal) ? AnimalSounds.Make(e.Kind[7..], rate, Seed(e), appData) : Make(e.Kind, rate, Seed(e));
            if (snd.Length == 0) continue;
            int start = (int)(e.T * rate);
            for (int i = 0; i < snd.Length && start + i < n; i++)
                if (start + i >= 0) mix[start + i] += snd[i];
            count++;
        }
        var bytes = new byte[n * 2];
        for (int i = 0; i < n; i++)
        {
            // a soft limiter, so overlapping effects never crackle
            float v = (float)Math.Tanh(mix[i] * 1.2) * 0.9f;
            short s = (short)Math.Clamp(v * 32767f, short.MinValue, short.MaxValue);
            bytes[2 * i] = (byte)(s & 0xff);
            bytes[2 * i + 1] = (byte)((s >> 8) & 0xff);
        }
        WavUtil.Write(outWav, rate, 1, 16, bytes);
        return count;
    }

    // the same noise every time the same video is made (string.GetHashCode changes from run to run)
    private static int Seed(Event e) => ((int)(e.T * 1000) * 31 + e.Kind.Sum(ch => ch)) & 0x7fffffff;

    /// <summary>One sound effect, synthesised (amplitude about 0.5 at most).</summary>
    public static float[] Make(string kind, int rate, int seed = 1)
    {
        var rnd = new Random(seed);
        float[] Buf(double sec) => new float[(int)(sec * rate)];
        double Env(double t, double attack, double len) => t < attack ? t / attack : Math.Max(0, 1 - (t - attack) / (len - attack));

        switch (kind)
        {
            case "snore":
            {
                // 😴 a sleeper's breath: a slow breath in with a soft low rattle in it, a pause, a longer quiet breath
                // out - noise through a low filter, the rattle a flutter of about 30 a second. Quiet: it lies under
                // the story.
                var b = Buf(2.6);
                double lp = 0;
                for (int i = 0; i < b.Length; i++)
                {
                    double t = (double)i / rate;
                    double breathIn = t < 1.0 ? Math.Sin(Math.PI * t / 1.0) : 0;
                    double breathOut = t > 1.25 ? Math.Sin(Math.PI * (t - 1.25) / 1.35) * 0.45 : 0;
                    double rattle = 0.55 + 0.45 * Math.Sign(Math.Sin(2 * Math.PI * 31 * t));
                    double src = (rnd.NextDouble() * 2 - 1) * (breathIn * rattle + breathOut);
                    lp += (t < 1.1 ? 0.07 : 0.16) * (src - lp);
                    b[i] = (float)(lp * 0.9);
                }
                return b;
            }
            case "heartbeat":
            {
                // 😱 lub-dub: two low thumps close together
                var b = Buf(0.5);
                foreach (var (at, f, vol) in new[] { (0.0, 58.0, 0.5), (0.17, 50.0, 0.36) })
                    for (int i = (int)(at * rate); i < b.Length; i++)
                    {
                        double t = (double)i / rate - at;
                        b[i] += (float)(Math.Sin(2 * Math.PI * (f + 26 * Math.Exp(-t * 40)) * t) * Math.Exp(-t * 17) * vol);
                    }
                return b;
            }
            case "eerie":
            {
                // 😱 a low swell that rises and dies away: two tones a hair apart that beat against each other, and a
                // thin high one above them
                var b = Buf(4.5);
                for (int i = 0; i < b.Length; i++)
                {
                    double t = (double)i / rate;
                    double env = Math.Pow(Math.Sin(Math.PI * t / 4.5), 2);
                    double tone = Math.Sin(2 * Math.PI * 98 * t) + Math.Sin(2 * Math.PI * 103.5 * t) + 0.25 * Math.Sin(2 * Math.PI * 587 * t + 3 * Math.Sin(2 * Math.PI * 0.7 * t));
                    b[i] = (float)(tone * env * 0.085);
                }
                return b;
            }
            case "murmur":
            {
                // several people talking low at once, no words to make out: three buzzing "voices", each with its own
                // pitch, its own vowel colours (two resonances that change with every syllable) and its own rhythm of
                // syllables and pauses - all of it muffled. 3 s with a soft rise and fall, so pieces laid 1.5 s apart
                // add up to one steady murmur.
                var b = Buf(3.0);
                for (int v = 0; v < 3; v++)
                {
                    double f0 = 95 + rnd.Next(0, 90), ph = 0, lp1 = 0, bp1 = 0, lp2 = 0, bp2 = 0, muff = 0;
                    double sylEnd = 0, sylStart = 0, f1 = 500, f2 = 1300, level = 0;
                    for (int i = 0; i < b.Length; i++)
                    {
                        double t = (double)i / rate;
                        if (t >= sylEnd)
                        {
                            sylStart = t;
                            sylEnd = t + 0.13 + rnd.NextDouble() * 0.16;
                            level = rnd.NextDouble() < 0.22 ? 0 : 0.5 + rnd.NextDouble() * 0.5;      // a breath between words
                            f1 = 320 + rnd.NextDouble() * 420;
                            f2 = 900 + rnd.NextDouble() * 900;
                            f0 *= 0.96 + rnd.NextDouble() * 0.08;
                            f0 = Math.Clamp(f0, 85, 210);
                        }
                        ph += f0 / rate;
                        ph -= Math.Floor(ph);
                        double src = (2 * ph - 1) * 0.6 + (rnd.NextDouble() * 2 - 1) * 0.08;   // a buzz + a little breath
                        double q1 = 2 * Math.Sin(Math.PI * f1 / rate), q2 = 2 * Math.Sin(Math.PI * f2 / rate);
                        lp1 += q1 * bp1; bp1 += q1 * (src - lp1 - 0.25 * bp1);
                        lp2 += q2 * bp2; bp2 += q2 * (src - lp2 - 0.25 * bp2);
                        double u = (t - sylStart) / (sylEnd - sylStart);
                        double syl = level * Math.Sin(Math.PI * Math.Clamp(u, 0, 1));
                        muff += 0.22 * ((bp1 + 0.5 * bp2) * syl - muff);                     // heard from a few steps away
                        b[i] += (float)(muff * 0.05);
                    }
                }
                for (int i = 0; i < b.Length; i++)
                    b[i] = (float)Math.Clamp(b[i] * Math.Pow(Math.Sin(Math.PI * i / b.Length), 2), -0.2, 0.2);
                return b;
            }
            case "boing":
            {
                // a spring: a wobbling tone sliding up, then fading with a vibrato
                var b = Buf(0.45);
                double ph = 0;
                for (int i = 0; i < b.Length; i++)
                {
                    double t = (double)i / rate;
                    double f = 220 + 380 * Math.Min(1, t / 0.12) + 60 * Math.Sin(2 * Math.PI * 14 * t);
                    ph += 2 * Math.PI * f / rate;
                    b[i] = (float)(0.33 * Math.Sin(ph) * Math.Exp(-t * 6) * Math.Min(1, t / 0.005));
                }
                return b;
            }
            case "thud":
            case "thud_heavy":
            {
                // a low drop in pitch plus a little noise: a body landing on the ground (deeper for a heavy one)
                bool heavy = kind == "thud_heavy";
                var b = Buf(heavy ? 0.35 : 0.22);
                double ph = 0, lp = 0;
                for (int i = 0; i < b.Length; i++)
                {
                    double t = (double)i / rate;
                    double f = (heavy ? 95 : 140) * Math.Exp(-t * 9) + (heavy ? 38 : 55);
                    ph += 2 * Math.PI * f / rate;
                    lp += 0.08 * (rnd.NextDouble() * 2 - 1 - lp);
                    b[i] = (float)((0.5 * Math.Sin(ph) + 0.6 * lp) * Math.Exp(-t * (heavy ? 11 : 16)) * Math.Min(1, t / 0.002)
                                   * (heavy ? 0.65 : 0.45));
                }
                return b;
            }
            case "bonk":
            {
                // a hollow knock: two bright tones that drop and ring out
                var b = Buf(0.5);
                double p1 = 0, p2 = 0;
                for (int i = 0; i < b.Length; i++)
                {
                    double t = (double)i / rate;
                    double drop = 1 + 0.6 * Math.Exp(-t * 30);
                    p1 += 2 * Math.PI * 520 * drop / rate;
                    p2 += 2 * Math.PI * 1310 * drop / rate;
                    b[i] = (float)((0.32 * Math.Sin(p1) * Math.Exp(-t * 9) + 0.16 * Math.Sin(p2) * Math.Exp(-t * 18))
                                   * Math.Min(1, t / 0.001));
                }
                return b;
            }
            case "whoosh":
            case "zip":
            {
                // filtered noise sweeping through (a zip is shorter and higher)
                bool zip = kind == "zip";
                double len = zip ? 0.32 : 0.45;
                var b = Buf(len);
                double lp = 0, bp = 0;
                for (int i = 0; i < b.Length; i++)
                {
                    double t = (double)i / rate;
                    double u = t / len;
                    // a state-variable band-pass whose centre slides up (zip) or rises and falls (whoosh)
                    double fc = zip ? 600 + 3800 * u : 400 + 1800 * Math.Sin(Math.PI * u);
                    double fq = 2 * Math.Sin(Math.PI * fc / rate);
                    double x = rnd.NextDouble() * 2 - 1;
                    lp += fq * bp;
                    double hp = x - lp - 0.6 * bp;
                    bp += fq * hp;
                    b[i] = (float)(bp * 0.35 * Math.Sin(Math.PI * u) * (zip ? 1.1 : 0.9));
                }
                return b;
            }
            case "punch":
            {
                // a short thump with a slap of noise on top
                var b = Buf(0.16);
                double ph = 0;
                for (int i = 0; i < b.Length; i++)
                {
                    double t = (double)i / rate;
                    double f = 160 * Math.Exp(-t * 25) + 70;
                    ph += 2 * Math.PI * f / rate;
                    double noise = (rnd.NextDouble() * 2 - 1) * Math.Exp(-t * 60);
                    b[i] = (float)((0.45 * Math.Sin(ph) * Math.Exp(-t * 22) + 0.25 * noise) * Math.Min(1, t / 0.001) * 0.8);
                }
                return b;
            }
            case "take":
            {
                // the rising "whoop!" of a slide whistle when someone gets a fright
                var b = Buf(0.42);
                double ph = 0;
                for (int i = 0; i < b.Length; i++)
                {
                    double t = (double)i / rate;
                    double f = 500 * Math.Pow(4, t / 0.42) + 18 * Math.Sin(2 * Math.PI * 9 * t);
                    ph += 2 * Math.PI * f / rate;
                    b[i] = (float)(0.22 * (Math.Sin(ph) + 0.25 * Math.Sin(2 * ph)) * Env(t, 0.03, 0.42));
                }
                return b;
            }
            // ---- natural sounds (the 2D story style, like the reference's): soft and real, not cartoon noises ----
            case "step":
            case "step_in":
            case "run_step":
            case "run_step_in":
            {
                // a footstep: a soft low thump of the heel and a short gritty scuff (dirt outdoors); indoors a duller
                // tap on a floor. Every step a little different (no machine-gun repeats)
                bool indoor = kind.EndsWith("_in", StringComparison.Ordinal);
                bool run = kind.StartsWith("run", StringComparison.Ordinal);
                var b = Buf(0.16);
                double lp = 0, lp2 = 0, ph = 0;
                double vol = (run ? 0.30 : 0.20) * (0.8 + 0.4 * rnd.NextDouble());
                double fThump = (indoor ? 110 : 80) * (0.9 + 0.2 * rnd.NextDouble());
                double grit = indoor ? 0.10 : 0.30;
                for (int i = 0; i < b.Length; i++)
                {
                    double t = (double)i / rate;
                    double n = rnd.NextDouble() * 2 - 1;
                    lp += 0.25 * (n - lp);              // a soft scuff
                    lp2 += 0.6 * (lp - lp2);
                    ph += 2 * Math.PI * fThump / rate;
                    double thump = Math.Sin(ph) * Math.Exp(-t * 45);
                    double scuff = (n - lp2) * Math.Exp(-t * (indoor ? 60 : 28)) * grit;
                    b[i] = (float)(vol * (thump + scuff) * Math.Min(1, t / 0.002));
                }
                return b;
            }
            case "land":
            case "body":
            case "sit":
            {
                // feet landing / a body hitting the ground / sitting down: a low thud with a little dust and cloth
                double len = kind == "body" ? 0.5 : kind == "sit" ? 0.25 : 0.3;
                double vol = kind == "body" ? 0.55 : kind == "sit" ? 0.22 : 0.4;
                var b = Buf(len);
                double ph = 0, lp = 0;
                for (int i = 0; i < b.Length; i++)
                {
                    double t = (double)i / rate;
                    double f = 58 + 60 * Math.Exp(-t * 20);
                    ph += 2 * Math.PI * f / rate;
                    lp += 0.12 * (rnd.NextDouble() * 2 - 1 - lp);
                    double dust = lp * Math.Exp(-t * 10) * 0.5;
                    double thud = Math.Sin(ph) * Math.Exp(-t * (kind == "body" ? 9 : 14));
                    b[i] = (float)(vol * (thud + dust) * Math.Min(1, t / 0.003));
                }
                return b;
            }
            case "hit":
            {
                // a punch landing: a sharp slap of skin on top of a deep, short body thump
                var b = Buf(0.22);
                double ph = 0, hp = 0, prev = 0;
                for (int i = 0; i < b.Length; i++)
                {
                    double t = (double)i / rate;
                    double n = rnd.NextDouble() * 2 - 1;
                    hp = 0.85 * (hp + n - prev);       // bright crack
                    prev = n;
                    ph += 2 * Math.PI * (70 + 90 * Math.Exp(-t * 30)) / rate;
                    double slap = hp * Math.Exp(-t * 70) * 0.5;
                    double thump = Math.Sin(ph) * Math.Exp(-t * 18);
                    b[i] = (float)(0.45 * (slap + thump) * Math.Min(1, t / 0.001));
                }
                return b;
            }
            case "laugh":
            case "sob":
            {
                // a laugh: five short voiced "ha"s, each a little lower and softer than the one before; a sob: three
                // longer, lower ones that fall in pitch. A buzzing tone through two mouth resonances, no words.
                bool sob = kind == "sob";
                int n = sob ? 3 : 5;
                double each = sob ? 0.36 : 0.19, f0 = (sob ? 250 : 330) * (0.92 + 0.16 * rnd.NextDouble());
                var b = Buf(n * each + 0.1);
                double r1 = 0, r2 = 0, ph = 0;
                for (int i = 0; i < b.Length; i++)
                {
                    double t = (double)i / rate;
                    int k = Math.Min(n - 1, (int)(t / each));
                    double u = (t - k * each) / each;
                    double f = f0 * (1 - 0.07 * k) * (sob ? 1 - 0.25 * u : 1 + 0.10 * Math.Sin(Math.PI * u));
                    ph += f / rate;
                    double saw = 2 * (ph - Math.Floor(ph)) - 1;
                    double breath = (rnd.NextDouble() * 2 - 1) * 0.25;
                    double src = saw + breath;
                    r1 += 0.22 * (src - r1);
                    r2 += 0.07 * (r1 - r2);
                    double env = u < 0.12 ? u / 0.12 : Math.Max(0, 1 - (u - 0.12) / (sob ? 0.8 : 0.62));
                    b[i] = (float)(0.34 * (r1 - 0.55 * r2) * env * (1 - 0.12 * k));
                }
                return b;
            }
            case "clap":
            {
                // a hand clap: two or three very short bursts of noise, bright around 1–2 kHz, a short room tail
                var b = Buf(0.12);
                double lp = 0, prev = 0;
                for (int i = 0; i < b.Length; i++)
                {
                    double t = (double)i / rate;
                    double n = rnd.NextDouble() * 2 - 1;
                    double hp = n - prev;
                    prev = n;
                    lp += 0.45 * (hp - lp);
                    double env = Math.Exp(-t * 55) + 0.6 * Math.Exp(-Math.Abs(t - 0.008) * 400) + 0.4 * Math.Exp(-Math.Abs(t - 0.016) * 400);
                    b[i] = (float)(0.32 * lp * env);
                }
                return b;
            }
            case "swish":
            {
                // a soft swish of moving air / clothes (an arm swinging, a body falling)
                var b = Buf(0.28);
                double lp = 0, lp2 = 0;
                for (int i = 0; i < b.Length; i++)
                {
                    double t = (double)i / rate;
                    double k = 0.05 + 0.25 * Math.Sin(Math.PI * t / 0.28);
                    lp += k * (rnd.NextDouble() * 2 - 1 - lp);
                    lp2 += 0.5 * (lp - lp2);
                    b[i] = (float)(0.20 * (lp - lp2) * Math.Sin(Math.PI * t / 0.28));
                }
                return b;
            }
            default:
                return Array.Empty<float>();
        }
    }
}
