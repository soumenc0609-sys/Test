using System.Globalization;
using System.Text;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// The colour-grading presets of the DaVinci Resolve module, as real 3D LUT files (.cube, 33³) that work in the
/// website's "✨ Improve" (ffmpeg lut3d) and in DaVinci Resolve's own LUT list (Color page › LUTs, or a node's LUT).
/// Rule-based and gentle on purpose: lift / gamma / gain, contrast round a mid pivot, warmth / tint, saturation –
/// never crushing the blacks or clipping the whites, and skin tones keep their colour (saturation and warmth changes
/// are reduced in the skin hue range). Which preset fits is suggested from the video's own scenes and measurements.
/// </summary>
public static class ColorPresets
{
    /// <param name="Temp">warmer (+) / cooler (−), ≈ ±0.1 = a clearly visible shift</param>
    /// <param name="Tint">magenta (+) / green (−)</param>
    /// <param name="Lift">shadow colour lift (R, G, B) added in the darks</param>
    /// <param name="Gain">highlight multiplier (R, G, B)</param>
    public sealed record Preset(string Id, string Name, string Use, double Temp, double Tint, double Contrast, double Saturation,
        double Gamma, (double R, double G, double B) Lift, (double R, double G, double B) Gain, double Exposure);

    public static readonly Preset[] All =
    {
        new("indian-village", "Cinematic Indian village", "village and field scenes by day: warm earth, rich but natural greens",
            0.05, 0.0, 1.08, 1.08, 1.0, (0.012, 0.008, 0.0), (1.02, 1.0, 0.96), 0.0),
        new("daylight", "Natural daylight", "any day scene: neutral, a little more contrast and clarity",
            0.0, 0.0, 1.06, 1.04, 1.0, (0, 0, 0), (1, 1, 1), 0.0),
        new("golden-hour", "Golden-hour sunlight", "late afternoon: warm highlights, soft shadows",
            0.09, 0.01, 1.05, 1.06, 0.98, (0.01, 0.005, 0.0), (1.05, 1.0, 0.9), 0.02),
        new("sunset", "Sunset", "evening scenes: orange-pink sky, cooler shadows",
            0.1, 0.03, 1.08, 1.1, 0.97, (0.0, 0.0, 0.018), (1.06, 0.98, 0.88), 0.0),
        new("moonlight", "Moonlight", "night scenes outdoors: cool blue, readable faces",
            -0.1, 0.0, 1.05, 0.88, 1.02, (0.0, 0.008, 0.03), (0.94, 0.98, 1.06), -0.02),
        new("dark-forest", "Dark forest", "forest at night / dusk: deep greens, cool shadows",
            -0.05, -0.02, 1.1, 0.92, 0.97, (0.0, 0.012, 0.016), (0.96, 1.0, 1.0), -0.03),
        new("haunted", "Haunted atmosphere", "ghost stories: cold teal, less colour, heavier shadows",
            -0.08, -0.03, 1.12, 0.72, 0.95, (0.0, 0.015, 0.02), (0.94, 1.0, 1.02), -0.04),
        new("rainy", "Rainy weather", "rain or clouds: grey-blue, soft contrast",
            -0.06, 0.0, 0.94, 0.8, 1.03, (0.012, 0.014, 0.02), (0.96, 0.98, 1.02), -0.02),
        new("winter", "Winter environment", "cold mornings, fog: pale blue highlights, low colour",
            -0.09, 0.01, 0.96, 0.78, 1.04, (0.01, 0.012, 0.022), (0.97, 1.0, 1.05), 0.02),
        new("warm-indoor", "Warm indoor lighting", "rooms with lamps: amber light, warm shadows",
            0.1, 0.0, 1.05, 1.02, 1.0, (0.016, 0.01, 0.0), (1.05, 1.0, 0.9), 0.0),
        new("firelight", "Firelight", "a campfire / diya at night: strong orange glow",
            0.15, 0.02, 1.1, 1.05, 0.97, (0.02, 0.006, 0.0), (1.08, 0.97, 0.82), 0.0),
        new("fantasy", "Fantasy storytelling", "magic and fairy-tale scenes: lifted colour, soft glow",
            0.02, 0.04, 1.02, 1.18, 1.02, (0.0, 0.006, 0.016), (1.02, 1.0, 1.02), 0.02),
        new("dramatic", "Emotional dramatic scenes", "sad / tense moments: muted colour, deeper contrast",
            -0.02, 0.0, 1.14, 0.82, 0.96, (0.004, 0.004, 0.01), (1.0, 1.0, 1.0), -0.02),
        new("bright-children", "Bright children's storytelling", "comic and folk-tale videos for children: clean, bright, cheerful",
            0.02, 0.0, 1.04, 1.16, 1.05, (0.0, 0.0, 0.0), (1.02, 1.02, 1.0), 0.03),
    };

