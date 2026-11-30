using System.Collections.Concurrent;
using System.Text.Json;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// DaVinci Resolve on this PC: is it installed, is the import script installed, and – for DaVinci Resolve STUDIO
/// only – driving it from the website (ResolveScripts/resolve_bridge.py: import the timeline, LUT / grade, render).
/// The free version can't be downloaded or controlled automatically (Blackmagic: registration form; external
/// scripting is a Studio feature), so the website links to the official download page and makes the editing
/// package + import script for it instead.
/// </summary>
public sealed class ResolveStudioService
{
    public const string DownloadPage = "https://www.blackmagicdesign.com/products/davinciresolve";

    private readonly ToolRunner _run;
    private readonly ToolLocator _tools;
    private readonly StudioPaths _paths;
    private readonly IWebHostEnvironment _env;
    private readonly ILogger<ResolveStudioService> _log;
    private readonly SemaphoreSlim _gate = new(1, 1);
    private readonly ConcurrentDictionary<string, Entry> _items = new();
    private object? _probe;           // last answer of "probe" (product / version / error)
    private DateTime _probeUtc;

    public ResolveStudioService(ToolRunner run, ToolLocator tools, StudioPaths paths, IWebHostEnvironment env,
        ILogger<ResolveStudioService> log)
    {
        _run = run;
        _tools = tools;
        _paths = paths;
        _env = env;
        _log = log;
    }

    private sealed class Entry
    {
        public string State = "queued", Message = "Waiting…";
        public int Percent;
        public string? Url;
        public string? OutFile;   // the file Resolve is rendering into (deleted when cancelled)
        public bool Rendering;
        public string? Timeline;  // the timeline the website asked Resolve to import (removed when cancelled)
        public readonly CancellationTokenSource Cts = new();
    }

    private const string ProjectName = "Animated Video Studio";

    /// <summary>
    /// Which DaVinci Resolve is installed, from Windows' list of installed programs (no need to start Resolve):
    /// "DaVinci Resolve" = the free edition, "DaVinci Resolve Studio" = Studio. (null, false, null) = not installed.
    /// </summary>
    public static (string? Version, bool Studio, string? Name) Edition()
    {
        if (!OperatingSystem.IsWindows()) return (null, false, null);
        foreach (var root in new[] { @"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall", @"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall" })
        {
            using var key = Microsoft.Win32.Registry.LocalMachine.OpenSubKey(root);
            if (key is null) continue;
            foreach (var sub in key.GetSubKeyNames())
            {
                using var k = key.OpenSubKey(sub);
                var name = k?.GetValue("DisplayName") as string;
                if (name is null || !name.StartsWith("DaVinci Resolve", StringComparison.OrdinalIgnoreCase)
                    || name.Contains("Panels", StringComparison.OrdinalIgnoreCase) || name.Contains("Fairlight", StringComparison.OrdinalIgnoreCase))
                    continue;
                if (name.Trim() is not ("DaVinci Resolve" or "DaVinci Resolve Studio")) continue;
                return (k!.GetValue("DisplayVersion") as string, name.Contains("Studio", StringComparison.OrdinalIgnoreCase), name.Trim());
            }
        }
        return (null, false, null);
    }

    /// <summary>
    /// What this website can do with the DaVinci Resolve on this PC - honestly: "auto" = the website does it,
    /// "script" = one click inside Resolve (Workspace › Scripts, works in the free edition), "manual" = you do it
    /// in Resolve (the guide shows how), "no" = not possible here.
    /// </summary>
    public static List<object> Capabilities(bool installed, bool studio, bool underIis)
    {
        string desk(string a) => underIis ? "manual" : a;   // a Windows service can't reach the Resolve on your desktop
        return new List<object>
        {
            new { task = "Prepare the editing package (picture or layers, every voice, music, sound effects, subtitles, scene markers, timeline)", how = "auto" },
            new { task = "Put the colour presets (LUTs) into Resolve's LUT list", how = installed ? "auto" : "no" },
            new { task = "Start DaVinci Resolve", how = installed ? desk("auto") : "no" },
            new { task = "Import the timeline into a project, sort it into bins, add scene markers, subtitles", how = installed ? (studio ? desk("auto") : "script") : "no" },
            new { task = "Apply a colour preset (LUT) to every clip", how = installed ? (studio ? desk("auto") : "script") : "no" },
            new { task = "Render from Resolve back to the website", how = installed && studio ? desk("auto") : installed ? "manual" : "no" },
            new { task = "Confirm that Resolve opened the project", how = installed && studio ? desk("auto") : installed ? "manual" : "no" },
            new { task = "Fusion effects, colour grading by hand, Fairlight mixing, Deliver page", how = installed ? "manual" : "no" },
            new { task = "Studio-only tools (noise reduction, Magic Mask, Voice Isolation, Speed Warp …)", how = studio ? "manual" : "no" },
        };
    }

