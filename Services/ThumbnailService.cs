using System.Diagnostics;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// Phase 2: pictures for the built-in assets (animals, birds, places, objects, movements, effects). They are drawn
/// by the real 2D renderer (Renderer2D/thumbs.py), in the background a little after the website starts, at low
/// priority, once - and again only when the renderer's drawings change (the version stamp is a hash of its code).
/// Stored in App_Data/assets/thumbs/, shown in the asset library. Characters have their own preview pictures, sounds
/// and voices show an icon.
/// </summary>
public sealed class ThumbnailService : BackgroundService
{
    public static readonly string[] Kinds = { "animal", "bird", "environment", "prop", "animation", "effect" };

    private readonly AssetLibrary _lib;
    private readonly ToolLocator _tools;
    private readonly StudioPaths _paths;
    private readonly Renderer2DService _r2d;
    private readonly CharacterStore _characters;
    private readonly ILogger<ThumbnailService> _log;

    public ThumbnailService(AssetLibrary lib, ToolLocator tools, StudioPaths paths, Renderer2DService r2d, CharacterStore characters,
        ILogger<ThumbnailService> log)
    {
        _lib = lib;
        _tools = tools;
        _paths = paths;
        _r2d = r2d;
        _characters = characters;
        _log = log;
    }

    /// <summary>what the renderer draws now (its code): a new stamp = new pictures</summary>
    public static string Stamp(string rendererScript)
    {
        using var sha = IncrementalHash.CreateHash(HashAlgorithmName.SHA1);
        sha.AppendData(Encoding.UTF8.GetBytes("thumbs-v1"));
        var dir = Path.GetDirectoryName(rendererScript);
        if (dir is not null && Directory.Exists(dir))
            foreach (var py in Directory.GetFiles(dir, "*.py").OrderBy(x => x, StringComparer.Ordinal))
                sha.AppendData(File.ReadAllBytes(py));
        return Convert.ToHexString(sha.GetHashAndReset())[..10].ToLowerInvariant();
    }

    // (.png: a character, an animal or an object is pictured ALONE on a see-through sheet - a .jpg cannot be see-through)
    public static string FileName(string id) => id.Replace(':', '_').Replace('/', '_') + ".png";

    private readonly SemaphoreSlim _kick = new(0);

    /// <summary>something changed (a character was saved): draw what is missing / out of date soon</summary>
    public void Kick()
    {
        if (_kick.CurrentCount == 0) _kick.Release();
    }

    protected override async Task ExecuteAsync(CancellationToken stoppingToken)
    {
        try
        {
            await Task.Delay(TimeSpan.FromSeconds(20), stoppingToken);   // after start-up (the library sync runs first)
            while (!stoppingToken.IsCancellationRequested)
            {
                try { await MakeMissingAsync(stoppingToken); }
                catch (Exception ex) when (ex is not OperationCanceledException)
                {
                    _log.LogWarning(ex, "Asset library pictures were not drawn");
                }
                await _kick.WaitAsync(stoppingToken);
                await Task.Delay(TimeSpan.FromSeconds(3), stoppingToken);   // several saves in a row = one run
                while (_kick.CurrentCount > 0) await _kick.WaitAsync(stoppingToken);
            }
        }
        catch (OperationCanceledException) { }
    }

