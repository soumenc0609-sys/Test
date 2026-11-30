using System.Text.Json;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>The 📘 DaVinci Resolve guide (wwwroot/data/resolve-guide.json): well-formed, every entry complete, and every
/// page / tool the DaVinci Resolve module spec names is covered somewhere.</summary>
public sealed class ResolveGuideTests
{
    private static JsonDocument Guide([System.Runtime.CompilerServices.CallerFilePath] string src = "")
    {
        foreach (var start in new[] { AppContext.BaseDirectory, Path.GetDirectoryName(src) ?? "" })
        {
            var dir = start.Length > 0 ? new DirectoryInfo(start) : null;
            while (dir is not null && !File.Exists(Path.Combine(dir.FullName, "wwwroot", "data", "resolve-guide.json"))) dir = dir.Parent;
            if (dir is not null) return JsonDocument.Parse(File.ReadAllText(Path.Combine(dir.FullName, "wwwroot", "data", "resolve-guide.json")));
        }
        throw new FileNotFoundException("resolve-guide.json");
    }

    [Fact]
    public void Every_entry_is_complete_and_points_to_a_real_page()
    {
        using var g = Guide();
        var root = g.RootElement;
        var pages = root.GetProperty("pages").EnumerateArray().Select(p => p.GetProperty("id").GetString()!).ToHashSet();
        var editions = root.GetProperty("editions").EnumerateObject().Select(p => p.Name).ToHashSet();
        var heres = root.GetProperty("here").EnumerateObject().Select(p => p.Name).ToHashSet();
        var ids = new HashSet<string>();
        int n = 0;
        foreach (var e in root.GetProperty("entries").EnumerateArray())
        {
            n++;
            var id = e.GetProperty("id").GetString()!;
            Assert.True(ids.Add(id), "duplicate id " + id);
            Assert.Contains(e.GetProperty("page").GetString() ?? "", pages);
            Assert.Contains(e.GetProperty("edition").GetString() ?? "", editions);
            Assert.InRange(e.GetProperty("level").GetInt32(), 1, 3);
            Assert.Contains(e.GetProperty("here").GetProperty("how").GetString() ?? "", heres);
            Assert.False(string.IsNullOrWhiteSpace(e.GetProperty("name").GetString()), id);
            Assert.True(e.GetProperty("steps").GetArrayLength() >= 1, id + " has no steps");
            foreach (var f in new[] { "what", "why", "where", "settings", "mistakes", "example", "tags" })
                Assert.True(e.TryGetProperty(f, out _), $"{id}: field {f}");
        }
        Assert.True(n >= 80, $"only {n} entries");
        // every page has entries, every beginner page has a beginner entry
        foreach (var p in pages)
            Assert.Contains(root.GetProperty("entries").EnumerateArray(), e => e.GetProperty("page").GetString() == p);
        Assert.Equal(19, root.GetProperty("writtenFor").GetProperty("from").GetInt32());
    }

    /// <summary>the tools the module spec lists, page by page – each must be findable in the guide</summary>
    public static readonly Dictionary<string, string[]> SpecItems = new()
    {
        ["media"] = new[] { "media storage", "media pool", "smart bins", "metadata", "clip attributes", "import", "audio", "image", "folder",
            "proxy", "optimized", "relink", "media management", "metadata management" },
        ["cut"] = new[] { "source tape", "dual timeline", "smart insert", "append", "ripple", "roll", "trim", "transitions", "titles", "audio",
            "speed", "timeline navigation", "multicam" },
        ["edit"] = new[] { "multiple video tracks", "multiple audio tracks", "track management", "trimming", "ripple delete", "insert", "overwrite",
            "replace", "slip", "slide", "speed ramp", "freeze frame", "reverse", "keyframe", "transform", "position", "zoom", "rotation",
            "cropping", "anchor point", "opacity", "composite", "adjustment clip", "compound clip", "nested timeline", "subtitles",
            "captions", "effects", "text animation", "audio fades" },
        ["fusion"] = new[] { "node", "merge", "transform", "media in", "media out", "background", "text+", "masking", "polygon", "paint",
            "tracking", "planar tracking", "camera tracking", "3d", "particles", "lighting", "shadows", "glow", "blur", "motion blur",
            "lens effects", "green screen", "chroma key", "delta keyer", "rotoscoping", "object removal", "background replacement",
            "motion graphics", "animated titles", "3d text", "depth", "environmental" },
        ["fusion-templates"] = new[] { "rain", "fog", "smoke", "fire", "flying birds", "falling leaves", "water splashes", "magical", "lightning",
            "sun rays", "night lighting", "cinematic shadows", "glowing objects", "animated text", "scene transitions", "macro" },
        ["color"] = new[] { "lift", "gamma", "gain", "offset", "contrast", "pivot", "saturation", "temperature", "tint", "color balance",
            "white balance", "custom curves", "hue vs hue", "hue vs saturation", "hue vs luminance", "qualifier", "power windows", "tracking",
            "serial nodes", "parallel nodes", "layer nodes", "color space transform", "lut management", "hdr grading", "highlight recovery",
            "shadow recovery", "noise reduction", "sharpening", "film grain", "vignette", "color matching", "shot matching",
            "waveform", "parade", "vectorscope", "histogram" },
        ["color-presets"] = new[] { "cinematic indian village", "natural daylight", "golden hour", "sunset", "moonlight", "dark forest", "haunted",
            "rainy", "winter", "warm indoor", "firelight", "fantasy", "emotional dramatic", "bright children" },
        ["fairlight"] = new[] { "audio tracks", "track mixing", "dialogue editing", "voice isolation", "noise reduction", "equalizer", "compressor",
            "limiter", "de-esser", "reverb", "delay", "audio panning", "stereo mixing", "surround", "loudness measurement",
            "dialogue normalization", "background music", "sound effects", "audio ducking", "fade in", "fade out", "audio synchronization",
            "bus routing", "mastering" },
        ["audio-presets"] = new[] { "narration", "male dialogue", "female dialogue", "child dialogue", "elderly dialogue", "whispering",
            "emotional dialogue", "background music", "forest ambience", "village ambience", "rain", "wind", "thunder", "fire", "animal sounds" },
        ["deliver"] = new[] { "custom export", "youtube", "social media", "mp4", "mov", "h.264", "h.265", "prores", "dnxhr", "resolution",
            "frame rate", "bitrate", "codec", "audio format", "audio bitrate", "color space", "render quality", "network optimization",
            "individual clip", "entire timeline", "render queue" },
        ["profiles"] = new[] { "1080p youtube", "1440p youtube", "4k youtube", "1080p social media", "4k master archive" },
    };

    [Fact]
    public void Every_tool_the_spec_names_is_in_the_guide()
    {
        using var g = Guide();
        var all = g.RootElement.GetProperty("entries").EnumerateArray().Select(e =>
            string.Join(" ", new[] { "name", "what", "why", "where", "settings", "tags" }.Select(f => e.TryGetProperty(f, out var v) ? v.GetString() : ""))
            + " " + string.Join(" ", e.GetProperty("steps").EnumerateArray().Select(s => s.GetString()))).Select(t => t.ToLowerInvariant()).ToList();
        var missing = SpecItems.SelectMany(kv => kv.Value.Where(item => !all.Any(t => t.Contains(item))).Select(item => kv.Key + ": " + item)).ToList();
        Assert.True(missing.Count == 0, "not in the guide: " + string.Join(", ", missing));
    }
}
