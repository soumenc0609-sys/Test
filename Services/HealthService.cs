using System.Net.Sockets;
using System.Runtime.InteropServices;
using AnimatedVideoStudio.Models;
using Microsoft.Extensions.Options;

namespace AnimatedVideoStudio.Services;

public sealed record ToolCheck(string Key, string Name, string Role, bool Ok, bool Optional, string Detail,
    string? Path, string? Help);

public sealed record HealthReport(bool Ready, int MissingRequired, int MissingOptional, bool CanAutoInstall,
    string InstallHint, DateTime CheckedUtc, IReadOnlyList<ToolCheck> Items)
{
    /// <summary>MPFB or a human asset pack is missing ("Realistic people" type can't be used yet).</summary>
    public bool RealisticMissing { get; init; }
    /// <summary>The page may show "Install realistic people" (no admin rights needed, also under IIS).</summary>
    public bool CanInstallRealistic { get; init; }
}

/// <summary>Checks that every program the website needs is installed and actually runs.</summary>
public sealed class HealthService
{
    private static readonly TimeSpan CacheFor = TimeSpan.FromSeconds(30);

    private readonly ToolLocator _tools;
    private readonly ToolRunner _run;
    private readonly StudioPaths _paths;
    private readonly IOptionsMonitor<StudioOptions> _o;
    private readonly Renderer2DService _r2d;
    private readonly SemaphoreSlim _gate = new(1, 1);
    private HealthReport? _last;

    public HealthService(ToolLocator tools, ToolRunner run, StudioPaths paths, IOptionsMonitor<StudioOptions> o, Renderer2DService r2d)
    {
        _r2d = r2d;
        _tools = tools;
        _run = run;
        _paths = paths;
        _o = o;
    }

    public async Task<HealthReport> GetAsync(bool refresh)
    {
        await _gate.WaitAsync();
        try
        {
            if (!refresh && _last != null && DateTime.UtcNow - _last.CheckedUtc < CacheFor) return _last;
            _last = await CheckAsync();
            return _last;
        }
        finally
        {
            _gate.Release();
        }
    }

    public void Invalidate() => _last = null;

    private async Task<HealthReport> CheckAsync()
    {
        const string script = "Run install-tools.ps1 (or click \"Install missing tools\").";
        var o = _o.CurrentValue;
        var edgePath = _tools.EdgeTts;
        var pyPath = _tools.Python;

        var tasks = new List<Task<ToolCheck>>
        {
            Task.FromResult(new ToolCheck("dotnet", ".NET", "runs the website", true, false,
                RuntimeInformation.FrameworkDescription, null, null)),
            Task.FromResult(pyPath != null
                ? new ToolCheck("python", "Python", "needed by edge-tts", true, false, "Found", pyPath, null)
                : new ToolCheck("python", "Python", "needed by edge-tts", edgePath != null, false,
                    edgePath != null ? "Not found separately, but edge-tts is installed" : "Not found",
                    null, script + " Or install Python 3.12 from python.org (tick \"Install for all users\").")),
            Exe("edge-tts", "edge-tts", "Microsoft voices", edgePath, "--help", false,
                script + " Or: pip install edge-tts", _ => "Installed"),
            Exe("blender", "Blender", "3D cartoon styles (optional for the 2D style)", _tools.Blender, "--version", true,
                script + " Or download Blender 4.5 LTS from blender.org."),
            PillowAsync(),
            Exe("ffmpeg", "ffmpeg", "video", _tools.Ffmpeg, "-version", false,
                script + " Or download from gyan.dev/ffmpeg/builds.",
                first => first.Length > 60 ? first[..60] : first),
            _tools.RhubarbDisabled
                ? Task.FromResult(new ToolCheck("rhubarb", "Rhubarb", "lip-sync", false, true,
                    "Turned off in appsettings.json (RhubarbPath = \"off\") – volume-based mouth movement is used",
                    null, null))
                : Exe("rhubarb", "Rhubarb", "lip-sync", _tools.Rhubarb, "--version", true,
                    "Optional. Without it the mouth moves by loudness. " + script),
            InternetAsync(),
        };

        var items = (await Task.WhenAll(tasks)).ToList();
        items.Add(Storage());
        items.Add(new ToolCheck("script", "Blender script", "builds the cartoon", File.Exists(_paths.BlenderScript), false,
            File.Exists(_paths.BlenderScript) ? "Found" : "Missing: " + _paths.BlenderScript, _paths.BlenderScript,
            "BlenderScripts\\make_cartoon.py must be next to the website. Rebuild / republish."));
        items.Add(new ToolCheck("script2d", "2D renderer", "draws the 2D story cartoon", File.Exists(_paths.Renderer2DScript), false,
            File.Exists(_paths.Renderer2DScript) ? "Found" : "Missing: " + _paths.Renderer2DScript, _paths.Renderer2DScript,
            "The Renderer2D folder must be next to the website. Rebuild / republish."));
        var packs = _tools.MissingHumanPacks();
        items.Add(new ToolCheck("mpfb", "MPFB", "realistic people (MakeHuman for Blender)", _tools.MpfbInstalled, true,
            _tools.MpfbInstalled ? "Installed" : "Not installed – needed only for the \"Realistic people\" type",
            _tools.MpfbInstalled ? _tools.MpfbDir : null,
            "Click \"Install realistic people\" in the status bar (no Administrator rights needed), or run install-tools.ps1."));
        items.Add(new ToolCheck("humanpacks", "Human assets", "realistic skins, eyes, hair, clothes, lip-sync", packs.Count == 0, true,
            packs.Count == 0 ? "All packs installed" : "Missing: " + string.Join(", ", packs),
            packs.Count == 0 ? _tools.MpfbDataDir : null,
            "Free CC0 MakeHuman asset packs, about 450 MB. Click \"Install realistic people\" in the status bar."));
        items.Add(new ToolCheck("realscript", "Realistic renderer", "builds the realistic people", File.Exists(_paths.RealisticScript), true,
            File.Exists(_paths.RealisticScript) ? "Found" : "Missing: " + _paths.RealisticScript, _paths.RealisticScript,
            "BlenderScripts\\make_realistic.py must be next to the website. Rebuild / republish."));
        bool mp = File.Exists(Path.Combine(_paths.PyLibDir, ".ok-mediapipe")) && Directory.Exists(Path.Combine(_paths.PyLibDir, "mediapipe"));
        items.Add(new ToolCheck("photo", "Photo analysis", "make characters from a photo (MediaPipe)", mp, true,
            mp ? "Installed" : "Installed automatically the first time you upload a character photo",
            mp ? _paths.PyLibDir : null, null));
        items.Add(new ToolCheck("google", "Google TTS", "optional voices", !string.IsNullOrWhiteSpace(o.GoogleTtsApiKey), true,
            string.IsNullOrWhiteSpace(o.GoogleTtsApiKey) ? "No API key (optional)" : "API key set", null,
            "Optional. Add the key under ⚙ Settings (API keys) in this bar to use Google WaveNet voices."));

        int missingRequired = items.Count(i => !i.Optional && !i.Ok);
        int missingOptional = items.Count(i => i.Optional && !i.Ok && i.Key != "google" && i.Key != "photo"
                                               && !(i.Key == "rhubarb" && _tools.RhubarbDisabled));
        var hint = InstallerService.UnderIis
            ? "The website runs under IIS, so it can't install programs itself. Open an Administrator PowerShell in the project folder and run:  .\\install-tools.ps1 -WithIis"
            : "Run in the project folder:  powershell -ExecutionPolicy Bypass -File .\\install-tools.ps1";

        return new HealthReport(missingRequired == 0, missingRequired, missingOptional, false, hint, DateTime.UtcNow, items)
        {
            RealisticMissing = !_tools.MpfbInstalled || packs.Count > 0,
        };
    }

