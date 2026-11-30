using System.ComponentModel;
using System.Diagnostics;
using System.IO.Compression;
using System.Text.RegularExpressions;
using Microsoft.Win32;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// "🎬 DaVinci Resolve" in the top bar: checks this PC against Blackmagic's requirements and installs DaVinci Resolve
/// semi-automatically. Blackmagic only hands out the installer after its registration form, so the person downloads it
/// on the official page; this service then finds it in their Downloads folder, unpacks the zip, starts the setup
/// (Windows asks for Administrator rights) and checks again when the setup closes.
/// </summary>
public sealed partial class ResolveSetupService
{
    private const long MinRamBytes = 16L << 30;        // Blackmagic: 16 GB system memory (32 GB with Fusion)
    private const long MinVramBytes = 2L << 30;        // Blackmagic: 2 GB GPU memory
    private const long NeedDiskBytes = 15L << 30;      // unpacked installer (~3 GB) + the program (~5 GB) + headroom

    private readonly string _workDir;
    private readonly ILogger<ResolveSetupService> _log;
    private readonly object _lock = new();
    private string _state = "idle", _message = "";     // idle | unpacking | running | done | error | cancelled
    private int _percent;
    private CancellationTokenSource? _cts;

    public ResolveSetupService(IWebHostEnvironment env, ILogger<ResolveSetupService> log)
    {
        _workDir = Path.Combine(env.ContentRootPath, "App_Data", "resolve-setup");
        _log = log;
    }

    [GeneratedRegex(@"^DaVinci_Resolve(_Studio)?_.*Windows.*\.(zip|exe)$", RegexOptions.IgnoreCase)]
    private static partial Regex InstallerName();

