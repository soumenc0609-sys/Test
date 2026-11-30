using System.Diagnostics;
using AnimatedVideoStudio.Models;
using AnimatedVideoStudio.Services;
using Microsoft.AspNetCore.Hosting;
using Microsoft.Extensions.FileProviders;
using Microsoft.Extensions.Logging.Abstractions;
using Microsoft.Extensions.Options;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>Comparison with the reference videos (docs/ARCHITECTURE.md, Phase 9): the measuring on made-up frames,
/// the verdicts and tips, the sound parsing, and a real run through ffmpeg (profile, picture sheet, side-by-side clip).</summary>
public sealed class StyleCompareTests : IDisposable
{
    private readonly string _dir = Path.Combine(Path.GetTempPath(), "avs_cmp_" + Guid.NewGuid().ToString("N")[..8]);

    public StyleCompareTests() => Directory.CreateDirectory(_dir);

    public void Dispose()
    {
        try { Directory.Delete(_dir, true); } catch (IOException) { }
    }

    private const int N = StyleMeasure.W * StyleMeasure.H;

    private static byte[] Flat(byte r, byte g, byte b)
    {
        var f = new byte[N * 3];
        for (int i = 0; i < N; i++) { f[i * 3] = r; f[i * 3 + 1] = g; f[i * 3 + 2] = b; }
        return f;
    }

    private static VideoProfile Feed(IEnumerable<byte[]> frames)
    {
        var acc = new StyleMeasure.Accumulator();
        int i = 0;
        foreach (var f in frames) acc.Add(f, i++ / (double)StyleMeasure.SampleFps);
        return acc.Result("t", i / (double)StyleMeasure.SampleFps, 160, 90, null, 1);
    }

    [Fact]
    public void Light_colour_and_warmth_of_flat_pictures()
    {
        var white = Feed(Enumerable.Repeat(Flat(255, 255, 255), 10));
        Assert.Equal(1.0, white.Brightness, 2);
        Assert.Equal(0.0, white.Saturation, 2);
        Assert.Equal(0.0, white.Detail, 3);
        Assert.Equal(0.0, white.Motion, 3);
        var red = Feed(Enumerable.Repeat(Flat(220, 30, 30), 10));
        Assert.True(red.Saturation > 0.8);
        Assert.True(red.Warmth > 0.6);
        Assert.Equal("#d010", red.Palette[0].Hex[..5]);      // 220 -> box 6 (208)
        Assert.True(red.Palette[0].Share > 0.99);
        var blue = Feed(Enumerable.Repeat(Flat(30, 30, 220), 10));
        Assert.True(blue.Warmth < -0.6);
    }

    [Fact]
    public void Shot_changes_are_counted_and_fades_are_not()
    {
        // 2 s red, 2 s green, 2 s blue, then a 1 s fade to black (5 samples a second)
        var frames = new List<byte[]>();
        for (int i = 0; i < 10; i++) frames.Add(Flat(200, 40, 40));
        for (int i = 0; i < 10; i++) frames.Add(Flat(40, 200, 40));
        for (int i = 0; i < 10; i++) frames.Add(Flat(40, 40, 200));
        for (int i = 4; i >= 0; i--) frames.Add(Flat(8, 8, (byte)(40 * i)));
        var p = Feed(frames);
        Assert.Equal(3, p.Shots);                  // red | green | blue (+ the fade is not a shot)
        Assert.Equal(2.0, p.MedianShotSeconds, 1);
    }

    [Fact]
    public void Movement_inside_a_shot_is_measured()
    {
        // a white square sliding over grey: movement, but no cut
        var frames = new List<byte[]>();
        for (int k = 0; k < 15; k++)
        {
            var f = Flat(120, 120, 120);
            for (int y = 30; y < 60; y++)
                for (int x = 10 + k * 6; x < 40 + k * 6 && x < StyleMeasure.W; x++)
                {
                    int i = (y * StyleMeasure.W + x) * 3;
                    f[i] = f[i + 1] = f[i + 2] = 250;
                }
            frames.Add(f);
        }
        var p = Feed(frames);
        Assert.Equal(1, p.Shots);
        Assert.True(p.Motion > 0.005, p.Motion.ToString());
        Assert.True(p.Detail > 0.005, p.Detail.ToString());      // the square's edges
    }