    public static Preset? Find(string? id) => All.FirstOrDefault(p => p.Id == id);

    public const int Size = 33;

    /// <summary>one colour through the preset (0..1 in, 0..1 out)</summary>
    public static (double R, double G, double B) Apply(Preset p, double r, double g, double b)
    {
        var full = Grade(p, r, g, b, colour: true);
        // skin tones (orange-red hues with some colour) keep their own colour: there the result is mostly the
        // "light only" grade (exposure, gamma, contrast - the same brightness as everything else, no colour shift)
        double skin = SkinWeight(r, g, b);
        if (skin <= 0) return full;
        var light = Grade(p, r, g, b, colour: false);
        return (full.R + (light.R - full.R) * skin, full.G + (light.G - full.G) * skin, full.B + (light.B - full.B) * skin);
    }

    /// <summary>0..0.85: how much a colour is a skin tone (hue 5-45°, some colour, not too dark), smooth at the edges
    /// (a little of the look stays on skin too: by a fire a face is a bit warmer, but it stays a face's colour)</summary>
    public static double SkinWeight(double r, double g, double b)
    {
        var (h, s, v) = Hsv(r, g, b);
        if (s < 0.1 || s > 0.8 || v < 0.15) return 0;
        double hueW = h is >= 5 and <= 45 ? 1 : h is > 45 and < 60 ? (60 - h) / 15 : h is > 350 or < 5 ? 0.5 : 0;
        double satW = s < 0.18 ? (s - 0.1) / 0.08 : s > 0.65 ? (0.8 - s) / 0.15 : 1;
        return 0.85 * hueW * satW;
    }

    private static (double R, double G, double B) Grade(Preset p, double r, double g, double b, bool colour)
    {
        if (!colour)
        {
            // light only: the brightness (Rec.709 luma) goes through exposure / lift-gain / gamma / contrast, the
            // colour is scaled with it - hue and the share of colour stay exactly as they were
            double y0 = 0.2126 * r + 0.7152 * g + 0.0722 * b;
            if (y0 <= 1e-6) return (r, g, b);
            var lg = Avg3(p.Lift);
            var gn = Avg3(p.Gain);
            double y1 = Contrast(Lgg(y0 * Math.Pow(2, p.Exposure), lg.R, gn.R, p.Gamma), p.Contrast);
            double f = y1 / y0;
            double peak = Math.Max(r, Math.Max(g, b)) * f;
            if (peak > 1) f /= peak;            // keep the colour's proportions instead of clipping one channel
            return (Clamp(r * f), Clamp(g * f), Clamp(b * f));
        }
        {
            // white balance
            r *= 1 + p.Temp;
            b *= 1 - p.Temp;
            g *= 1 - p.Tint * 0.5;
        }
        // exposure
        double e = Math.Pow(2, p.Exposure);
        r *= e; g *= e; b *= e;
        // lift (shadows) / gain (highlights) / gamma - without colour: the channels' average
        var lift = colour ? p.Lift : Avg3(p.Lift);
        var gain = colour ? p.Gain : Avg3(p.Gain);
        r = Lgg(r, lift.R, gain.R, p.Gamma);
        g = Lgg(g, lift.G, gain.G, p.Gamma);
        b = Lgg(b, lift.B, gain.B, p.Gamma);
        // contrast round a mid pivot, with a soft shoulder / toe so nothing clips hard
        r = Contrast(r, p.Contrast);
        g = Contrast(g, p.Contrast);
        b = Contrast(b, p.Contrast);
        if (colour)
        {
            // saturation (Rec.709 luma kept)
            double y = 0.2126 * r + 0.7152 * g + 0.0722 * b;
            r = y + (r - y) * p.Saturation;
            g = y + (g - y) * p.Saturation;
            b = y + (b - y) * p.Saturation;
        }
        return (Clamp(r), Clamp(g), Clamp(b));
    }

    private static (double R, double G, double B) Avg3((double R, double G, double B) v)
    {
        double a = (v.R + v.G + v.B) / 3;
        return (a, a, a);
    }

    private static double Lgg(double v, double lift, double gain, double gamma)
    {
        v = Math.Max(0, v);
        v = v * gain + lift * (1 - v);
        return Math.Pow(Math.Max(0, v), 1 / gamma);
    }

