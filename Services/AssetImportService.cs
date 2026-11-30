using System.Diagnostics;
using System.Globalization;
using System.Security.Cryptography;
using System.Text.Json;
using System.Text.RegularExpressions;
using AnimatedVideoStudio.Models;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// Phase 2: your own files in the asset library - a picture as a <b>place</b> (a scene background), a picture as an
/// <b>object</b> (a cut-out placed in scenes, PNG with transparency is best) or a song as <b>music</b>.
/// Every file is checked and converted by ffmpeg (a clean PNG / AAC file - nothing of the original file but the
/// picture / sound is kept), stored once by its content (App_Data/assets/&lt;type&gt;/&lt;name&gt;/&lt;hash&gt;/) and
/// registered as a version: importing a changed file under the same name makes version N+1, the same file again
/// changes nothing, and a locked (approved) asset is not replaced. Videos use them by name ([bg=My farm],
/// [props=Red cart:left], music from the library) and remember the exact version they used.
/// 3D models (.glb / .fbx) are attached to a character in the character editor (they become part of its versions).
/// </summary>
public sealed class AssetImportService
{
    public sealed record Kind(string Type, string Prefix, string[] Extensions, long MaxBytes, string Label);

    public static readonly Kind[] Kinds =
    {
        new("environment", "env", new[] { ".png", ".jpg", ".jpeg", ".webp" }, 25L << 20, "a place (scene background)"),
        new("prop", "prop", new[] { ".png", ".webp", ".jpg", ".jpeg" }, 15L << 20, "an object (cut-out picture)"),
        new("music", "music", new[] { ".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac", ".wma" }, 60L << 20, "music (a song)"),
    };

    public const string Source = "import";
    public const double MaxMusicSeconds = 30 * 60;

    private readonly AssetLibrary _lib;
    private readonly ToolLocator _tools;
    private readonly AssetRedrawService? _redraw;
    private readonly object _one = new();

    public AssetImportService(AssetLibrary lib, ToolLocator tools, AssetRedrawService? redraw = null)
    {
        _lib = lib;
        _tools = tools;
        _redraw = redraw;
    }

    public static Kind? KindOf(string type) => Kinds.FirstOrDefault(k => k.Type == type);

    /// <summary>"My Farm 2" → "my-farm-2" (letters of any language kept: "নদীর ঘাট" → "নদীর-ঘাট")</summary>
    public static string Slug(string name)
    {
        var s = Regex.Replace(name.Trim().ToLowerInvariant(), @"[^\p{L}\p{M}\p{N}]+", "-").Trim('-');
        return s.Length > 40 ? s[..40].Trim('-') : s;
    }

    public sealed record ImportResult(string Id, int Version, bool NewVersion, bool NewAsset, string Message);

