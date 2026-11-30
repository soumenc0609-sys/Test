using System.ComponentModel;
using System.Diagnostics;
using AnimatedVideoStudio.Models;
using Microsoft.Extensions.Options;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// Starts install-tools.ps1 with Administrator rights (Windows shows the UAC prompt) and reports its progress.
/// Only available when the website runs on your desktop (dotnet run / VS Code), not under IIS, because a
/// Windows service can't show the permission prompt.
/// </summary>
public sealed class InstallerService
{
    private readonly IWebHostEnvironment _env;
    private readonly ILogger<InstallerService> _log;
    private readonly object _lock = new();
    private Process? _proc;
    private DateTime? _startedUtc;
    private string? _message;

    public InstallerService(IWebHostEnvironment env, ILogger<InstallerService> log)
    {
        _env = env;
        _log = log;
    }

    public static bool UnderIis => !string.IsNullOrEmpty(Environment.GetEnvironmentVariable("APP_POOL_ID"));

    public string ScriptPath => Path.Combine(_env.ContentRootPath, "install-tools.ps1");
    public string LogPath => Path.Combine(_env.ContentRootPath, "App_Data", "install.log");
    /// <summary>install-tools.ps1 stops when this file appears (see Stop-IfCancelled in the script)</summary>
    private string CancelPath => Path.Combine(_env.ContentRootPath, "App_Data", "install.cancel");
    private bool _cancelling;

    /// <summary>
    /// "Cancel": asks the installer to stop. The script checks for the cancel file every 1.5 s while downloading
    /// and between the steps. The hidden "realistic people" installer is also ended directly; the Administrator
    /// window can't be ended by the website (Windows does not allow it), so it stops itself at the next check.
    /// A setup program that is already running (e.g. winget, Python setup) finishes first, so nothing is left half-installed.
    /// </summary>
    public (bool Ok, string Message) Cancel()
    {
        lock (_lock)
        {
            if (!IsRunningUnsafe()) return (false, "The installer is not running.");
            try
            {
                File.WriteAllText(CancelPath, DateTime.UtcNow.ToString("o"));
            }
            catch (IOException)
            {
            }
            _cancelling = true;
            bool ended = false;
            try
            {
                _proc!.Kill(entireProcessTree: true);   // works for the hidden installer (not for the Administrator one)
                _proc.WaitForExit(5000);
                ended = true;
            }
            catch (Exception ex) when (ex is Win32Exception or InvalidOperationException or NotSupportedException)
            {
                // Administrator window: it stops itself at the next check
            }
            if (ended)
            {
                try
                {
                    File.Delete(CancelPath);
                    File.AppendAllText(LogPath, $"{DateTime.Now:HH:mm:ss}  === Cancelled by you - the installer stopped. ==={Environment.NewLine}");
                }
                catch (IOException)
                {
                }
                _message = "Cancelled – what was already installed stays installed. Press Install again later to continue.";
                _cancelling = false;
                return (true, _message);
            }
            _message = "Cancelling… the installer stops after the current step (a running setup program finishes first).";
            return (true, _message);
        }
    }

    public bool Supported => OperatingSystem.IsWindows() && !UnderIis && File.Exists(ScriptPath);

    public bool IsRunning
    {
        get
        {
            lock (_lock) return IsRunningUnsafe();
        }
    }