    private static VideoProfile Profile(double perMin, double median, double bright, double sat, double motion, double? lufs = -14) =>
        new("x", 600, 1280, 720, (int)(perMin * 10), perMin, 60 / perMin, median, bright, 0.15, sat, 0.05, motion, 0.07,
            new List<PaletteColor>(), lufs, 0.9, 3000, StyleMeasure.Version);

    [Fact]
    public void The_same_look_scores_100_and_differences_get_tips()
    {
        var reference = Profile(16, 2.6, 0.45, 0.5, 0.02);
        var (rows, score) = StyleMeasure.Compare(reference, new[] { reference });
        Assert.Equal(100, score);
        Assert.All(rows, r => Assert.Equal("close", r.Verdict));

        var mine = Profile(6, 8, 0.2, 0.3, 0.005);
        var (rows2, score2) = StyleMeasure.Compare(mine, new[] { reference });
        // 5 of the 10 measures are the same (contrast, warmth, detail, loudness, sound), the other 5 far off
        Assert.InRange(score2, 45, 65);
        var cuts = rows2.Single(r => r.Key == "cuts");
        Assert.Equal("less", cuts.Verdict);
        Assert.Contains("split long lines", cuts.Tip);
        Assert.Equal("less", rows2.Single(r => r.Key == "bright").Verdict);
        Assert.Equal("less", rows2.Single(r => r.Key == "motion").Verdict);
        Assert.Contains("actions", rows2.Single(r => r.Key == "motion").Tip);
    }

    [Fact]
    public void A_value_inside_the_references_own_range_is_close()
    {
        var a = Profile(6, 8, 0.18, 0.40, 0.01);
        var b = Profile(16, 3, 0.50, 0.55, 0.02);
        var mine = Profile(12, 4, 0.40, 0.50, 0.015);
        var (rows, _) = StyleMeasure.Compare(mine, new[] { a, b });
        Assert.Equal("close", rows.Single(r => r.Key == "cuts").Verdict);
        Assert.Equal("close", rows.Single(r => r.Key == "bright").Verdict);
        var cuts = rows.Single(r => r.Key == "cuts");
        Assert.Equal((6, 16), (cuts.Low, cuts.High));
    }

    [Fact]
    public void Youtube_loudness_is_fine_even_when_the_reference_is_louder()
    {
        var (rows, score) = StyleMeasure.Compare(Profile(10, 5, 0.3, 0.4, 0.01, -14.6), new[] { Profile(10, 5, 0.3, 0.4, 0.01, -11) });
        var loud = rows.Single(r => r.Key == "loud");
        Assert.Equal("fine", loud.Verdict);
        Assert.Contains("YouTube", loud.Tip);
        Assert.Equal(100, score);
        // really quiet is still "less"
        var (rows2, _) = StyleMeasure.Compare(Profile(10, 5, 0.3, 0.4, 0.01, -24), new[] { Profile(10, 5, 0.3, 0.4, 0.01, -11) });
        Assert.Equal("less", rows2.Single(r => r.Key == "loud").Verdict);
    }

    [Fact]
    public void No_sound_measure_is_left_out_not_guessed()
    {
        var (rows, _) = StyleMeasure.Compare(Profile(10, 5, 0.3, 0.4, 0.01, null), new[] { Profile(10, 5, 0.3, 0.4, 0.01) });
        Assert.DoesNotContain(rows, r => r.Key == "loud");
    }