    /// <summary>Imports <paramref name="file"/> (an uploaded temp file) as <paramref name="type"/> named
    /// <paramref name="name"/>. Throws ArgumentException with a message for the user when it can't.</summary>
    /// <param name="redraw">✏ the studio draws its own version of the photo / 3D model (AssetRedrawService) and only
    /// that drawing goes into the library - not the uploaded picture</param>
    public async Task<ImportResult> ImportAsync(string file, string originalName, string type, string name, string description,
        IEnumerable<string> tags, CancellationToken ct, bool redraw = false)
    {
        var kind = KindOf(type) ?? throw new ArgumentException("Choose what the file is: a place, an object or music.");
        name = Regex.Replace(name ?? "", @"\s+", " ").Trim();
        if (name.Length == 0) name = Path.GetFileNameWithoutExtension(originalName);
        if (name.Length > 60) name = name[..60].Trim();
        var slug = Slug(name);
        if (slug.Length < 2) throw new ArgumentException("Give it a name of at least two letters.");
        var ext = Path.GetExtension(originalName).ToLowerInvariant();
        if (redraw && type == "music") throw new ArgumentException("Only pictures and 3D models can be drawn – music is imported as it is.");
        bool modelFile = redraw && type == "prop" && AssetRedrawService.ModelExtensions.Contains(ext);
        if (!kind.Extensions.Contains(ext) && !modelFile)
            throw new ArgumentException($"For {kind.Label} use {string.Join(", ", kind.Extensions)} files" +
                                        (redraw && type == "prop" ? " or a 3D model (.glb, .gltf, .obj, .fbx, .stl, .ply)." : "."));
        Dictionary<string, object?>? drawn = null;
        string? drawDir = null;
        var size = new FileInfo(file).Length;
        if (size == 0) throw new ArgumentException("The file is empty.");
        if (size > kind.MaxBytes) throw new ArgumentException($"The file is too big (max {kind.MaxBytes >> 20} MB).");

        var id = $"{kind.Prefix}:{slug}";
        var existing = _lib.Get(id);
        if (existing is not null && existing.Asset.Source != Source)
            throw new ArgumentException($"A built-in {type} is already called “{existing.Asset.Name}” – give yours another name.");
        // the same name as a built-in place / object (the planner would not know which one is meant)
        if (type == "environment" && Catalog.Has(Catalog.Backgrounds, slug) || type == "prop" && Catalog.Has(Catalog.Props, slug))
            throw new ArgumentException($"“{name}” is already a built-in {(type == "prop" ? "object" : "place")} – give yours another name.");
        if (existing is not null && existing.Asset.Locked)
            throw new ArgumentException($"“{existing.Asset.Name}” is locked (approved). Unlock it in its details first to import a new version.");

        // ---- check + convert (ffmpeg reads the file; only its picture / sound is written to a new file)
        var ffmpeg = _tools.Ffmpeg ?? throw new ToolMissingException("ffmpeg");
        var work = Path.Combine(Path.GetTempPath(), "avs-import-" + Guid.NewGuid().ToString("N")[..8]);
        Directory.CreateDirectory(work);
        try
        {
            if (redraw)
            {
                // ✏ the studio's own drawing replaces the upload from here on
                if (_redraw is null) throw new ArgumentException("Drawing our own version is not available here.");
                if (new FileInfo(file).Length > (modelFile ? 60L << 20 : kind.MaxBytes))
                    throw new ArgumentException("The file is too big.");
                drawDir = Path.Combine(work, "draw");
                var d = await _redraw.RedrawAsync(file, originalName, type == "prop" ? "object" : "place", drawDir, ct);
                file = d.Png;
                originalName = Path.GetFileNameWithoutExtension(originalName) + ".png";
                ext = ".png";
                drawn = new Dictionary<string, object?>
                {
                    ["by"] = "studio", ["from"] = d.FromModel ? "3d model" : "photo", ["cutout"] = d.How,
                    ["colours"] = d.Colours, ["shapes"] = d.Shapes,
                };
            }
            var probe = await ProbeAsync(Path.Combine(Path.GetDirectoryName(ffmpeg)!, "ffprobe.exe"), file, ct);
            string outName, thumbName = "thumb.png";
            var spec = new Dictionary<string, object?> { ["original"] = Path.GetFileName(originalName) };
            if (drawn is not null) spec["drawn"] = drawn;
            if (type == "music")
            {
                if (probe.AudioSeconds is not { } secs || secs <= 0.5)
                    throw new ArgumentException("This is not a sound file ffmpeg can read.");
                if (secs > MaxMusicSeconds) throw new ArgumentException("The song is longer than 30 minutes.");
                outName = "music.m4a";
                await Ffmpeg(ffmpeg, ct, "-i", file, "-vn", "-map_metadata", "-1", "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
                    Path.Combine(work, outName));
                await Ffmpeg(ffmpeg, ct, "-i", Path.Combine(work, outName), "-filter_complex",
                    "aformat=channel_layouts=mono,showwavespic=s=320x90:colors=0xd08a12", "-frames:v", "1", Path.Combine(work, thumbName));
                spec["seconds"] = Math.Round(secs, 1);
            }
            else
            {
                if (probe.Width is not { } w || probe.Height is not { } h || w < 16 || h < 16)
                    throw new ArgumentException("This is not a picture ffmpeg can read.");
                outName = "image.png";
                // places up to 3840×2160, objects up to 2048 px - only made smaller, never blown up; objects keep
                // their transparency
                var (mw, mh) = type == "environment" ? (3840, 2160) : (2048, 2048);
                await Ffmpeg(ffmpeg, ct, "-i", file, "-frames:v", "1", "-map_metadata", "-1", "-vf",
                    $"scale='min({mw},iw)':'min({mh},ih)':force_original_aspect_ratio=decrease,format={(type == "prop" ? "rgba" : "rgb24")}",
                    Path.Combine(work, outName));
                await Ffmpeg(ffmpeg, ct, "-i", Path.Combine(work, outName), "-frames:v", "1", "-vf",
                    type == "environment"
                        ? "scale=320:180:force_original_aspect_ratio=increase,crop=320:180"
                        : "scale=320:180:force_original_aspect_ratio=decrease,format=rgba",
                    Path.Combine(work, thumbName));
                var op = await ProbeAsync(Path.Combine(Path.GetDirectoryName(ffmpeg)!, "ffprobe.exe"), Path.Combine(work, outName), ct);
                spec["width"] = op.Width;
                spec["height"] = op.Height;
                if (type == "prop") spec["transparent"] = await HasTransparencyAsync(ffmpeg, Path.Combine(work, outName), ct);
            }

            var mainPath = Path.Combine(work, outName);
            var sha1 = Convert.ToHexString(SHA1.HashData(await File.ReadAllBytesAsync(mainPath, ct))).ToLowerInvariant();
            var rel = $"{type}/{slug}/{sha1[..12]}";
            var dir = Path.Combine(_lib.AssetsDir, type, slug, sha1[..12]);
            Directory.CreateDirectory(dir);
            File.Copy(mainPath, Path.Combine(dir, outName), true);
            File.Copy(Path.Combine(work, thumbName), Path.Combine(dir, thumbName), true);
            spec["file"] = $"{rel}/{outName}";
            spec["sha1"] = sha1;
            spec["bytes"] = new FileInfo(mainPath).Length;
            // (the original file name goes into the version note: the same picture under another file name is no change)
            spec.Remove("original");

            var desc = string.IsNullOrWhiteSpace(description) ? DefaultDescription(type, name) : description.Trim();
            if (drawn is not null && string.IsNullOrWhiteSpace(description))
                desc = $"✏ Drawn by the studio in its own cartoon style from your {drawn["from"]} " +
                       $"({drawn["colours"]} colours, {drawn["shapes"]} shapes) – none of the original picture is in it. " +
                       (type == "prop" ? $"Put it in a scene: [props={name}:left]." : $"Use it as a place: [bg={name}].");
            if (desc.Length > 300) desc = desc[..300];
            var allTags = (tags ?? Array.Empty<string>()).Append(name).Append(drawn is not null ? "drawn" : "imported")
                .Append(type == "environment" ? "place" : type == "prop" ? "object" : "song");
            int before = existing?.Asset.Version ?? 0;
            int version;
            lock (_one)
            {
                version = _lib.Upsert(id, type, name, desc, Source, slug, JsonSerializer.Serialize(spec), allTags,
                    $"assetfiles/{rel}/{thumbName}", drawn is not null
                        ? $"drawn by the studio from {Path.GetFileNameWithoutExtension(originalName)} ({drawn["from"]})"
                        : $"imported from {Path.GetFileName(originalName)}");
            }
            _lib.AddFile(id, version, "main", $"{rel}/{outName}", sha1, new FileInfo(mainPath).Length);
            _lib.AddFile(id, version, "thumbnail", $"{rel}/{thumbName}", "", new FileInfo(Path.Combine(work, thumbName)).Length);
            if (existing is not null && existing.Asset.Status == "archived") _lib.SetArchived(id, false);
            bool newVersion = version != before;
            var msg = existing is null ? $"“{name}” is in the library (version 1)."
                : newVersion ? $"“{name}” now has version {version} (the earlier versions stay)."
                : $"“{name}” already has exactly this file (version {version}) – nothing changed.";
            return new ImportResult(id, version, newVersion, existing is null, msg);
        }
        finally
        {
            try { Directory.Delete(work, true); } catch (IOException) { }
        }
    }

