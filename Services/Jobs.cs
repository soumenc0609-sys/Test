using System.Collections.Concurrent;
using System.Text.Json;
using System.Text.Json.Serialization;
using System.Threading.Channels;
using AnimatedVideoStudio.Models;
using Microsoft.Extensions.Options;

namespace AnimatedVideoStudio.Services;

/// <summary>Resolves folders (relative paths are inside the website folder).</summary>
public sealed class StudioPaths
{
    public string WorkDir { get; }
    public string OutputDir { get; }
    /// <summary>The SQLite database "Animation_DB" (asset library, versions, projects).</summary>
    public string DatabasePath { get; }
    public string BlenderScript { get; }
    public string Renderer2DScript { get; }
    /// <summary>Blender script of the "Realistic people" type (MPFB humans).</summary>
    public string RealisticScript { get; }

    public StudioPaths(IOptions<StudioOptions> o, IWebHostEnvironment env)
    {
        string Resolve(string p) => Path.IsPathRooted(p) ? p : Path.Combine(env.ContentRootPath, p);
        WorkDir = Resolve(o.Value.WorkFolder);
        OutputDir = Resolve(o.Value.OutputFolder);
        DatabasePath = Resolve(string.IsNullOrWhiteSpace(o.Value.DatabasePath) ? "App_Data/Animation_DB.db" : o.Value.DatabasePath);
        Directory.CreateDirectory(WorkDir);
        Directory.CreateDirectory(OutputDir);

        BlenderScript = Path.Combine(AppContext.BaseDirectory, "BlenderScripts", "make_cartoon.py");
        if (!File.Exists(BlenderScript))
            BlenderScript = Path.Combine(env.ContentRootPath, "BlenderScripts", "make_cartoon.py");

        // (2026-11-29: the project's own Renderer2D folder first. The copy beside the program is only refreshed by a
        // build, so a site started from bin\Debug kept drawing with the Python files of the last build - fixes to the
        // drawing code "did nothing" until the next rebuild. On a published site both folders are the same one.)
        Renderer2DScript = Path.Combine(env.ContentRootPath, "Renderer2D", "render2d.py");
        if (!File.Exists(Renderer2DScript))
            Renderer2DScript = Path.Combine(AppContext.BaseDirectory, "Renderer2D", "render2d.py");

        RealisticScript = Path.Combine(AppContext.BaseDirectory, "BlenderScripts", "make_realistic.py");
        if (!File.Exists(RealisticScript))
            RealisticScript = Path.Combine(env.ContentRootPath, "BlenderScripts", "make_realistic.py");

        PhotoScript = Path.Combine(AppContext.BaseDirectory, "PhotoAnalysis", "analyze_photo.py");
        if (!File.Exists(PhotoScript))
            PhotoScript = Path.Combine(env.ContentRootPath, "PhotoAnalysis", "analyze_photo.py");
        // Python libraries the website installs itself (MediaPipe for photo analysis); App_Data is writable for IIS too
        PyLibDir = Path.Combine(env.ContentRootPath, "App_Data", "pylibs");

        LipSyncScript = Path.Combine(AppContext.BaseDirectory, "LipSync", "lipsync.py");
        if (!File.Exists(LipSyncScript))
            LipSyncScript = Path.Combine(env.ContentRootPath, "LipSync", "lipsync.py");
    }

    /// <summary>⏺ recordings of your own voice for single lines (kept: videos made with them can be made again).</summary>
    public string RecordingsDir => Path.Combine(Path.GetDirectoryName(OutputDir)!, "recordings");

    /// <summary>Text-driven, audio-timed lip-sync (Hindi / Bengali / English syllables → visemes).</summary>
    public string LipSyncScript { get; }

    /// <summary>faster-whisper models (downloaded once by "import a video" / dictation).</summary>
    public string WhisperModels => Path.Combine(Path.GetDirectoryName(PyLibDir)!, "whisper-models");

    /// <summary>🪄 the free background-removal models (U²-Net small, ISNet), downloaded once by the Editing Studio.</summary>
    public string MattingModels => Path.Combine(Path.GetDirectoryName(PyLibDir)!, "matting-models");

