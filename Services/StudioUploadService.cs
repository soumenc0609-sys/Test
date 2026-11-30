using System.Globalization;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// Videos uploaded in the "🎬 DaVinci Resolve" tab (any video – not only the ones this website made), so they can
/// be improved there with the simple Resolve-style options. Kept in videos/uploads/&lt;key&gt;.&lt;ext&gt; + &lt;key&gt;.json;
/// the improved copies are videos/&lt;key&gt;.vN.mp4 like the copies of generated videos.
/// </summary>
public sealed partial class StudioUploadService
{
    public const long MaxBytes = VideoImportService.MaxBytes;   // 1 GB – the same limit as web.config allows under IIS
    public static readonly string[] Extensions =
        [".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".3gp", ".wmv", ".flv", ".mpg", ".mpeg", ".mts", ".m2ts"];

    private readonly StudioPaths _paths;
    private readonly ToolRunner _run;
    private readonly ToolLocator _tools;

    public StudioUploadService(StudioPaths paths, ToolRunner run, ToolLocator tools)
    {
        _paths = paths;
        _run = run;
        _tools = tools;
    }

    public string Dir => Path.Combine(_paths.OutputDir, "uploads");

    public sealed record Upload(string Key, string Name, string File, string Url, double Duration, bool HasAudio, string Size, DateTime Created);

    [GeneratedRegex("^up-[0-9a-f]{10}$")]
    private static partial Regex KeyRx();

    public static bool IsKey(string key) => KeyRx().IsMatch(key);

    public async Task<Upload> SaveAsync(string fileName, Stream data, CancellationToken ct)
    {
        var ext = Path.GetExtension(fileName).ToLowerInvariant();
        if (!Extensions.Contains(ext)) throw new ArgumentException("This is not a video file (use MP4, MOV, MKV, AVI, WEBM…).");
        if (_tools.Ffmpeg is null) throw new ToolMissingException("ffmpeg");
        Directory.CreateDirectory(Dir);
        var key = "up-" + Guid.NewGuid().ToString("N")[..10];
        var file = Path.Combine(Dir, key + ext);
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

        var (duration, hasAudio, hasVideo) = await ProbeAsync(file, ct);
        if (!hasVideo)
        {
            File.Delete(file);
            throw new ArgumentException("No picture was found in this file – is it really a video?");
        }
        var name = Path.GetFileNameWithoutExtension(fileName);
        if (name.Length > 80) name = name[..80];
        File.WriteAllText(Path.Combine(Dir, key + ".json"),
            JsonSerializer.Serialize(new { name, duration, hasAudio, created = DateTime.UtcNow }), new UTF8Encoding(false));
        return Get(key)!;
    }

    /// <summary>length + whether there is sound / picture, from ffmpeg's description of the file</summary>
    private async Task<(double Duration, bool Audio, bool Video)> ProbeAsync(string file, CancellationToken ct)
    {
        var r = await _run.RunAsync(_tools.Ffmpeg!, new[] { "-hide_banner", "-i", file }, Path.GetDirectoryName(file), null,
            TimeSpan.FromMinutes(1), ct);
        var text = r.OutputTail;
        double dur = 0;
        var m = Regex.Match(text, @"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)");
        if (m.Success)
            dur = int.Parse(m.Groups[1].Value, CultureInfo.InvariantCulture) * 3600 + int.Parse(m.Groups[2].Value, CultureInfo.InvariantCulture) * 60
                  + double.Parse(m.Groups[3].Value, CultureInfo.InvariantCulture);
        return (dur, Regex.IsMatch(text, @"Stream #\S+.*: Audio:"), Regex.IsMatch(text, @"Stream #\S+.*: Video:(?!.*attached pic)"));
    }

    public Upload? Get(string key)
    {
        if (!IsKey(key) || !Directory.Exists(Dir)) return null;
        var file = Directory.EnumerateFiles(Dir, key + ".*").FirstOrDefault(f => Extensions.Contains(Path.GetExtension(f).ToLowerInvariant()));
        if (file is null) return null;
        string name = key;
        double duration = 0;
        bool audio = true;
        var meta = Path.Combine(Dir, key + ".json");
        if (File.Exists(meta))
        {
            try
            {
                using var doc = JsonDocument.Parse(File.ReadAllText(meta));
                var root = doc.RootElement;
                if (root.TryGetProperty("name", out var n)) name = n.GetString() ?? key;
                if (root.TryGetProperty("duration", out var d)) duration = d.GetDouble();
                if (root.TryGetProperty("hasAudio", out var a)) audio = a.GetBoolean();
            }
            catch (JsonException) { }
        }
        var fi = new FileInfo(file);
        return new Upload(key, name, file, $"videos/uploads/{Path.GetFileName(file)}", duration, audio,
            $"{fi.Length / 1048576.0:0.#} MB", fi.CreationTimeUtc);
    }

    public List<Upload> All() =>
        !Directory.Exists(Dir) ? []
            : Directory.EnumerateFiles(Dir, "up-*.json")
                .Select(f => Get(Path.GetFileNameWithoutExtension(f)))
                .OfType<Upload>()
                .OrderByDescending(u => u.Created)
                .ToList();

    /// <summary>removes the upload and its improved copies</summary>
    public bool Delete(string key)
    {
        var u = Get(key);
        if (u is null) return false;
        File.Delete(u.File);
        var meta = Path.Combine(Dir, key + ".json");
        if (File.Exists(meta)) File.Delete(meta);
        foreach (var f in Directory.EnumerateFiles(_paths.OutputDir, key + ".v*.*"))
            try { File.Delete(f); } catch (IOException) { }
        return true;
    }
}
