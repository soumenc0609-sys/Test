using System.Collections.Concurrent;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// "Make the character from a photo": runs PhotoAnalysis/analyze_photo.py (Python + MediaPipe) in the
/// background and keeps the result for the page to poll. MediaPipe is installed by the website itself the
/// first time (pip --target App_Data/pylibs: no Administrator rights, works under IIS). If that is not
/// possible the analysis still runs in "basic" mode (main colours only).
/// The uploaded photo is deleted after the analysis; only the face crops are kept (as the character's photo).
/// </summary>
public sealed class PhotoAnalysisService
{
    public const long MaxBytes = 20L * 1024 * 1024;
    private const string MediaPipePin = "mediapipe==0.10.14"; // last versions with the "solutions" API + Python 3.12 wheels
    private static readonly TimeSpan Keep = TimeSpan.FromMinutes(30);

    private readonly ToolRunner _run;
    private readonly ToolLocator _tools;
    private readonly StudioPaths _paths;
    private readonly CharacterStore _store;
    private readonly Renderer2DService _r2d;
    private readonly ILogger<PhotoAnalysisService> _log;
    private readonly SemaphoreSlim _gate = new(1, 1);
    private readonly ConcurrentDictionary<string, Entry> _items = new();
    private DateTime _installFailedUtc = DateTime.MinValue;

    public PhotoAnalysisService(ToolRunner run, ToolLocator tools, StudioPaths paths, CharacterStore store,
        Renderer2DService r2d, ILogger<PhotoAnalysisService> log)
    {
        _run = run;
        _tools = tools;
        _paths = paths;
        _store = store;
        _r2d = r2d;
        _log = log;
    }

    private sealed class Entry
    {
        public string State = "queued"; // queued, installing, analysing, done, error
        public string Message = "Waiting…";
        public JsonObject? Result;
        public DateTime CreatedUtc = DateTime.UtcNow;
        public readonly CancellationTokenSource Cts = new();
    }

    /// <summary>"Cancel": stops looking at the photo (nothing is changed in the character).</summary>
    public bool Cancel(string id)
    {
        if (!_items.TryGetValue(id, out var e)) return false;
        lock (e)
        {
            if (e.State is "done" or "error" or "cancelled") return false;
            e.State = "cancelled";
            e.Message = "Cancelled.";
        }
        e.Cts.Cancel();
        return true;
    }

    private string Marker => Path.Combine(_paths.PyLibDir, ".ok-mediapipe");
    /// <summary>installed = the marker AND the package itself are there (a marker without the package – e.g. a partly
    /// copied App_Data – is removed, so MediaPipe is installed again instead of being missing for ever)</summary>
    public bool MediaPipeInstalled
    {
        get
        {
            if (!File.Exists(Marker)) return false;
            if (Directory.Exists(Path.Combine(_paths.PyLibDir, "mediapipe"))) return true;
            try { File.Delete(Marker); } catch (IOException) { }
            return false;
        }
    }

    public object? Get(string id)
    {
        foreach (var kv in _items.Where(kv => DateTime.UtcNow - kv.Value.CreatedUtc > Keep).ToList())
            _items.TryRemove(kv.Key, out _);
        if (!_items.TryGetValue(id, out var e)) return null;
        lock (e) return new { state = e.State, message = e.Message, result = e.Result };
    }

    /// <summary>Starts the analysis of an uploaded picture; returns the id to poll.</summary>
    public string Start(byte[] image)
    {
        if (!LooksLikeImage(image))
            throw new ArgumentException("This file is not a photo. Use a JPG, PNG or WEBP picture.");
        if (_tools.Python is null) throw new ToolMissingException("Python");
        if (!File.Exists(_paths.PhotoScript))
            throw new ArgumentException("PhotoAnalysis\\analyze_photo.py is missing next to the website. Rebuild / republish.");
        var id = Guid.NewGuid().ToString("N")[..12];
        var e = new Entry();
        _items[id] = e;
        _ = Task.Run(() => RunAsync(id, e, image));
        return id;
    }

    private static bool LooksLikeImage(byte[] b) =>
        b.Length > 12 && (
            (b[0] == 0xFF && b[1] == 0xD8) ||                                    // JPEG
            (b[0] == 0x89 && b[1] == 0x50 && b[2] == 0x4E && b[3] == 0x47) ||    // PNG
            (b[0] == 'R' && b[1] == 'I' && b[2] == 'F' && b[3] == 'F' && b[8] == 'W' && b[9] == 'E' && b[10] == 'B' && b[11] == 'P') ||
            (b[0] == 'B' && b[1] == 'M'));                                       // BMP

