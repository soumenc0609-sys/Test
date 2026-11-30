using AnimatedVideoStudio.Models;
using AnimatedVideoStudio.Services;
using Microsoft.AspNetCore.Hosting;
using Microsoft.Extensions.FileProviders;
using Microsoft.Extensions.Logging.Abstractions;
using Microsoft.Extensions.Options;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>Phase 8 quality report: the checks are run on small real MP4s made with ffmpeg.</summary>
public sealed class QualityServiceTests : IDisposable
{
    private readonly string _dir = Path.Combine(Path.GetTempPath(), "avs-qc-" + Guid.NewGuid().ToString("N"));
    private readonly ToolLocator _tools;
    private readonly QualityService _qc;

    public QualityServiceTests()
    {
        Directory.CreateDirectory(_dir);
        _tools = new ToolLocator(new Monitor(new StudioOptions()), new TestEnv(_dir));
        _qc = new QualityService(new ToolRunner(NullLogger<ToolRunner>.Instance), _tools);
    }

    public void Dispose()
    {
        Microsoft.Data.Sqlite.SqliteConnection.ClearAllPools();
        try { Directory.Delete(_dir, true); } catch { /* best effort */ }
    }

    // two scenes: 0–4 s and 4–8 s, one spoken line in each
    private static StoryPlan Story()
    {
        var s1 = new Scene { Index = 0, Start = 0, End = 4 };
        s1.Lines.Add(new Line { Text = "Hello there", Start = 0.5, End = 2.0 });
        var s2 = new Scene { Index = 1, Start = 4, End = 8 };
        s2.Lines.Add(new Line { Text = "Good bye", Start = 4.5, End = 6.0 });
        return new StoryPlan(new() { s1, s2 }, new(), new());
    }

    private string? MakeVideo(string name, string videoFilter)
    {
        var ffmpeg = _tools.Ffmpeg;
        if (ffmpeg is null) return null;
        var mp4 = Path.Combine(_dir, name + ".mp4");
        var r = new ToolRunner(NullLogger<ToolRunner>.Instance).RunAsync(ffmpeg, new[]
        {
            "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=24:duration=8",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=8",
            "-vf", videoFilter, "-af", "volume=0.5", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", mp4,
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

    private QcReport Run(string mp4, string? cues, IReadOnlyList<(int, string, int)>? usage = null, StoryPlan? story = null) =>
        _qc.RunAsync(new QcInput(new VideoJob { Id = "test" }, story ?? Story(), mp4, Path.Combine(_dir, "noframes"), 192, 24, cues,
            usage ?? new List<(int, string, int)> { (0, "char:laddu", 3), (1, "char:laddu", 3) }), CancellationToken.None).GetAwaiter().GetResult();

    private static QcCheck Check(QcReport r, string id) => r.Checks.Single(c => c.Id == id);

    [Fact]
    public void A_clean_video_passes_the_picture_sync_lipsync_and_identity_checks()
    {
        var mp4 = MakeVideo("clean", "null");
        if (_tools.Ffmpeg is null) return; // ffmpeg is not installed on this machine
        Assert.NotNull(mp4);
        var r = Run(mp4, Cues(GoodCues()));

        Assert.Equal("pass", Check(r, "frames").Status);
        Assert.Equal("pass", Check(r, "av-sync").Status);
        Assert.Equal("pass", Check(r, "lipsync").Status);
        Assert.Equal("pass", Check(r, "frozen").Status);
        Assert.Equal("pass", Check(r, "black").Status);
        Assert.Equal("pass", Check(r, "identity").Status);
        Assert.NotEqual("fail", Check(r, "audio").Status);
        Assert.Equal(192, r.Metrics["frames_in_video"]);
        Assert.NotNull(r.Metrics["loudness_lufs"]);
    }

    [Fact]
    public void Black_and_frozen_stretches_are_found_in_the_right_scene()
    {
        // 1.5–2.5 s black (scene 1); 4.5–8 s the picture stands still (scene 2)
        var mp4 = MakeVideo("bad", "drawbox=enable='between(t,1.5,2.5)':color=black:t=fill,trim=end=4.5,tpad=stop_mode=clone:stop_duration=3.5");
        if (_tools.Ffmpeg is null) return;
        Assert.NotNull(mp4);
        var r = Run(mp4, Cues(GoodCues()));

        var black = Check(r, "black");
        Assert.Equal("fail", black.Status);
        Assert.Equal(new[] { 1 }, black.Scenes);
        var frozen = Check(r, "frozen");
        Assert.NotEqual("pass", frozen.Status);
        Assert.Contains(2, frozen.Scenes);
        Assert.Equal("fail", r.Overall);
        Assert.Contains("Black frames (scene 1)", QualityService.Summary(r));
    }

    [Fact]
    public void Lipsync_problems_point_at_their_scene()
    {
        var mp4 = MakeVideo("lips", "null");
        if (_tools.Ffmpeg is null) return;
        Assert.NotNull(mp4);
        var cues = GoodCues().ToList();
        cues.Add((7.0, 7.3, "D"));   // the mouth moves where nobody speaks (scene 2)
        cues.Add((0.6, 1.95, "D"));  // and is held wide open for 1.35 s (scene 1)
        var r = Run(mp4, Cues(cues.ToArray()));

        var lips = Check(r, "lipsync");
        Assert.Equal("warn", lips.Status);
        Assert.Contains("outside the spoken lines", lips.Detail);
        Assert.Contains("held open", lips.Detail);
        Assert.Equal(new[] { 1, 2 }, lips.Scenes);
        Assert.Equal(1, r.Metrics["mouth_moves_outside_speech"]);
    }

    [Fact]
    public void No_lipsync_data_and_mixed_character_versions_are_reported()
    {
        var mp4 = MakeVideo("ident", "null");
        if (_tools.Ffmpeg is null) return;
        Assert.NotNull(mp4);
        var story = Story();
        story.Notes.Add("\"Mystery Man\" is not in the character library – drawn with a default look.");
        var r = Run(mp4, null, new List<(int, string, int)> { (0, "char:laddu", 2), (1, "char:laddu", 3), (1, "char:tinku", 1) }, story);

        Assert.Equal("warn", Check(r, "lipsync").Status);
        var id = Check(r, "identity");
        Assert.Equal("fail", id.Status);
        Assert.Contains("laddu", id.Detail);
        Assert.DoesNotContain("tinku", id.Detail);
        Assert.Equal(new[] { 1, 2 }, id.Scenes);
        Assert.Equal("warn", Check(r, "assets").Status);
        Assert.Contains("Mystery Man", Check(r, "assets").Detail);
    }

    [Fact]
    public void Reports_are_saved_in_the_library_and_read_back()
    {
        var lib = new AssetLibrary(Path.Combine(_dir, "db"));
        var report = new QcReport("job1", "2026-11-15T10:00:00Z", "warn",
            new[] { new QcCheck("lipsync", "Lip-sync", "warn", "few mouth changes", new[] { 2 }) },
            new Dictionary<string, double?> { ["mbp_offset_ms"] = 41 });
        lib.SaveQc("job1", System.Text.Json.JsonSerializer.Serialize(report));
        lib.SaveQc("job1", System.Text.Json.JsonSerializer.Serialize(report with { Overall = "pass" }));  // a re-check replaces it

        var back = lib.GetQc("job1");
        Assert.NotNull(back);
        Assert.Contains("\"pass\"", back);
        Assert.Null(lib.GetQc("nope"));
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