    public (bool Ok, string Message) Start(string reason)
    {
        lock (_lock)
        {
            if (!Supported)
                return (false, UnderIis
                    ? "Automatic install is not possible while the website runs under IIS. Open an Administrator PowerShell in the project folder and run:  .\\install-tools.ps1 -WithIis"
                    : "install-tools.ps1 was not found in " + _env.ContentRootPath);
            if (IsRunningUnsafe()) return (true, "The installer is already running.");

            Directory.CreateDirectory(Path.GetDirectoryName(LogPath)!);
            try
            {
                if (File.Exists(LogPath) && new FileInfo(LogPath).Length > 1_000_000) File.Delete(LogPath);
                File.AppendAllText(LogPath,
                    $"{Environment.NewLine}===== {DateTime.Now:yyyy-MM-dd HH:mm:ss}  installer started ({reason}) ====={Environment.NewLine}");
            }
            catch (IOException)
            {
                // the log is only for display
            }

            var psi = new ProcessStartInfo("powershell.exe")
            {
                UseShellExecute = true,
                Verb = "runas", // ask Windows for Administrator rights
                Arguments = $"-NoProfile -ExecutionPolicy Bypass -File \"{ScriptPath}\" -LogFile \"{LogPath}\" -Unattended",
                WorkingDirectory = _env.ContentRootPath,
            };
            try
            {
                try { File.Delete(CancelPath); } catch (IOException) { }   // an old "Cancel" does not stop this run
                _cancelling = false;
                _proc = Process.Start(psi);
                _startedUtc = DateTime.UtcNow;
                _message = "Installing… a window shows the progress. This can take 5–15 minutes (Blender is a big download).";
                _log.LogInformation("install-tools.ps1 started ({Reason})", reason);
                return (true, _message);
            }
            catch (Win32Exception ex) when (ex.NativeErrorCode == 1223)
            {
                _message = "The Windows permission prompt was cancelled, so nothing was installed.";
                return (false, _message);
            }
            catch (Exception ex)
            {
                _message = "Could not start the installer: " + ex.Message;
                return (false, _message);
            }
        }
    }

    /// <summary>
    /// Installs only MPFB + the human asset packs ("Realistic people"). This needs no Administrator rights,
    /// so it also works while the website runs under IIS (no permission prompt; runs hidden in the background).
    /// </summary>
    public bool RealisticSupported => OperatingSystem.IsWindows() && File.Exists(ScriptPath);

    public (bool Ok, string Message) StartRealistic(string reason, string toolsDir, string extensionsDir)
    {
        lock (_lock)
        {
            if (!RealisticSupported) return (false, "install-tools.ps1 was not found in " + _env.ContentRootPath);
            if (IsRunningUnsafe()) return (true, "The installer is already running.");
            Directory.CreateDirectory(Path.GetDirectoryName(LogPath)!);
            try
            {
                File.AppendAllText(LogPath,
                    $"{Environment.NewLine}===== {DateTime.Now:yyyy-MM-dd HH:mm:ss}  realistic people install started ({reason}) ====={Environment.NewLine}");
            }
            catch (IOException)
            {
                // the log is only for display
            }

            var psi = new ProcessStartInfo("powershell.exe")
            {
                UseShellExecute = false,
                CreateNoWindow = true,
                Arguments = $"-NoProfile -ExecutionPolicy Bypass -File \"{ScriptPath}\" -RealisticOnly " +
                            $"-ToolsDir \"{toolsDir.TrimEnd('\\')}\" -ExtensionsDir \"{extensionsDir.TrimEnd('\\')}\" " +
                            $"-LogFile \"{LogPath}\" -Unattended",
                WorkingDirectory = _env.ContentRootPath,
            };
            try
            {
                try { File.Delete(CancelPath); } catch (IOException) { }   // an old "Cancel" does not stop this run
                _cancelling = false;
                _proc = Process.Start(psi);
                _startedUtc = DateTime.UtcNow;
                _message = "Installing realistic people (MPFB + human asset packs, about 450 MB). This runs in the background " +
                           "and can take 5–20 minutes depending on the internet speed.";
                _log.LogInformation("install-tools.ps1 -RealisticOnly started ({Reason})", reason);
                return (true, _message);
            }
            catch (Exception ex)
            {
                _message = "Could not start the installer: " + ex.Message;
                return (false, _message);
            }
        }
    }

    public object Status()
    {
        lock (_lock)
        {
            bool running = IsRunningUnsafe();
            int? exitCode = null;
            if (_proc != null && !running)
            {
                try { exitCode = _proc.ExitCode; } catch { /* not available for some elevated processes */ }
            }
            if (!running && _cancelling)   // the Administrator window stopped itself after "Cancel"
            {
                _cancelling = false;
                try { File.Delete(CancelPath); } catch (IOException) { }
                _message = "Cancelled – what was already installed stays installed. Press Install again later to continue.";
            }
            return new
            {
                supported = Supported,
                underIis = UnderIis,
                running,
                cancelling = running && _cancelling,
                started = _startedUtc,
                exitCode,
                message = _message,
                log = ReadTail(60),
                download = running ? ReadProgress() : null,
            };
        }
    }

