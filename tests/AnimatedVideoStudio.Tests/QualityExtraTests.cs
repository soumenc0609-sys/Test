using AnimatedVideoStudio.Models;
using AnimatedVideoStudio.Services;
using Microsoft.AspNetCore.Hosting;
using Microsoft.Extensions.FileProviders;
using Microsoft.Extensions.Logging.Abstractions;
using Microsoft.Extensions.Options;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>The extra quality checks (side actions in time, cast appears, mouth after the last line, frame rate and
/// size), run on small real MP4s made with ffmpeg - like QualityServiceTests.</summary>
public sealed class QualityExtraTests : IDisposable
{
    private readonly string _dir = Path.Combine(Path.GetTempPath(), "avs-qcx-" + Guid.NewGuid().ToString("N"));
    private readonly ToolLocator _tools;
    private readonly QualityService _qc;

    public QualityExtraTests()
    {
        Directory.CreateDirectory(_dir);
        _tools = new ToolLocator(new Monitor(new StudioOptions()), new TestEnv(_dir));
        _qc = new QualityService(new ToolRunner(NullLogger<ToolRunner>.Instance), _tools);
    }

    public void Dispose()
    {
        try { Directory.Delete(_dir, true); } catch { /* best effort */ }
    }

    // two scenes: 0–4 s and 4–8 s, one spoken line in each; Mina waves during the second half of line 1 and comes
    // into scene 2 with its line
    private static StoryPlan Story()
    {
        var s1 = new Scene { Index = 0, Start = 0, End = 4 };
        s1.Cast.Add(new CastMember { Id = "laddu" });
        s1.Cast.Add(new CastMember { Id = "mina" });
        var l1 = new Line { Text = "Hello there", Start = 0.5, End = 2.0 };
        l1.Acts.Add(new LineAct { Id = "mina", Action = "wave", Start = 1.2, End = 2.0 });
        l1.Acts.Add(new LineAct { Id = "laddu", Action = "nod" });          // no times = the whole line
        s1.Lines.Add(l1);
        var s2 = new Scene { Index = 1, Start = 4, End = 8 };
        s2.Cast.Add(new CastMember { Id = "laddu" });
        s2.Cast.Add(new CastMember { Id = "mina", AppearLine = 0, AppearFrom = 0.5 });
        s2.Lines.Add(new Line { Text = "Good bye", Start = 4.5, End = 6.0 });
        return new StoryPlan(new() { s1, s2 }, new(), new());
    }

    private string? MakeVideo(string name, string videoFilter, string size = "854x480", int rate = 24)
    {
        var ffmpeg = _tools.Ffmpeg;
        if (ffmpeg is null) return null;
        var mp4 = Path.Combine(_dir, name + ".mp4");
        var r = new ToolRunner(NullLogger<ToolRunner>.Instance).RunAsync(ffmpeg, new[]
        {
            "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", $"testsrc2=size={size}:rate={rate}:duration=8",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=8",
            "-vf", videoFilter, "-af", "volume=0.5", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-shortest", mp4,
        }, null, null, TimeSpan.FromMinutes(2), CancellationToken.None).GetAwaiter().GetResult();
        return r.ExitCode == 0 && File.Exists(mp4) ? mp4 : null;
    }

    private string Cues(params (double s, double e, string v)[] cues)
    {
        var path = Path.Combine(_dir, Guid.NewGuid().ToString("N") + ".json");
        File.WriteAllText(path, System.Text.Json.JsonSerializer.Serialize(new
        {
            mouthCues = cues.Select(c => new { start = c.s, end = c.e, value = c.v }),
            report = new { summary = new { mbp_offset_ms = 40.0, mouth_open_after_speech_s = 0.0 } },
        }));
        return path;
    }

    // a natural mouth: a new shape every 0.15 s while speaking, rest (X) otherwise
    private static (double, double, string)[] GoodCues()
    {
        var list = new List<(double, double, string)> { (0, 0.5, "X") };
        string[] shapes = { "B", "C", "D", "E", "F" };
        foreach (var (a, b) in new[] { (0.5, 2.0), (4.5, 6.0) })
        {
            int k = 0;
            for (double t = a; t < b - 1e-6; t += 0.15) list.Add((t, Math.Min(b, t + 0.15), shapes[k++ % shapes.Length]));
            list.Add((b, a < 4 ? 4.5 : 8.0, "X"));
        }
        return list.ToArray();
    }

    // the request: draft quality = 854×480, 24 frames per second (8 s = 192 frames)
    private QcReport Run(string mp4, string? cues, StoryPlan? story = null) =>
        _qc.RunAsync(new QcInput(new VideoJob { Id = "test", Request = new VideoRequest { Quality = "draft", Aspect = "landscape" } },
            story ?? Story(), mp4, Path.Combine(_dir, "noframes"), 192, 24, cues,
            new List<(int, string, int)> { (0, "char:laddu", 3), (1, "char:laddu", 3) }), CancellationToken.None).GetAwaiter().GetResult();

    private static QcCheck Check(QcReport r, string id) => r.Checks.Single(c => c.Id == id);

    [Fact]
    public void A_clean_video_passes_the_extra_checks()
    {
        var mp4 = MakeVideo("clean", "null");
        if (_tools.Ffmpeg is null) return; // ffmpeg is not installed on this machine
        Assert.NotNull(mp4);
        var r = Run(mp4, Cues(GoodCues()));

        Assert.Equal("pass", Check(r, "acts").Status);
        Assert.Contains("2 side action", Check(r, "acts").Detail);
        Assert.Equal("pass", Check(r, "cast").Status);
        Assert.Equal("pass", Check(r, "mouth-end").Status);
        Assert.Equal("pass", Check(r, "format").Status);
        Assert.Equal(854, r.Metrics["video_width"]);
        Assert.Equal(480, r.Metrics["video_height"]);
        Assert.Equal(24, r.Metrics["video_fps"]);
        Assert.Equal(0, r.Metrics["mouth_open_after_last_line_s"]);
    }

    [Fact]
    public void A_scene_that_stands_still_on_purpose_is_not_flagged_by_the_extra_checks()
    {
        // 4.5–8 s the picture does not change at all (a held picture)
        var mp4 = MakeVideo("still", "trim=end=4.5,tpad=stop_mode=clone:stop_duration=3.5");
        if (_tools.Ffmpeg is null) return;
        Assert.NotNull(mp4);
        var r = Run(mp4, Cues(GoodCues()));

        Assert.Equal("pass", Check(r, "acts").Status);
        Assert.Equal("pass", Check(r, "cast").Status);
        Assert.Equal("pass", Check(r, "mouth-end").Status);
        Assert.Equal("pass", Check(r, "format").Status);
    }

    [Fact]
    public void Side_actions_outside_their_line_or_scene_point_at_their_scene()
    {
        var mp4 = MakeVideo("acts", "null");
        if (_tools.Ffmpeg is null) return;
        Assert.NotNull(mp4);
        var story = Story();
        // scene 1: the wave goes on 1.5 s after its line has ended
        story.Scenes[0].Lines[0].Acts[0].End = 3.5;
        // scene 2: a line that runs past the end of its scene, and an action timed up to the line's end
        var late = new Line { Text = "One more thing", Start = 6.5, End = 8.6 };
        late.Acts.Add(new LineAct { Id = "mina", Action = "bow", Start = 7.5, End = 8.6 });
        story.Scenes[1].Lines.Add(late);
        var r = Run(mp4, Cues(GoodCues()), story);

        var acts = Check(r, "acts");
        Assert.Equal("warn", acts.Status);
        Assert.Contains("2 of 3", acts.Detail);
        Assert.Contains("outside its line", acts.Detail);
        Assert.Contains("outside its scene", acts.Detail);
        Assert.Equal(new[] { 1, 2 }, acts.Scenes);
        Assert.Contains("Side actions in time (scene 1, 2)", QualityService.Summary(r));
    }

    [Fact]
    public void A_character_that_never_comes_into_its_scene_is_reported()
    {
        var mp4 = MakeVideo("cast", "null");
        if (_tools.Ffmpeg is null) return;
        Assert.NotNull(mp4);
        var story = Story();
        // scene 1: Tinku is brought in by a line the scene does not have
        story.Scenes[0].Cast.Add(new CastMember { Id = "tinku", AppearLine = 3 });
        // scene 2: Golu is named at the very end of a line that ends after the scene
        story.Scenes[1].Lines.Add(new Line { Text = "And there is Golu", Start = 6.5, End = 8.4 });
        story.Scenes[1].Cast.Add(new CastMember { Id = "golu", AppearLine = 1, AppearFrom = 1.0 });
        var r = Run(mp4, Cues(GoodCues()), story);

        var cast = Check(r, "cast");
        Assert.Equal("warn", cast.Status);
        Assert.Contains("tinku", cast.Detail);
        Assert.Contains("golu", cast.Detail);
        Assert.DoesNotContain("mina", cast.Detail);     // comes in at 5.25 s, well inside scene 2
        Assert.Equal(new[] { 1, 2 }, cast.Scenes);
    }

    [Fact]
    public void An_open_mouth_after_the_last_line_is_reported()
    {
        var mp4 = MakeVideo("mouth", "null");
        if (_tools.Ffmpeg is null) return;
        Assert.NotNull(mp4);

        // the last line ends at 6.0 s: a shape that closes within 0.4 s is fine
        var ok = GoodCues().ToList();
        ok.Add((6.0, 6.3, "C"));
        Assert.Equal("pass", Check(Run(mp4, Cues(ok.ToArray())), "mouth-end").Status);

        // … one that is still open at 6.9 s is not
        var bad = GoodCues().ToList();
        bad.Add((6.5, 6.9, "D"));
        var r = Run(mp4, Cues(bad.ToArray()));
        var end = Check(r, "mouth-end");
        Assert.Equal("warn", end.Status);
        Assert.Contains("after the last line ended", end.Detail);
        Assert.Equal(new[] { 2 }, end.Scenes);
        Assert.Equal(0.9, r.Metrics["mouth_open_after_last_line_s"]);

        // without lip-sync data there is nothing to decide (the lip-sync check already says so)
        Assert.DoesNotContain(Run(mp4, null).Checks, c => c.Id == "mouth-end");
    }

    [Fact]
    public void A_wrong_frame_rate_or_size_is_reported()
    {
        var mp4 = MakeVideo("format", "null", "320x180", 30);
        if (_tools.Ffmpeg is null) return;
        Assert.NotNull(mp4);
        var r = Run(mp4, Cues(GoodCues()));

        var f = Check(r, "format");
        Assert.Equal("warn", f.Status);
        Assert.Contains("30 frames per second instead of 24", f.Detail);
        Assert.Contains("320×180 instead of 854×480", f.Detail);
        Assert.Equal(320, r.Metrics["video_width"]);
    }

    private sealed class Monitor : IOptionsMonitor<StudioOptions>
    {
        public Monitor(StudioOptions o) => CurrentValue = o;
        public StudioOptions CurrentValue { get; }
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
