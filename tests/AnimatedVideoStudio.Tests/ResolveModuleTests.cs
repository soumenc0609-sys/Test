using System.Xml.Linq;
using AnimatedVideoStudio.Models;
using AnimatedVideoStudio.Services;
using Microsoft.AspNetCore.Hosting;
using Microsoft.Extensions.FileProviders;
using Microsoft.Extensions.Logging.Abstractions;
using Microsoft.Extensions.Options;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>DaVinci Resolve module, stage 1: colour presets as real LUTs, the editing package (sound effects track,
/// scene markers, the per-scene / layers timeline), "open in Resolve" checks (missing media) and the edition list.</summary>
public sealed class ResolveModuleTests : IDisposable
{
    private readonly string _dir = Path.Combine(Path.GetTempPath(), "avs_rs_" + Guid.NewGuid().ToString("N")[..8]);

    public ResolveModuleTests() => Directory.CreateDirectory(_dir);

    public void Dispose()
    {
        try { Directory.Delete(_dir, true); } catch (IOException) { }
    }

    // ---- colour presets

    [Fact]
    public void Fourteen_presets_become_valid_cube_luts()
    {
        Assert.Equal(14, ColorPresets.All.Length);
        Assert.Equal(14, ColorPresets.All.Select(p => p.Id).Distinct().Count());
        var cube = ColorPresets.Cube(ColorPresets.Find("moonlight")!);
        var lines = cube.Split('\n', StringSplitOptions.RemoveEmptyEntries);
        Assert.Contains("LUT_3D_SIZE 33", lines);
        var values = lines.Where(l => char.IsDigit(l[0])).ToList();
        Assert.Equal(33 * 33 * 33, values.Count);
        Assert.All(values.Take(500), v =>
        {
            var parts = v.Split(' ').Select(x => double.Parse(x, System.Globalization.CultureInfo.InvariantCulture)).ToArray();
            Assert.Equal(3, parts.Length);
            Assert.All(parts, x => Assert.InRange(x, 0, 1));
        });
        Assert.Equal(14, ColorPresets.WriteAll(Path.Combine(_dir, "luts")));
        Assert.Equal(14, Directory.GetFiles(Path.Combine(_dir, "luts"), "AVS - *.cube").Length);
    }

    [Fact]
    public void Presets_do_what_their_names_say_and_stay_gentle()
    {
        var grey = (0.5, 0.5, 0.5);
        var moon = ColorPresets.Apply(ColorPresets.Find("moonlight")!, grey.Item1, grey.Item2, grey.Item3);
        Assert.True(moon.B > moon.R + 0.03, "moonlight is cooler");
        var gold = ColorPresets.Apply(ColorPresets.Find("golden-hour")!, 0.5, 0.5, 0.5);
        Assert.True(gold.R > gold.B + 0.03, "golden hour is warmer");
        // daylight: mid grey stays almost where it was, black and white are not crushed / clipped hard
        var day = ColorPresets.Find("daylight")!;
        var mid = ColorPresets.Apply(day, 0.45, 0.45, 0.45);
        Assert.InRange(mid.R, 0.4, 0.5);
        var black = ColorPresets.Apply(day, 0, 0, 0);
        var white = ColorPresets.Apply(day, 1, 1, 1);
        Assert.InRange(black.R, 0.0, 0.02);
        Assert.InRange(white.R, 0.97, 1.0);
        // skin keeps its colour better than a non-skin colour under a strong warm / cool preset
        var haunted = ColorPresets.Find("haunted")!;
        // (relative saturation: how much of the pixel is colour - contrast / exposure don't change it much)
        static double Sat((double R, double G, double B) c)
        {
            double mx = Math.Max(c.R, Math.Max(c.G, c.B)), mn = Math.Min(c.R, Math.Min(c.G, c.B));
            return mx <= 0 ? 0 : (mx - mn) / mx;
        }
        var skin = (0.78, 0.55, 0.42);
        var green = (0.30, 0.60, 0.30);
        static double Hue((double R, double G, double B) c)
        {
            double mx = Math.Max(c.R, Math.Max(c.G, c.B)), mn = Math.Min(c.R, Math.Min(c.G, c.B)), d = mx - mn;
            double h = d < 1e-9 ? 0 : mx == c.R ? 60 * (((c.G - c.B) / d) % 6) : mx == c.G ? 60 * ((c.B - c.R) / d + 2) : 60 * ((c.R - c.G) / d + 4);
            return h < 0 ? h + 360 : h;
        }
        foreach (var id in new[] { "haunted", "moonlight", "firelight", "rainy" })
        {
            var p = ColorPresets.Find(id)!;
            var graded = ColorPresets.Apply(p, skin.Item1, skin.Item2, skin.Item3);
            Assert.InRange(Sat(graded) / Sat(skin), 0.85, 1.15);              // skin keeps (about) its colour …
            Assert.InRange(Math.Abs(Hue(graded) - Hue(skin)), 0, 6);           // … and its hue
            // a neutral grey under the same preset does move (the look is there)
            var g = ColorPresets.Apply(p, 0.5, 0.5, 0.5);
            Assert.True(Math.Abs(g.R - g.B) > 0.03, id);
        }
        Assert.Equal(0, ColorPresets.SkinWeight(green.Item1, green.Item2, green.Item3));
    }

    [Fact]
    public void The_suggested_preset_follows_the_scenes()
    {
        Assert.Equal("moonlight", ColorPresets.Suggest(new[] { ("village", "night"), ("river", "night"), ("village", "day") }, "bangla2d").Preset.Id);
        Assert.Equal("haunted", ColorPresets.Suggest(new[] { ("haunted", "spooky"), ("haunted", "night") }, "bangla2d").Preset.Id);
        Assert.Equal("dark-forest", ColorPresets.Suggest(new[] { ("forest", "night") }, "bangla2d").Preset.Id);
        Assert.Equal("warm-indoor", ColorPresets.Suggest(new[] { ("room", "night"), ("room", "evening") }, "bangla2d").Preset.Id);
        Assert.Equal("indian-village", ColorPresets.Suggest(new[] { ("village", "day") }, "bangla2d").Preset.Id);
        Assert.Equal("bright-children", ColorPresets.Suggest(new[] { ("village", "day") }, "comic2d").Preset.Id);
        var (p, why) = ColorPresets.Suggest(new[] { ("village", "evening"), ("field", "evening") }, "bangla2d");
        Assert.Equal("sunset", p.Id);
        Assert.Contains("2 of 2", why);
    }

    // ---- the editing package

    private (ResolveExportService Rx, VideoJob Job, string Dir) Package(bool layers, bool sfx)
    {
        var opts = Options.Create(new StudioOptions { WorkFolder = Path.Combine(_dir, "jobs"), OutputFolder = Path.Combine(_dir, "videos") });
        var paths = new StudioPaths(opts, new TestEnv(_dir));
        var rx = new ResolveExportService(paths, NullLogger<ResolveExportService>.Instance);
        var job = new VideoJob { Id = "20260101-120000-abcdef", Title = "Test story", Request = new VideoRequest() };
        File.WriteAllBytes(Path.Combine(paths.OutputDir, job.Id + ".mp4"), new byte[] { 1, 2, 3 });
        var work = Path.Combine(paths.WorkDir, job.Id);
        Directory.CreateDirectory(work);
        var srt = Path.Combine(work, "subtitles.srt");
        File.WriteAllText(srt, "1\n00:00:00,500 --> 00:00:02,000\nHello\n");
        if (sfx) File.WriteAllBytes(Path.Combine(work, "sfx.wav"), Wav(4.0));
        string? layersDir = null;
        if (layers)
        {
            layersDir = Path.Combine(work, "layers");
            Directory.CreateDirectory(layersDir);
            File.WriteAllBytes(Path.Combine(layersDir, "background.mp4"), new byte[] { 1 });
            File.WriteAllBytes(Path.Combine(layersDir, "characters.mov"), new byte[] { 1 });
        }
        var scenes = new List<Scene>
        {
            new() { Index = 0, Background = "village", Time = "day", Start = 0, End = 2,
                Lines = { new Line { SpeakerName = "Raju", Text = "Hello", Start = 0.5, End = 1.5 } } },
            new() { Index = 1, Background = "forest", Time = "night", Start = 2, End = 4,
                Lines = { new Line { SpeakerName = "Narrator", Text = "Night fell.", Start = 2.3, End = 3.5 } } },
        };
        var pcm = new WavUtil.Pcm(44100, 1, 16, new byte[44100]);
        rx.SaveStems(job, scenes, new List<List<WavUtil.Pcm>> { new() { pcm }, new() { pcm } }, 4.0, null, srt, 24, 1280, 720, layersDir);
        return (rx, job, rx.PackageDir(job.Id));
    }

    private static byte[] Wav(double seconds)
    {
        int n = (int)(seconds * 44100) * 2;
        using var ms = new MemoryStream();
        using var bw = new BinaryWriter(ms);
        bw.Write("RIFF"u8.ToArray()); bw.Write(36 + n); bw.Write("WAVEfmt "u8.ToArray()); bw.Write(16); bw.Write((short)1); bw.Write((short)1);
        bw.Write(44100); bw.Write(88200); bw.Write((short)2); bw.Write((short)16); bw.Write("data"u8.ToArray()); bw.Write(n); bw.Write(new byte[n]);
        return ms.ToArray();
    }

    [Fact]
    public void The_package_has_sound_effects_markers_and_a_scene_timeline()
    {
        var (rx, job, dir) = Package(layers: false, sfx: true);
        var main = rx.MainTimeline(job.Id)!;
        var scenes = rx.SceneTimeline(job.Id)!;
        Assert.DoesNotContain(" - scenes", Path.GetFileName(main));
        var m = XDocument.Load(main);                                     // well-formed XML
        Assert.Contains(m.Descendants("asset"), a => (string?)a.Attribute("name") == "Sound effects");
        var markers = m.Descendants("marker").Select(x => (string?)x.Attribute("value")).ToList();
        Assert.Equal(new[] { "Scene 1 – village, day", "Scene 2 – forest, night" }, markers);
        Assert.Equal("48/24s", (string?)m.Descendants("marker").Last().Attribute("start"));   // scene 2 starts at 2 s

        var s = XDocument.Load(scenes);
        var spine = s.Descendants("spine").Single().Elements("asset-clip").ToList();
        Assert.Equal(2, spine.Count);                                     // one clip per scene
        Assert.Equal(("0/24s", "48/24s"), ((string?)spine[0].Attribute("offset"), (string?)spine[1].Attribute("offset")));
        Assert.Equal("48/24s", (string?)spine[1].Attribute("duration"));
        Assert.True(File.Exists(Path.Combine(dir, "markers.txt")));
        Assert.StartsWith("0\tScene 1 – village, day\tRaju: Hello", File.ReadAllLines(Path.Combine(dir, "markers.txt"))[0]);
        Assert.True(File.Exists(Path.Combine(dir, "sound_effects.wav")));
        Assert.Empty(new ResolveOpenService(rx, null!, NullLogger<ResolveOpenService>.Instance).MissingMedia(job.Id));
    }

    [Fact]
    public void With_layers_the_scene_timeline_stacks_background_characters_and_the_picture()
    {
        var (rx, job, dir) = Package(layers: true, sfx: false);
        Assert.True(File.Exists(Path.Combine(dir, "layers", "characters.mov")));
        var scenes = rx.SceneTimeline(job.Id)!;
        Assert.EndsWith("scenes + layers.fcpxml", scenes);
        var x = XDocument.Load(scenes);
        var first = x.Descendants("spine").Single().Elements("asset-clip").First();
        Assert.Equal("rb", (string?)first.Attribute("ref"));                               // V1 background
        var lanes = first.Elements("asset-clip").ToDictionary(c => (string?)c.Attribute("lane") ?? "", c => c);
        Assert.Equal("rc", (string?)lanes["1"].Attribute("ref"));                          // V2 characters
        Assert.Equal("0", (string?)lanes["2"].Attribute("enabled"));                       // V3 finished picture, off
        Assert.Contains(lanes.Keys, k => k.StartsWith('-'));                                 // sound tracks below
        // a layer file gone: "open in Resolve" names it
        File.Delete(Path.Combine(dir, "layers", "characters.mov"));
        var missing = new ResolveOpenService(rx, null!, NullLogger<ResolveOpenService>.Instance).MissingMedia(job.Id);
        Assert.Single(missing);
        Assert.EndsWith("characters.mov", missing[0]);
    }

    [Fact]
    public void The_import_script_does_bins_markers_and_the_preset_each_step_guarded()
    {
        var opts = Options.Create(new StudioOptions { WorkFolder = Path.Combine(_dir, "j"), OutputFolder = Path.Combine(_dir, "v") });
        var rx = new ResolveExportService(new StudioPaths(opts, new TestEnv(_dir)), NullLogger<ResolveExportService>.Instance);
        var lua = rx.LuaScript();
        Assert.Contains("AddSubFolder", lua);
        Assert.Contains("AddMarker", lua);
        Assert.Contains("SetLUT", lua);
        Assert.Contains("pcall", lua);
        Assert.Contains("ImportTimelineFromFile", lua);
        // the essential import is not inside a guard: it either works or says why
        Assert.Contains("could not import", lua);
    }

    [Fact]
    public void Capabilities_are_said_honestly_per_edition()
    {
        static string How(List<object> caps, string startsWith) =>
            (string)caps.Select(c => c.GetType().GetProperty("how")!.GetValue(c)!).ElementAt(
                caps.FindIndex(c => ((string)c.GetType().GetProperty("task")!.GetValue(c)!).StartsWith(startsWith)));
        var free = ResolveStudioService.Capabilities(true, false, false);
        Assert.Equal("script", How(free, "Import the timeline"));
        Assert.Equal("manual", How(free, "Confirm"));
        Assert.Equal("no", How(free, "Studio-only"));
        var studio = ResolveStudioService.Capabilities(true, true, false);
        Assert.Equal("auto", How(studio, "Import the timeline"));
        var iis = ResolveStudioService.Capabilities(true, true, true);
        Assert.Equal("manual", How(iis, "Start DaVinci Resolve"));
        var none = ResolveStudioService.Capabilities(false, false, false);
        Assert.Equal("no", How(none, "Start DaVinci Resolve"));
        Assert.Equal("auto", How(none, "Prepare"));
    }

    private sealed class TestEnv : IWebHostEnvironment
    {
        public TestEnv(string root)
        {
            ContentRootPath = WebRootPath = root;
            ContentRootFileProvider = WebRootFileProvider = new NullFileProvider();
        }

        public string ApplicationName { get; set; } = "tests";
        public IFileProvider ContentRootFileProvider { get; set; }
        public string ContentRootPath { get; set; }
        public string EnvironmentName { get; set; } = "Development";
        public string WebRootPath { get; set; }
        public IFileProvider WebRootFileProvider { get; set; }
    }
}
