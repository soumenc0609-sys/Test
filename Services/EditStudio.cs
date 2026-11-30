using System.Collections.Concurrent;
using System.Diagnostics;
using System.Globalization;
using System.IO.Compression;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;
using AnimatedVideoStudio.Models;

namespace AnimatedVideoStudio.Services;

/// <summary>One media file an editing project can use. <see cref="File"/> / <see cref="Proxy"/> are server paths
/// and are never sent to the browser (it gets <see cref="Url"/>); a project only names media by id, so a project
/// sent by the browser can never point the engine at another file.</summary>
public sealed class EditMedia
{
    public string Id { get; set; } = "";
    /// <summary>video, image or audio</summary>
    public string Kind { get; set; } = "video";
    public string Name { get; set; } = "";
    public string File { get; set; } = "";
    public string? Proxy { get; set; }
    public double Duration { get; set; }
    public int Width { get; set; }
    public int Height { get; set; }
    public double Fps { get; set; }
    public bool HasAudio { get; set; }
    public bool Alpha { get; set; }
    /// <summary>upload, job, layer, stem, library, character, cutout, recording, render</summary>
    public string Source { get; set; } = "upload";
    public string? Role { get; set; }
    public string Url { get; set; } = "";
    public DateTime Added { get; set; } = DateTime.UtcNow;

    public object View(Func<string, string?> url) => new
    {
        id = Id, kind = Kind, name = Name, duration = Duration, width = Width, height = Height, fps = Fps, hasAudio = HasAudio,
        alpha = Alpha, source = Source, role = Role, url = Url,
        proxyUrl = Proxy is not null && System.IO.File.Exists(Proxy) ? url(Proxy) : null,
        added = Added, missing = !System.IO.File.Exists(File),
    };
}

/// <summary>A long-running editing task (export, preview video, drawing a character, tracking …) with its progress.</summary>
public sealed class EditTask
{
    public string Id { get; init; } = "";
    public string Project { get; init; } = "";
    public string Kind { get; init; } = "";
    public string Status { get; set; } = "queued";
    public int Progress { get; set; }
    public string Message { get; set; } = "Waiting…";
    public string? Error { get; set; }
    public object? Result { get; set; }
    public DateTime Created { get; } = DateTime.UtcNow;
    public double? SecondsLeft { get; set; }
    internal CancellationTokenSource Cts { get; } = new();

    public object View() => new { id = Id, project = Project, kind = Kind, status = Status, progress = Progress, message = Message,
        error = Error, result = Result, secondsLeft = SecondsLeft };
}

/// <summary>
/// 🎞 Editing Studio: editing projects (App_Data/editor/&lt;id&gt;/project.json – the timeline as data), their media,
/// version history, preview stills (a resident Python engine), preview / final renders (a queue, one at a time) and
/// the media tools (proxies, waveforms, background removal, tracking, characters drawn by the 2D renderer).
/// Original files are only read: every change lives in the project data, every render is a new file.
/// </summary>
public sealed partial class EditStudioService : IDisposable
{
    private readonly StudioPaths _paths;
    private readonly ToolLocator _tools;
    private readonly ToolRunner _run;
    private readonly JobStore _jobs;
    private readonly ResolveExportService _rx;
    private readonly AssetLibrary _lib;
    private readonly CharacterStore _characters;
    private readonly Renderer2DService _r2d;
    private readonly PhotoAnalysisService _photo;
    private readonly ILogger<EditStudioService> _log;
    private readonly ConcurrentDictionary<string, EditTask> _tasks = new();
    private readonly SemaphoreSlim _renderGate = new(1, 1);
    private readonly SemaphoreSlim _engineGate = new(1, 1);
    private readonly SemaphoreSlim _projectGate = new(1, 1);

    public IEnumerable<RunningTask> Running() =>
        _tasks.Values.Where(t => t.Status is "queued" or "running")
            .Select(t => new RunningTask("edit", t.Id, "🎞 Editing Studio – " + t.Kind, t.Progress, t.Message, "editor"));