    /// <summary>Photo analysis for "make the character from a photo" (Python + MediaPipe).</summary>
    public string PhotoScript { get; }
    public string PyLibDir { get; }

    /// <summary>
    /// Added to every pip install into <see cref="PyLibDir"/>: MediaPipe 0.10 needs protobuf &lt; 5 and onnxruntime
    /// needs ≥ 4.25.8. An install without it pulled protobuf 7 into the shared folder and MediaPipe's person
    /// detection broke ("FieldDescriptor has no attribute 'label'") – "Copy a video" then found no people.
    /// </summary>
    public const string ProtobufPin = "protobuf>=4.25.8,<5";
}

/// <summary>Keeps all jobs in memory and saves finished ones as JSON next to the videos.</summary>
public sealed class JobStore
{
    public static readonly JsonSerializerOptions Json = new()
    {
        WriteIndented = true,
        Converters = { new JsonStringEnumConverter() },
    };

    private readonly ConcurrentDictionary<string, VideoJob> _jobs = new();
    private readonly StudioPaths _paths;
    private readonly ILogger<JobStore> _log;

    public JobStore(StudioPaths paths, ILogger<JobStore> log)
    {
        _paths = paths;
        _log = log;
        LoadHistory();
        try { EmptyOldTrash(); } catch (Exception) { /* next time */ }
    }

    public VideoJob Create(string id, VideoRequest req)
    {
        var job = new VideoJob
        {
            Id = id,
            Title = string.IsNullOrWhiteSpace(req.Title) ? "My cartoon" : req.Title.Trim(),
            CreatedUtc = DateTime.UtcNow,
            Status = JobStatus.Queued,
            Request = req,
        };
        job.AddLog("Job created and queued.");
        _jobs[id] = job;
        Persist(job);      // saved at once: a restart before it is finished picks it up again
        return job;
    }

    /// <summary>A website restart may happen this many times while one video is made; then it is given up (something
    /// in that video may be what brings the website down).</summary>
    public const int MaxRecoveries = 3;

    private readonly List<string> _recovered = new();

    /// <summary>The videos that were waiting or being made when the website stopped, oldest first (once).</summary>
    public List<string> TakeRecovered()
    {
        lock (_recovered)
        {
            var list = _recovered.ToList();
            _recovered.Clear();
            return list;
        }
    }

    public bool TryGet(string id, out VideoJob job) => _jobs.TryGetValue(id, out job!);

    public IEnumerable<VideoJob> All() => _jobs.Values;

    /// <summary>
    /// How many seconds your last finished videos of the same cartoon type and quality needed per second of video
    /// (average of the latest 3) – the first guess of the time left. Null when there is no such video yet.
    /// </summary>
    public double? SecondsPerVideoSecond(VideoRequest r)
    {
        var ratios = _jobs.Values
            .Where(j => j.Status == JobStatus.Completed && j.DurationSeconds > 1
                        && j.Request.Style == r.Style && j.Request.Quality == r.Quality)
            .OrderByDescending(j => j.CreatedUtc)
            .Select(j => (j.ActiveSeconds > 0 ? j.ActiveSeconds
                          : j.FinishedUtc is { } f ? (f - j.CreatedUtc).TotalSeconds : 0) / j.DurationSeconds)
            .Where(x => x > 0)
            .Take(3)
            .ToList();
        return ratios.Count > 0 ? ratios.Average() : null;
    }

    public JobView View(VideoJob j, bool fullLog) =>
        j.ToView(fullLog, j.Status == JobStatus.Running ? SecondsPerVideoSecond(j.Request) : null);

    // ---- deleting a video: its files go to a hidden trash folder first ("↺ Undo" brings them back); the trash is
    // emptied after an hour
    private string TrashDir => Path.Combine(_paths.OutputDir, ".trash");
    private static readonly TimeSpan TrashKeep = TimeSpan.FromHours(1);

    private void EmptyOldTrash()
    {
        if (!Directory.Exists(TrashDir)) return;
        foreach (var d in Directory.EnumerateDirectories(TrashDir))
            try { if (Directory.GetCreationTimeUtc(d) < DateTime.UtcNow - TrashKeep) Directory.Delete(d, true); } catch (IOException) { }
    }

