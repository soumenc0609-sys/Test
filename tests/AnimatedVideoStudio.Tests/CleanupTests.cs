using AnimatedVideoStudio.Models;
using AnimatedVideoStudio.Services;
using Microsoft.AspNetCore.Hosting;
using Microsoft.Extensions.FileProviders;
using Microsoft.Extensions.Logging.Abstractions;
using Microsoft.Extensions.Options;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>🧹 Free up space: every big kind of file the studio keeps is on the list with its size, deleting a kind
/// removes that kind only, and nothing a video being made needs is touched.</summary>
public sealed class CleanupTests : IDisposable
{
    private readonly string _dir = Path.Combine(Path.GetTempPath(), "avs_clean_" + Guid.NewGuid().ToString("N")[..8]);
    private string Data(params string[] p) => Path.Combine(new[] { _dir, "App_Data" }.Concat(p).ToArray());

    public CleanupTests() => Directory.CreateDirectory(Data());

    public void Dispose()
    {
        try { Directory.Delete(_dir, true); } catch (IOException) { }
    }

    private string Put(int bytes, params string[] path)
    {
        var f = Data(path);
        Directory.CreateDirectory(Path.GetDirectoryName(f)!);
        File.WriteAllBytes(f, new byte[bytes]);
        return f;
    }

    private (JobStore Jobs, StudioPaths Paths) Studio()
    {
        var opts = Options.Create(new StudioOptions { WorkFolder = Data("jobs"), OutputFolder = Data("videos") });
        var paths = new StudioPaths(opts, new TestEnv(_dir));
        return (new JobStore(paths, NullLogger<JobStore>.Instance), paths);
    }

    [Fact]
    public void The_big_folders_are_listed_biggest_first_and_each_kind_deletes_only_itself()
    {
        var (jobs, paths) = Studio();
        Put(9000, "cache", "places", "a.png");
        Put(5000, "backup-20261119-before-clear", "assets", "x.png");
        Put(700, "references", "r.jpg");
        Put(600, "whisper-models", "small", "model.bin");
        Put(500, "previews", "p.png");
        var kept = Put(400, "previews", "scenes", "s.png");                    // (the gallery's scenes: a kind of their own)
        Put(300, "videos", "20260101-100000-aaaaaa.resolve", "layer.mov");
        var video = Put(200, "videos", "20260101-100000-aaaaaa.mp4");
        var mine = Put(100, "characters.json");

        var kinds = Cleanup.Kinds(_dir, jobs, paths);
        Assert.Equal(new[] { "cache", "backups" }, kinds.Take(2).Select(k => k.Id));
        long Of(string id) => kinds.Single(k => k.Id == id).Bytes;
        Assert.Equal(5000, Of("backups"));
        Assert.Equal(700, Of("references"));
        Assert.Equal(600, Of("models"));
        Assert.Equal(500, Of("previews"));
        Assert.Equal(300, Of("exports"));

        foreach (var what in new[] { "backups", "references", "models", "previews", "exports" })
            Assert.NotNull(Cleanup.Run(what, _dir, jobs, paths, null!, null!));
        Assert.False(Directory.Exists(Data("backup-20261119-before-clear")));
        Assert.False(File.Exists(Data("references", "r.jpg")));
        Assert.False(File.Exists(Data("whisper-models", "small", "model.bin")));
        Assert.False(File.Exists(Data("previews", "p.png")));
        Assert.False(Directory.Exists(Data("videos", "20260101-100000-aaaaaa.resolve")));
        // what was not asked for stays: the finished video, your characters, the gallery's scenes, the drawing cache
        Assert.True(File.Exists(video));
        Assert.True(File.Exists(mine));
        Assert.True(File.Exists(kept));
        Assert.True(File.Exists(Data("cache", "places", "a.png")));
        Assert.All(new[] { "backups", "references", "models", "previews", "exports" }, id => Assert.Equal(0, Cleanup.Kinds(_dir, jobs, paths).Single(k => k.Id == id).Bytes));
    }

    [Fact]
    public void The_drawing_cache_is_left_alone_while_a_video_is_being_made()
    {
        var (jobs, paths) = Studio();
        var cached = Put(1000, "cache", "places", "a.png");
        var job = jobs.Create("20260101-100100-bbbbbb", new VideoRequest { Title = "being made" });
        Assert.Contains("left alone", Cleanup.Run("cache", _dir, jobs, paths, null!, null!));
        Assert.True(File.Exists(cached));
        job.Complete();
        Assert.Contains("deleted", Cleanup.Run("cache", _dir, jobs, paths, null!, null!));
        Assert.False(File.Exists(cached));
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
        public IFileProvider WebRootFileProvider { get; set; }
        public string WebRootPath { get; set; }
    }
}