using System.Text.RegularExpressions;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// Phase 5 extras (rule-based, offline):
///  • 🎭 emotion in the voices - a line's tone ("Raju (sad): …", "(whisper)", or the emotion of its movement: angry,
///    cry, scared, laugh …) changes how fast, how high and how loud the voice speaks. edge-tts takes speed / pitch /
///    volume (Microsoft's free service does not accept the "speaking styles" of the paid Azure voices, so this is the
///    honest way to give the free voices feeling);
///  • ⏺ your own voice - a line can carry a recording ("{rec:ab12…}") that is used instead of the made voice;
///  • head nods - the stressed syllables of a line (clear loudness peaks of its voice) become small head nods.
/// </summary>
public static partial class Prosody
{
    /// <summary>(speed %, pitch Hz, loudness %) added to the character's own voice for a tone</summary>
    public static readonly Dictionary<string, (int Rate, int Pitch, int Volume, string Label)> Tones = new()
    {
        ["angry"] = (8, -2, 15, "angry – faster, harder, louder"),
        ["shout"] = (6, 6, 30, "shouting – loud and high"),
        ["excited"] = (10, 8, 8, "excited – quick and bright"),
        ["happy"] = (5, 6, 4, "happy – a little quicker and brighter"),
        ["scared"] = (12, 8, -6, "scared – hurried, high, held back"),
        ["sad"] = (-14, -8, -10, "sad – slow, low, soft"),
        ["calm"] = (-6, -2, -4, "calm – unhurried"),
        ["whisper"] = (-8, -4, -45, "whispering – slow and very soft"),
    };

    /// <summary>words for a tone (also in Hindi / Bengali) written in the parenthesis: "Raju (dukhi): …"</summary>
    private static readonly Dictionary<string, string> ToneWords = new(StringComparer.OrdinalIgnoreCase)
    {
        ["angry"] = "angry", ["gussa"] = "angry", ["गुस्सा"] = "angry", ["রাগ"] = "angry", ["furious"] = "angry",
        ["shout"] = "shout", ["shouting"] = "shout", ["yell"] = "shout", ["चिल्लाना"] = "shout", ["চিৎকার"] = "shout",
        ["excited"] = "excited", ["joyful"] = "excited",
        ["happy"] = "happy", ["khush"] = "happy", ["खुश"] = "happy", ["খুশি"] = "happy", ["cheerful"] = "happy",
        ["scared"] = "scared", ["afraid"] = "scared", ["fear"] = "scared", ["डर"] = "scared", ["ভয়"] = "scared", ["nervous"] = "scared",
        ["sad"] = "sad", ["dukhi"] = "sad", ["दुखी"] = "sad", ["দুঃখী"] = "sad", ["crying"] = "sad",
        ["calm"] = "calm", ["softly"] = "calm", ["gentle"] = "calm",
        ["whisper"] = "whisper", ["whispering"] = "whisper", ["फुसफुसा"] = "whisper", ["ফিসফিস"] = "whisper",
    };

    /// <summary>a tone word written in the parenthesis (null = not a tone word, maybe a movement)</summary>
    public static string? ToneOf(string? word) =>
        string.IsNullOrWhiteSpace(word) ? null : ToneWords.TryGetValue(word.Trim(), out var t) ? t : null;

    /// <summary>the tone that fits a movement (somebody crying sounds sad)</summary>
    public static string? ToneFromAction(string? action) => action switch
    {
        "angry" or "fight" => "angry",
        "cry" => "sad",
        "scared" => "scared",
        "laugh" => "happy",
        "celebrate" or "jump" or "dance" => "excited",
        "shout" => "shout",
        _ => null,
    };

    /// <summary>bump when the sweetening changes (voice lines made before are then made again, not reused)</summary>
    public const string SweetVersion = "sw5";

    /// <summary>
    /// 🍯 The finish every made voice gets (plain audio filters, no AI): the way a voice is treated for radio or an
    /// audio book - rumble off, warmth in the chest, clarity where the words are, a little air on top, harsh "s"
    /// softened, the loud and soft parts brought closer together, and a touch of a small room so it does not sound
    /// like a machine in a void. Children's voices are made smaller (higher with a smaller mouth and throat, not only
    /// a higher note), old voices a little bigger and slower with a slight tremble. Null = leave the voice as it is.
    /// </summary>
    public static string? SweetFilter(string? engine, string? voice)
    {
        if (engine is "studio" or "myvoice" or "indicparler") return null;        // those have their own finish
        voice = Catalog.VoiceKind(voice);                        // (a voice chosen by name: the finish of its kind)
        // Smooth, not bright (the first version pushed the highs and its short echoes gave a slight metallic edge):
        // more warmth, the sharp 5 kHz region and everything above 8 kHz eased off, a stronger de-esser, a slower and
        // gentler compressor (no pumping), and longer, quieter room reflections that do not colour the voice.
        // Set from measurements of reference4.mp4's voice track against ours (Renderer2D is not involved; see
        // docs/ARCHITECTURE.md §23): the reference's voices are forward and clear - 1.5 dB more at 1.25–2.5 kHz and
        // 2–4 dB more at 2.5–5 kHz than the plain voices, less boom under 160 Hz on the men - and evenly loud
        // (10–12 dB between soft and loud speech; ours had 15). So: presence up, boom down, firmer compression.
        // (2026-11-17: the user still heard "AI / robot" in a few voices - the ones the studio changes most: girl,
        // boy and the old voices. A big pitch change, the added tremble and the short room echoes are exactly what
        // gives a voice a machine edge, so they are gone: the echoes for every voice, the tremble for the old ones,
        // and the children are now raised mostly by the voice service itself with only a small change of size here.)
        const string tail = "deesser=i=0.4,acompressor=threshold=-24dB:ratio=2.2:attack=10:release=180:makeup=1.6," +
                            "volume=1.05,alimiter=limit=0.93";                                       // (the finish must not make the voice quieter)
        const string rb = ":pitchq=quality:transients=smooth:formant=shifted";                      // the cleanest pitch change
        string head = voice switch
        {
            "male" => "highpass=f=80,equalizer=f=120:t=q:w=1:g=-3,equalizer=f=1800:t=q:w=1.2:g=3.5,equalizer=f=3500:t=q:w=1.4:g=3",
            "girl" => "rubberband=pitch=1.05" + rb + ",highpass=f=110,equalizer=f=1800:t=q:w=1.2:g=1.5,equalizer=f=3500:t=q:w=1.4:g=1.5",
            "boy" => "rubberband=pitch=1.03" + rb + ",highpass=f=100,equalizer=f=1800:t=q:w=1.2:g=1.5,equalizer=f=3500:t=q:w=1.4:g=1.5",
            "oldman" => "highpass=f=80,equalizer=f=120:t=q:w=1:g=-2,equalizer=f=1800:t=q:w=1.2:g=2.5,equalizer=f=3500:t=q:w=1.4:g=1.5,equalizer=f=6000:t=q:w=2:g=-2",
            "oldwoman" => "highpass=f=90,equalizer=f=1800:t=q:w=1.2:g=1.5,equalizer=f=3500:t=q:w=1.4:g=1,equalizer=f=6000:t=q:w=2:g=-2",
            _ => "highpass=f=90,equalizer=f=200:t=q:w=1:g=1,equalizer=f=1800:t=q:w=1.2:g=1.5,equalizer=f=3500:t=q:w=1.4:g=2",
        };
        return head + "," + tail;
    }

