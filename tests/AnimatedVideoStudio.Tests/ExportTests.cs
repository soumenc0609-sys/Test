using System.Diagnostics;
using AnimatedVideoStudio.Models;
using AnimatedVideoStudio.Services;
using Microsoft.AspNetCore.Hosting;
using Microsoft.Extensions.FileProviders;
using Microsoft.Extensions.Logging.Abstractions;
using Microsoft.Extensions.Options;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>Export (docs/ARCHITECTURE.md, Phase 7): frame rates, the H.265 copy, and the render queue surviving a
/// restart (jobs picked up again, voices and drawn frames reused only when nothing changed).</summary>
public sealed class ExportTests : IDisposable
{
    private readonly string _dir = Path.Combine(Path.GetTempPath(), "avs_export_" + Guid.NewGuid().ToString("N")[..8]);

    public ExportTests() => Directory.CreateDirectory(_dir);

    public void Dispose()
    {
        try { Directory.Delete(_dir, true); } catch (IOException) { }
    }

    private static string? Ffmpeg(string exe = "ffmpeg")
    {
        var p = Path.Combine(@"C:\Tools\ffmpeg\bin", exe + ".exe");
        return File.Exists(p) ? p : null;
    }

    private static (int Code, string Out) Run(string exe, params string[] args)
    {
        var psi = new ProcessStartInfo(exe) { RedirectStandardOutput = true, RedirectStandardError = true, UseShellExecute = false };
        foreach (var a in args) psi.ArgumentList.Add(a);
        using var p = Process.Start(psi)!;
        var errTask = p.StandardError.ReadToEndAsync();
        var o = p.StandardOutput.ReadToEnd();
        p.WaitForExit(120_000);
        return (p.ExitCode, o + errTask.Result);
    }

    // ---- frame rates

    [Theory]
    [InlineData(24, 24)]
    [InlineData(25, 25)]
    [InlineData(30, 30)]
    [InlineData(60, 60)]
    [InlineData(23, 24)]
    [InlineData(0, 24)]
    public void Frame_rate_is_one_of_the_offered_ones(int asked, int got)
    {
        var r = Catalog.Render("hd", "landscape", asked);
        Assert.Equal(got, r.Fps);
        Assert.Equal((1280, 720), (r.W, r.H));
        Assert.Equal(24, Catalog.Render("hd", "landscape").Fps);     // the old call keeps 24
    }

    [Fact]
    public void Old_saved_jobs_without_fps_or_codec_read_as_24_and_h264()
    {
        var req = System.Text.Json.JsonSerializer.Deserialize<VideoRequest>("{\"Title\":\"x\",\"Quality\":\"hd\"}")!;
        Assert.Equal(24, req.Fps);
        Assert.Equal("h264", req.Codec);
    }

    // ---- reusing work after a restart