    private static void Set(Entry e, string state, string message)
    {
        lock (e)
        {
            if (e.State == "cancelled") return;   // keeps showing "cancelled"
            e.State = state;
            e.Message = message;
        }
    }

    private async Task RunAsync(string id, Entry e, byte[] image)
    {
        var dir = Path.Combine(_paths.WorkDir, "analyze", id);
        var ct = e.Cts.Token;
        bool entered = false;
        try
        {
            await _gate.WaitAsync(ct);
            entered = true;
            Directory.CreateDirectory(dir);
            var src = Path.Combine(dir, "photo.img");
            await File.WriteAllBytesAsync(src, image, ct);
            // the one-time download can be cancelled too: the "installed" marker is only written after a complete,
            // working install, so a cancelled one is simply done again next time
            var notes = await EnsureMediaPipeAsync(m => Set(e, "installing", m), ct);
            ct.ThrowIfCancellationRequested();
            Set(e, "analysing", "Looking at the photo: face, body, hair, clothes…");
            var result = await AnalyzeImageAsync(src, dir, notes, false, ct);
            ct.ThrowIfCancellationRequested();
            lock (e)
            {
                e.Result = result;
                e.State = "done";
                e.Message = "Done";
            }
        }
        catch (Exception) when (ct.IsCancellationRequested)
        {
            // cancelled by you: nothing to report
        }
        catch (Exception ex)
        {
            _log.LogWarning(ex, "Photo analysis failed");
            Set(e, "error", ex is ArgumentException or ToolMissingException ? ex.Message : "The photo could not be analysed: " + ex.Message);
        }
        finally
        {
            if (entered) _gate.Release();
            try
            {
                if (Directory.Exists(dir)) Directory.Delete(dir, true); // the uploaded photo is not kept
            }
            catch (IOException)
            {
                // a file is still in use – App_Data clean-up removes it later
            }
            catch (UnauthorizedAccessException)
            {
            }
        }
    }

    /// <summary>Installs MediaPipe the first time (status = progress text). Returns notes for the user.</summary>
    public async Task<List<string>> EnsureMediaPipeAsync(Action<string>? status, CancellationToken ct = default)
    {
        var notes = new List<string>();
        var py = _tools.Python ?? throw new ToolMissingException("Python");
        if (!MediaPipeInstalled && DateTime.UtcNow - _installFailedUtc > TimeSpan.FromHours(1))
        {
            status?.Invoke("Preparing photo analysis – one-time download of MediaPipe (about 150–250 MB). This can take a few minutes – ✕ Cancel stops it, it is tried again next time…");
            if (!await InstallMediaPipeAsync(py, ct))   // "Cancel" stops the download (it is tried again next time)
            {
                _installFailedUtc = DateTime.UtcNow;
                notes.Add("MediaPipe could not be installed (see the website log) – only colours were read. " +
                          "Check the internet connection and try again later.");
            }
        }
        if (!MediaPipeInstalled)
            await _r2d.EnsurePillowAsync(null, ct); // basic mode still needs Pillow
        return notes;
    }