    public const int MaxProjectBytes = 8 << 20;
    public const long MaxUploadBytes = 1L << 30;
    public static readonly string[] VideoExt = [".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".mpg", ".mpeg", ".mts", ".wmv", ".flv", ".3gp"];
    public static readonly string[] ImageExt = [".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff"];
    public static readonly string[] AudioExt = [".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac", ".wma", ".opus", ".weba"];

    public EditStudioService(StudioPaths paths, ToolLocator tools, ToolRunner run, JobStore jobs, ResolveExportService rx,
        AssetLibrary lib, CharacterStore characters, Renderer2DService r2d, PhotoAnalysisService photo, ILogger<EditStudioService> log)
    {
        _paths = paths;
        _tools = tools;
        _run = run;
        _jobs = jobs;
        _rx = rx;
        _lib = lib;
        _characters = characters;
        _r2d = r2d;
        _photo = photo;
        _log = log;
        Root = Path.Combine(Path.GetDirectoryName(Path.GetFullPath(paths.OutputDir))!, "editor");
        Directory.CreateDirectory(Root);
    }

    /// <summary>App_Data/editor (served read-only at /editfiles)</summary>
    public string Root { get; }
    public string Engine => Path.Combine(Path.GetDirectoryName(_paths.Renderer2DScript)!, "studio_engine.py");
    public string PresetsFile => Path.Combine(Path.GetDirectoryName(_paths.Renderer2DScript)!, "studio_presets.json");

    [GeneratedRegex("^ed-[0-9a-f]{10}$")] private static partial Regex ProjectIdRx();
    [GeneratedRegex("^m[0-9a-f]{8}$")] private static partial Regex MediaIdRx();
    public static bool IsProjectId(string id) => ProjectIdRx().IsMatch(id ?? "");
    public static bool IsMediaId(string id) => MediaIdRx().IsMatch(id ?? "");

    private string Dir(string pid) => Path.Combine(Root, pid);
    private string ProjectFile(string pid) => Path.Combine(Dir(pid), "project.json");
    private string MediaFile(string pid) => Path.Combine(Dir(pid), "media.json");
    private string HistoryDir(string pid) => Path.Combine(Dir(pid), "history");
    private string CacheDir(string pid) => Path.Combine(Dir(pid), "cache");
    private string RendersDir(string pid) => Path.Combine(Dir(pid), "renders");
    private string MattesDir(string pid) => Path.Combine(Dir(pid), "mattes");
    public bool Exists(string pid) => IsProjectId(pid) && File.Exists(ProjectFile(pid));

    private static readonly JsonSerializerOptions Indented = new() { WriteIndented = true };
    private static readonly UTF8Encoding Utf8 = new(false);

    // ============================================================================ URLs
    /// <summary>the browser address of a file the website serves (null: not served)</summary>
    public string? UrlFor(string path)
    {
        var full = Path.GetFullPath(path);
        foreach (var (dir, prefix) in new[]
                 {
                     (Root, "editfiles"), (Path.GetFullPath(_paths.OutputDir), "videos"), (Path.GetFullPath(_lib.AssetsDir), "assetfiles"),
                     (Path.GetFullPath(_paths.RecordingsDir), "recordings"),
                 })
        {
            var d = dir.TrimEnd('\\', '/') + Path.DirectorySeparatorChar;
            if (full.StartsWith(d, StringComparison.OrdinalIgnoreCase))
                return prefix + "/" + string.Join("/", full[d.Length..].Split(Path.DirectorySeparatorChar).Select(Uri.EscapeDataString));
        }
        return null;
    }

    // ============================================================================ projects
    public sealed record ProjectSummary(string Id, string Name, DateTime Updated, double Duration, int Clips, string? Thumb, int Width, int Height);

    public List<ProjectSummary> List()
    {
        var list = new List<ProjectSummary>();
        foreach (var d in Directory.EnumerateDirectories(Root, "ed-*"))
        {
            var id = Path.GetFileName(d);
            if (!Exists(id)) continue;
            try
            {
                var p = JsonNode.Parse(File.ReadAllText(ProjectFile(id)))!.AsObject();
                var thumb = Path.Combine(d, "thumb.jpg");
                list.Add(new ProjectSummary(id, (string?)p["name"] ?? "Untitled", File.GetLastWriteTimeUtc(ProjectFile(id)), Duration(p),
                    (p["clips"] as JsonArray)?.Count ?? 0, File.Exists(thumb) ? UrlFor(thumb) + "?v=" + File.GetLastWriteTimeUtc(thumb).Ticks : null,
                    (int?)p["settings"]?["width"] ?? 1920, (int?)p["settings"]?["height"] ?? 1080));
            }
            catch (Exception ex) when (ex is JsonException or IOException or InvalidOperationException)
            {
                _log.LogWarning(ex, "Editing project {Id} unreadable", id);
            }
        }
        return list.OrderByDescending(p => p.Updated).ToList();
    }

    public static double Duration(JsonObject p)
    {
        double end = 0;
        foreach (var c in (p["clips"] as JsonArray ?? []).OfType<JsonObject>())
            if (!(c["disabled"] is JsonValue dv && dv.TryGetValue<bool>(out var off) && off))
                end = Math.Max(end, Num(c, "start") + Num(c, "dur"));
        return end;
    }

    /// <summary>a number from the project, whatever made it (parsed JSON, or a C# int / double / decimal / string)</summary>
    public static double Num(JsonNode? o, string key, double def = 0)
    {
        if (o is not JsonObject obj || obj[key] is not JsonValue v) return def;
        if (v.TryGetValue<double>(out var d)) return d;
        if (v.TryGetValue<int>(out var i)) return i;
        if (v.TryGetValue<long>(out var l)) return l;
        if (v.TryGetValue<float>(out var f)) return f;
        if (v.TryGetValue<decimal>(out var m)) return (double)m;
        if (v.TryGetValue<JsonElement>(out var e) && e.ValueKind == JsonValueKind.Number) return e.GetDouble();
        if (v.TryGetValue<string>(out var s) && double.TryParse(s, NumberStyles.Float, CultureInfo.InvariantCulture, out var ps)) return ps;
        return def;
    }

    public static JsonObject NewProject(string name, int w, int h, double fps) => new()
    {
        ["version"] = 1,
        ["name"] = string.IsNullOrWhiteSpace(name) ? "My edit" : name.Trim()[..Math.Min(80, name.Trim().Length)],
        ["settings"] = new JsonObject { ["width"] = w, ["height"] = h, ["fps"] = fps, ["background"] = "#000000" },
        ["tracks"] = new JsonArray
        {
            Track("v1", "video", "video", "Video 1"), Track("v2", "video", "overlay", "Video 2 (objects)"),
            Track("fx", "video", "effects", "Effects"), Track("tx", "video", "text", "Text & titles"),
            Track("a1", "audio", "dialogue", "Dialogue"), Track("a2", "audio", "music", "Music", duck: true),
            Track("a3", "audio", "sfx", "Sound effects"),
        },
        ["clips"] = new JsonArray(),
        ["markers"] = new JsonArray(),
        ["camera"] = new JsonObject { ["zoom"] = 1, ["x"] = 0.5, ["y"] = 0.5, ["rotation"] = 0, ["keyframes"] = new JsonObject() },
        ["color"] = new JsonObject(),
        ["master"] = new JsonObject { ["normalize"] = true, ["loudness"] = -14, ["gain"] = 0 },
    };

    public static JsonObject Track(string id, string kind, string role, string name, bool duck = false) => new()
    {
        ["id"] = id, ["kind"] = kind, ["role"] = role, ["name"] = name, ["hidden"] = false, ["locked"] = false, ["muted"] = false,
        ["volume"] = 0, ["duck"] = duck,
    };

    public static string NewId(string prefix, int n = 8) => prefix + Guid.NewGuid().ToString("N")[..n];

    public async Task<string> CreateAsync(string? name, int w, int h, double fps)
    {
        var pid = "ed-" + Guid.NewGuid().ToString("N")[..10];
        Directory.CreateDirectory(Dir(pid));
        Directory.CreateDirectory(Path.Combine(Dir(pid), "media"));
        w = Math.Clamp(w <= 0 ? 1920 : w, 160, 7680) / 2 * 2;
        h = Math.Clamp(h <= 0 ? 1080 : h, 160, 7680) / 2 * 2;
        fps = fps is 24 or 25 or 30 or 50 or 60 ? fps : 30;
        await SaveAsync(pid, NewProject(name ?? "My edit", w, h, fps), "Created", snapshot: true);
        File.WriteAllText(MediaFile(pid), "[]", Utf8);
        return pid;
    }

    public JsonObject? Load(string pid) =>
        Exists(pid) ? JsonNode.Parse(File.ReadAllText(ProjectFile(pid)))!.AsObject() : null;

    /// <summary>saves the project (autosave) and, now and then or when asked, a version for the history</summary>
    public async Task<int> SaveAsync(string pid, JsonObject project, string? label, bool snapshot)
    {
        var json = project.ToJsonString(Indented);
        if (Encoding.UTF8.GetByteCount(json) > MaxProjectBytes) throw new ArgumentException("The project is too big.");
        await _projectGate.WaitAsync();
        try
        {
            Directory.CreateDirectory(Dir(pid));
            var tmp = ProjectFile(pid) + ".tmp";
            await File.WriteAllTextAsync(tmp, json, Utf8);
            File.Move(tmp, ProjectFile(pid), true);
            var hd = HistoryDir(pid);
            Directory.CreateDirectory(hd);
            var last = Directory.EnumerateFiles(hd, "*.json").OrderByDescending(f => f, StringComparer.Ordinal).FirstOrDefault();
            bool due = last is null || (DateTime.UtcNow - File.GetLastWriteTimeUtc(last)).TotalMinutes >= 3;
            if (!snapshot && !due) return 0;
            if (last is not null && await File.ReadAllTextAsync(last) is var prev && Strip(prev) == Strip(json)) return 0;
            int n = last is null ? 1 : int.Parse(Path.GetFileNameWithoutExtension(last)[..5], CultureInfo.InvariantCulture) + 1;
            var safe = Regex.Replace(label ?? (snapshot ? "Saved" : "Autosave"), @"[^\w \-]", "").Trim();
            if (safe.Length > 40) safe = safe[..40];
            await File.WriteAllTextAsync(Path.Combine(hd, $"{n:00000}_{(safe.Length == 0 ? "Saved" : safe)}.json"), json, Utf8);
            foreach (var old in Directory.EnumerateFiles(hd, "*.json").OrderByDescending(f => f, StringComparer.Ordinal).Skip(150))
                File.Delete(old);
            return n;
        }
        finally
        {
            _projectGate.Release();
        }
    }

    private static string Strip(string json) => Regex.Replace(json, @"\s+", "");

    public sealed record HistoryItem(int N, string Label, DateTime Saved, int Clips);

    public List<HistoryItem> History(string pid)
    {
        if (!Exists(pid) || !Directory.Exists(HistoryDir(pid))) return [];
        return Directory.EnumerateFiles(HistoryDir(pid), "*.json").Select(f =>
        {
            var name = Path.GetFileNameWithoutExtension(f);
            int clips = 0;
            try { clips = (JsonNode.Parse(File.ReadAllText(f))?["clips"] as JsonArray)?.Count ?? 0; } catch (JsonException) { }
            return new HistoryItem(int.Parse(name[..5], CultureInfo.InvariantCulture), name.Length > 6 ? name[6..] : "", File.GetLastWriteTimeUtc(f), clips);
        }).OrderByDescending(h => h.N).ToList();
    }

    public JsonObject? HistoryVersion(string pid, int n)
    {
        if (!Exists(pid)) return null;
        var f = Directory.EnumerateFiles(HistoryDir(pid), $"{n:00000}_*.json").FirstOrDefault();
        return f is null ? null : JsonNode.Parse(File.ReadAllText(f))!.AsObject();
    }

    public void Delete(string pid)
    {
        if (!Exists(pid)) return;
        StopEngine();       // the engine may hold a proxy open
        Directory.Delete(Dir(pid), true);
    }

    public async Task<string> RenameAsync(string pid, string name)
    {
        var p = Load(pid) ?? throw new FileNotFoundException();
        p["name"] = string.IsNullOrWhiteSpace(name) ? "My edit" : name.Trim()[..Math.Min(80, name.Trim().Length)];
        await SaveAsync(pid, p, "Renamed", snapshot: false);
        return (string)p["name"]!;
    }

    // ============================================================================ media
    public List<EditMedia> Media(string pid)
    {
        if (!Exists(pid) || !File.Exists(MediaFile(pid))) return [];
        try { return JsonSerializer.Deserialize<List<EditMedia>>(File.ReadAllText(MediaFile(pid))) ?? []; }
        catch (JsonException) { return []; }
    }

    private readonly object _mediaLock = new();

    private void SaveMedia(string pid, Func<List<EditMedia>, List<EditMedia>> change)
    {
        lock (_mediaLock)
        {
            var list = change(Media(pid));
            var tmp = MediaFile(pid) + ".tmp";
            File.WriteAllText(tmp, JsonSerializer.Serialize(list, Indented), Utf8);
            File.Move(tmp, MediaFile(pid), true);
        }
    }

    public IEnumerable<object> MediaView(string pid) => Media(pid).Select(m => m.View(UrlFor));

    public sealed record Probe(double Duration, int Width, int Height, double Fps, bool Video, bool Audio, bool Alpha, string PixFmt);

    public async Task<Probe> ProbeAsync(string file, CancellationToken ct)
    {
        var r = await _run.RunAsync(_tools.Ffmpeg ?? throw new ToolMissingException("ffmpeg"), ["-hide_banner", "-i", file],
            Path.GetDirectoryName(file), null, TimeSpan.FromMinutes(1), ct);
        var text = r.OutputTail;
        double dur = 0;
        var m = Regex.Match(text, @"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)");
        if (m.Success)
            dur = int.Parse(m.Groups[1].Value, CultureInfo.InvariantCulture) * 3600 + int.Parse(m.Groups[2].Value, CultureInfo.InvariantCulture) * 60
                  + double.Parse(m.Groups[3].Value, CultureInfo.InvariantCulture);
        var v = Regex.Match(text, @"Stream #\S+.*?: Video: ([^\r\n]+)");
        int w = 0, h = 0;
        double fps = 0;
        string pix = "";
        bool video = v.Success && !v.Groups[1].Value.Contains("attached pic", StringComparison.Ordinal);
        if (v.Success)
        {
            var line = v.Groups[1].Value;
            var sz = Regex.Match(line, @"\b(\d{2,5})x(\d{2,5})\b");
            if (sz.Success) { w = int.Parse(sz.Groups[1].Value, CultureInfo.InvariantCulture); h = int.Parse(sz.Groups[2].Value, CultureInfo.InvariantCulture); }
            var f = Regex.Match(line, @"([\d.]+) fps");
            if (f.Success) fps = double.Parse(f.Groups[1].Value, CultureInfo.InvariantCulture);
            var pf = Regex.Match(line, @"^[^,]+,\s*([a-z0-9_]+)");
            if (pf.Success) pix = pf.Groups[1].Value;
        }
        bool alpha = Regex.IsMatch(pix, "^(yuva|rgba|argb|bgra|abgr|gbrap|ya8|ya16|rgba64|bgra64|pal8)");
        return new Probe(dur, w, h, fps, video, Regex.IsMatch(text, @"Stream #\S+.*: Audio:"), alpha, pix);
    }

    public static string KindOf(string fileName)
    {
        var ext = Path.GetExtension(fileName).ToLowerInvariant();
        return VideoExt.Contains(ext) ? "video" : ImageExt.Contains(ext) ? "image" : AudioExt.Contains(ext) ? "audio" : "";
    }

    /// <summary>a file you add (video, picture, sound): stored in the project's media folder, never changed</summary>
    public async Task<EditMedia> UploadAsync(string pid, string fileName, Stream data, CancellationToken ct, string source = "upload")
    {
        if (!Exists(pid)) throw new FileNotFoundException("No such project.");
        var kind = KindOf(fileName);
        if (kind == "") throw new ArgumentException("This kind of file cannot be used (videos: MP4, MOV, WEBM…; pictures: PNG, JPG, WEBP…; sound: MP3, WAV, M4A…).");
        var id = NewId("m");
        var ext = Path.GetExtension(fileName).ToLowerInvariant();
        var dir = Path.Combine(Dir(pid), "media");
        Directory.CreateDirectory(dir);
        var file = Path.Combine(dir, id + ext);
        var part = file + ".part";
        try
        {
            await using (var fs = File.Create(part)) await data.CopyToAsync(fs, ct);
            File.Move(part, file);
        }
        finally
        {
            try { if (File.Exists(part)) File.Delete(part); } catch (IOException) { }
        }
        var name = Path.GetFileNameWithoutExtension(fileName);
        try
        {
            return await RegisterAsync(pid, file, kind, name.Length > 80 ? name[..80] : name, source, null, id, ct);
        }
        catch
        {
            File.Delete(file);
            throw;
        }
    }

    /// <summary>adds a file (inside the project, or one of the website's own files) to the project's media</summary>
    public async Task<EditMedia> RegisterAsync(string pid, string file, string kind, string name, string source, string? role,
        string? id, CancellationToken ct)
    {
        var p = await ProbeAsync(file, ct);
        if (kind == "video" && !p.Video) throw new ArgumentException("No picture was found in this file.");
        if (kind == "audio" && !p.Audio) throw new ArgumentException("No sound was found in this file.");
        if (kind == "image" && p.Width == 0) throw new ArgumentException("This picture could not be read.");
        var m = new EditMedia
        {
            Id = id ?? NewId("m"), Kind = kind, Name = name, File = Path.GetFullPath(file), Duration = kind == "image" ? 0 : p.Duration,
            Width = p.Width, Height = p.Height, Fps = p.Fps, HasAudio = kind != "image" && p.Audio, Alpha = p.Alpha || (kind == "image" && file.EndsWith(".png", StringComparison.OrdinalIgnoreCase) && p.PixFmt.Contains('a')),
            Source = source, Role = role, Url = UrlFor(file) ?? "",
        };
        SaveMedia(pid, list => { list.RemoveAll(x => x.Id == m.Id); list.Add(m); return list; });
        if (kind == "video") _ = Task.Run(() => MakeProxyAsync(pid, m));
        return m;
    }

    /// <summary>a small, quick-to-seek copy of a video for the preview (the export always reads the original)</summary>
    private async Task MakeProxyAsync(string pid, EditMedia m)
    {
        try
        {
            if (m.Width <= 960 && m.Height <= 960) return;      // small already
            var dir = Path.Combine(Dir(pid), "proxies");
            Directory.CreateDirectory(dir);
            var outFile = Path.Combine(dir, m.Id + (m.Alpha ? ".mov" : ".mp4"));
            var args = new List<string> { "-hide_banner", "-loglevel", "error", "-y", "-i", m.File, "-vf", "scale=640:-2", "-an" };
            args.AddRange(m.Alpha
                ? ["-c:v", "prores_ks", "-profile:v", "4", "-pix_fmt", "yuva444p10le"]
                : ["-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-g", "6", "-pix_fmt", "yuv420p"]);
            args.Add(outFile + ".part" + Path.GetExtension(outFile));
            var r = await _run.RunAsync(_tools.Ffmpeg!, args, dir, null, TimeSpan.FromHours(2), CancellationToken.None);
            var part = outFile + ".part" + Path.GetExtension(outFile);
            if (r.ExitCode == 0 && File.Exists(part))
            {
                File.Move(part, outFile, true);
                SaveMedia(pid, list => { foreach (var x in list.Where(x => x.Id == m.Id)) x.Proxy = outFile; return list; });
            }
            else if (File.Exists(part)) File.Delete(part);
        }
        catch (Exception ex)
        {
            _log.LogWarning(ex, "Proxy for {Media} not made", m.Id);
        }
    }

    public bool RemoveMedia(string pid, string mid)
    {
        var m = Media(pid).FirstOrDefault(x => x.Id == mid);
        if (m is null) return false;
        SaveMedia(pid, list => { list.RemoveAll(x => x.Id == mid); return list; });
        // only files that belong to the project are deleted (never a generated video or a library file)
        foreach (var f in new[] { m.File, m.Proxy })
            if (f is not null && Path.GetFullPath(f).StartsWith(Dir(pid) + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
                try { StopEngine(); File.Delete(f); } catch (IOException) { }
        return true;
    }

    /// <summary>the loudness outline of a sound (for the timeline): 50 values per second, 0..100</summary>
    public async Task<object?> PeaksAsync(string pid, string mid, CancellationToken ct)
    {
        var m = Media(pid).FirstOrDefault(x => x.Id == mid);
        if (m is null || !m.HasAudio) return null;
        var cache = Path.Combine(CacheDir(pid), $"peaks_{mid}.json");
        if (File.Exists(cache)) return JsonNode.Parse(await File.ReadAllTextAsync(cache, ct));
        Directory.CreateDirectory(CacheDir(pid));
        var raw = Path.Combine(CacheDir(pid), $"peaks_{mid}.raw");
        const int rate = 2000, per = 50;
        var r = await _run.RunAsync(_tools.Ffmpeg!, ["-hide_banner", "-loglevel", "error", "-y", "-i", m.File, "-vn", "-ac", "1", "-ar", rate.ToString(CultureInfo.InvariantCulture),
            "-f", "s16le", raw], CacheDir(pid), null, TimeSpan.FromMinutes(10), ct);
        if (r.ExitCode != 0 || !File.Exists(raw)) return null;
        var bytes = await File.ReadAllBytesAsync(raw, ct);
        File.Delete(raw);
        int step = rate / per, n = bytes.Length / 2;
        var vals = new List<int>(n / step + 1);
        int peak = 1;
        for (int i = 0; i < n; i += step)
        {
            int mx = 0;
            for (int j = i; j < Math.Min(n, i + step); j++) mx = Math.Max(mx, Math.Abs((int)BitConverter.ToInt16(bytes, j * 2)));
            vals.Add(mx);
            peak = Math.Max(peak, mx);
        }
        var obj = new JsonObject { ["perSecond"] = per, ["values"] = new JsonArray(vals.Select(v => (JsonNode)JsonValue.Create((int)Math.Round(100.0 * v / peak))).ToArray()) };
        await File.WriteAllTextAsync(cache, obj.ToJsonString(), Utf8, ct);
        return obj;
    }

    // ============================================================================ generated videos → project
    /// <summary>
    /// Opens one of your generated videos in the project: the finished picture, and – when the video's editing
    /// package has them – its separate background and characters (so the background can be changed), every voice,
    /// the music and the sound effects on their own tracks, the subtitles as editable text, and the scene markers.
    /// Returns what the browser adds to the timeline (one undoable step).
    /// </summary>
    public async Task<JsonObject> ImportJobAsync(string pid, string jobId, bool placeAtEnd, double at, CancellationToken ct)
    {
        if (!_jobs.TryGet(jobId, out var job)) throw new FileNotFoundException("No such video.");
        // (the story itself, without a warning card / ending: its times match the layers, voices, subtitles and markers)
        var mp4 = VideoPipeline.StoryMp4(_paths.OutputDir, job.Id);
        if (!File.Exists(mp4)) throw new FileNotFoundException("This video has no finished file yet.");
        var pkg = _rx.PackageDir(job.Id);
        var media = new List<EditMedia>();
        var main = await RegisterAsync(pid, mp4, "video", job.Title, "job", "picture", null, ct);
        media.Add(main);
        var bgFile = Path.Combine(pkg, "layers", "background.mp4");
        var chFile = Path.Combine(pkg, "layers", "characters.mov");
        bool layers = File.Exists(bgFile) && File.Exists(chFile);
        EditMedia? bg = null, ch = null;
        if (layers)
        {
            bg = await RegisterAsync(pid, bgFile, "video", job.Title + " – background", "layer", "background", null, ct);
            ch = await RegisterAsync(pid, chFile, "video", job.Title + " – characters", "layer", "characters", null, ct);
            media.Add(bg);
            media.Add(ch);
        }
        var voices = Directory.Exists(Path.Combine(pkg, "voices"))
            ? Directory.EnumerateFiles(Path.Combine(pkg, "voices"), "*.wav").OrderBy(f => f, StringComparer.Ordinal).ToList() : [];
        var stems = new List<(EditMedia M, string Role)>();
        foreach (var v in voices)
        {
            var who = Regex.Replace(Path.GetFileNameWithoutExtension(v), @"^\d+_", "").Replace('_', ' ');
            stems.Add((await RegisterAsync(pid, v, "audio", "Voice – " + who, "stem", "dialogue", null, ct), "dialogue"));
        }
        foreach (var (file, nm, role) in new[] { ("music.wav", "Music", "music"), ("sound_effects.wav", "Sound effects", "sfx") })
        {
            var f = Path.Combine(pkg, file);
            if (File.Exists(f)) stems.Add((await RegisterAsync(pid, f, "audio", job.Title + " – " + nm, "stem", role, null, ct), role));
        }
        media.AddRange(stems.Select(s => s.M));

        double dur = main.Duration;
        var tracks = new JsonArray();
        var clips = new JsonArray();
        var tag = NewId("", 4);
        string T(string role) => role + "_" + tag;
        double start = Math.Max(0, at);
        JsonObject Clip(string track, string type, EditMedia m, string name) => new()
        {
            ["id"] = NewId("c"), ["track"] = track, ["type"] = type, ["media"] = m.Id, ["name"] = name, ["start"] = start, ["dur"] = Math.Round(m.Duration > 0 ? m.Duration : dur, 3),
            ["in"] = 0, ["speed"] = 1, ["transform"] = new JsonObject { ["x"] = 0.5, ["y"] = 0.5, ["scale"] = 1, ["rotation"] = 0, ["opacity"] = 1 },
            ["fit"] = "fit", ["color"] = new JsonObject(), ["fx"] = new JsonArray(), ["keyframes"] = new JsonObject(),
            ["audio"] = new JsonObject { ["gain"] = 0 },
        };
        bool hasStems = stems.Count > 0;
        var picClip = Clip(T("pic"), "video", main, job.Title);
        if (hasStems) picClip["audio"]!["mute"] = true;   // its sound is on the separate tracks below
        if (layers)
        {
            var pt = Track(T("pic"), "video", "video", "Finished picture (original)");
            pt["hidden"] = true;
            tracks.Add(pt);
            tracks.Add(Track(T("bg"), "video", "background", "Background (place)"));
            tracks.Add(Track(T("ch"), "video", "characters", "Characters"));
            clips.Add(picClip);
            var bc = Clip(T("bg"), "video", bg!, "Background");
            bc["audio"]!["mute"] = true;
            clips.Add(bc);
            var cc = Clip(T("ch"), "video", ch!, "Characters");
            cc["audio"]!["mute"] = true;
            clips.Add(cc);
        }
        else
        {
            tracks.Add(Track(T("pic"), "video", "video", "Picture"));
            clips.Add(picClip);
        }
        foreach (var (m, role) in stems)
        {
            var tid = T(role + stems.IndexOf((m, role)));
            tracks.Add(Track(tid, "audio", role, m.Name, duck: role == "music"));
            clips.Add(Clip(tid, "audio", m, m.Name));
        }
        // subtitles as editable text (track hidden: the finished picture may show them already)
        var srt = Path.Combine(pkg, "subtitles.srt");
        if (File.Exists(srt))
        {
            var items = ParseSrt(await File.ReadAllTextAsync(srt, ct));
            if (items.Count > 0)
            {
                var st = Track(T("sub"), "video", "subtitle", "Subtitles");
                st["hidden"] = true;
                tracks.Add(st);
                foreach (var (s, e, text) in items)
                    clips.Add(SubtitleClip(T("sub"), start + s, e - s, text));
            }
        }
        var markers = new JsonArray();
        var mk = Path.Combine(pkg, "markers.txt");
        double fps = main.Fps > 0 ? main.Fps : 24;
        if (File.Exists(mk))
            foreach (var line in await File.ReadAllLinesAsync(mk, ct))
            {
                var parts = line.Split('\t');
                if (parts.Length >= 2 && long.TryParse(parts[0], out var fr))
                    markers.Add(new JsonObject { ["t"] = Math.Round(start + fr / fps, 3), ["name"] = parts[1], ["note"] = parts.Length > 2 ? parts[2] : "", ["color"] = "#f5b301" });
            }
        return new JsonObject
        {
            ["media"] = new JsonArray(media.Select(m => JsonSerializer.SerializeToNode(m.View(UrlFor))).ToArray()),
            ["tracks"] = tracks, ["clips"] = clips, ["markers"] = markers,
            ["layers"] = layers, ["stems"] = hasStems,
            ["settings"] = new JsonObject { ["width"] = main.Width, ["height"] = main.Height, ["fps"] = Math.Round(fps, 3) },
            ["note"] = layers ? "Opened with the background and the characters on their own tracks – the background can be changed."
                : "This video was made without separate layers: to change its background, make it again with \"🎬 Layers for DaVinci Resolve\" ticked (or use a colour key).",
        };
    }

    /// <summary>an improved copy of one of your videos (✨ Improve, 🩺, 🎥 depth &amp; light) as a media item</summary>
    public async Task<EditMedia> AddCopyAsync(string pid, string jobId, int n, CancellationToken ct)
    {
        if (!_jobs.TryGet(jobId, out var job)) throw new FileNotFoundException("No such video.");
        var f = EnhanceService.CopyFile(_paths.OutputDir, job.Id, n) ?? throw new FileNotFoundException("No such copy.");
        string note = "copy " + n;
        try
        {
            var meta = Path.ChangeExtension(f, ".json");
            if (File.Exists(meta) && JsonNode.Parse(await File.ReadAllTextAsync(meta, ct))?["note"] is JsonValue nv && nv.TryGetValue<string>(out var s) && s.Length > 0)
                note = s;
        }
        catch (JsonException) { }
        return await RegisterAsync(pid, f, "video", $"{job.Title} – {note}", "job", "picture", null, ct);
    }

    public static JsonObject SubtitleClip(string track, double start, double dur, string text) => new()
    {
        ["id"] = NewId("c"), ["track"] = track, ["type"] = "text", ["name"] = text.Length > 30 ? text[..30] + "…" : text,
        ["start"] = Math.Round(start, 3), ["dur"] = Math.Round(Math.Max(0.2, dur), 3),
        ["text"] = new JsonObject { ["text"] = text, ["font"] = "Nirmala UI", ["size"] = 44, ["color"] = "#ffffff", ["outline"] = 3, ["outlineColor"] = "#000000",
            ["shadow"] = 2, ["align"] = "center", ["animIn"] = "none", ["animOut"] = "none" },
        ["transform"] = new JsonObject { ["x"] = 0.5, ["y"] = 0.9, ["scale"] = 1, ["rotation"] = 0, ["opacity"] = 1 },
        ["keyframes"] = new JsonObject(), ["fx"] = new JsonArray(),
    };

    public static List<(double Start, double End, string Text)> ParseSrt(string srt)
    {
        var list = new List<(double, double, string)>();
        foreach (var block in Regex.Split(srt.Replace("\r\n", "\n").Trim(), @"\n\s*\n"))
        {
            var lines = block.Split('\n').Select(l => l.Trim()).ToList();
            int ti = lines.FindIndex(l => l.Contains("-->", StringComparison.Ordinal));
            if (ti < 0) continue;
            var m = Regex.Match(lines[ti], @"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)");
            if (!m.Success) continue;
            double S(int g) => int.Parse(m.Groups[g].Value, CultureInfo.InvariantCulture) * 3600 + int.Parse(m.Groups[g + 1].Value, CultureInfo.InvariantCulture) * 60
                               + int.Parse(m.Groups[g + 2].Value, CultureInfo.InvariantCulture) + int.Parse(m.Groups[g + 3].Value.PadRight(3, '0')[..3], CultureInfo.InvariantCulture) / 1000.0;
            var text = string.Join("\n", lines.Skip(ti + 1).Where(l => l.Length > 0));
            if (text.Length > 0) list.Add((S(1), S(5), text));
        }
        return list;
    }

    /// <summary>a picture from the asset library (your imported places / objects, or a built-in's picture)</summary>
    public async Task<EditMedia> AddLibraryAsync(string pid, string assetId, CancellationToken ct)
    {
        var d = _lib.Get(assetId) ?? throw new FileNotFoundException("No such asset.");
        string? file = null;
        var main = _lib.Files(assetId).FirstOrDefault(f => f.Role == "main" && f.Version == d.Asset.Version)
                   ?? _lib.Files(assetId).FirstOrDefault(f => f.Role == "main");
        if (main is not null)
        {
            var p = Path.GetFullPath(Path.Combine(_lib.AssetsDir, main.Path));
            if (p.StartsWith(Path.GetFullPath(_lib.AssetsDir), StringComparison.OrdinalIgnoreCase) && File.Exists(p)) file = p;
        }
        if (file is null && d.Asset.Thumb is { } th && th.StartsWith("assetfiles/", StringComparison.Ordinal))
        {
            var rel = Uri.UnescapeDataString(th["assetfiles/".Length..].Split('?')[0]).Replace('/', Path.DirectorySeparatorChar);
            var p = Path.GetFullPath(Path.Combine(_lib.AssetsDir, rel));
            if (p.StartsWith(Path.GetFullPath(_lib.AssetsDir), StringComparison.OrdinalIgnoreCase) && File.Exists(p)) file = p;
        }
        if (file is null) throw new FileNotFoundException("This asset has no picture or sound file yet (its preview is still being drawn).");
        var kind = KindOf(file);
        if (kind == "") throw new ArgumentException("This asset cannot be placed on the timeline.");
        return await RegisterAsync(pid, file, kind, d.Asset.Name, "library", d.Asset.Type, null, ct);
    }

    // ============================================================================ tasks
    public EditTask? GetTask(string tid) => _tasks.TryGetValue(tid, out var t) ? t : null;
    public IEnumerable<EditTask> Tasks(string pid) => _tasks.Values.Where(t => t.Project == pid).OrderByDescending(t => t.Created);

    public bool Cancel(string tid)
    {
        if (!_tasks.TryGetValue(tid, out var t) || t.Status is "done" or "failed" or "cancelled") return false;
        t.Cts.Cancel();
        return true;
    }

    private EditTask StartTask(string pid, string kind, Func<EditTask, Task> work)
    {
        var t = new EditTask { Id = NewId("tk", 10), Project = pid, Kind = kind };
        _tasks[t.Id] = t;
        foreach (var old in _tasks.Values.Where(x => (DateTime.UtcNow - x.Created).TotalHours > 12).ToList()) _tasks.TryRemove(old.Id, out _);
        _ = System.Threading.Tasks.Task.Run(async () =>
        {
            try
            {
                t.Status = "running";
                await work(t);
                if (t.Status == "running") { t.Status = "done"; t.Progress = 100; }
            }
            catch (OperationCanceledException)
            {
                t.Status = "cancelled";
                t.Message = "Stopped.";
            }
            catch (Exception ex)
            {
                _log.LogWarning(ex, "Editing task {Kind} failed", kind);
                t.Status = "failed";
                t.Error = ex is ToolMissingException ? ex.Message : ex.Message.Length > 600 ? ex.Message[..600] : ex.Message;
                t.Message = "Failed.";
            }
        });
        return t;
    }

    // ============================================================================ python engine
    private IReadOnlyDictionary<string, string> PyEnv => new Dictionary<string, string>
    {
        ["PYTHONPATH"] = _paths.PyLibDir, ["PYTHONNOUSERSITE"] = "1", ["PYTHONIOENCODING"] = "utf-8",
    };

    private bool _libsOk;

    /// <summary>numpy, OpenCV, PyAV and Pillow (installed into App_Data/pylibs the first time: no Administrator rights)</summary>
    public async Task EnsureLibsAsync(CancellationToken ct)
    {
        if (_libsOk) return;
        var py = _tools.Python ?? throw new ToolMissingException("Python");
        var check = await _run.RunAsync(py, ["-c", "import numpy, cv2, av, PIL; print('ok')"], null, null, TimeSpan.FromMinutes(1), ct, PyEnv);
        if (check.ExitCode != 0)
        {
            Directory.CreateDirectory(_paths.PyLibDir);
            var missing = new List<string>();
            foreach (var (mod, pkg) in new[] { ("numpy", "numpy"), ("cv2", "opencv-python-headless"), ("av", "av"), ("PIL", "pillow") })
            {
                var c = await _run.RunAsync(py, ["-c", $"import {mod}"], null, null, TimeSpan.FromMinutes(1), ct, PyEnv);
                if (c.ExitCode != 0) missing.Add(pkg);
            }
            _log.LogInformation("Installing {Pkgs} for the editing studio", string.Join(", ", missing));
            var pip = await _run.RunAsync(py, new[] { "-m", "pip", "install", "--disable-pip-version-check", "--no-warn-script-location",
                "--target", _paths.PyLibDir }.Concat(missing).Append(StudioPaths.ProtobufPin), null, null, TimeSpan.FromMinutes(30), ct,
                new Dictionary<string, string> { ["PYTHONNOUSERSITE"] = "1" });
            check = await _run.RunAsync(py, ["-c", "import numpy, cv2, av, PIL; print('ok')"], null, null, TimeSpan.FromMinutes(1), ct, PyEnv);
            if (check.ExitCode != 0)
                throw new InvalidOperationException("The editing studio needs the Python libraries numpy, opencv-python-headless, av and pillow, and they could not be installed: "
                                                    + ToolRunner.LastLines(pip.OutputTail, 4));
        }
        _libsOk = true;
    }

    public Dictionary<string, string> Fonts()
    {
        var dir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows), "Fonts");
        var all = new (string Name, string File)[]
        {
            ("Nirmala UI", "Nirmala.ttc"), ("Vrinda", "vrinda.ttf"), ("Shonar Bangla", "shonar.ttf"), ("Mangal", "mangal.ttf"),
            ("Kokila", "kokila.ttf"), ("Aparajita", "aparaj.ttf"), ("Utsaah", "utsaah.ttf"),
            ("Arial", "arial.ttf"), ("Arial Bold", "arialbd.ttf"), ("Segoe UI", "segoeui.ttf"), ("Segoe UI Bold", "segoeuib.ttf"),
            ("Georgia", "georgia.ttf"), ("Times New Roman", "times.ttf"), ("Verdana", "verdana.ttf"), ("Tahoma", "tahoma.ttf"),
            ("Trebuchet MS", "trebuc.ttf"), ("Calibri", "calibri.ttf"), ("Cambria", "cambria.ttc"), ("Impact", "impact.ttf"),
            ("Comic Sans MS", "comic.ttf"), ("Bahnschrift", "bahnschrift.ttf"), ("Gabriola", "Gabriola.ttf"), ("Segoe Print", "segoepr.ttf"),
            ("Segoe Script", "segoesc.ttf"), ("Consolas", "consola.ttf"),
        };
        var d = new Dictionary<string, string>();
        foreach (var (n, f) in all)
        {
            var p = Path.Combine(dir, f);
            if (File.Exists(p)) d[n] = p;
        }
        return d;
    }

    /// <summary>what the engine reads: the project plus the real files of the media it names</summary>
    public JsonObject Spec(string pid, JsonObject project)
    {
        var media = new JsonObject();
        foreach (var m in Media(pid))
        {
            if (!File.Exists(m.File)) continue;
            media[m.Id] = new JsonObject
            {
                ["file"] = m.File, ["proxy"] = m.Proxy is not null && File.Exists(m.Proxy) ? m.Proxy : null,
                ["kind"] = m.Kind, ["alpha"] = m.Alpha, ["duration"] = m.Duration, ["width"] = m.Width, ["height"] = m.Height,
                ["fps"] = m.Fps, ["hasAudio"] = m.HasAudio,
            };
        }
        Directory.CreateDirectory(CacheDir(pid));
        return new JsonObject
        {
            ["project"] = project.DeepClone(), ["media"] = media, ["ffmpeg"] = _tools.Ffmpeg, ["cache"] = CacheDir(pid), ["gpuCache"] = Root, ["matteDir"] = MattesDir(pid),
            ["fonts"] = new JsonObject(Fonts().Select(kv => KeyValuePair.Create(kv.Key, (JsonNode?)JsonValue.Create(kv.Value)))),
        };
    }

    private Process? _engine;
    private int _reqId;

    private async Task<Process> EngineAsync(CancellationToken ct)
    {
        if (_engine is { HasExited: false }) return _engine;
        await EnsureLibsAsync(ct);
        var psi = new ProcessStartInfo
        {
            FileName = _tools.Python ?? throw new ToolMissingException("Python"),
            UseShellExecute = false, RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true,
            CreateNoWindow = true, StandardOutputEncoding = Utf8, StandardErrorEncoding = Utf8, StandardInputEncoding = Utf8,
            WorkingDirectory = Path.GetDirectoryName(Engine)!,
        };
        psi.ArgumentList.Add("-u");
        psi.ArgumentList.Add(Engine);
        psi.ArgumentList.Add("serve");
        foreach (var kv in PyEnv) psi.Environment[kv.Key] = kv.Value;
        psi.Environment["PYTHONUTF8"] = "1";
        var p = Process.Start(psi) ?? throw new InvalidOperationException("The editing engine could not be started.");
        p.ErrorDataReceived += (_, e) => { if (!string.IsNullOrWhiteSpace(e.Data)) _log.LogDebug("studio engine: {Line}", e.Data); };
        p.BeginErrorReadLine();
        _engine = p;
        return p;
    }

    public void StopEngine()
    {
        try
        {
            if (_engine is { HasExited: false })
            {
                _engine.Kill(true);
                _engine.WaitForExit(3000);
            }
        }
        catch (Exception) { /* gone */ }
        _engine = null;
    }

    /// <summary>one picture of the timeline at time t (the preview monitor): "edited" or "original"</summary>
    public async Task<byte[]> StillAsync(string pid, JsonObject project, double t, int w, string mode, CancellationToken ct)
    {
        await _engineGate.WaitAsync(ct);
        try
        {
            for (int attempt = 0; attempt < 2; attempt++)
            {
                var p = await EngineAsync(ct);
                var specPath = Path.Combine(CacheDir(pid), "still-spec.json");
                Directory.CreateDirectory(CacheDir(pid));
                await File.WriteAllTextAsync(specPath, Spec(pid, project).ToJsonString(), Utf8, ct);
                var outFile = Path.Combine(CacheDir(pid), $"still-{Guid.NewGuid():N}.jpg");
                var id = Interlocked.Increment(ref _reqId);
                var req = new JsonObject { ["id"] = id, ["cmd"] = "still", ["spec"] = specPath, ["t"] = t, ["w"] = Math.Clamp(w, 64, 3840),
                    ["mode"] = mode == "original" ? "original" : "edited", ["out"] = outFile };
                try
                {
                    await p.StandardInput.WriteLineAsync(req.ToJsonString().AsMemory(), ct);
                    await p.StandardInput.FlushAsync(ct);
                    using var cts = CancellationTokenSource.CreateLinkedTokenSource(ct);
                    cts.CancelAfter(TimeSpan.FromSeconds(attempt == 0 ? 120 : 180));
                    while (true)
                    {
                        var line = await p.StandardOutput.ReadLineAsync(cts.Token) ?? throw new IOException("The editing engine stopped.");
                        JsonNode? reply;
                        try { reply = JsonNode.Parse(line); } catch (JsonException) { continue; }
                        if ((int?)reply?["id"] != id) continue;
                        if ((bool?)reply?["ok"] != true) throw new InvalidOperationException((string?)reply?["error"] ?? "The picture could not be made.");
                        var bytes = await File.ReadAllBytesAsync(outFile, ct);
                        File.Delete(outFile);
                        return bytes;
                    }
                }
                catch (Exception ex) when (ex is IOException or OperationCanceledException && !ct.IsCancellationRequested)
                {
                    _log.LogWarning(ex, "Editing engine restarted");
                    StopEngine();
                    if (attempt == 1) throw new InvalidOperationException("The preview engine did not answer.");
                }
            }
            throw new InvalidOperationException("The preview engine did not answer.");
        }
        finally
        {
            _engineGate.Release();
        }
    }

    // ============================================================================ render / export
    /// <param name="Loudness">LUFS for the master (e.g. −14 YouTube, −16 podcast, −23 broadcast); null = the project's own</param>
    /// <param name="Frame">another shape for social media: shorts / shorts-fill (9:16), square / square-fill (1:1)</param>
    /// <param name="Profile">the 📤 Deliver profile's name (for the file name / message)</param>
    /// <param name="Encoder">⚡ auto (the graphics card when one works, else the processor) / gpu / cpu</param>
    public sealed record RenderOptions(string? Mode, int? Short, double? Fps, string? Codec, string? Quality, string? Name,
        double? Loudness = null, string? Frame = null, string? Profile = null, string? Encoder = null);

    /// <summary>the same graphics-card encoder settings as gpu_args in studio_engine.py (for the reshaping step)</summary>
    public static string[] GpuArgs(string name, int crf)
    {
        string N(int v) => v.ToString(CultureInfo.InvariantCulture);
        if (name.EndsWith("_nvenc", StringComparison.Ordinal))
            return ["-c:v", name, "-preset", "p5", "-tune", "hq", "-rc", "vbr", "-cq", N(crf + 2), "-b:v", "0", "-pix_fmt", "yuv420p"];
        if (name.EndsWith("_amf", StringComparison.Ordinal))
            return ["-c:v", name, "-usage", "transcoding", "-quality", "quality", "-rc", "cqp", "-qp_i", N(crf + 3), "-qp_p", N(crf + 5), "-qp_b", N(crf + 7), "-pix_fmt", "yuv420p"];
        if (name.EndsWith("_qsv", StringComparison.Ordinal))
            return ["-c:v", name, "-preset", "medium", "-global_quality", N(crf + 3), "-pix_fmt", "nv12"];
        throw new ArgumentException("not a graphics-card encoder: " + name);
    }

    private JsonObject? _gpuInfo;

    /// <summary>⚡ which graphics-card encoders work on this PC: {"h264": [encoder, maker] | null, "h265": …} (found once, remembered)</summary>
    public async Task<JsonObject> GpuInfoAsync(bool fresh, CancellationToken ct)
    {
        if (_gpuInfo is not null && !fresh) return _gpuInfo;
        await EnsureLibsAsync(ct);
        var args = new List<string> { "-u", Engine, "gpu", _tools.Ffmpeg ?? "ffmpeg", Root };
        if (fresh) args.Add("--fresh");
        var r = await _run.RunAsync(_tools.Python!, args, Root, null, TimeSpan.FromMinutes(3), ct, PyEnv);
        var line = r.OutputTail.Split('\n').Select(l => l.Trim()).LastOrDefault(l => l.StartsWith('{'));
        _gpuInfo = (line is null ? null : JsonNode.Parse(line) as JsonObject) ?? new JsonObject { ["h264"] = null, ["h265"] = null };
        return _gpuInfo;
    }

    public static (int W, int H) OutputSize(int pw, int ph, int shortSide)
    {
        shortSide = Math.Clamp(shortSide, 144, 4320);
        int w, h;
        if (pw >= ph) { h = shortSide; w = (int)Math.Round(shortSide * (double)pw / ph); }
        else { w = shortSide; h = (int)Math.Round(shortSide * (double)ph / pw); }
        return (w / 2 * 2, h / 2 * 2);
    }

    /// <summary>"preview": a small quick video to play in the monitor; "export": the finished video (720p … 4K,
    /// 24 … 60 fps, H.264 / H.265 / ProRes / DNxHR). One render runs at a time, the others wait their turn.</summary>
    public EditTask Render(string pid, JsonObject project, RenderOptions o)
    {
        bool preview = o.Mode != "export";
        var pw = (int)Num(project["settings"], "width", 1920);
        var ph = (int)Num(project["settings"], "height", 1080);
        // never bigger than the project: a larger file would only be the same picture enlarged
        int projShort = Math.Min(pw, ph);
        int wantShort = o.Short is > 0 ? o.Short.Value : projShort;
        bool capped = !preview && wantShort > projShort;
        var (w, h) = OutputSize(pw, ph, preview ? Math.Min(360, projShort) : Math.Min(wantShort, projShort));
        // another shape (Shorts / square) only when the project is not already that shape
        string? frame = preview ? null : o.Frame switch
        {
            "shorts" or "shorts-fill" when pw * 16 != ph * 9 => o.Frame,
            "square" or "square-fill" when pw != ph => o.Frame,
            _ => null,
        };
        if (o.Loudness is { } lufs && !preview)
        {
            project = (JsonObject)project.DeepClone();
            var master = project["master"] as JsonObject ?? new JsonObject();
            master["normalize"] = true;
            master["loudness"] = Math.Clamp(lufs, -31, -9);
            project["master"] = master;
        }
        double fps = o.Fps is 24 or 25 or 30 or 50 or 60 ? o.Fps.Value : Num(project["settings"], "fps", 30);
        var codec = o.Codec is "h265" or "prores" or "dnxhr" ? o.Codec : "h264";
        int crf = o.Quality switch { "small" => 26, "standard" => 22, _ => 18 };
        if (preview) { codec = "h264"; crf = 28; }
        var total = Duration(project);
        if (total <= 0) throw new ArgumentException("The timeline is empty – add a clip first.");
        return StartTask(pid, preview ? "preview" : "export", async t =>
        {
            t.Message = "Waiting for the renderer…";
            await _renderGate.WaitAsync(t.Cts.Token);
            try
            {
                await EnsureLibsAsync(t.Cts.Token);
                Directory.CreateDirectory(RendersDir(pid));
                var stamp = DateTime.Now.ToString("yyyyMMdd-HHmmss", CultureInfo.InvariantCulture);
                var baseName = Regex.Replace(o.Name ?? (string?)project["name"] ?? "edit", @"[^\w\-]+", "_").Trim('_');
                if (baseName.Length == 0) baseName = "edit";
                if (baseName.Length > 40) baseName = baseName[..40];
                var ext = codec is "prores" or "dnxhr" ? ".mov" : ".mp4";
                var shapeTag = frame is null ? $"{h}p" : frame.StartsWith("shorts", StringComparison.Ordinal) ? "9x16" : "1x1";
                var outFile = preview ? Path.Combine(CacheDir(pid), "preview.mp4") : Path.Combine(RendersDir(pid), $"{baseName}_{shapeTag}_{stamp}{ext}");
                var work = preview ? CacheDir(pid) : RendersDir(pid);
                var specPath = Path.Combine(work, preview ? "preview-spec.json" : $"spec_{stamp}.json");
                await File.WriteAllTextAsync(specPath, Spec(pid, project).ToJsonString(), Utf8, t.Cts.Token);
                var tmpOut = Path.Combine(work, Path.GetFileNameWithoutExtension(outFile) + ".part" + ext);
                var args = new List<string> { "-u", Engine, "render", specPath, tmpOut, "--w", w.ToString(CultureInfo.InvariantCulture), "--h", h.ToString(CultureInfo.InvariantCulture),
                    "--fps", fps.ToString(CultureInfo.InvariantCulture), "--crf", crf.ToString(CultureInfo.InvariantCulture), "--codec", codec };
                if (preview) args.Add("--preview");
                // ⚡ the finished video is encoded on the graphics card when one works (the small preview stays on the processor)
                var encMode = preview ? "cpu" : o.Encoder is "gpu" or "cpu" ? o.Encoder : "auto";
                args.AddRange(["--encoder", encMode]);
                string encKind = "cpu", encName = "", encVendor = "";
                t.Message = preview ? "Making the preview video…" : $"Rendering {w}×{h} at {fps:0.##} fps ({codec.ToUpperInvariant()})…";
                var r = await _run.RunAsync(_tools.Python!, args, work, line =>
                {
                    var em = Regex.Match(line, @"^ENCODER (gpu|cpu-fallback|cpu)\s*(\S*)\s*(.*)$");
                    if (em.Success)
                    {
                        encKind = em.Groups[1].Value;
                        if (encKind != "cpu") { encName = em.Groups[2].Value; encVendor = em.Groups[3].Value.Trim(); }
                        if (encKind == "cpu-fallback") t.Message = "The graphics card could not encode – making it on the processor…";
                        return;
                    }
                    var m = Regex.Match(line, @"^PROGRESS (\d+) (\d+) ([\d.]+)");
                    if (m.Success)
                    {
                        int a = int.Parse(m.Groups[1].Value, CultureInfo.InvariantCulture), b = Math.Max(1, int.Parse(m.Groups[2].Value, CultureInfo.InvariantCulture));
                        double sec = double.Parse(m.Groups[3].Value, CultureInfo.InvariantCulture);
                        t.Progress = Math.Min(99, 3 + 96 * a / b);
                        t.SecondsLeft = a > 0 ? Math.Round(sec / a * (b - a)) : null;
                        t.Message = $"{a} / {b} frames";
                    }
                    else if (line.StartsWith("PHASE audio", StringComparison.Ordinal)) t.Message = "Mixing the sound…";
                }, TimeSpan.FromHours(8), t.Cts.Token, PyEnv);
                if (r.ExitCode != 0 || !File.Exists(tmpOut))
                {
                    if (File.Exists(tmpOut)) File.Delete(tmpOut);
                    throw new InvalidOperationException("The render failed: " + ToolRunner.LastLines(r.OutputTail, 5));
                }
                int ow = w, oh = h;
                if (frame is not null)
                {
                    // 9:16 / 1:1 for social media: the whole picture over a blurred copy, or filled (sides cut) –
                    // the picture is made smaller when needed, never bigger
                    t.Message = "Reshaping for " + (frame.StartsWith("shorts", StringComparison.Ordinal) ? "Shorts / Reels (9:16)…" : "a square post (1:1)…");
                    var (fw, fh) = frame.StartsWith("shorts", StringComparison.Ordinal) ? (1080, 1920) : (1080, 1080);
                    var vf = frame.EndsWith("-fill", StringComparison.Ordinal)
                        ? EnhanceService.Fill(fw == fh ? 1 : 9, fw == fh ? 1 : 16, fw)
                        : EnhanceService.Fit(fw, fh);
                    var shaped = Path.Combine(work, Path.GetFileNameWithoutExtension(outFile) + ".shape" + ext);
                    var enc = encKind == "gpu" && encName.Length > 0 ? [.. GpuArgs(encName, crf), .. (codec == "h265" ? new[] { "-tag:v", "hvc1" } : [])] : codec switch
                    {
                        "prores" => new[] { "-c:v", "prores_ks", "-profile:v", "3", "-pix_fmt", "yuv422p10le" },
                        "dnxhr" => new[] { "-c:v", "dnxhd", "-profile:v", "dnxhr_hq", "-pix_fmt", "yuv422p" },
                        "h265" => new[] { "-c:v", "libx265", "-preset", "medium", "-crf", (crf + 2).ToString(CultureInfo.InvariantCulture), "-pix_fmt", "yuv420p", "-tag:v", "hvc1" },
                        _ => new[] { "-c:v", "libx264", "-preset", "medium", "-crf", crf.ToString(CultureInfo.InvariantCulture), "-pix_fmt", "yuv420p" },
                    };
                    var sr = await _run.RunAsync(_tools.Ffmpeg!, new[] { "-hide_banner", "-loglevel", "error", "-y", "-i", tmpOut, "-vf", vf }.Concat(enc)
                        .Concat(["-c:a", "copy", shaped]), work, null, TimeSpan.FromHours(2), t.Cts.Token);
                    File.Delete(tmpOut);
                    if (sr.ExitCode != 0 || !File.Exists(shaped)) throw new InvalidOperationException("Reshaping failed: " + ToolRunner.LastLines(sr.OutputTail, 3));
                    tmpOut = shaped;
                    var pr = await ProbeAsync(shaped, t.Cts.Token);
                    (ow, oh) = (pr.Width, pr.Height);
                }
                File.Move(tmpOut, outFile, true);
                if (!preview) File.Delete(specPath);
                var url = UrlFor(outFile) + "?v=" + DateTime.UtcNow.Ticks;
                var encoder = new { kind = encKind, name = encName, vendor = encVendor };
                t.Result = new { url, file = Path.GetFileName(outFile), width = ow, height = oh, fps, codec, bytes = new FileInfo(outFile).Length,
                    playable = ext == ".mp4", capped, profile = o.Profile, encoder };
                var encNote = encKind switch
                {
                    "gpu" => $" Encoded on the graphics card ({encVendor}).",
                    "cpu-fallback" => " The graphics card could not encode it, so it was made on the processor.",
                    _ => "",
                };
                t.Message = preview ? "Preview ready."
                    : (frame is not null ? $"Exported as {ow}×{oh}; the picture inside keeps the project's sharpness ({w}×{h} – never enlarged)."
                    : capped ? $"Exported at the project's size ({w}×{h}) – a bigger size would only enlarge the same picture." : "Exported.") + encNote;
                t.SecondsLeft = 0;
                if (!preview) _ = System.Threading.Tasks.Task.Run(() => ThumbAsync(pid, outFile));
            }
            finally
            {
                _renderGate.Release();
            }
        });
    }

    private async Task ThumbAsync(string pid, string video)
    {
        try
        {
            await _run.RunAsync(_tools.Ffmpeg!, ["-hide_banner", "-loglevel", "error", "-y", "-ss", "1", "-i", video, "-frames:v", "1", "-vf", "scale=320:-2",
                Path.Combine(Dir(pid), "thumb.jpg")], Dir(pid), null, TimeSpan.FromMinutes(1), CancellationToken.None);
        }
        catch (Exception) { /* only a thumbnail */ }
    }

    public List<object> Renders(string pid) =>
        !Directory.Exists(RendersDir(pid)) ? []
            : Directory.EnumerateFiles(RendersDir(pid)).Where(f => f.EndsWith(".mp4", StringComparison.OrdinalIgnoreCase) || f.EndsWith(".mov", StringComparison.OrdinalIgnoreCase))
                .Where(f => !Path.GetFileName(f).Contains(".part", StringComparison.Ordinal))
                .OrderByDescending(File.GetLastWriteTimeUtc)
                .Select(f => (object)new { file = Path.GetFileName(f), url = UrlFor(f), bytes = new FileInfo(f).Length, created = File.GetLastWriteTimeUtc(f) }).ToList();

    public bool DeleteRender(string pid, string file)
    {
        if (!Exists(pid) || file.Contains("..", StringComparison.Ordinal) || file.IndexOfAny(['/', '\\']) >= 0) return false;
        var f = Path.Combine(RendersDir(pid), file);
        if (!File.Exists(f)) return false;
        File.Delete(f);
        return true;
    }

    // ============================================================================ media tools
    // ---------------------------------------------------------------------------- 🪄 AI background removal
    /// <summary>the free models (Renderer2D/studio_matte.py): people = MediaPipe (installed with photo analysis), object /
    /// detail = U²-Net small / ISNet (onnxruntime, the model downloaded once into App_Data/matting-models)</summary>
    public static readonly string[] MatteModels = ["people", "object", "detail", "both"];

    [GeneratedRegex("^mt_m[0-9a-f]{8}_(people|object|detail|both)_[0-9a-f]{8}$")] private static partial Regex MatteKeyRx();
    public static bool IsMatteKey(string key) => MatteKeyRx().IsMatch(key ?? "");

    private async Task EnsureMattingAsync(string model, EditTask t)
    {
        await EnsureLibsAsync(t.Cts.Token);
        if (model is "people" or "both")
        {
            await _photo.EnsureMediaPipeAsync(s => t.Message = s, t.Cts.Token);
            if (!_photo.MediaPipeInstalled) throw new InvalidOperationException("MediaPipe (the free people model) could not be installed – check the internet connection and try again, or choose “Main object”.");
        }
        if (model is "object" or "detail" or "both")
        {
            var py = _tools.Python!;
            var ok = await _run.RunAsync(py, ["-c", "import onnxruntime"], null, null, TimeSpan.FromMinutes(1), t.Cts.Token, PyEnv);
            if (ok.ExitCode != 0)
            {
                t.Message = "One-time install of the model runner (onnxruntime, about 15 MB)…";
                Directory.CreateDirectory(_paths.PyLibDir);
                var pip = await _run.RunAsync(py, ["-m", "pip", "install", "--disable-pip-version-check", "--no-warn-script-location", "--target", _paths.PyLibDir, "onnxruntime", StudioPaths.ProtobufPin],
                    null, null, TimeSpan.FromMinutes(20), t.Cts.Token, new Dictionary<string, string> { ["PYTHONNOUSERSITE"] = "1" });
                ok = await _run.RunAsync(py, ["-c", "import onnxruntime"], null, null, TimeSpan.FromMinutes(1), t.Cts.Token, PyEnv);
                if (ok.ExitCode != 0) throw new InvalidOperationException("The model runner (onnxruntime) could not be installed: " + ToolRunner.LastLines(pip.OutputTail, 3));
            }
        }
    }

    private static void ModelProgress(EditTask t, string line, string what)
    {
        var d = Regex.Match(line, @"^DOWNLOAD (\d+) (\d+)");
        if (d.Success)
        {
            double a = double.Parse(d.Groups[1].Value, CultureInfo.InvariantCulture), b = Math.Max(1, double.Parse(d.Groups[2].Value, CultureInfo.InvariantCulture));
            t.Message = $"One-time download of the free model: {a / 1048576:0} of {b / 1048576:0} MB…";
            t.Progress = (int)Math.Min(20, 20 * a / b);
            return;
        }
        var m = Regex.Match(line, @"^PROGRESS (\d+) (\d+) ([\d.]+)");
        if (m.Success)
        {
            int a = int.Parse(m.Groups[1].Value, CultureInfo.InvariantCulture), b = Math.Max(1, int.Parse(m.Groups[2].Value, CultureInfo.InvariantCulture));
            double sec = double.Parse(m.Groups[3].Value, CultureInfo.InvariantCulture);
            t.Progress = Math.Min(99, 20 + 79 * a / b);
            t.SecondsLeft = a > 0 ? Math.Round(sec / a * (b - a)) : null;
            t.Message = $"{what}: frame {a} of {b}";
        }
    }

    /// <summary>🪄 the AI cut-out of a video from t0 to t1 (seconds of the file): made once, kept in mattes/ (small lossless
    /// grey video); a clip shows it through clip.matte = {key, model, hard, grow, soft, invert, on}</summary>
    public EditTask MakeMatte(string pid, string mid, double t0, double t1, string model)
    {
        var m = Media(pid).FirstOrDefault(v => v.Id == mid) ?? throw new FileNotFoundException("No such media.");
        if (m.Kind != "video") throw new ArgumentException("This is for videos – for a picture use “Remove picture background”.");
        if (!MatteModels.Contains(model)) throw new ArgumentException("Unknown model.");
        t0 = Math.Max(0, t0);
        var end = m.Duration > 0 ? m.Duration : t1;
        t1 = Math.Clamp(t1, t0 + 0.05, Math.Max(t0 + 0.05, end));
        if (t1 - t0 > 1800) throw new ArgumentException("At most 30 minutes at a time – split the clip and cut out each part.");
        var hash = Convert.ToHexString(System.Security.Cryptography.SHA1.HashData(Encoding.UTF8.GetBytes(
            $"{m.File}|{(File.Exists(m.File) ? new FileInfo(m.File).Length : 0)}|{t0:0.###}|{t1:0.###}|{model}")))[..8].ToLowerInvariant();
        var key = $"mt_{mid}_{model}_{hash}";
        return StartTask(pid, "matte", async t =>
        {
            Directory.CreateDirectory(MattesDir(pid));
            var outFile = Path.Combine(MattesDir(pid), key + ".mkv");
            if (File.Exists(outFile) && File.Exists(outFile + ".json"))
            {
                t.Result = new { key, model, t0, t1, info = JsonNode.Parse(await File.ReadAllTextAsync(outFile + ".json", t.Cts.Token)), reused = true };
                t.Message = "Done (it was made before).";
                return;
            }
            await EnsureMattingAsync(model, t);
            t.Message = "Starting the cut-out…";
            var spec = Path.Combine(CacheDir(pid), $"matte-{t.Id}.json");
            Directory.CreateDirectory(CacheDir(pid));
            await File.WriteAllTextAsync(spec, Spec(pid, new JsonObject()).ToJsonString(), Utf8, t.Cts.Token);
            string F(double v) => v.ToString("0.#####", CultureInfo.InvariantCulture);
            try
            {
                var r = await _run.RunAsync(_tools.Python!, ["-u", Engine, "matte", spec, mid, F(t0), F(t1), model, outFile, _paths.MattingModels],
                    MattesDir(pid), line => ModelProgress(t, line, "Cutting out"), TimeSpan.FromHours(6), t.Cts.Token, PyEnv);
                if (r.ExitCode != 0 || !File.Exists(outFile) || !File.Exists(outFile + ".json"))
                    throw new InvalidOperationException("The cut-out failed: " + ToolRunner.LastLines(r.OutputTail, 3));
            }
            finally
            {
                File.Delete(spec);
                foreach (var f in new[] { outFile + ".part.mkv" }) if (File.Exists(f)) File.Delete(f);
            }
            t.Result = new { key, model, t0, t1, info = JsonNode.Parse(await File.ReadAllTextAsync(outFile + ".json", t.Cts.Token)), reused = false };
            t.Message = "Done – the background is see-through now.";
        });
    }

    /// <summary>the cut-outs a project has: key → {t0, frames, fps, model}</summary>
    public JsonObject Mattes(string pid)
    {
        var o = new JsonObject();
        if (!Directory.Exists(MattesDir(pid))) return o;
        foreach (var j in Directory.EnumerateFiles(MattesDir(pid), "mt_*.mkv.json"))
        {
            var key = Path.GetFileName(j)[..^".mkv.json".Length];
            if (!IsMatteKey(key) || !File.Exists(Path.Combine(MattesDir(pid), key + ".mkv"))) continue;
            try { o[key] = JsonNode.Parse(File.ReadAllText(j)); } catch (JsonException) { }
        }
        return o;
    }

    /// <summary>✂ cuts the background out of a picture → a new see-through picture (the original stays). model null =
    /// the plain-colour / GrabCut way; people / object / detail / both = 🪄 the AI models</summary>
    public EditTask RemoveBackground(string pid, string mid, string? model = null)
    {
        var m = Media(pid).FirstOrDefault(x => x.Id == mid) ?? throw new FileNotFoundException("No such media.");
        if (m.Kind != "image") throw new ArgumentException("This makes a see-through copy of a picture. For a video clip use 🪄 “Cut out with AI” in the Background tab.");
        if (model is not null && !MatteModels.Contains(model)) throw new ArgumentException("Unknown model.");
        return StartTask(pid, "removebg", async t =>
        {
            if (model is null) await EnsureLibsAsync(t.Cts.Token); else await EnsureMattingAsync(model, t);
            t.Message = "Finding the subject…";
            var id = NewId("m");
            var outFile = Path.Combine(Dir(pid), "media", id + ".png");
            Directory.CreateDirectory(Path.GetDirectoryName(outFile)!);
            var args = new List<string> { "-u", Engine, "removebg", m.File, outFile };
            if (model is not null) args.AddRange(["--model", model, "--models", _paths.MattingModels]);
            var r = await _run.RunAsync(_tools.Python!, args, Dir(pid), line => ModelProgress(t, line, "Cutting out"), TimeSpan.FromMinutes(15), t.Cts.Token, PyEnv);
            if (r.ExitCode != 0 || !File.Exists(outFile)) throw new InvalidOperationException("The background could not be removed: " + ToolRunner.LastLines(r.OutputTail, 3));
            var info = Regex.Match(r.OutputTail, @"\{.*""method"".*\}");
            var nm = await RegisterAsync(pid, outFile, "image", m.Name + " (cut out)", "cutout", m.Role, id, t.Cts.Token);
            t.Result = new { media = nm.View(UrlFor), detail = info.Success ? JsonNode.Parse(info.Value) : null };
            t.Message = "Done – added as a new picture.";
        });
    }

    /// <summary>🎯 follows a thing you boxed in a video clip; the path becomes keyframes in the browser</summary>
    public EditTask TrackMotion(string pid, string mid, double t0, double t1, double x, double y, double w, double h)
    {
        var m = Media(pid).FirstOrDefault(v => v.Id == mid) ?? throw new FileNotFoundException("No such media.");
        if (m.Kind != "video") throw new ArgumentException("Tracking needs a video.");
        t0 = Math.Max(0, t0);
        t1 = Math.Clamp(t1, t0 + 0.1, Math.Max(t0 + 0.1, m.Duration));
        if (t1 - t0 > 120) t1 = t0 + 120;
        return StartTask(pid, "track", async t =>
        {
            await EnsureLibsAsync(t.Cts.Token);
            t.Message = "Following…";
            var spec = Path.Combine(CacheDir(pid), $"track-{t.Id}.json");
            var outFile = Path.Combine(CacheDir(pid), $"track-{t.Id}.out.json");
            Directory.CreateDirectory(CacheDir(pid));
            await File.WriteAllTextAsync(spec, Spec(pid, new JsonObject()).ToJsonString(), Utf8, t.Cts.Token);
            string F(double v) => v.ToString("0.#####", CultureInfo.InvariantCulture);
            var r = await _run.RunAsync(_tools.Python!, ["-u", Engine, "track", spec, mid, F(t0), F(t1), F(x), F(y), F(w), F(h), outFile],
                CacheDir(pid), null, TimeSpan.FromMinutes(20), t.Cts.Token, PyEnv);
            if (r.ExitCode != 0 || !File.Exists(outFile)) throw new InvalidOperationException("Tracking failed: " + ToolRunner.LastLines(r.OutputTail, 3));
            t.Result = JsonNode.Parse(await File.ReadAllTextAsync(outFile, t.Cts.Token));
            File.Delete(spec);
            File.Delete(outFile);
            t.Message = "Done.";
        });
    }

    /// <summary>
    /// 🧍 one of your characters (or a built-in person / animal) drawn by the 2D story renderer, doing an action, on a
    /// see-through background → a video with alpha, cut to the character, ready to place in any scene.
    /// </summary>
    public EditTask DrawCharacter(string pid, string? characterId, string? body, string action, double seconds, bool talk, string? style)
    {
        var project = Load(pid) ?? throw new FileNotFoundException("No such project.");
        CharacterProfile prof;
        if (!string.IsNullOrWhiteSpace(characterId))
            prof = _characters.Get(characterId) ?? throw new FileNotFoundException("No such character.");
        else
        {
            var b = string.IsNullOrWhiteSpace(body) ? "man" : body.Trim().ToLowerInvariant();
            if (!Catalog.IsBase(b)) throw new ArgumentException("Unknown body type: " + b);
            var label = Catalog.PeopleBases.Concat(Catalog.AnimalBases).Concat(Catalog.BirdBases).First(o => o.Id == b).Label;
            prof = new CharacterProfile { Id = "actor", Name = Regex.Replace(label, @"\s*\(.*\)$", ""), Base = b };
        }
        if (!Catalog.Actions.Any(a => a.Id == action)) action = "idle";
        seconds = Math.Clamp(seconds, 1, 30);
        var st = Renderer2DService.Is2D(style) ? style! : Renderer2DService.StyleId;
        int pw = (int)Num(project["settings"], "width", 1920), ph = (int)Num(project["settings"], "height", 1080);
        double fps = Num(project["settings"], "fps", 30);
        // drawn at the project's size (at most 1920 wide) so it needs no scaling
        double k = Math.Min(1.0, 1920.0 / Math.Max(pw, ph));
        int w = (int)(pw * k) / 2 * 2, h = (int)(ph * k) / 2 * 2;
        return StartTask(pid, "character", async t =>
        {
            await EnsureLibsAsync(t.Cts.Token);
            var work = Path.Combine(CacheDir(pid), "char-" + t.Id);
            Directory.CreateDirectory(work);
            try
            {
                var c = CharacterStore.Sanitize(prof);
                c.Id = "actor";
                // outdoors: only the soft shadow on the ground is drawn (a plain background is treated as a wall, and
                // the cast shadow on that wall would come along as a grey smear)
                var scene = new Scene { Background = "sky", Time = "day", Start = 0, End = seconds, SpeechStart = 0, SpeechEnd = seconds };
                scene.Cast.Add(new CastMember { Id = "actor", Action = action });
                string? cues = null;
                if (talk)
                {
                    scene.Lines.Add(new Line { SpeakerId = "actor", SpeakerName = c.Name, Text = "…", Start = 0.25, End = Math.Max(0.5, seconds - 0.25) });
                    // mouth shapes changing like speech (no sound needed): ~10 per second with short pauses
                    var arr = new JsonArray();
                    var rnd = new Random(7);
                    string[] shapes = ["B", "C", "D", "E", "C", "F", "B", "D"];
                    for (double s = 0.25; s < seconds - 0.25; s += 0.09)
                        arr.Add(new JsonObject { ["start"] = Math.Round(s, 3), ["value"] = rnd.NextDouble() < 0.12 ? "X" : shapes[rnd.Next(shapes.Length)] });
                    arr.Add(new JsonObject { ["start"] = Math.Round(seconds - 0.25, 3), ["value"] = "X" });
                    cues = Path.Combine(work, "cues.json");
                    await File.WriteAllTextAsync(cues, new JsonObject { ["mouthCues"] = arr }.ToJsonString(), Utf8, t.Cts.Token);
                }
                var story = new StoryPlan(new() { scene }, new() { ["actor"] = c }, new());
                var req = new VideoRequest { Style = st, Aspect = pw >= ph ? "landscape" : "portrait", Layers = true };
                int total = Math.Max(2, (int)Math.Ceiling(seconds * fps));
                var framesDir = Path.Combine(work, "frames");
                var plan = VideoPipeline.BlenderPlan(_characters, story, req, (int)Math.Round(fps), w, h, total, 16, 12, null, cues, framesDir, null, "video", layers: true);
                var planPath = Path.Combine(work, "plan.json");
                await File.WriteAllTextAsync(planPath, JsonSerializer.Serialize(plan), Utf8, t.Cts.Token);
                var job = new VideoJob { Id = "edit-char", Title = c.Name, Request = req };
                t.Message = $"Drawing {c.Name} ({action})…";
                var watch = System.Threading.Tasks.Task.Run(async () =>
                {
                    while (!t.Cts.IsCancellationRequested && t.Status == "running")
                    {
                        t.Progress = Math.Min(90, job.Progress);
                        await System.Threading.Tasks.Task.Delay(500);
                    }
                });
                await _r2d.RenderAsync(planPath, framesDir, total, job, 0, 90, t.Cts.Token);
                // cut to the character (all frames together) so it can be placed and scaled like any object
                t.Message = "Cutting out…";
                var r = await _run.RunAsync(_tools.Python!, ["-u", Engine, "alphabox", framesDir], work, null, TimeSpan.FromMinutes(5), t.Cts.Token, PyEnv);
                var box = Regex.Match(r.OutputTail, @"BOX (\d+) (\d+) (\d+) (\d+)");
                if (!box.Success) throw new InvalidOperationException("Nothing was drawn: " + ToolRunner.LastLines(r.OutputTail, 3));
                int bx = int.Parse(box.Groups[1].Value, CultureInfo.InvariantCulture), by = int.Parse(box.Groups[2].Value, CultureInfo.InvariantCulture);
                int bw = int.Parse(box.Groups[3].Value, CultureInfo.InvariantCulture), bh = int.Parse(box.Groups[4].Value, CultureInfo.InvariantCulture);
                var id = NewId("m");
                var outFile = Path.Combine(Dir(pid), "media", id + ".mov");
                var enc = await _run.RunAsync(_tools.Ffmpeg!, ["-hide_banner", "-loglevel", "error", "-y", "-framerate", fps.ToString(CultureInfo.InvariantCulture),
                    "-i", Path.Combine(framesDir, "ch_%05d.png"), "-vf", $"crop={bw}:{bh}:{bx}:{by}", "-c:v", "prores_ks", "-profile:v", "4",
                    "-pix_fmt", "yuva444p10le", "-alpha_bits", "16", outFile], work, null, TimeSpan.FromMinutes(20), t.Cts.Token);
                if (enc.ExitCode != 0 || !File.Exists(outFile)) throw new InvalidOperationException("The character video could not be written: " + ToolRunner.LastLines(enc.OutputTail, 3));
                var actionName = Catalog.Actions.FirstOrDefault(a => a.Id == action)?.Label ?? action;
                var media = await RegisterAsync(pid, outFile, "video", $"{c.Name} – {actionName}{(talk ? " (talking)" : "")}", "character", "characters", id, t.Cts.Token);
                // where it stood in the drawing, a little smaller than drawn (a lone character is drawn big), feet in place
                const double k2 = 0.8;
                double scale = Math.Max((double)bw / w, (double)bh / h) * k2;
                double bottom = (by + bh) / (double)h;
                t.Result = new
                {
                    media = media.View(UrlFor),
                    transform = new { x = Math.Round((bx + bw / 2.0) / w, 4), y = Math.Round(bottom - (double)bh / h * k2 / 2, 4), scale = Math.Round(scale, 4) },
                };
                t.Message = "Done.";
            }
            finally
            {
                try { Directory.Delete(work, true); } catch (Exception) { /* temporary */ }
            }
        });
    }

    // ============================================================================ project safety
    private string BackupsDir(string pid) => Path.Combine(Dir(pid), "backups");

    /// <summary>
    /// 📦 the whole project in one .zip: the timeline, its version history and every file it uses – also the
    /// generated videos, voices, music and layers it only points to, so the backup works on its own (on another PC
    /// too). Exports, proxies and the preview cache are left out (they can be made again).
    /// </summary>
    public EditTask Backup(string pid)
    {
        if (!Exists(pid)) throw new FileNotFoundException("No such project.");
        return StartTask(pid, "backup", async t =>
        {
            var p = Load(pid)!;
            var media = Media(pid);
            Directory.CreateDirectory(BackupsDir(pid));
            var safe = Regex.Replace((string?)p["name"] ?? "project", @"[^\w\-]+", "_").Trim('_');
            if (safe.Length == 0) safe = "project";
            if (safe.Length > 40) safe = safe[..40];
            var file = Path.Combine(BackupsDir(pid), $"{safe}_{DateTime.Now:yyyyMMdd-HHmmss}.avsedit.zip");
            var part = file + ".part";
            var missing = new List<string>();
            long total = media.Where(m => File.Exists(m.File)).Sum(m => new FileInfo(m.File).Length), done = 0;
            try
            {
                using (var zip = new System.IO.Compression.ZipArchive(File.Create(part), System.IO.Compression.ZipArchiveMode.Create))
                {
                    void Text(string name, string text)
                    {
                        using var w = new StreamWriter(zip.CreateEntry(name).Open(), Utf8);
                        w.Write(text);
                    }
                    var packed = new List<EditMedia>();
                    foreach (var m in media)
                    {
                        t.Cts.Token.ThrowIfCancellationRequested();
                        if (!File.Exists(m.File)) { missing.Add($"{m.Id}\t{m.Name}\t{m.File}"); continue; }
                        var entry = $"media/{m.Id}{Path.GetExtension(m.File).ToLowerInvariant()}";
                        // pictures / sounds squeeze a little; videos are compressed already
                        var level = m.Kind == "video" ? System.IO.Compression.CompressionLevel.NoCompression : System.IO.Compression.CompressionLevel.Fastest;
                        await using (var src = File.OpenRead(m.File))
                        await using (var dst = zip.CreateEntry(entry, level).Open())
                            await src.CopyToAsync(dst, t.Cts.Token);
                        done += new FileInfo(m.File).Length;
                        t.Progress = (int)(95.0 * done / Math.Max(1, total));
                        t.Message = $"Packing {m.Name}…";
                        packed.Add(new EditMedia
                        {
                            Id = m.Id, Kind = m.Kind, Name = m.Name, File = entry, Duration = m.Duration, Width = m.Width, Height = m.Height, Fps = m.Fps,
                            HasAudio = m.HasAudio, Alpha = m.Alpha, Source = m.Source, Role = m.Role, Added = m.Added,
                        });
                    }
                    Text("project.json", p.ToJsonString(Indented));
                    Text("media.json", JsonSerializer.Serialize(packed, Indented));
                    if (Directory.Exists(HistoryDir(pid)))
                        foreach (var h in Directory.EnumerateFiles(HistoryDir(pid), "*.json"))
                            zip.CreateEntryFromFile(h, "history/" + Path.GetFileName(h), System.IO.Compression.CompressionLevel.Optimal);
                    // 🪄 the AI cut-outs (small, but minutes of work to make again)
                    if (Directory.Exists(MattesDir(pid)))
                        foreach (var f in Directory.EnumerateFiles(MattesDir(pid), "mt_*"))
                            if (BackupEntryRx().IsMatch("mattes/" + Path.GetFileName(f)))
                                zip.CreateEntryFromFile(f, "mattes/" + Path.GetFileName(f), System.IO.Compression.CompressionLevel.NoCompression);
                    if (missing.Count > 0) Text("missing.txt", string.Join("\n", missing));
                    Text("manifest.json", JsonSerializer.Serialize(new { format = "avs-edit-backup", version = 1, name = (string?)p["name"], created = DateTime.UtcNow, media = packed.Count, missing = missing.Count }, Indented));
                }
                File.Move(part, file, true);
            }
            finally
            {
                if (File.Exists(part)) File.Delete(part);
            }
            foreach (var old in Directory.EnumerateFiles(BackupsDir(pid), "*.zip").OrderByDescending(File.GetLastWriteTimeUtc).Skip(5))
                File.Delete(old);           // the last 5 are kept
            t.Result = new { url = UrlFor(file), file = Path.GetFileName(file), bytes = new FileInfo(file).Length, missing };
            t.Message = missing.Count == 0 ? "Backup ready." : $"Backup ready – {missing.Count} file(s) were missing and are not in it.";
        });
    }

    public List<object> Backups(string pid) =>
        !Directory.Exists(BackupsDir(pid)) ? []
            : Directory.EnumerateFiles(BackupsDir(pid), "*.zip").OrderByDescending(File.GetLastWriteTimeUtc)
                .Select(f => (object)new { file = Path.GetFileName(f), url = UrlFor(f), bytes = new FileInfo(f).Length, created = File.GetLastWriteTimeUtc(f) }).ToList();

    [GeneratedRegex(@"^(project\.json|media\.json|manifest\.json|missing\.txt|history/\d{5}_[\w \-]{0,40}\.json|media/m[0-9a-f]{8}\.[a-z0-9]{2,5}|mattes/mt_m[0-9a-f]{8}_(people|object|detail|both)_[0-9a-f]{8}\.mkv(\.json)?)$")]
    private static partial Regex BackupEntryRx();

    /// <summary>⬆ a 📦 backup → a new project (its own copy of every file; the original project, if still here, is untouched)</summary>
    public async Task<string> RestoreAsync(Stream zipStream, CancellationToken ct)
    {
        var tmp = Path.Combine(Root, "restore-" + Guid.NewGuid().ToString("N")[..8] + ".zip");
        string? pid = null;
        try
        {
            await using (var fs = File.Create(tmp)) await zipStream.CopyToAsync(fs, ct);
            using var zip = System.IO.Compression.ZipFile.OpenRead(tmp);
            var manifest = zip.GetEntry("manifest.json") ?? throw new ArgumentException("This is not a project backup of the Editing Studio.");
            using (var r = new StreamReader(manifest.Open()))
                if ((string?)JsonNode.Parse(await r.ReadToEndAsync(ct))?["format"] != "avs-edit-backup")
                    throw new ArgumentException("This is not a project backup of the Editing Studio.");
            if (zip.GetEntry("project.json") is null || zip.GetEntry("media.json") is null) throw new ArgumentException("The backup is incomplete.");
            pid = "ed-" + Guid.NewGuid().ToString("N")[..10];
            var dir = Dir(pid);
            Directory.CreateDirectory(Path.Combine(dir, "media"));
            foreach (var e in zip.Entries)
            {
                if (e.FullName.EndsWith('/')) continue;
                // only the files a backup has, by their exact names (nothing can be written outside the new project)
                if (!BackupEntryRx().IsMatch(e.FullName)) continue;
                var dest = Path.GetFullPath(Path.Combine(dir, e.FullName.Replace('/', Path.DirectorySeparatorChar)));
                if (!dest.StartsWith(dir + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase)) continue;
                Directory.CreateDirectory(Path.GetDirectoryName(dest)!);
                e.ExtractToFile(dest, true);
            }
            var p = JsonNode.Parse(await File.ReadAllTextAsync(Path.Combine(dir, "project.json"), ct))!.AsObject();
            p["name"] = ((string?)p["name"] ?? "Project") + " (restored)";
            await File.WriteAllTextAsync(Path.Combine(dir, "project.json"), p.ToJsonString(Indented), Utf8, ct);
            var list = JsonSerializer.Deserialize<List<EditMedia>>(await File.ReadAllTextAsync(Path.Combine(dir, "media.json"), ct)) ?? [];
            foreach (var m in list)
            {
                m.File = Path.GetFullPath(Path.Combine(dir, m.File.Replace('/', Path.DirectorySeparatorChar)));
                m.Proxy = null;
                m.Url = File.Exists(m.File) ? UrlFor(m.File) ?? "" : "";
            }
            list.RemoveAll(m => !m.File.StartsWith(dir + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase));
            await File.WriteAllTextAsync(MediaFile(pid), JsonSerializer.Serialize(list, Indented), Utf8, ct);
            foreach (var m in list.Where(m => m.Kind == "video" && File.Exists(m.File))) _ = System.Threading.Tasks.Task.Run(() => MakeProxyAsync(pid, m));
            return pid;
        }
        catch (InvalidDataException)
        {
            if (pid is not null && Directory.Exists(Dir(pid))) Directory.Delete(Dir(pid), true);
            throw new ArgumentException("The file is not a readable .zip backup.");
        }
        catch
        {
            if (pid is not null && Directory.Exists(Dir(pid))) Directory.Delete(Dir(pid), true);
            throw;
        }
        finally
        {
            try { File.Delete(tmp); } catch (IOException) { }
        }
    }

    /// <summary>🔗 a media file that went missing (or should be swapped) gets a new file; every clip that uses it keeps
    /// its place, length, colour, effects and keyframes</summary>
    public async Task<EditMedia> RelinkAsync(string pid, string mid, string fileName, Stream data, CancellationToken ct)
    {
        var old = Media(pid).FirstOrDefault(m => m.Id == mid) ?? throw new FileNotFoundException("No such media.");
        var kind = KindOf(fileName);
        if (kind != old.Kind) throw new ArgumentException($"Choose a {old.Kind} file (this one is a {(kind == "" ? "file that cannot be used" : kind)}).");
        var file = Path.Combine(Dir(pid), "media", $"{mid}-{Guid.NewGuid().ToString("N")[..4]}{Path.GetExtension(fileName).ToLowerInvariant()}");
        Directory.CreateDirectory(Path.GetDirectoryName(file)!);
        await using (var fs = File.Create(file)) await data.CopyToAsync(fs, ct);
        try
        {
            var m = await RegisterAsync(pid, file, kind, old.Name, old.Source, old.Role, mid, ct);
            // the old file goes only when it belonged to this project
            foreach (var f in new[] { old.File, old.Proxy })
                if (f is not null && File.Exists(f) && Path.GetFullPath(f).StartsWith(Dir(pid) + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
                    try { StopEngine(); File.Delete(f); } catch (IOException) { }
            return m;
        }
        catch
        {
            File.Delete(file);
            throw;
        }
    }

    public void Dispose()
    {
        StopEngine();
        _renderGate.Dispose();
        _engineGate.Dispose();
        _projectGate.Dispose();
    }
}