    /// <summary>the video, its subtitles, picture, Resolve package and improved copies (of one video id)</summary>
    private IEnumerable<string> FilesOf(string id, string dir)
    {
        foreach (var ext in new[] { ".mp4", ".story.mp4", ".story.json", ".hevc.mp4", ".srt", ".jpg", ".json", ".qc.json" })
        {
            var f = Path.Combine(dir, id + ext);
            if (File.Exists(f)) yield return f;
        }
        foreach (var f in Directory.EnumerateFiles(dir, id + ".v*.*")) yield return f;
        // the DaVinci Resolve package and the scene kit (re-render one scene)
        foreach (var sub in new[] { ".resolve", ".render", ".compare", ".assist" })
        {
            var pkg = Path.Combine(dir, id + sub);
            if (Directory.Exists(pkg)) yield return pkg;
        }
    }

    private static void MoveAny(string from, string to)
    {
        if (Directory.Exists(from)) Directory.Move(from, to);
        else File.Move(from, to, true);
    }

    public bool Delete(string id)
    {
        if (!_jobs.TryGetValue(id, out var job) || job.Status is JobStatus.Running or JobStatus.Queued) return false;
        _jobs.TryRemove(id, out _);
        EmptyOldTrash();
        var bin = Path.Combine(TrashDir, id);
        try
        {
            if (Directory.Exists(bin)) Directory.Delete(bin, true);
            Directory.CreateDirectory(bin);
        }
        catch (IOException) { }
        foreach (var f in FilesOf(id, _paths.OutputDir).ToList())
        {
            try { MoveAny(f, Path.Combine(bin, Path.GetFileName(f))); }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
            {
                // still playing: deleted for good instead
                try { if (File.Exists(f)) File.Delete(f); } catch (IOException) { }
            }
        }
        var work = Path.Combine(_paths.WorkDir, id);
        try { if (Directory.Exists(work)) Directory.Delete(work, true); } catch { /* kept work files */ }
        return true;
    }

    /// <summary>"↺ Undo" of a delete: the video comes back from the trash (within an hour)</summary>
    public bool Undelete(string id)
    {
        if (id.Contains('/') || id.Contains('\\') || id.Contains("..")) return false;
        var bin = Path.Combine(TrashDir, id);
        var json = Path.Combine(bin, id + ".json");
        if (!File.Exists(json)) return false;
        foreach (var f in Directory.EnumerateFileSystemEntries(bin).ToList())
            try { MoveAny(f, Path.Combine(_paths.OutputDir, Path.GetFileName(f))); } catch (IOException) { }
        try { Directory.Delete(bin, true); } catch (IOException) { }
        try
        {
            var job = JsonSerializer.Deserialize<VideoJob>(File.ReadAllText(Path.Combine(_paths.OutputDir, id + ".json")), Json);
            if (job is null) return false;
            _jobs[job.Id] = job;
            return true;
        }
        catch (Exception ex) when (ex is IOException or JsonException)
        {
            _log.LogWarning(ex, "Could not bring back video {Id}", id);
            return false;
        }
    }

    public void Persist(VideoJob job)
    {
        try
        {
            File.WriteAllText(Path.Combine(_paths.OutputDir, job.Id + ".json"), JsonSerializer.Serialize(job, Json));
        }
        catch (Exception ex)
        {
            _log.LogWarning(ex, "Could not save job {Id}", job.Id);
        }
    }