    private static double Contrast(double v, double c)
    {
        const double pivot = 0.435;
        v = (v - pivot) * c + pivot;
        // soft toe / shoulder: values outside 0..1 are rolled in instead of clipped
        if (v < 0.02) v = 0.02 * Math.Exp((v - 0.02) / 0.02);
        if (v > 0.98) v = 1 - 0.02 * Math.Exp(-(v - 0.98) / 0.02);
        return v;
    }

    private static double Clamp(double v) => Math.Clamp(v, 0, 1);

    private static (double H, double S, double V) Hsv(double r, double g, double b)
    {
        double mx = Math.Max(r, Math.Max(g, b)), mn = Math.Min(r, Math.Min(g, b)), c = mx - mn;
        double h = c < 1e-9 ? 0 : mx == r ? 60 * (((g - b) / c) % 6) : mx == g ? 60 * ((b - r) / c + 2) : 60 * ((r - g) / c + 4);
        if (h < 0) h += 360;
        return (h, mx <= 0 ? 0 : c / mx, mx);
    }

    /// <summary>the .cube text (Adobe / Resolve format: red changes fastest)</summary>
    public static string Cube(Preset p)
    {
        var sb = new StringBuilder();
        // (one line ending throughout: "\n")
        sb.Append($"TITLE \"AVS - {p.Name}\"\n");
        sb.Append($"# Animated Video Studio colour preset: {p.Use}\n");
        sb.Append($"LUT_3D_SIZE {Size}\n");
        sb.Append("DOMAIN_MIN 0.0 0.0 0.0\n");
        sb.Append("DOMAIN_MAX 1.0 1.0 1.0\n");
        for (int bi = 0; bi < Size; bi++)
            for (int gi = 0; gi < Size; gi++)
                for (int ri = 0; ri < Size; ri++)
                {
                    var (r, g, b) = Apply(p, ri / (Size - 1.0), gi / (Size - 1.0), bi / (Size - 1.0));
                    sb.Append(r.ToString("0.000000", CultureInfo.InvariantCulture)).Append(' ')
                      .Append(g.ToString("0.000000", CultureInfo.InvariantCulture)).Append(' ')
                      .Append(b.ToString("0.000000", CultureInfo.InvariantCulture)).Append('\n');
                }
        return sb.ToString();
    }

    public static string FileName(Preset p) => $"AVS - {p.Name}.cube";

    /// <summary>writes every preset LUT into a folder (unchanged files are not rewritten); returns how many</summary>
    public static int WriteAll(string dir)
    {
        Directory.CreateDirectory(dir);
        int n = 0;
        foreach (var p in All)
        {
            var path = Path.Combine(dir, FileName(p));
            var text = Cube(p);
            if (!File.Exists(path) || File.ReadAllText(path) != text) File.WriteAllText(path, text, new UTF8Encoding(false));
            n++;
        }
        return n;
    }

    /// <summary>DaVinci Resolve's LUT folder for all users; the presets go into a sub-folder of their own</summary>
    public static string ResolveLutDir() =>
        Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData),
            "Blackmagic Design", "DaVinci Resolve", "Support", "LUT", "Animated Video Studio");

    /// <summary>
    /// The preset that suits a video, from its scenes (place + time of day, the most common one wins) and its look
    /// (type of cartoon): night outdoors → Moonlight, haunted → Haunted, evening → Sunset / Golden hour, a room
    /// with lamps at night → Warm indoor, comic / folk-tale types → Bright children's, village by day → Indian village …
    /// Returns the preset and the reason in plain words.
    /// </summary>
    public static (Preset Preset, string Why) Suggest(IEnumerable<(string Background, string Time)> scenes, string style)
    {
        var list = scenes.ToList();
        if (list.Count == 0) return (All[1], "no scenes – neutral daylight");
        string Kind((string Background, string Time) s) => (s.Background, s.Time) switch
        {
            (_, "spooky") or ("haunted" or "abandoned", _) => "haunted",
            ("forest" or "jungle", "night") => "dark-forest",
            ("room" or "hut" or "palace" or "school" or "temple_in", "night" or "evening") => "warm-indoor",
            (_, "night") => "moonlight",
            (_, "evening") => "sunset",
            ("village" or "field" or "forestvillage", _) => "indian-village",
            _ => "daylight",
        };
        var top = list.GroupBy(Kind).OrderByDescending(g => g.Count()).First();
        var id = top.Key;
        // comic / folk-tale videos for children by day: bright and cheerful
        if (style is "comic2d" or "folktale2d" && id is "daylight" or "indian-village") id = "bright-children";
        var p = Find(id)!;
        return (p, $"{top.Count()} of {list.Count} scene(s) are {Describe(top.First())}");
    }

    private static string Describe((string Background, string Time) s) => $"{s.Background} at {s.Time}";
}