    private async Task<ToolCheck> PillowAsync()
    {
        bool ok = await _r2d.PillowInstalledAsync();
        return new ToolCheck("pillow", "Pillow", "draws the 2D story cartoon", ok, false,
            ok ? "Installed" : (_tools.Python is null ? "Python not found" : "Not installed (it is installed automatically on the first 2D video)"),
            null, "Run in a terminal:  py -m pip install pillow   (or run install-tools.ps1)");
    }

    private async Task<ToolCheck> Exe(string key, string name, string role, string? path, string arg, bool optional,
        string help, Func<string, string>? describe = null)
    {
        if (path is null) return new ToolCheck(key, name, role, false, optional, "Not installed", null, help);
        try
        {
            var r = await _run.RunAsync(path, new[] { arg }, null, null, TimeSpan.FromSeconds(30), CancellationToken.None);
            var first = r.OutputTail.Split('\n').Select(l => l.Trim()).FirstOrDefault(l => l.Length > 0) ?? "";
            if (r.ExitCode != 0)
                return new ToolCheck(key, name, role, false, optional, $"Found but does not run (exit code {r.ExitCode}) {first}", path, help);
            return new ToolCheck(key, name, role, true, optional, describe?.Invoke(first) ?? first, path, null);
        }
        catch (Exception ex)
        {
            return new ToolCheck(key, name, role, false, optional, ex.Message, path, help);
        }
    }

    private static async Task<ToolCheck> InternetAsync()
    {
        // edge-tts streams the Microsoft voices from this server
        const string host = "speech.platform.bing.com";
        try
        {
            using var tcp = new TcpClient();
            using var cts = new CancellationTokenSource(TimeSpan.FromSeconds(5));
            await tcp.ConnectAsync(host, 443, cts.Token);
            return new ToolCheck("internet", "Internet", "voices are made online", true, false, "Connected", null, null);
        }
        catch (Exception)
        {
            return new ToolCheck("internet", "Internet", "voices are made online", false, false,
                $"Cannot reach {host}", null, "edge-tts and Google TTS need internet. Check the connection / firewall / proxy.");
        }
    }

    private ToolCheck Storage()
    {
        try
        {
            var probe = Path.Combine(_paths.WorkDir, ".write-test");
            File.WriteAllText(probe, "ok");
            File.Delete(probe);
            var root = Path.GetPathRoot(_paths.OutputDir)!;
            double gb = new DriveInfo(root).AvailableFreeSpace / 1024.0 / 1024 / 1024;
            bool ok = gb >= 1.0;
            return new ToolCheck("storage", "Storage", "videos and frames", ok, false,
                $"{gb:0.0} GB free on {root} · videos in {_paths.OutputDir}", _paths.OutputDir,
                ok ? null : "Less than 1 GB free. Rendering needs space for PNG frames – free some disk space.");
        }
        catch (Exception ex)
        {
            return new ToolCheck("storage", "Storage", "videos and frames", false, false,
                "Cannot write to App_Data: " + ex.Message, _paths.OutputDir,
                "Give the website's user (IIS app pool) Modify rights on the App_Data folder.");
        }
    }
}