    /// <summary>draws the pictures that are missing or out of date; returns how many were made</summary>
    public async Task<int> MakeMissingAsync(CancellationToken ct)
    {
        var py = _tools.Python;
        var script = Path.Combine(Path.GetDirectoryName(_paths.Renderer2DScript)!, "thumbs.py");
        if (py is null || !File.Exists(script)) return 0;
        var stamp = Stamp(_paths.Renderer2DScript);
        var dir = Path.Combine(_lib.AssetsDir, "thumbs");
        Directory.CreateDirectory(dir);
        // things that have no picture (a transition) are remembered for this stamp, so they are not tried every start
        var noPicFile = Path.Combine(dir, $"none-{stamp}.txt");
        var noPic = File.Exists(noPicFile) ? File.ReadAllLines(noPicFile).ToHashSet() : new HashSet<string>();
        var todo = _lib.Builtins(Kinds).Where(a => !noPic.Contains(a.Id)
                                                  && (a.Thumb is null || !a.Thumb.EndsWith("?v=" + stamp, StringComparison.Ordinal)))
            .Select(a => (a.Id, a.Type, a.Key, Spec: (object?)null, Version: stamp)).ToList();
        // characters (built-in and yours) without a preview picture of their own: drawn from their look; drawn again
        // when the look changes (the stamp then includes a hash of the look)
        foreach (var ch in _characters.All())
        {
            var id = "char:" + ch.Id;
            var thumb = _lib.Get(id)?.Asset.Thumb;
            if (thumb is not null && !thumb.StartsWith("assetfiles/thumbs/", StringComparison.Ordinal)) continue;  // its own preview
            var spec = _characters.ToSpec(ch);
            var look = Convert.ToHexString(SHA1.HashData(Encoding.UTF8.GetBytes(JsonSerializer.Serialize(spec))))[..8].ToLowerInvariant();
            var v = stamp + "-" + look;
            if (!noPic.Contains(id) && (thumb is null || !thumb.EndsWith("?v=" + v, StringComparison.Ordinal)))
                todo.Add((id, "character", ch.Base, spec, v));
        }
        if (todo.Count == 0) return 0;
        await _r2d.EnsurePillowAsync(null, ct);
        foreach (var old in Directory.GetFiles(dir, "none-*.txt").Where(f => f != noPicFile)) File.Delete(old);
        var versions = todo.ToDictionary(t => t.Id, t => t.Version);
        var jobsFile = Path.Combine(dir, "jobs.json");
        await File.WriteAllTextAsync(jobsFile, JsonSerializer.Serialize(todo.Select(a => new
        {
            id = a.Id, kind = a.Type, key = a.Key, spec = a.Spec, @out = Path.Combine(dir, FileName(a.Id)),
        })), ct);
        _log.LogInformation("Drawing {N} built-in asset pictures", todo.Count);
        var sw = Stopwatch.StartNew();
        int made = 0, failed = 0;
        var psi = new ProcessStartInfo(py) { RedirectStandardOutput = true, RedirectStandardError = true, UseShellExecute = false };
        foreach (var a in new[] { "-u", script, jobsFile }) psi.ArgumentList.Add(a);
        psi.Environment["PYTHONHASHSEED"] = "0";
        using var p = Process.Start(psi)!;
        try { p.PriorityClass = ProcessPriorityClass.BelowNormal; } catch (Exception) { /* not allowed: normal priority */ }
        var err = p.StandardError.ReadToEndAsync(ct);
        using (ct.Register(() => { try { p.Kill(true); } catch (InvalidOperationException) { } }))
        {
            while (await p.StandardOutput.ReadLineAsync(ct) is { } line)
            {
                if (line.StartsWith("THUMB ", StringComparison.Ordinal))
                {
                    var id = line[6..].Trim();
                    _lib.SetThumb(id, $"assetfiles/thumbs/{FileName(id)}?v={versions.GetValueOrDefault(id, stamp)}");
                    made++;
                }
                else if (line.StartsWith("FAIL ", StringComparison.Ordinal))
                {
                    failed++;
                    _log.LogInformation("No picture for {Line}", line[5..]);
                    noPic.Add(line[5..].Split(' ')[0]);
                }
            }
            await p.WaitForExitAsync(ct);
        }
        await err;
        if (noPic.Count > 0) await File.WriteAllLinesAsync(noPicFile, noPic, ct);
        try { File.Delete(jobsFile); } catch (IOException) { }
        _log.LogInformation("Built-in asset pictures: {Made} drawn, {Failed} without a picture, in {S:0} s", made, failed, sw.Elapsed.TotalSeconds);
        return made;
    }
}