    private void LoadHistory()
    {
        var waiting = new List<VideoJob>();
        foreach (var file in Directory.EnumerateFiles(_paths.OutputDir, "*.json"))
        {
            if (file.EndsWith(".qc.json", StringComparison.OrdinalIgnoreCase)) continue;   // quality reports
            if (file.EndsWith(".story.json", StringComparison.OrdinalIgnoreCase)) continue;   // warning-card length (VideoPipeline)

            try
            {
                var job = JsonSerializer.Deserialize<VideoJob>(File.ReadAllText(file), Json);
                if (job is null || string.IsNullOrEmpty(job.Id)) continue;
                _jobs[job.Id] = job;
                if (job.Status is JobStatus.Running or JobStatus.Queued)
                {
                    // the render queue survives a restart: the video is made again, reusing its voices and the
                    // frames already drawn (VideoPipeline) - unless restarts keep happening while making it
                    if (job.Recoveries >= MaxRecoveries)
                        job.Fail($"The website restarted {job.Recoveries + 1} times while this video was being made – " +
                                 "it was given up. Please create it again (and check the log).");
                    else
                    {
                        job.MarkRecovered();
                        waiting.Add(job);
                    }
                    Persist(job);
                }
            }
            catch (Exception ex)
            {
                _log.LogWarning(ex, "Skipping unreadable job file {File}", file);
            }
        }
        lock (_recovered) _recovered.AddRange(waiting.OrderBy(j => j.CreatedUtc).Select(j => j.Id));
    }
}

public sealed class JobQueue
{
    private readonly Channel<string> _channel = Channel.CreateUnbounded<string>();
    public ValueTask EnqueueAsync(string id) => _channel.Writer.WriteAsync(id);
    public ChannelReader<string> Reader => _channel.Reader;
}

/// <summary>Makes one video at a time in the background (rendering uses the whole CPU/GPU).</summary>
public sealed class VideoWorker : BackgroundService
{
    private readonly JobQueue _queue;
    private readonly JobStore _store;
    private readonly VideoPipeline _pipeline;
    private readonly ILogger<VideoWorker> _log;
    private readonly DepthLightService _depth;

    public VideoWorker(JobQueue queue, JobStore store, VideoPipeline pipeline, DepthLightService depth, ILogger<VideoWorker> log)
    {
        _queue = queue;
        _store = store;
        _pipeline = pipeline;
        _depth = depth;
        _log = log;
    }

    protected override async Task ExecuteAsync(CancellationToken stoppingToken)
    {
        // the videos that were waiting or being made when the website stopped come first, in their old order
        foreach (var id in _store.TakeRecovered())
        {
            _log.LogInformation("Continuing video {Id} after the restart", id);
            await _queue.EnqueueAsync(id);
        }
        await foreach (var id in _queue.Reader.ReadAllAsync(stoppingToken))
        {
            if (!_store.TryGet(id, out var job)) continue;
            if (job.StopRequested || job.Status == JobStatus.Stopped)   // stopped while waiting in the queue
            {
                if (job.Status != JobStatus.Stopped) job.MarkStopped();
                _store.Persist(job);
                continue;
            }
            using var linked = CancellationTokenSource.CreateLinkedTokenSource(stoppingToken, job.Cancel.Token);
            VideoJob.Current.Value = job;
            bool interrupted = false;
            try
            {
                await job.WaitIfPausedAsync(linked.Token);   // paused while waiting in the queue
                await _pipeline.RunAsync(job, linked.Token);
                job.Complete();
                // 🎥 ticked "depth & light with Blender": the copy is made next (the video itself is ready already)
                if (job.Request.BlenderDepth)
                {
                    try
                    {
                        _store.Persist(job);
                        _depth.Start(job.Id, null);
                        job.AddLog("🎥 Depth & light with Blender started – the copy appears with the improved copies when it is ready.");
                    }
                    catch (ArgumentException ex)
                    {
                        job.AddLog("🎥 Depth & light skipped: " + ex.Message);
                    }
                }
            }
            catch (OperationCanceledException) when (job.StopRequested)
            {
                job.MarkStopped();
            }
            catch (Exception) when (job.StopRequested)
            {
                job.MarkStopped();   // a tool ended by "Stop" can also show up as a failure
            }
            catch (Exception) when (stoppingToken.IsCancellationRequested)
            {
                // the website is shutting down (IIS recycling the app pool, a restart, an update): the video waits
                // and continues when the website starts again; its work folder (voices, frames) is kept for that
                job.MarkInterrupted();
                interrupted = true;
            }
            catch (Exception ex)
            {
                _log.LogError(ex, "Job {Id} failed", id);
                job.Fail(ex.Message);
            }
            finally
            {
                VideoJob.Current.Value = null;
                _store.Persist(job);
                if (!interrupted) _pipeline.CleanupWork(id);
            }
        }
    }
}