    public static string DefaultDescription(string type, string name) => type switch
    {
        "environment" => $"Your picture as a place – use it in a scene: [bg={name}] (or pick it on a scene card).",
        "prop" => $"Your picture as an object – put it in a scene: [props={name}:left] (or add it on a scene card).",
        _ => "Your song – choose it under Music when you make a video.",
    };

    // tags the library adds for its own filing - they say what kind of entry it is, not what it shows
    public static readonly HashSet<string> FilingTags = new(StringComparer.OrdinalIgnoreCase)
    {
        "prop", "object", "environment", "place", "music", "song", "imported", "drawn", "made", "moving", "still", "my",
    };

    /// <summary>Your active imports by name, as a video uses them (the current version's file).</summary>
    public Dictionary<string, ImportedAsset> ForVideo()
    {
        var map = new Dictionary<string, ImportedAsset>(StringComparer.OrdinalIgnoreCase);
        foreach (var (id, type, name, version, specJson) in _lib.ActiveOfSource(Source))
        {
            try
            {
                using var doc = JsonDocument.Parse(specJson);
                if (!doc.RootElement.TryGetProperty("file", out var f) || f.GetString() is not { } rel) continue;
                var path = Path.Combine(_lib.AssetsDir, rel.Replace('/', Path.DirectorySeparatorChar));
                if (File.Exists(path))
                    map.TryAdd(name, new ImportedAsset(id, type, name, version, path)
                    {
                        Code = AssetLibrary.CodeOf(id),
                        // 🏷 the words that bring it into a scene (not the library's own filing words)
                        Tags = (_lib.Get(id)?.Asset.Tags ?? Array.Empty<string>()).Where(t => !FilingTags.Contains(t)).ToList(),
                    });
            }
            catch (JsonException) { }
        }
        return map;
    }