    /// <summary>(speed %, pitch Hz, loudness %) for a tone; zeros for none / unknown</summary>
    public static (int Rate, int Pitch, int Volume) Emotion(string? tone) =>
        tone is not null && Tones.TryGetValue(tone, out var t) ? (t.Rate, t.Pitch, t.Volume) : (0, 0, 0);

    // ------------------------------------------------------------------ ⏺ recordings

    [GeneratedRegex(@"\s*\{\s*rec\s*:\s*([a-f0-9]{12,32})\s*\}\s*", RegexOptions.IgnoreCase)]
    private static partial Regex RecRx();

    public static bool IsRecordingId(string? id) => id is not null && Regex.IsMatch(id, "^[a-f0-9]{12,32}$");

    /// <summary>"Hello! {rec:ab12cd34ef56}" → ("Hello!", "ab12cd34ef56")</summary>
    public static (string Text, string? Recording) TakeRecording(string text)
    {
        var m = RecRx().Match(text ?? "");
        if (!m.Success) return (text ?? "", null);
        return (RecRx().Replace(text!, " ").Trim(), m.Groups[1].Value.ToLowerInvariant());
    }

    // ------------------------------------------------------------------ head nods

    /// <summary>
    /// Times (seconds from the start of the line) of the stressed syllables: 20 ms loudness steps, smoothed; a nod
    /// where the loudness peaks clearly above the line's typical speaking level, at least 0.9 s after the last nod,
    /// not in the first 0.25 s or the last 0.2 s. A short line gets one nod at most, a flat line none.
    /// </summary>
    public static List<double> NodTimes(WavUtil.Pcm pcm)
    {
        var nods = new List<double>();
        if (pcm.Bits != 16 || pcm.SampleRate <= 0 || pcm.Data.Length < 4) return nods;
        int ch = Math.Max(1, (int)pcm.Channels);
        int samples = pcm.Data.Length / 2 / ch;
        int step = Math.Max(1, pcm.SampleRate / 50);                  // 20 ms
        int n = samples / step;
        if (n < 10) return nods;
        var rms = new double[n];
        for (int i = 0; i < n; i++)
        {
            double sum = 0;
            for (int k = 0; k < step; k++)
            {
                int idx = ((i * step + k) * ch) * 2;
                short v = (short)(pcm.Data[idx] | (pcm.Data[idx + 1] << 8));
                sum += (double)v * v;
            }
            rms[i] = Math.Sqrt(sum / step);
        }
        // smooth over 100 ms
        var sm = new double[n];
        for (int i = 0; i < n; i++)
        {
            double s = 0;
            int c = 0;
            for (int j = Math.Max(0, i - 2); j <= Math.Min(n - 1, i + 2); j++) { s += rms[j]; c++; }
            sm[i] = s / c;
        }
        var voiced = sm.Where(v => v > 300).OrderBy(v => v).ToList();      // ~ -40 dBFS: speaking, not silence
        if (voiced.Count < 10) return nods;
        double median = voiced[voiced.Count / 2];
        double seconds = n * 0.02;
        double last = -10;
        for (int i = 3; i < n - 3; i++)
        {
            double t = i * 0.02;
            if (t < 0.25 || t > seconds - 0.2) continue;
            bool peak = sm[i] >= sm[i - 1] && sm[i] >= sm[i + 1] && sm[i] >= sm[i - 3] && sm[i] >= sm[i + 3];
            if (!peak || sm[i] < median * 1.35 || t - last < 0.9) continue;
            nods.Add(Math.Round(t, 2));
            last = t;
        }
        // at most one nod per 1.2 s of speech (keep the strongest)
        int max = Math.Max(1, (int)(seconds / 1.2));
        if (nods.Count > max)
            nods = nods.OrderByDescending(t => sm[(int)Math.Round(t / 0.02)]).Take(max).OrderBy(t => t).ToList();
        return nods;
    }
}