    /// <summary>Live download status written by install-tools.ps1 every ~1.5 s (file, bytes, total, speed).</summary>
    public sealed record DownloadProgress(string? Name, long Bytes, long Total, double Speed, bool Done);

    private DownloadProgress? ReadProgress()
    {
        try
        {
            var path = Path.Combine(Path.GetDirectoryName(LogPath)!, "install.progress.json");
            if (!File.Exists(path) || File.GetLastWriteTimeUtc(path) < DateTime.UtcNow.AddSeconds(-30)) return null;
            if (_startedUtc is { } s && File.GetLastWriteTimeUtc(path) < s) return null; // from an earlier install
            using var fs = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
            using var sr = new StreamReader(fs, detectEncodingFromByteOrderMarks: true);
            return System.Text.Json.JsonSerializer.Deserialize<DownloadProgress>(sr.ReadToEnd(),
                new System.Text.Json.JsonSerializerOptions { PropertyNameCaseInsensitive = true });
        }
        catch (Exception)
        {
            return null; // being rewritten right now – the next poll gets it
        }
    }

    private bool IsRunningUnsafe()
    {
        try
        {
            return _proc is { HasExited: false };
        }
        catch (InvalidOperationException)
        {
            return false;
        }
    }

    private List<string> ReadTail(int lines)
    {
        try
        {
            if (!File.Exists(LogPath)) return new List<string>();
            using var fs = new FileStream(LogPath, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
            using var sr = new StreamReader(fs, detectEncodingFromByteOrderMarks: true);
            var all = sr.ReadToEnd().Split('\n').Select(l => l.TrimEnd('\r')).Where(l => l.Length > 0).ToList();
            return all.TakeLast(lines).ToList();
        }
        catch (IOException)
        {
            return new List<string>();
        }
    }
}

/// <summary>
/// When the website starts on your desktop and a required tool is missing, starts the installer once
/// (at most every 12 hours, so a failing install doesn't ask for permission on every start).
/// Turn it off with "AutoInstallMissingTools": false in appsettings.json.
/// </summary>
public sealed class AutoInstallOnStartup : BackgroundService
{
    private readonly InstallerService _installer;
    private readonly ToolLocator _tools;
    private readonly IOptionsMonitor<StudioOptions> _o;
    private readonly IWebHostEnvironment _env;
    private readonly ILogger<AutoInstallOnStartup> _log;

    public AutoInstallOnStartup(InstallerService installer, ToolLocator tools, IOptionsMonitor<StudioOptions> o,
        IWebHostEnvironment env, ILogger<AutoInstallOnStartup> log)
    {
        _installer = installer;
        _tools = tools;
        _o = o;
        _env = env;
        _log = log;
    }

    protected override async Task ExecuteAsync(CancellationToken ct)
    {
        await Task.Delay(TimeSpan.FromSeconds(2), ct);
        var missing = _tools.MissingRequired();
        if (missing.Count == 0)
        {
            _log.LogInformation("All required tools found.");
            return;
        }

        _log.LogWarning("Missing tools: {Missing}", string.Join(", ", missing));
        if (!_o.CurrentValue.AutoInstallMissingTools || !_installer.Supported) return;

        var stamp = Path.Combine(_env.ContentRootPath, "App_Data", "install.last-auto");
        if (File.Exists(stamp) && File.GetLastWriteTimeUtc(stamp) > DateTime.UtcNow.AddHours(-12))
        {
            _log.LogWarning("Automatic install was already tried in the last 12 hours – use the button on the page to retry.");
            return;
        }
        Directory.CreateDirectory(Path.GetDirectoryName(stamp)!);
        await File.WriteAllTextAsync(stamp, DateTime.UtcNow.ToString("o"), ct);

        var (_, message) = _installer.Start("automatic at startup – missing: " + string.Join(", ", missing));
        _log.LogWarning("{Message}", message);
    }
}
