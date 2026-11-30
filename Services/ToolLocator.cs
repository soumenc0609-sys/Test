using System.Text.RegularExpressions;
using AnimatedVideoStudio.Models;
using Microsoft.Extensions.Options;

namespace AnimatedVideoStudio.Services;

public sealed class ToolMissingException : InvalidOperationException
{
    public ToolMissingException(string tool) : base(
        $"{tool} is not installed (or its path in appsettings.json is wrong). Click \"Install missing tools\" " +
        "in the status bar at the top of the page, or run install-tools.ps1 in the project folder.")
    {
    }
}

/// <summary>
/// Finds the external programs. Order: the path in appsettings.json (if that file exists) → the usual
/// install folders (the same ones install-tools.ps1 uses) → PATH.
/// Paths are looked up every time, so tools installed while the website runs are found without a restart.
/// </summary>
public sealed class ToolLocator
{
    private static readonly string[] OffWords = { "off", "none", "disabled", "false", "no" };
    private readonly IOptionsMonitor<StudioOptions> _o;
    private readonly string _contentRoot;

    public ToolLocator(IOptionsMonitor<StudioOptions> o, IWebHostEnvironment env)
    {
        _o = o;
        _contentRoot = env.ContentRootPath;
    }

    private StudioOptions O => _o.CurrentValue;
    private string ToolsDir => string.IsNullOrWhiteSpace(O.ToolsFolder) ? @"C:\Tools" : O.ToolsFolder;
    private static string ProgramFiles => Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles);
    private static string LocalAppData => Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
    private static string AppData => Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData);

    public string? EdgeTts => Find(O.EdgeTtsPath, "edge-tts.exe", () =>
        PythonHomes().Select(h => Path.Combine(h, "Scripts", "edge-tts.exe"))
            .Concat(Dirs(Path.Combine(AppData, "Python"), "Python3*").Select(d => Path.Combine(d, "Scripts", "edge-tts.exe"))));

    public string? Blender => Find(O.BlenderPath, "blender.exe", () =>
        new[] { Path.Combine(ToolsDir, "Blender", "blender.exe") }
            .Concat(Dirs(Path.Combine(ProgramFiles, "Blender Foundation"), "Blender*").Select(d => Path.Combine(d, "blender.exe")))
            .Concat(Dirs(ToolsDir, "blender-*").Select(d => Path.Combine(d, "blender.exe"))));

    public string? Ffmpeg => Find(O.FfmpegPath, "ffmpeg.exe", () => new[]
    {
        Path.Combine(ToolsDir, "ffmpeg", "bin", "ffmpeg.exe"),
        @"C:\ffmpeg\bin\ffmpeg.exe",
        Path.Combine(ProgramFiles, "ffmpeg", "bin", "ffmpeg.exe"),
        Path.Combine(LocalAppData, "Microsoft", "WinGet", "Links", "ffmpeg.exe"),
    });

    public bool RhubarbDisabled => OffWords.Contains((O.RhubarbPath ?? "").Trim().ToLowerInvariant());

    public string? Rhubarb => RhubarbDisabled ? null : Find(O.RhubarbPath, "rhubarb.exe", () =>
        new[] { Path.Combine(ToolsDir, "Rhubarb-Lip-Sync", "rhubarb.exe") }
            .Concat(Dirs(ToolsDir, "Rhubarb*").Select(d => Path.Combine(d, "rhubarb.exe"))));

    /// <summary>Python is only needed for edge-tts. Prefer the Python that edge-tts was installed into.</summary>
    public string? Python
    {
        get
        {
            var edge = EdgeTts;
            if (edge != null)
            {
                var home = Path.GetDirectoryName(Path.GetDirectoryName(edge));
                if (home != null && File.Exists(Path.Combine(home, "python.exe"))) return Path.Combine(home, "python.exe");
            }
            foreach (var h in PythonHomes())
            {
                var py = Path.Combine(h, "python.exe");
                if (File.Exists(py)) return py;
            }
            return FindOnPath("python.exe");
        }
    }

    // ------------------------------------------------------------------ realistic people (MPFB)
    public static readonly string[] HumanPacks = { "makehuman_system_assets", "skins01", "skins02", "visemes01", "faceunits01" };

    private string? ConfiguredExtensionsDir
    {
        get
        {
            var c = Environment.ExpandEnvironmentVariables((O.BlenderExtensionsFolder ?? "").Trim().Trim('"'));
            return c.Length > 0 && Path.IsPathRooted(c) ? c : null;
        }
    }

    /// <summary>Shared folder (desktop + IIS), filled by install-tools.ps1 run as Administrator.</summary>
    private string SharedExtensionsDir => Path.Combine(ToolsDir, "BlenderExtensions");

    /// <summary>
    /// The website's own folder: used when the website (e.g. the IIS app pool) may not write to the shared
    /// folder, so "Install realistic people" works without Administrator rights. App_Data is already writable
    /// for the website (it keeps the videos there).
    /// </summary>
    private string LocalExtensionsDir => Path.Combine(_contentRoot, "App_Data", "BlenderExtensions");

    private static bool HasMpfb(string dir) =>
        File.Exists(Path.Combine(dir, "user_default", "mpfb", "blender_manifest.toml"));

    /// <summary>Folder given to Blender as BLENDER_USER_EXTENSIONS (MPFB lives in its "user_default" repository).
    /// Order: appsettings.json → the shared folder if MPFB is there → the website's App_Data copy → shared.</summary>
    public string ExtensionsDir
    {
        get
        {
            var c = ConfiguredExtensionsDir;
            if (c != null) return c;
            if (HasMpfb(SharedExtensionsDir)) return SharedExtensionsDir;
            if (HasMpfb(LocalExtensionsDir)) return LocalExtensionsDir;
            return SharedExtensionsDir;
        }
    }

    /// <summary>Where "Install realistic people" puts MPFB: a folder the current user can write to.</summary>
    public string ExtensionsInstallDir
    {
        get
        {
            var c = ConfiguredExtensionsDir;
            if (c != null) return c;
            if (HasMpfb(SharedExtensionsDir) || CanWrite(SharedExtensionsDir)) return SharedExtensionsDir;
            return LocalExtensionsDir;
        }
    }

    public string ToolsFolder => ToolsDir;

    public string MpfbDir => Path.Combine(ExtensionsDir, "user_default", "mpfb");
    public string MpfbDataDir => Path.Combine(ExtensionsDir, ".user", "user_default", "mpfb", "data");
    public bool MpfbInstalled => File.Exists(Path.Combine(MpfbDir, "blender_manifest.toml"));

    /// <summary>Asset packs install-tools.ps1 has not unpacked yet (it leaves a ".pack-name" marker for each).</summary>
    public List<string> MissingHumanPacks() =>
        HumanPacks.Where(p => !File.Exists(Path.Combine(MpfbDataDir, ".pack-" + p))).ToList();

    private static bool CanWrite(string dir)
    {
        try
        {
            Directory.CreateDirectory(dir);
            var probe = Path.Combine(dir, ".write-test-" + Guid.NewGuid().ToString("N"));
            File.WriteAllText(probe, "ok");
            File.Delete(probe);
            return true;
        }
        catch (Exception)
        {
            return false;
        }
    }

    /// <summary>Required tools that cannot be found (used before a job starts and at startup).</summary>
    public List<string> MissingRequired(string ttsEngine = "edge", string? style = null)
    {
        var missing = new List<string>();
        if (ttsEngine is "edge" or "edgechat" && EdgeTts is null) missing.Add("edge-tts (voices)");
        if (RealisticService.Is(style))
        {
            if (Blender is null) missing.Add("Blender (animation)");
            if (!MpfbInstalled) missing.Add("MPFB (realistic people)");
            var packs = MissingHumanPacks();
            if (packs.Count > 0) missing.Add("human asset packs (" + string.Join(", ", packs) + ")");
        }
        else if (Renderer2DService.Is2D(style))
        {
            // the 2D story-cartoon style draws with Python + Pillow, no Blender needed
            if (Python is null) missing.Add("Python (2D cartoon)");
        }
        else if (Blender is null) missing.Add("Blender (animation)");
        if (Ffmpeg is null) missing.Add("ffmpeg (video)");
        return missing;
    }

    // ------------------------------------------------------------------------------------ helpers

    private IEnumerable<string> PythonHomes() =>
        Dirs(ProgramFiles, "Python3*")
            .Concat(Dirs(Path.Combine(LocalAppData, "Programs", "Python"), "Python3*"))
            .Concat(Dirs(ToolsDir, "Python3*"))
            .Concat(Dirs(@"C:\", "Python3*"));

    private static string? Find(string? configured, string exeName, Func<IEnumerable<string>> candidates)
    {
        var c = (configured ?? "").Trim().Trim('"');
        if (c.Length > 0 && !OffWords.Contains(c.ToLowerInvariant()))
        {
            c = Environment.ExpandEnvironmentVariables(c);
            if (Path.IsPathRooted(c))
            {
                if (File.Exists(c)) return c;
            }
            else if (FindOnPath(c) is { } onPath)
            {
                return onPath;
            }
        }

        foreach (var p in candidates())
            if (File.Exists(p)) return p;

        return FindOnPath(exeName);
    }

    private static string? FindOnPath(string name)
    {
        if (!Path.HasExtension(name)) name += ".exe";
        var path = Environment.GetEnvironmentVariable("PATH") ?? "";
        foreach (var dir in path.Split(Path.PathSeparator, StringSplitOptions.RemoveEmptyEntries))
        {
            // WindowsApps holds the Microsoft Store "python.exe" stub that only opens the Store
            if (dir.Contains(@"\WindowsApps", StringComparison.OrdinalIgnoreCase)) continue;
            try
            {
                var full = Path.Combine(dir.Trim().Trim('"'), name);
                if (File.Exists(full)) return full;
            }
            catch (ArgumentException)
            {
                // a broken PATH entry
            }
        }
        return null;
    }

    /// <summary>Sub-folders that match a pattern, newest version first ("Blender 4.5" before "Blender 4.2").</summary>
    private static IEnumerable<string> Dirs(string parent, string pattern)
    {
        try
        {
            if (!Directory.Exists(parent)) return Array.Empty<string>();
            return Directory.EnumerateDirectories(parent, pattern)
                .OrderByDescending(d => VersionOf(Path.GetFileName(d)))
                .ThenByDescending(d => d, StringComparer.OrdinalIgnoreCase)
                .ToList();
        }
        catch (Exception)
        {
            return Array.Empty<string>();
        }
    }

    private static Version VersionOf(string name)
    {
        var m = Regex.Match(name, @"\d+(?:\.\d+){0,3}");
        if (!m.Success) return new Version(0, 0);
        var v = m.Value.Contains('.') ? m.Value : m.Value + ".0";
        // "Python312" → 312.0, good enough for ordering within one family
        return Version.TryParse(v, out var parsed) ? parsed : new Version(0, 0);
    }
}