    [Fact]
    public void Sound_logs_are_read()
    {
        const string log = """
            [silencedetect @ 0] silence_start: 0
            [silencedetect @ 0] silence_end: 1.5 | silence_duration: 1.5
            [silencedetect @ 0] silence_start: 8.0
            [Parsed_ebur128_1 @ 0] Summary:
              Integrated loudness:
                I:         -16.4 LUFS
            """;
        Assert.Equal(-16.4, StyleMeasure.ParseLoudness(log));
        Assert.Equal(1 - (1.5 + 2.0) / 10.0, StyleMeasure.SoundShare(log, 10), 3);   // + the silence still running at the end
        Assert.Null(StyleMeasure.ParseLoudness("nothing"));
    }

    // ---- through ffmpeg

    private static string? Ffmpeg() => File.Exists(@"C:\Tools\ffmpeg\bin\ffmpeg.exe") ? @"C:\Tools\ffmpeg\bin\ffmpeg.exe" : null;

    private static void Run(string exe, params string[] args)
    {
        var psi = new ProcessStartInfo(exe) { RedirectStandardError = true, RedirectStandardOutput = true, UseShellExecute = false };
        foreach (var a in args) psi.ArgumentList.Add(a);
        using var p = Process.Start(psi)!;
        var e = p.StandardError.ReadToEndAsync();
        p.StandardOutput.ReadToEnd();
        p.WaitForExit(120_000);
        Assert.True(p.ExitCode == 0, e.Result);
    }

    [Fact]
    public async Task A_real_video_is_measured_and_shown_side_by_side()
    {
        var ffmpeg = Ffmpeg();
        if (ffmpeg is null) return;
        // "reference": 3 shots of 3 s (red, green, blue) with a tone; "yours": one 6 s grey shot, 2 s of tone, 4 s quiet
        var refMp4 = Path.Combine(_dir, "reference9.mp4");
        Run(ffmpeg, "-y", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=0xc83030:s=640x360:r=25:d=3", "-f", "lavfi", "-i", "color=c=0x30c830:s=640x360:r=25:d=3",
            "-f", "lavfi", "-i", "color=c=0x3030c8:s=640x360:r=25:d=3", "-f", "lavfi", "-i", "sine=frequency=300:duration=9",
            "-filter_complex", "[0:v][1:v][2:v]concat=n=3:v=1:a=0[v]", "-map", "[v]", "-map", "3:a",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", refMp4);
        var mine = Path.Combine(_dir, "mine.mp4");
        Run(ffmpeg, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=0x808080:s=854x480:r=24:d=6",
            "-f", "lavfi", "-i", "sine=frequency=500:duration=2", "-af", "apad=whole_dur=6",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-t", "6", mine);

        var opts = Options.Create(new StudioOptions { WorkFolder = Path.Combine(_dir, "jobs"), OutputFolder = Path.Combine(_dir, "videos") });
        var env = new TestEnv(_dir);
        var cmp = new CompareService(new StudioPaths(opts, env), new ToolLocator(new Monitor(), env), env, NullLogger<CompareService>.Instance);
        Assert.Contains("reference9", cmp.References().Keys);

        var rp = await cmp.MeasureAsync(refMp4, "reference9", CancellationToken.None);
        Assert.Equal(3, rp.Shots);
        Assert.True(rp.SoundShare > 0.9, rp.SoundShare.ToString());
        Assert.NotNull(rp.LoudnessLufs);
        var yp = await cmp.MeasureAsync(mine, "yours", CancellationToken.None);
        Assert.Equal(1, yp.Shots);
        Assert.InRange(yp.SoundShare, 0.25, 0.45);
        Assert.True(yp.Saturation < 0.05);

        var sheet = Path.Combine(_dir, "sheet.jpg");
        await cmp.SheetAsync(refMp4, rp.Seconds, mine, yp.Seconds, sheet);
        Assert.True(new FileInfo(sheet).Length > 1000);
        var clip = Path.Combine(_dir, "clip.mp4");
        await cmp.ClipAsync(refMp4, rp.Seconds, mine, yp.Seconds, clip);
        Assert.True(new FileInfo(clip).Length > 1000);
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
