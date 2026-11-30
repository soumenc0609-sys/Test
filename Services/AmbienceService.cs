using AnimatedVideoStudio.Models;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// 🌙 The quiet sound of the place under every scene, made by the website itself (no sound files, no accounts):
/// crickets and a soft breeze outdoors at night, a low eerie wind in haunted places, a light breeze by day and in
/// the evening, a faint room tone indoors. Measured against reference.mp4 the videos were silent 38 % of the time
/// (between and around the lines) while the reference always has sound under it; the bed fills those gaps far
/// under the voices (about −36 dB), so it is felt rather than heard. Scenes blend into each other over half a second.
/// </summary>
public static class AmbienceService
{
    private static readonly HashSet<string> Indoors = new(StringComparer.OrdinalIgnoreCase)
        { "room", "school", "palace", "temple_in", "hut", "abandoned", "station", "eatinghouse", "boatcabin" };

    private static readonly HashSet<string> Eerie = new(StringComparer.OrdinalIgnoreCase)
        { "haunted", "graveyard", "abandoned", "ruins" };

    /// <summary>What a scene sounds like: "night", "eerie", "breeze", "room" or "" (nothing).</summary>
    public static string KindOf(Scene s)
    {
        var bg = (s.Background ?? "").ToLowerInvariant();
        var time = (s.Time ?? "day").ToLowerInvariant();
        if (bg is "plain" or "image" or "studio" or "sky") return "";
        if (Eerie.Contains(bg) || time == "spooky") return "eerie";
        if (Indoors.Contains(bg)) return "room";
        return time == "night" ? "night" : "breeze";
    }

    /// <summary>Writes the bed (mono, 16 bit) as long as the video. Returns how many scenes got one.</summary>
    public static int WriteTrack(IReadOnlyList<Scene> scenes, double totalSeconds, int rate, string outWav)
    {
        int n = Math.Max(1, (int)Math.Ceiling(totalSeconds * rate));
        var mix = new float[n];
        int fade = rate / 2, count = 0;
        foreach (var s in scenes)
        {
            var kind = KindOf(s);
            if (kind == "") continue;
            int a = Math.Max(0, (int)(s.Start * rate) - fade / 2), b = Math.Min(n, (int)(s.End * rate) + fade / 2);
            if (b - a < rate / 4) continue;
            var snd = Make(kind, b - a, rate, 7919 * (s.Index + 1));
            for (int i = 0; i < snd.Length; i++)
            {
                double g = Math.Min(1.0, Math.Min(i, snd.Length - 1 - i) / (double)fade);   // half-second blend
                mix[a + i] += (float)(snd[i] * g);
            }
            count++;
        }
        var bytes = new byte[n * 2];
        for (int i = 0; i < n; i++)
        {
            short v = (short)Math.Clamp(mix[i] * 32767f, short.MinValue, short.MaxValue);
            bytes[2 * i] = (byte)(v & 0xff);
            bytes[2 * i + 1] = (byte)((v >> 8) & 0xff);
        }
        WavUtil.Write(outWav, rate, 1, 16, bytes);
        return count;
    }

    /// <summary><paramref name="len"/> samples of one kind of bed (peak about 0.05).</summary>
    public static float[] Make(string kind, int len, int rate, int seed = 1)
    {
        var rnd = new Random(seed);
        var b = new float[len];
        // wind: brown-ish noise through a slowly moving low-pass, swelling and easing like gusts
        double lp1 = 0, lp2 = 0, gustPh = rnd.NextDouble() * 6.28;
        double windLevel = kind switch { "eerie" => 0.05, "night" => 0.018, "breeze" => 0.016, _ => 0.006 };
        double cut = kind == "eerie" ? 260 : kind == "room" ? 120 : 420;
        for (int i = 0; i < len; i++)
        {
            double t = (double)i / rate;
            double gust = 0.55 + 0.45 * Math.Sin(gustPh + 2 * Math.PI * 0.07 * t) * Math.Sin(gustPh * 0.7 + 2 * Math.PI * 0.031 * t);
            double fc = cut * (0.7 + 0.6 * gust);
            double k = 1 - Math.Exp(-2 * Math.PI * fc / rate);
            double x = rnd.NextDouble() * 2 - 1;
            lp1 += k * (x - lp1);
            lp2 += k * (lp1 - lp2);
            b[i] = (float)(lp2 * windLevel * 9 * gust);
        }
        if (kind == "eerie")
        {
            // a far, hollow drone under the wind (two close low tones beating slowly)
            for (int i = 0; i < len; i++)
            {
                double t = (double)i / rate;
                b[i] += (float)(0.006 * (Math.Sin(2 * Math.PI * 55 * t) + Math.Sin(2 * Math.PI * 55.6 * t)) * (0.6 + 0.4 * Math.Sin(2 * Math.PI * 0.05 * t)));
            }
        }
        if (kind is "night" or "eerie")
        {
            // crickets: short bursts of a ~4.6 kHz tone pulsing about 30 times a second, a few insects at their own pitch
            int insects = kind == "night" ? 3 : 1;
            for (int c = 0; c < insects; c++)
            {
                double f = 4300 + rnd.NextDouble() * 900, pulse = 26 + rnd.NextDouble() * 10;
                double amp = (kind == "night" ? 0.010 : 0.005) * (0.6 + 0.4 * rnd.NextDouble());
                double tt = rnd.NextDouble() * 0.8;
                while (tt < (double)len / rate)
                {
                    double chirp = 0.25 + rnd.NextDouble() * 0.35;          // one chirp lasts 0.25–0.6 s
                    int s0 = (int)(tt * rate), s1 = Math.Min(len, (int)((tt + chirp) * rate));
                    for (int i = s0; i < s1; i++)
                    {
                        double t = (double)(i - s0) / rate;
                        double env = Math.Max(0, Math.Sin(Math.PI * 2 * pulse * t)) * Math.Sin(Math.PI * t / chirp);
                        b[i] += (float)(amp * env * Math.Sin(2 * Math.PI * f * t));
                    }
                    tt += chirp + 0.35 + rnd.NextDouble() * 1.1;              // a pause, then the next chirp
                }
            }
        }
        return b;
    }
}