    /// <summary>a 1×1 PNG</summary>
    private static readonly byte[] OnePixel = Convert.FromBase64String(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==");

    private static string Png(string path, int bytesToKeep = -1)
    {
        File.WriteAllBytes(path, bytesToKeep >= 0 ? OnePixel[..Math.Min(bytesToKeep, OnePixel.Length)] : OnePixel);
        return path;
    }

    [Fact]
    public void A_cut_off_png_is_not_complete()
    {
        Assert.True(VideoPipeline.PngComplete(Png(Path.Combine(_dir, "a.png"))));
        Assert.False(VideoPipeline.PngComplete(Png(Path.Combine(_dir, "b.png"), 40)));
        Assert.False(VideoPipeline.PngComplete(Path.Combine(_dir, "missing.png")));
        File.WriteAllText(Path.Combine(_dir, "c.png"), new string('x', 200));
        Assert.False(VideoPipeline.PngComplete(Path.Combine(_dir, "c.png")));
    }

    [Fact]
    public void Only_missing_or_broken_frames_are_drawn_again_and_only_when_nothing_changed()
    {
        var work = Path.Combine(_dir, "job");
        var frames = Path.Combine(work, "frames");
        Directory.CreateDirectory(frames);
        // the first time: everything is drawn (nothing usable from before)
        Assert.Null(VideoPipeline.FramesToRedraw(work, frames, 10, "SIG1"));
        // the website stopped after 8 frames, the 4th was being written
        for (int f = 1; f <= 8; f++) Png(Path.Combine(frames, $"frame_{f:00000}.png"), f == 4 ? 30 : -1);
        var todo = VideoPipeline.FramesToRedraw(work, frames, 10, "SIG1");
        Assert.Equal(new[] { 4, 9, 10 }, todo);
        Assert.False(File.Exists(Path.Combine(frames, "frame_00004.png")));    // the broken one is removed
        // something changed (other voices, another renderer): no frame from before is used
        Assert.Null(VideoPipeline.FramesToRedraw(work, frames, 10, "SIG2"));
    }

    [Fact]
    public void Frame_signature_changes_with_the_sound_the_plan_and_the_renderer()
    {
        var wav = Path.Combine(_dir, "v.wav");
        var cues = Path.Combine(_dir, "c.json");
        var rdir = Path.Combine(_dir, "Renderer2D");
        Directory.CreateDirectory(rdir);
        var script = Path.Combine(rdir, "render2d.py");
        File.WriteAllText(script, "print(1)");
        File.WriteAllBytes(wav, new byte[] { 1, 2, 3 });
        File.WriteAllText(cues, "{}");
        var a = VideoPipeline.FrameSignature("{plan}", wav, cues, script);
        Assert.Equal(a, VideoPipeline.FrameSignature("{plan}", wav, cues, script));
        Assert.NotEqual(a, VideoPipeline.FrameSignature("{plan2}", wav, cues, script));
        File.WriteAllBytes(wav, new byte[] { 1, 2, 4 });
        var b = VideoPipeline.FrameSignature("{plan}", wav, cues, script);
        Assert.NotEqual(a, b);
        File.WriteAllText(Path.Combine(rdir, "people.py"), "x = 2");
        Assert.NotEqual(b, VideoPipeline.FrameSignature("{plan}", wav, cues, script));
    }

    [Fact]
    public void Voice_key_changes_with_what_is_said_and_how()
    {
        var k = VideoPipeline.VoiceKey("नमस्ते", "hi-IN", "male", "edge", 0, 0);
        Assert.Equal(k, VideoPipeline.VoiceKey("नमस्ते", "hi-IN", "male", "edge", 0, 0));
        Assert.NotEqual(k, VideoPipeline.VoiceKey("नमस्ते!", "hi-IN", "male", "edge", 0, 0));
        Assert.NotEqual(k, VideoPipeline.VoiceKey("नमस्ते", "hi-IN", "female", "edge", 0, 0));
        Assert.NotEqual(k, VideoPipeline.VoiceKey("नमस्ते", "hi-IN", "male", "edge", 2, 0));
    }

    [Fact]
    public void Voice_key_changes_when_my_words_change_how_a_word_is_said()
    {
        var before = MyWords.All().ToList();
        try
        {
            MyWords.Save(new());
            const string line = "Acharyi এলেন";
            Assert.Equal(line, VideoPipeline.SpokenKeyText(line));          // untouched line: old voices stay valid
            MyWords.Save(new() { new MyWords.Entry { Word = "Acharyi", Say = "আচার্যি" } });
            var a = VideoPipeline.SpokenKeyText(line);
            Assert.NotEqual(line, a);
            MyWords.Save(new() { new MyWords.Entry { Word = "Acharyi", Say = "আচাজ্জি" } });
            Assert.NotEqual(a, VideoPipeline.SpokenKeyText(line));
        }
        finally { MyWords.Save(before); }
    }

    // ---- the render queue survives a restart

    private JobStore NewStore()
    {
        var opts = Options.Create(new StudioOptions { WorkFolder = Path.Combine(_dir, "jobs"), OutputFolder = Path.Combine(_dir, "videos") });
        return new JobStore(new StudioPaths(opts, new TestEnv(_dir)), NullLogger<JobStore>.Instance);
    }

    [Fact]
    public void Waiting_and_running_videos_continue_after_a_restart_in_their_order()
    {
        var s1 = NewStore();
        var a = s1.Create("20260101-100000-aaaaaa", new VideoRequest { Title = "first", Fps = 30, Codec = "h265" });
        a.CreatedUtc = DateTime.UtcNow.AddMinutes(-5);
        s1.Persist(a);
        var b = s1.Create("20260101-100100-bbbbbb", new VideoRequest { Title = "second" });
        b.Update(40, "Drawing the 2D cartoon");        // running when the website stopped
        s1.Persist(b);
        var done = s1.Create("20260101-090000-cccccc", new VideoRequest { Title = "finished" });
        done.Complete();
        s1.Persist(done);

        var s2 = NewStore();                            // "the website started again"
        Assert.Equal(new[] { a.Id, b.Id }, s2.TakeRecovered());
        Assert.Empty(s2.TakeRecovered());              // handed out once
        Assert.True(s2.TryGet(a.Id, out var a2));
        Assert.Equal(JobStatus.Queued, a2.Status);
        Assert.Equal(1, a2.Recoveries);
        Assert.Equal(30, a2.Request.Fps);
        Assert.Equal("h265", a2.Request.Codec);
        Assert.Contains(a2.Log, l => l.Contains("restarted"));
        Assert.True(s2.TryGet(done.Id, out var d2));
        Assert.Equal(JobStatus.Completed, d2.Status);
    }

    [Fact]
    public void A_video_that_keeps_bringing_the_website_down_is_given_up()
    {
        var s = NewStore();
        var j = s.Create("20260101-110000-dddddd", new VideoRequest { Title = "trouble" });
        for (int i = 0; i < JobStore.MaxRecoveries; i++)
        {
            s = NewStore();
            Assert.Equal(new[] { j.Id }, s.TakeRecovered());
        }
        s = NewStore();
        Assert.Empty(s.TakeRecovered());
        Assert.True(s.TryGet(j.Id, out var j2));
        Assert.Equal(JobStatus.Failed, j2.Status);
    }

    [Fact]
    public void A_shutdown_puts_the_video_back_in_the_queue()
    {
        var job = new VideoJob { Id = "x", Request = new VideoRequest() };
        job.Update(50, "Drawing");
        job.MarkInterrupted();
        Assert.Equal(JobStatus.Queued, job.Status);
        Assert.Contains("continues", job.Step);
        Assert.Equal(24, job.ToView(false).Fps);
    }

    // ---- the H.265 copy (real ffmpeg)

    [Fact]
    public void The_hevc_copy_is_h265_tagged_hvc1_with_the_sound_of_the_h264_video()
    {
        var ffmpeg = Ffmpeg();
        var ffprobe = Ffmpeg("ffprobe");
        if (ffmpeg is null || ffprobe is null) return;
        var frames = Path.Combine(_dir, "frames");
        Directory.CreateDirectory(frames);
        Assert.Equal(0, Run(ffmpeg, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=30:duration=2",
            Path.Combine(frames, "frame_%05d.png")).Code);
        var h264 = Path.Combine(_dir, "video.mp4");
        Assert.Equal(0, Run(ffmpeg, "-y", "-loglevel", "error", "-framerate", "30", "-i", Path.Combine(frames, "frame_%05d.png"),
            "-f", "lavfi", "-i", "sine=frequency=440:duration=2", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
            "-shortest", h264).Code);
        var hevc = Path.Combine(_dir, "video.hevc.mp4");
        var r = Run(ffmpeg, VideoPipeline.HevcArgs(Path.Combine(frames, "frame_%05d.png"), 30, h264,
            VideoPipeline.PolishGrade("hd"), hevc));
        Assert.True(r.Code == 0, r.Out);
        var probe = Run(ffprobe, "-v", "error", "-show_entries", "stream=codec_name,codec_tag_string,r_frame_rate,nb_frames",
            "-of", "csv=p=0", hevc).Out;
        Assert.Contains("hevc,hvc1,30/1,60", probe);
        Assert.Contains("aac", probe);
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