    public static string? InstallDir()
    {
        foreach (var root in new[] { Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), @"C:\Program Files" })
        {
            var d = Path.Combine(root, "Blackmagic Design", "DaVinci Resolve");
            if (File.Exists(Path.Combine(d, "Resolve.exe"))) return d;
        }
        return null;
    }

    private static string ScriptApiDir() =>
        Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData),
            "Blackmagic Design", "DaVinci Resolve", "Support", "Developer", "Scripting");

    private string Bridge => Path.Combine(_env.ContentRootPath, "ResolveScripts", "resolve_bridge.py");

    public object Status()
    {
        var dir = InstallDir();
        var scriptFolder = ResolveExportService.ScriptFolder();
        var (version, studio, name) = Edition();
        return new
        {
            installed = dir != null,
            path = dir,
            version,
            edition = dir == null ? null : studio ? "Studio" : "Free",
            productName = name,
            capabilities = Capabilities(dir != null, studio, InstallerService.UnderIis),
            underIis = InstallerService.UnderIis,
            downloadPage = DownloadPage,
            scriptFolder,
            scriptInstalled = scriptFolder != null && File.Exists(Path.Combine(scriptFolder, ResolveExportService.ScriptFileName)),
            canDrive = dir != null && !InstallerService.UnderIis && _tools.Python != null,
            studio = _probe,
            probedUtc = _probe == null ? (DateTime?)null : _probeUtc,
        };
    }

    private Dictionary<string, string> Env()
    {
        var dir = InstallDir() ?? "";
        var api = ScriptApiDir();
        return new Dictionary<string, string>
        {
            ["RESOLVE_SCRIPT_API"] = api,
            ["RESOLVE_SCRIPT_LIB"] = Path.Combine(dir, "fusionscript.dll"),
            ["PYTHONPATH"] = Path.Combine(api, "Modules"),
            ["PYTHONNOUSERSITE"] = "1",
        };
    }

    private static JsonElement? ResultLine(string output)
    {
        var line = output.Split('\n').Select(l => l.Trim()).LastOrDefault(l => l.StartsWith("RESULT:", StringComparison.Ordinal));
        if (line is null) return null;
        try
        {
            return JsonDocument.Parse(line[7..]).RootElement.Clone();
        }
        catch (JsonException)
        {
            return null;
        }
    }

    /// <summary>asks the running DaVinci Resolve who it is (works only with Studio + external scripting = Local)</summary>
    public async Task<object> ProbeAsync(CancellationToken ct)
    {
        if (InstallDir() is null) return Remember(new { ok = false, error = "DaVinci Resolve is not installed on this PC." });
        if (InstallerService.UnderIis)
            return Remember(new { ok = false, error = "The website runs under IIS (a Windows service) – it can't reach DaVinci Resolve on your desktop. Run the website from Visual Studio / dotnet run to use Resolve Studio automation." });
        var py = _tools.Python ?? throw new ToolMissingException("Python");
        var r = await _run.RunAsync(py, new[] { "-s", Bridge, "probe" }, Path.GetDirectoryName(Bridge), null,
            TimeSpan.FromMinutes(1), ct, Env());
        var res = ResultLine(r.OutputTail);
        if (res is null) return Remember(new { ok = false, error = "No answer from the bridge: " + ToolRunner.LastLines(r.OutputTail, 3) });
        var ok = res.Value.TryGetProperty("ok", out var o) && o.GetBoolean();
        var product = res.Value.TryGetProperty("product", out var p) ? p.GetString() : null;
        if (ok && product != null && !product.Contains("Studio", StringComparison.OrdinalIgnoreCase))
            return Remember(new { ok = false, product, error = "This is the free DaVinci Resolve – automation needs Studio. Use the package / import script instead." });
        return Remember(JsonSerializer.Deserialize<object>(res.Value.GetRawText())!);
    }

    private object Remember(object o)
    {
        _probe = o;
        _probeUtc = DateTime.UtcNow;
        return o;
    }

    public object? Get(string id)
    {
        if (!_items.TryGetValue(id, out var e)) return null;
        lock (e) return new { state = e.State, percent = e.Percent, message = e.Message, url = e.Url };
    }

    /// <summary>
    /// ✕ Cancel (open or render): ends the bridge, tells DaVinci Resolve to stop a running render (bridge "stop"),
    /// deletes the half-rendered file and removes the timeline the website had imported (bridge "remove") – Resolve
    /// stays open, your project is as it was before.
    /// </summary>
    public bool Cancel(string id)
    {
        if (!_items.TryGetValue(id, out var e)) return false;
        bool rendering;
        string? outFile, timeline;
        lock (e)
        {
            if (e.State is "done" or "error" or "cancelled") return false;
            e.State = "cancelled";
            e.Message = e.Rendering ? "Cancelling – stopping the render in DaVinci Resolve…" : "Cancelling – undoing the import in DaVinci Resolve…";
            rendering = e.Rendering;
            outFile = e.OutFile;
            timeline = e.Timeline;
        }
        e.Cts.Cancel();
        _ = Task.Run(async () =>
        {
            var said = new List<string>();
            bool reached = true;
            async Task<JsonElement?> Bridge1(params string[] a)
            {
                var r = await _run.RunAsync(_tools.Python!, new[] { "-s", Bridge }.Concat(a), Path.GetDirectoryName(Bridge), null,
                    TimeSpan.FromMinutes(1), CancellationToken.None, Env());
                return ResultLine(r.OutputTail);
            }
            try
            {
                if (rendering)
                {
                    var res = await Bridge1("stop");
                    if (res is { } rr && rr.TryGetProperty("stopped", out var st) && st.GetBoolean()) said.Add("the render was stopped");
                    else if (res is null || !(res.Value.TryGetProperty("ok", out var ok) && ok.GetBoolean())) reached = false;
                    // the unfinished file (Resolve may hold it for a moment after stopping)
                    if (outFile != null)
                        for (int k = 0; k < 10 && File.Exists(outFile); k++)
                        {
                            try { File.Delete(outFile); }
                            catch (IOException) { await Task.Delay(1000); }
                            catch (UnauthorizedAccessException) { await Task.Delay(1000); }
                        }
                }
                if (timeline != null)
                {
                    // the import may still be finishing inside Resolve right after Cancel: try a few times
                    for (int k = 0; k < 4; k++)
                    {
                        var res = await Bridge1("remove", ProjectName, timeline);
                        if (res is { } rr && rr.TryGetProperty("removed", out var rm) && rm.GetBoolean())
                        {
                            said.Add("the imported timeline was removed");
                            break;
                        }
                        if (res is null || !(res.Value.TryGetProperty("ok", out var ok) && ok.GetBoolean())) { reached = false; break; }
                        await Task.Delay(2000);
                    }
                }
            }
            catch (Exception ex)
            {
                _log.LogWarning(ex, "Could not undo the Resolve action");
                reached = false;
            }
            var msg = said.Count > 0 ? "Cancelled – " + string.Join(", ", said) + "."
                : !reached ? "Cancelled here – DaVinci Resolve did not answer: stop the render / delete the timeline \"" + timeline + "\" there if needed."
                : "Cancelled – nothing had reached DaVinci Resolve yet.";
            lock (e) e.Message = msg;
        });
        return true;
    }

    private static void Set(Entry e, string state, int pct, string msg)
    {
        lock (e)
        {
            if (e.State == "cancelled") return;
            e.State = state;
            e.Percent = Math.Clamp(pct, 0, 100);
            e.Message = msg;
        }
    }

    /// <summary>action "open" (timeline into Resolve, Edit page) or "render" (LUT / grade + render back to the website)</summary>
    public string Start(string jobId, string fcpxml, string title, string action, string? lutFile, string? drxFile, string? preset)
    {
        if (InstallDir() is null) throw new ArgumentException("DaVinci Resolve is not installed on this PC.");
        if (InstallerService.UnderIis) throw new ArgumentException("Under IIS the website can't reach DaVinci Resolve – use the package / import script.");
        if (_tools.Python is null) throw new ToolMissingException("Python");
        var id = Guid.NewGuid().ToString("N")[..12];
        var e = new Entry();
        _items[id] = e;
        _ = Task.Run(() => RunAsync(e, jobId, fcpxml, title, action, lutFile, drxFile, preset));
        return id;
    }

    private async Task RunAsync(Entry e, string jobId, string fcpxml, string title, string action, string? lut, string? drx, string? preset)
    {
        var ct = e.Cts.Token;
        bool entered = false;
        try
        {
            await _gate.WaitAsync(ct);
            entered = true;
            var args = new List<string> { "-s", Bridge, action == "render" ? "render" : "open", fcpxml, ProjectName };
            string? outName = null;
            // the timeline's name is chosen here, so ✕ Cancel can remove exactly this timeline again
            var safeTitle = new string(title.Where(ch => !Path.GetInvalidFileNameChars().Contains(ch)).ToArray()).Trim();
            var timelineName = $"{(safeTitle.Length > 0 ? safeTitle : "Animated video")} {DateTime.Now:HHmmss}";
            lock (e) e.Timeline = timelineName;
            if (action == "render")
            {
                int n = EnhanceService.NextCopyNumber(_paths.OutputDir, jobId);
                outName = $"{jobId}.v{n}";
                args.AddRange(new[] { _paths.OutputDir, outName });
                lock (e)
                {
                    e.OutFile = Path.Combine(_paths.OutputDir, outName + ".mp4");
                    e.Rendering = true;
                }
                if (!string.IsNullOrEmpty(lut)) args.AddRange(new[] { "--lut", lut });
                if (!string.IsNullOrEmpty(drx)) args.AddRange(new[] { "--drx", drx });
                if (!string.IsNullOrEmpty(preset)) args.AddRange(new[] { "--preset", preset });
            }
            args.AddRange(new[] { "--name", timelineName });
            Set(e, "running", 2, "Talking to DaVinci Resolve Studio…");
            var r = await _run.RunAsync(_tools.Python!, args, Path.GetDirectoryName(Bridge), line =>
            {
                if (!line.StartsWith("RESOLVE:", StringComparison.Ordinal)) return;
                var rest = line[8..].Trim();
                var sp = rest.IndexOf(' ');
                if (sp > 0 && int.TryParse(rest[..sp], out var pct)) Set(e, "running", pct, rest[(sp + 1)..]);
            }, TimeSpan.FromHours(4), ct, Env());
            var res = ResultLine(r.OutputTail);
            if (res is null || !(res.Value.TryGetProperty("ok", out var ok) && ok.GetBoolean()))
            {
                var err = res is { } rr && rr.TryGetProperty("error", out var er) ? er.GetString() : ToolRunner.LastLines(r.OutputTail, 3);
                throw new InvalidOperationException(err ?? "DaVinci Resolve did not finish.");
            }
            string? url = null;
            if (outName != null && File.Exists(Path.Combine(_paths.OutputDir, outName + ".mp4")))
            {
                url = $"videos/{outName}.mp4";
                File.WriteAllText(Path.Combine(_paths.OutputDir, outName + ".json"), JsonSerializer.Serialize(new
                {
                    note = "Rendered by DaVinci Resolve Studio", summary = "DaVinci Resolve Studio" +
                        (string.IsNullOrEmpty(lut) ? "" : ", LUT " + Path.GetFileNameWithoutExtension(lut)) +
                        (string.IsNullOrEmpty(drx) ? "" : ", grade " + Path.GetFileNameWithoutExtension(drx)),
                    created = DateTime.UtcNow,
                }));
            }
            lock (e)
            {
                e.State = "done";
                e.Percent = 100;
                e.Message = action == "render" ? "Rendered by DaVinci Resolve Studio." : "Opened in DaVinci Resolve (Edit page).";
                e.Url = url;
            }
        }
        catch (Exception) when (ct.IsCancellationRequested)
        {
        }
        catch (Exception ex)
        {
            _log.LogWarning(ex, "Resolve Studio automation failed");
            Set(e, "error", 100, ex.Message);
        }
        finally
        {
            if (entered) _gate.Release();
        }
    }
}
