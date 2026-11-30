using AnimatedVideoStudio.Models;
using AnimatedVideoStudio.Services;
using Microsoft.AspNetCore.Hosting;
using Microsoft.Extensions.FileProviders;
using Microsoft.Extensions.Logging.Abstractions;
using Microsoft.Extensions.Options;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>Re-render one scene (Phase 8): the scene kit, the changes, the frame range and the frame-exact splice.</summary>
public sealed class SceneRerenderTests : IDisposable
{
    private readonly string _dir = Path.Combine(Path.GetTempPath(), "avs-scene-" + Guid.NewGuid().ToString("N"));

    public SceneRerenderTests() => Directory.CreateDirectory(_dir);

    public void Dispose()
    {
        try { Directory.Delete(_dir, true); } catch { /* best effort */ }
    }

    private static StoryPlan Story()
    {
        var s1 = new Scene { Index = 0, Start = 0, End = 4, Background = "village", Time = "day" };
        s1.Cast.Add(new CastMember { Id = "laddu", Action = "idle" });
        s1.Cast.Add(new CastMember { Id = "tinku", Action = "walk" });
        s1.Lines.Add(new Line { SpeakerId = "laddu", SpeakerName = "Laddu", Text = "Jalebi first!", Start = 0.5, End = 2 });
        var s2 = new Scene { Index = 1, Start = 4, End = 8, Background = "palace", Time = "evening" };
        s2.Props.Add(new PropRef { Name = "throne" });
        var chars = new Dictionary<string, CharacterProfile>
        {
            ["laddu"] = new() { Id = "laddu", Name = "Laddu", Base = "fatman" },
            ["tinku"] = new() { Id = "tinku", Name = "Tinku", Base = "man" },
        };
        return new StoryPlan(new() { s1, s2 }, chars, new() { "a note" });
    }

    [Fact]
    public void The_kit_keeps_the_timed_story_and_the_render_settings()
    {
        var kit = Path.Combine(_dir, "job.render");
        var wav = Path.Combine(_dir, "full.wav");
        File.WriteAllBytes(wav, new byte[] { 1, 2, 3 });
        var meta = new RenderMeta("comic2d", "hd", "landscape", 24, 1280, 720, 192, 8.0, 64, 32, true);
        SceneRerender.SaveKit(kit, Story(), meta, wav, null);

        Assert.True(SceneRerender.HasKit(_dir, "job"));
        var (story, back, voices, cues) = SceneRerender.LoadKit(kit);
        Assert.Equal(meta, back);
        Assert.NotNull(voices);
        Assert.Null(cues);
        Assert.Equal(2, story.Scenes.Count);
        Assert.Equal(0.5, story.Scenes[0].Lines[0].Start);
        Assert.Equal("walk", story.Scenes[0].Cast[1].Action);
        Assert.Equal("fatman", story.Characters["laddu"].Base);
        Assert.Equal("throne", story.Scenes[1].Props[0].Name);
    }

    [Fact]
    public void Changes_are_applied_to_the_one_scene_and_listed()
    {
        var story = Story();
        var changed = SceneRerender.Apply(story, new SceneChange
        {
            Scene = 0, Background = "Forest", Time = "night", Actions = new() { ["TINKU"] = "run", ["laddu"] = "idle" },
            Props = "tree*2:left, well",
        });

        var s = story.Scenes[0];
        Assert.Equal("forest", s.Background);
        Assert.Equal("night", s.Time);
        Assert.Equal("run", s.Cast[1].Action);
        Assert.Equal("tree*2:left, well", SceneRerender.PropsText(s.Props));
        Assert.Equal(4, changed.Count);                                   // laddu idle → idle is not a change
        Assert.Contains("Tinku: walk → run", changed);
        Assert.Equal("palace", story.Scenes[1].Background);               // the other scene is untouched
        Assert.Equal(0.5, s.Lines[0].Start);                              // timing untouched

        Assert.Empty(SceneRerender.Apply(story, new SceneChange { Scene = 1 }));   // nothing asked = nothing changed
        SceneRerender.Apply(story, new SceneChange { Scene = 1, Props = "-" });
        Assert.Empty(story.Scenes[1].Props);
    }

    [Theory]
    [InlineData(5, null, null, null, "no scene 6")]
    [InlineData(0, "moon", null, null, "Unknown place")]
    [InlineData(0, "image", null, null, "uploaded picture")]
    [InlineData(0, null, "noon", null, "Unknown time")]
    [InlineData(0, null, null, "spaceship", "Unknown object")]
    public void Wrong_changes_are_refused(int scene, string? bg, string? time, string? props, string message)
    {
        var ex = Assert.Throws<ArgumentException>(() =>
            SceneRerender.Apply(Story(), new SceneChange { Scene = scene, Background = bg, Time = time, Props = props }));
        Assert.Contains(message, ex.Message);
    }