    // ------------------------------------------------------------------ the Downloads folder (it can be moved)
    public static string DownloadsDir()
    {
        if (OperatingSystem.IsWindows())
        {
            try
            {
                using var k = Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders");
                if (k?.GetValue("{374DE290-123F-4565-9164-39C4925E467B}") is string s)
                {
                    var p = Environment.ExpandEnvironmentVariables(s);
                    if (Directory.Exists(p)) return p;
                }
            }
            catch (Exception ex) when (ex is System.Security.SecurityException or UnauthorizedAccessException or IOException) { }
        }
        return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), "Downloads");
    }

    private static FileInfo? FindInstaller()
    {
        var dir = DownloadsDir();
        if (!Directory.Exists(dir)) return null;
        try
        {
            return new DirectoryInfo(dir).EnumerateFiles()
                .Where(f => InstallerName().IsMatch(f.Name))
                .OrderByDescending(f => f.LastWriteTimeUtc)
                .FirstOrDefault();
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException) { return null; }
    }

    /// <summary>The browser still writes into the file while it downloads – then it can't be opened exclusively.</summary>
    private static bool StillDownloading(FileInfo f)
    {
        try
        {
            using var _ = f.Open(FileMode.Open, FileAccess.Read, FileShare.None);
            return false;
        }
        catch (IOException) { return true; }
        catch (UnauthorizedAccessException) { return false; }
    }

    // ------------------------------------------------------------------ system check
    private static List<object> SystemCheck()
    {
        var checks = new List<object>();
        void Add(string name, string value, string level, string hint = "") => checks.Add(new { name, value, level, hint });

        var win = Environment.OSVersion.Version;
        var is64 = Environment.Is64BitOperatingSystem;
        Add("Windows", $"{(win.Build >= 22000 ? "Windows 11" : win.Major >= 10 ? "Windows 10" : "Windows " + win)} · {(is64 ? "64-bit" : "32-bit")} (build {win.Build})",
            OperatingSystem.IsWindows() && win.Major >= 10 && is64 ? "ok" : "bad",
            "DaVinci Resolve needs 64-bit Windows 10 or 11.");

        var ram = GC.GetGCMemoryInfo().TotalAvailableMemoryBytes;
        Add("Memory (RAM)", Gb(ram), ram >= MinRamBytes - (1L << 30) ? "ok" : ram >= (8L << 30) ? "warn" : "bad",
            "Blackmagic asks for 16 GB (32 GB when you use Fusion). Less works for small projects but can be slow.");

        var gpus = Gpus();
        if (gpus.Count == 0) Add("Graphics card", "not found", "warn", "Resolve needs a GPU with at least 2 GB of memory and an up-to-date driver.");
        foreach (var (gpuName, vram) in gpus)
            Add("Graphics card", vram > 0 ? $"{gpuName} · {Gb(vram)}" : gpuName,
                vram == 0 ? "warn" : vram >= MinVramBytes ? "ok" : "bad",
                "Resolve needs at least 2 GB of GPU memory (NVIDIA, AMD or Intel Arc/Iris Xe with a current driver).");

        try
        {
            var root = Path.GetPathRoot(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles)) ?? @"C:\";
            var free = new DriveInfo(root).AvailableFreeSpace;
            Add($"Free space on {root.TrimEnd('\\')}", Gb(free), free >= NeedDiskBytes ? "ok" : free >= (8L << 30) ? "warn" : "bad",
                "About 15 GB free is needed: the unpacked installer plus the program.");
        }
        catch (Exception ex) when (ex is IOException or ArgumentException or UnauthorizedAccessException) { }
        return checks;
    }

    private static List<(string, long)> Gpus()
    {
        var list = new List<(string, long)>();
        if (!OperatingSystem.IsWindows()) return list;
        try
        {
            using var cls = Registry.LocalMachine.OpenSubKey(@"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}");
            if (cls is null) return list;
            foreach (var sub in cls.GetSubKeyNames().Where(n => n.Length == 4 && n.All(char.IsDigit)))
            {
                using var k = cls.OpenSubKey(sub);
                if (k?.GetValue("DriverDesc") is not string desc) continue;
                if (desc.Contains("Basic Display", StringComparison.OrdinalIgnoreCase) || desc.Contains("Remote", StringComparison.OrdinalIgnoreCase)) continue;
                long mem = k.GetValue("HardwareInformation.qwMemorySize") switch
                {
                    long l => l,
                    byte[] b when b.Length >= 8 => BitConverter.ToInt64(b, 0),
                    _ => 0,
                };
                if (mem == 0)
                    mem = k.GetValue("HardwareInformation.MemorySize") switch
                    {
                        int i => (uint)i,
                        byte[] b when b.Length >= 4 => BitConverter.ToUInt32(b, 0),
                        _ => 0,
                    };
                if (!list.Any(g => g.Item1 == desc)) list.Add((desc, mem));
            }
        }
        catch (Exception ex) when (ex is System.Security.SecurityException or UnauthorizedAccessException or IOException) { }
        return list;
    }

    private static string Gb(long bytes) => $"{bytes / (double)(1L << 30):0.#} GB";

    // ------------------------------------------------------------------ status
    public object Status()
    {
        var dir = ResolveStudioService.InstallDir();
        var f = FindInstaller();
        lock (_lock)
            return new
            {
                installed = dir != null,
                path = dir,
                underIis = InstallerService.UnderIis,
                downloadPage = ResolveStudioService.DownloadPage,
                downloads = DownloadsDir(),
                installer = f is null ? null : new
                {
                    name = f.Name,
                    path = f.FullName,
                    size = Gb(f.Length),
                    downloading = _state != "unpacking" && StillDownloading(f),   // while unpacking, the zip is open here
                },
                checks = SystemCheck(),
                state = _state,
                message = _message,
                percent = _percent,
            };
    }

    // ------------------------------------------------------------------ install
    public void Start()
    {
        if (!OperatingSystem.IsWindows()) throw new InvalidOperationException("DaVinci Resolve setup only runs on Windows here.");
        if (InstallerService.UnderIis)
            throw new InvalidOperationException("The website runs under IIS, which can't open a setup window. Double-click the installer in your Downloads folder instead.");
        var f = FindInstaller() ?? throw new InvalidOperationException(
            $"No DaVinci Resolve installer in {DownloadsDir()} yet. Download it on the official page first.");
        if (StillDownloading(f)) throw new InvalidOperationException("The installer is still downloading – wait until the browser has finished.");
        lock (_lock)
        {
            if (_state is "unpacking" or "running") throw new InvalidOperationException("The setup is already running.");
            _cts?.Dispose();
            _cts = new CancellationTokenSource();
            Set("unpacking", f.Extension.Equals(".zip", StringComparison.OrdinalIgnoreCase) ? "Unpacking the installer…" : "Starting the setup…", 1);
        }
        var ct = _cts.Token;
        _ = Task.Run(() => RunAsync(f, ct));
    }

    public bool Cancel()
    {
        lock (_lock)
        {
            if (_state != "unpacking") return false;   // the setup window itself is closed by the person
            _cts?.Cancel();
            return true;
        }
    }

    private void Set(string state, string message, int percent)
    {
        lock (_lock) { _state = state; _message = message; _percent = percent; }
    }

    private async Task RunAsync(FileInfo f, CancellationToken ct)
    {
        string? unpacked = null;
        try
        {
            var exe = f.FullName;
            if (f.Extension.Equals(".zip", StringComparison.OrdinalIgnoreCase))
            {
                unpacked = Path.Combine(_workDir, Path.GetFileNameWithoutExtension(f.Name));
                exe = await UnpackAsync(f.FullName, unpacked, ct);
            }

            Set("running", "The DaVinci Resolve setup is open – press Yes on the Windows prompt, then follow the setup window.", 100);
            Process? p;
            try
            {
                p = Process.Start(new ProcessStartInfo(exe) { UseShellExecute = true, Verb = "runas", WorkingDirectory = Path.GetDirectoryName(exe)! });
            }
            catch (Win32Exception ex) when (ex.NativeErrorCode == 1223)
            {
                Set("cancelled", "You pressed No on the Windows prompt – the setup was not started.", 100);
                return;
            }
            if (p is null) { Set("error", "Windows did not start the setup.", 100); return; }
            await p.WaitForExitAsync(CancellationToken.None);

            if (ResolveStudioService.InstallDir() is { } dir)
                Set("done", $"✅ DaVinci Resolve is installed ({dir}). If the setup asked for a restart, restart the PC before opening it.", 100);
            else
                Set("error", "The setup window was closed, but DaVinci Resolve is not installed. Press Install to start it again.", 100);
        }
        catch (OperationCanceledException)
        {
            Set("cancelled", "Cancelled – the half-unpacked installer was deleted.", 100);
        }
        catch (Exception ex) when (ex is IOException or InvalidDataException or UnauthorizedAccessException or Win32Exception or InvalidOperationException)
        {
            _log.LogWarning(ex, "DaVinci Resolve setup failed");
            Set("error", ex.Message, 100);
        }
        finally
        {
            // the unpacked copy (several GB) is not needed after the setup – the zip stays in Downloads
            if (unpacked != null)
                try { if (Directory.Exists(unpacked)) Directory.Delete(unpacked, true); }
                catch (Exception ex) when (ex is IOException or UnauthorizedAccessException) { _log.LogInformation("Could not delete {Dir}: {Msg}", unpacked, ex.Message); }
        }
    }

    private async Task<string> UnpackAsync(string zipPath, string dest, CancellationToken ct)
    {
        if (Directory.Exists(dest)) Directory.Delete(dest, true);
        Directory.CreateDirectory(dest);
        using var zip = ZipFile.OpenRead(zipPath);
        var total = Math.Max(1, zip.Entries.Sum(e => e.Length));
        long done = 0;
        var buf = new byte[1 << 20];
        string? exe = null;
        var root = Path.GetFullPath(dest) + Path.DirectorySeparatorChar;
        foreach (var e in zip.Entries)
        {
            var target = Path.GetFullPath(Path.Combine(dest, e.FullName));
            if (!target.StartsWith(root, StringComparison.OrdinalIgnoreCase)) continue;   // never write outside the folder
            if (string.IsNullOrEmpty(e.Name)) { Directory.CreateDirectory(target); continue; }
            Directory.CreateDirectory(Path.GetDirectoryName(target)!);
            await using (var src = e.Open())
            await using (var dst = File.Create(target))
            {
                int n;
                while ((n = await src.ReadAsync(buf, ct)) > 0)
                {
                    await dst.WriteAsync(buf.AsMemory(0, n), ct);
                    done += n;
                    Set("unpacking", $"Unpacking the installer… {Gb(done)} of {Gb(total)}", (int)Math.Clamp(done * 98 / total, 1, 98));
                }
            }
            if (e.Name.EndsWith(".exe", StringComparison.OrdinalIgnoreCase) && e.Name.StartsWith("DaVinci", StringComparison.OrdinalIgnoreCase))
                exe = target;
        }
        exe ??= Directory.EnumerateFiles(dest, "*.exe", SearchOption.AllDirectories).FirstOrDefault();
        return exe ?? throw new InvalidDataException("The zip has no setup program inside – download the installer again.");
    }
}