    /// <summary>
    /// Analyses one picture file (face / body / colours) and saves the face + whole-body cut-out as a character photo.
    /// work = a scratch folder. Also used by the video import for every person it finds.
    /// </summary>
    public async Task<JsonObject> AnalyzeImageAsync(string src, string work, List<string>? notes = null, bool assumeFull = false,
        CancellationToken ct = default)
    {
        {
            var py = _tools.Python ?? throw new ToolMissingException("Python");
            var dir = work;
            Directory.CreateDirectory(dir);
            var outDir = Path.Combine(dir, "out_" + Guid.NewGuid().ToString("N")[..6]);
            var env = new Dictionary<string, string> { ["PYTHONPATH"] = _paths.PyLibDir, ["PYTHONNOUSERSITE"] = "1" };
            var args = new List<string> { "-s", _paths.PhotoScript, src, outDir };
            if (assumeFull) args.Add("--assume-full");   // a whole drawn figure (video import): estimate the joints if needed
            var r = await _run.RunAsync(py, args, dir, null,
                TimeSpan.FromMinutes(4), ct, env);
            var jsonPath = Path.Combine(outDir, "analysis.json");
            if (!File.Exists(jsonPath))
                throw new InvalidOperationException("The photo analysis did not finish: " + ToolRunner.LastLines(r.OutputTail, 4));
            var result = JsonNode.Parse(await File.ReadAllTextAsync(jsonPath)) as JsonObject
                         ?? throw new InvalidOperationException("The photo analysis gave no result.");
            if (result["error"] is { } err) throw new ArgumentException(err.GetValue<string>());

            // the round face becomes the character's photo; the square face texture goes to the 3D head
            var round = Path.Combine(outDir, "face_round.png");
            if (File.Exists(round))
            {
                var photoId = _store.SavePhoto(await File.ReadAllBytesAsync(round));
                result["photo"] = photoId;
                result["photoUrl"] = $"charphotos/{photoId}.png";
                var tex = Path.Combine(outDir, "face_tex.png");
                if (File.Exists(tex) && result["tex"] is JsonObject uv)
                {
                    var info = new JsonObject { ["tex"] = uv.DeepClone(), ["skin"] = result["skin"]?.DeepClone() };
                    _store.SaveFaceTexture(photoId, await File.ReadAllBytesAsync(tex), info.ToJsonString());
                }
                // whole-body photo: the person cut out + joints, so the 2D style can animate the real person
                var body = Path.Combine(outDir, "body_cut.png");
                var bodyJson = Path.Combine(outDir, "body.json");
                if (File.Exists(body) && File.Exists(bodyJson))
                {
                    var torso = Path.Combine(outDir, "body_torso.png");
                    _store.SaveBody(photoId, await File.ReadAllBytesAsync(body), await File.ReadAllTextAsync(bodyJson),
                        File.Exists(torso) ? await File.ReadAllBytesAsync(torso) : null);
                    // puppet pieces for the 3D cartoon types
                    var parts = new List<(string, byte[])>();
                    foreach (var f in Directory.GetFiles(outDir, "bp*.*"))
                        parts.Add((Path.GetFileName(f), await File.ReadAllBytesAsync(f)));
                    if (parts.Count > 0) _store.SaveBodyParts(photoId, parts);
                    result["bodyPhoto"] = true;
                    result["bodyUrl"] = $"charphotos/{photoId}.body.png";
                }
            }
            if (notes is { Count: > 0 })
            {
                var arr = result["notes"] as JsonArray ?? new JsonArray();
                foreach (var n in notes) arr.Add(n);
                result["notes"] = arr;
            }
            result.Remove("tex");
            return result;
        }
    }

    private async Task<bool> InstallMediaPipeAsync(string py, CancellationToken ct)
    {
        Directory.CreateDirectory(_paths.PyLibDir);
        foreach (var spec in new[] { MediaPipePin, "mediapipe" })
        {
            _log.LogInformation("Installing {Spec} for photo analysis into {Dir}", spec, _paths.PyLibDir);
            var r = await _run.RunAsync(py, new[]
            {
                "-m", "pip", "install", "--disable-pip-version-check", "--no-warn-script-location", "--upgrade",
                "--target", _paths.PyLibDir, spec, "pillow", StudioPaths.ProtobufPin,
            }, null, null, TimeSpan.FromMinutes(25), ct, new Dictionary<string, string> { ["PYTHONNOUSERSITE"] = "1" });
            if (r.ExitCode != 0)
            {
                _log.LogWarning("pip install {Spec} failed: {Out}", spec, ToolRunner.LastLines(r.OutputTail, 8));
                continue;
            }
            // check that the "solutions" API is there (newer MediaPipe versions may drop it)
            var check = await _run.RunAsync(py, new[] { "-s", "-c", "import mediapipe as mp; mp.solutions.pose; print('ok')" },
                null, null, TimeSpan.FromMinutes(2), ct,
                new Dictionary<string, string> { ["PYTHONPATH"] = _paths.PyLibDir, ["PYTHONNOUSERSITE"] = "1" });
            if (check.ExitCode == 0)
            {
                await File.WriteAllTextAsync(Marker, spec + " " + DateTime.UtcNow.ToString("o"));
                return true;
            }
            _log.LogWarning("MediaPipe {Spec} installed but does not load: {Out}", spec, ToolRunner.LastLines(check.OutputTail, 6));
        }
        return false;
    }
}