    [Fact]
    public void Movements_must_exist_and_belong_to_someone_in_the_scene()
    {
        Assert.Contains("Unknown movement", Assert.Throws<ArgumentException>(() =>
            SceneRerender.Apply(Story(), new SceneChange { Actions = new() { ["laddu"] = "teleport" } })).Message);
        Assert.Contains("not in scene 2", Assert.Throws<ArgumentException>(() =>
            SceneRerender.Apply(Story(), new SceneChange { Scene = 1, Actions = new() { ["laddu"] = "run" } })).Message);
    }

    [Fact]
    public void The_frame_range_covers_the_scene_and_the_dissolves()
    {
        var story = Story();
        // scene 1: 0–4 s → frames 1 … 4.5 s; scene 2: 4–8 s → 3.5 s … the last frame
        Assert.Equal((1, 108), SceneRerender.FrameRange(story.Scenes[0], 24, 192));
        Assert.Equal((85, 192), SceneRerender.FrameRange(story.Scenes[1], 24, 192));
        // every moment of the scene is inside the range
        var (first, last) = SceneRerender.FrameRange(new Scene { Start = 2.02, End = 5.01 }, 24, 192);
        Assert.True((first - 1) / 24.0 <= 2.02 - SceneRerender.Margin + 1e-9);
        Assert.True((last - 1) / 24.0 >= 5.01 + SceneRerender.Margin - 1.0 / 24);
    }

    // ------------------------------------------------------------------ the splice, on real files
    private ToolLocator Tools() => new(new Monitor(), new TestEnv(_dir));

    private void Ffmpeg(params string[] args)
    {
        var r = new ToolRunner(NullLogger<ToolRunner>.Instance)
            .RunAsync(Tools().Ffmpeg!, args, _dir, null, TimeSpan.FromMinutes(2), CancellationToken.None).GetAwaiter().GetResult();
        Assert.True(r.ExitCode == 0, "ffmpeg failed: " + ToolRunner.LastLines(r.OutputTail, 4));
    }

    /// <summary>The colour of one frame (0-based index) of a video, as (r, g, b).</summary>
    private (int R, int G, int B) Pixel(string mp4, int index)
    {
        var raw = Path.Combine(_dir, $"px_{Guid.NewGuid():N}.rgb");
        Ffmpeg("-y", "-hide_banner", "-loglevel", "error", "-i", mp4, "-vf", $"select=eq(n\\,{index}),scale=1:1", "-frames:v", "1",
            "-f", "rawvideo", "-pix_fmt", "rgb24", raw);
        var b = File.ReadAllBytes(raw);
        return (b[0], b[1], b[2]);
    }

    private int FrameCount(string mp4)
    {
        var probe = Path.Combine(Path.GetDirectoryName(Tools().Ffmpeg!)!, "ffprobe.exe");
        var lines = new List<string>();
        new ToolRunner(NullLogger<ToolRunner>.Instance).RunAsync(probe, new[] { "-v", "error", "-count_frames", "-select_streams", "v:0",
            "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", mp4 }, _dir, lines.Add, TimeSpan.FromMinutes(1), CancellationToken.None)
            .GetAwaiter().GetResult();
        return int.Parse(lines.First(l => l.Trim().Length > 0).Trim());
    }

    [Theory]
    [InlineData(30, 60)]     // a scene in the middle
    [InlineData(1, 40)]      // the first scene
    [InlineData(90, 120)]    // the last scene
    public void New_frames_replace_exactly_their_range(int first, int last)
    {
        if (Tools().Ffmpeg is null) return;   // ffmpeg is not installed on this machine
        var orig = Path.Combine(_dir, "orig.mp4");
        Ffmpeg("-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=red:size=64x36:rate=24:duration=5",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=5", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", orig);
        var frames = Path.Combine(_dir, "frames");
        Directory.CreateDirectory(frames);
        Ffmpeg("-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=blue:size=64x36:rate=24",
            "-frames:v", (last - first + 1).ToString(), "-start_number", first.ToString(), Path.Combine(frames, "frame_%05d.png"));

        var outMp4 = Path.Combine(_dir, "out.mp4");
        Ffmpeg(SceneRerender.SpliceArgs(orig, frames, first, last, 120, 24, null, outMp4).ToArray());

        Assert.Equal(120, FrameCount(outMp4));
        bool Blue((int R, int G, int B) p) => p.B > 180 && p.R < 80;
        bool Red((int R, int G, int B) p) => p.R > 180 && p.B < 80;
        Assert.True(Blue(Pixel(outMp4, first - 1)), "the first new frame");
        Assert.True(Blue(Pixel(outMp4, last - 1)), "the last new frame");
        if (first > 1) Assert.True(Red(Pixel(outMp4, first - 2)), "the frame before the scene is the original");
        if (last < 120) Assert.True(Red(Pixel(outMp4, last)), "the frame after the scene is the original");
    }

    private sealed class Monitor : IOptionsMonitor<StudioOptions>
    {
        public StudioOptions CurrentValue { get; } = new();
        public StudioOptions Get(string? name) => CurrentValue;
        public IDisposable? OnChange(Action<StudioOptions, string?> listener) => null;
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