    // ------------------------------------------------------------------ ffmpeg helpers
    private sealed record Probe(int? Width, int? Height, double? AudioSeconds);

    private static async Task<Probe> ProbeAsync(string ffprobe, string file, CancellationToken ct)
    {
        var psi = new ProcessStartInfo(ffprobe) { RedirectStandardOutput = true, RedirectStandardError = true, UseShellExecute = false };
        foreach (var a in new[] { "-v", "error", "-show_entries", "stream=codec_type,width,height,duration:format=duration", "-of", "json", file })
            psi.ArgumentList.Add(a);
        using var p = Process.Start(psi)!;
        var errTask = p.StandardError.ReadToEndAsync(ct);
        var json = await p.StandardOutput.ReadToEndAsync(ct);
        await p.WaitForExitAsync(ct);
        await errTask;
        if (p.ExitCode != 0 || json.Length == 0) return new Probe(null, null, null);
        try
        {
            using var doc = JsonDocument.Parse(json);
            int? w = null, h = null;
            double? secs = null;
            if (doc.RootElement.TryGetProperty("streams", out var streams))
                foreach (var s in streams.EnumerateArray())
                {
                    var t = s.TryGetProperty("codec_type", out var ctp) ? ctp.GetString() : null;
                    if (t == "video" && w is null && s.TryGetProperty("width", out var sw) && s.TryGetProperty("height", out var sh))
                    {
                        w = sw.GetInt32();
                        h = sh.GetInt32();
                    }
                    if (t == "audio") secs = 0;
                }
            if (secs is not null && doc.RootElement.TryGetProperty("format", out var fmt) && fmt.TryGetProperty("duration", out var d)
                && double.TryParse(d.GetString(), NumberStyles.Float, CultureInfo.InvariantCulture, out var ds))
                secs = ds;
            return new Probe(w, h, secs);
        }
        catch (JsonException)
        {
            return new Probe(null, null, null);
        }
    }

    private static async Task Ffmpeg(string ffmpeg, CancellationToken ct, params string[] args)
    {
        var psi = new ProcessStartInfo(ffmpeg) { RedirectStandardOutput = true, RedirectStandardError = true, UseShellExecute = false };
        foreach (var a in new[] { "-y", "-hide_banner", "-loglevel", "error" }.Concat(args)) psi.ArgumentList.Add(a);
        using var p = Process.Start(psi)!;
        var o = p.StandardOutput.ReadToEndAsync(ct);
        var e = await p.StandardError.ReadToEndAsync(ct);
        using (ct.Register(() => { try { p.Kill(true); } catch (InvalidOperationException) { } }))
            await p.WaitForExitAsync(ct);
        await o;
        if (p.ExitCode != 0)
            throw new ArgumentException("The file could not be read: " + (e.Trim().Split('\n').LastOrDefault() ?? "").Trim());
    }

    /// <summary>does the picture have see-through parts (alpha below 250 anywhere)?</summary>
    private static async Task<bool> HasTransparencyAsync(string ffmpeg, string png, CancellationToken ct)
    {
        var psi = new ProcessStartInfo(ffmpeg) { RedirectStandardOutput = true, RedirectStandardError = true, UseShellExecute = false };
        foreach (var a in new[] { "-hide_banner", "-loglevel", "error", "-i", png, "-vf", "scale=64:64,format=rgba,alphaextract",
                     "-f", "rawvideo", "-pix_fmt", "gray", "-" })
            psi.ArgumentList.Add(a);
        using var p = Process.Start(psi)!;
        var e = p.StandardError.ReadToEndAsync(ct);
        using var ms = new MemoryStream();
        await p.StandardOutput.BaseStream.CopyToAsync(ms, ct);
        await p.WaitForExitAsync(ct);
        await e;
        return ms.Length > 0 && ms.ToArray().Any(b => b < 250);
    }
}
