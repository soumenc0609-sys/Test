using System.Collections.Concurrent;
using System.ComponentModel;
using System.Diagnostics;
using System.Text;

namespace AnimatedVideoStudio.Services;

public sealed record ToolResult(int ExitCode, string OutputTail);

/// <summary>
/// Every tool the website starts (Blender, ffmpeg, edge-tts, Python …) is put in one Windows "job" that is
/// closed when the website process ends – Windows then ends those tools too. Without it, stopping the website
/// (Visual Studio "Stop", an IIS recycle, a crash) left Blender rendering for hours with nobody waiting for it.
/// </summary>
internal static class ChildProcessGuard
{
    [System.Runtime.InteropServices.DllImport("kernel32.dll", CharSet = System.Runtime.InteropServices.CharSet.Unicode)]
    private static extern IntPtr CreateJobObject(IntPtr attributes, string? name);
    [System.Runtime.InteropServices.DllImport("kernel32.dll")]
    private static extern bool SetInformationJobObject(IntPtr job, int infoClass, ref ExtendedLimits info, int length);
    [System.Runtime.InteropServices.DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);

    [System.Runtime.InteropServices.StructLayout(System.Runtime.InteropServices.LayoutKind.Sequential)]
    private struct BasicLimits
    {
        public long PerProcessUserTimeLimit, PerJobUserTimeLimit;
        public uint LimitFlags;
        public UIntPtr MinimumWorkingSetSize, MaximumWorkingSetSize;
        public uint ActiveProcessLimit;
        public UIntPtr Affinity;
        public uint PriorityClass, SchedulingClass;
    }

    [System.Runtime.InteropServices.StructLayout(System.Runtime.InteropServices.LayoutKind.Sequential)]
    private struct IoCounters
    {
        public ulong ReadOperationCount, WriteOperationCount, OtherOperationCount, ReadTransferCount, WriteTransferCount, OtherTransferCount;
    }

    [System.Runtime.InteropServices.StructLayout(System.Runtime.InteropServices.LayoutKind.Sequential)]
    private struct ExtendedLimits
    {
        public BasicLimits Basic;
        public IoCounters Io;
        public UIntPtr ProcessMemoryLimit, JobMemoryLimit, PeakProcessMemoryUsed, PeakJobMemoryUsed;
    }

    private const int ExtendedLimitInformation = 9;
    private const uint KillOnJobClose = 0x2000;
    private static readonly Lazy<IntPtr> Job = new(Create);

    private static IntPtr Create()
    {
        if (!OperatingSystem.IsWindows()) return IntPtr.Zero;
        var job = CreateJobObject(IntPtr.Zero, null);   // the handle stays open as long as the website runs
        if (job == IntPtr.Zero) return IntPtr.Zero;
        var info = new ExtendedLimits { Basic = new BasicLimits { LimitFlags = KillOnJobClose } };
        return SetInformationJobObject(job, ExtendedLimitInformation, ref info,
            System.Runtime.InteropServices.Marshal.SizeOf<ExtendedLimits>()) ? job : IntPtr.Zero;
    }

    [System.Runtime.InteropServices.DllImport("kernel32.dll")]
    private static extern bool TerminateJobObject(IntPtr job, uint exitCode);

    /// <summary>⏹ ends every tool the website started and all their child processes at once (also ones whose parent
    /// already ended, like the drawing workers of a stopped render). The website itself is not in the job.</summary>
    public static bool KillAll()
    {
        try
        {
            return Job.IsValueCreated && Job.Value != IntPtr.Zero && TerminateJobObject(Job.Value, 1);
        }
        catch (Exception)
        {
            return false;
        }
    }

    /// <summary>adds a just-started tool (its own child processes follow automatically)</summary>
    public static void Add(Process p)
    {
        try
        {
            var job = Job.Value;
            if (job != IntPtr.Zero) AssignProcessToJobObject(job, p.Handle);   // fails harmlessly if not allowed
        }
        catch (Exception ex) when (ex is InvalidOperationException or System.ComponentModel.Win32Exception)
        {
            // the tool already ended
        }
    }
}

/// <summary>Starts command-line tools (edge-tts, Blender, Rhubarb, ffmpeg) and streams their output.</summary>
public sealed class ToolRunner
{
    private readonly ILogger<ToolRunner> _log;
    public ToolRunner(ILogger<ToolRunner> log) => _log = log;

    /// <summary>every tool (Blender, ffmpeg, Python …) running for the website right now, whoever started it</summary>
    private static readonly ConcurrentDictionary<int, Process> AllRunning = new();
    public static int RunningCount => AllRunning.Count;

    /// <summary>⏹ Stop everything: ends every running tool with its child processes (also frozen / paused ones), so the
    /// processor and the graphics card are free again. Returns how many were ended.</summary>
    public static int KillAll()
    {
        int n = 0;
        foreach (var (pid, p) in AllRunning.ToArray())
        {
            try
            {
                if (!p.HasExited)
                {
                    p.Kill(entireProcessTree: true);
                    n++;
                }
            }
            catch (Exception ex) when (ex is InvalidOperationException or Win32Exception or NotSupportedException)
            {
                // already gone
            }
            AllRunning.TryRemove(pid, out _);
        }
        ChildProcessGuard.KillAll();   // … and whatever their child processes left behind
        return n;
    }

    public async Task<ToolResult> RunAsync(string exe, IEnumerable<string> args, string? workDir,
        Action<string>? onLine, TimeSpan timeout, CancellationToken ct, IReadOnlyDictionary<string, string>? env = null)
    {
        var psi = new ProcessStartInfo
        {
            FileName = exe,
            UseShellExecute = false,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            CreateNoWindow = true,
            StandardOutputEncoding = Encoding.UTF8,
            StandardErrorEncoding = Encoding.UTF8,
            WorkingDirectory = string.IsNullOrEmpty(workDir) || !Directory.Exists(workDir)
                ? AppContext.BaseDirectory
                : workDir,
        };
        foreach (var a in args) psi.ArgumentList.Add(a);
        // Makes Python tools (edge-tts) read and print Hindi/Bengali correctly on Windows
        psi.Environment["PYTHONIOENCODING"] = "utf-8";
        psi.Environment["PYTHONUTF8"] = "1";
        if (env != null)
            foreach (var kv in env) psi.Environment[kv.Key] = kv.Value;

        var tail = new ConcurrentQueue<string>();
        void Handle(string? line)
        {
            if (line is null) return;
            tail.Enqueue(line);
            while (tail.Count > 80) tail.TryDequeue(out _);
            try { onLine?.Invoke(line); } catch { /* never let a progress callback kill the tool */ }
        }

        using var proc = new Process { StartInfo = psi, EnableRaisingEvents = true };
        proc.OutputDataReceived += (_, e) => Handle(e.Data);
        proc.ErrorDataReceived += (_, e) => Handle(e.Data);

        // the video job this tool works for: "Pause" freezes it, "Stop" ends it
        var job = AnimatedVideoStudio.Models.VideoJob.Current.Value;
        CancellationTokenSource? linked = null;
        if (job != null)
        {
            linked = CancellationTokenSource.CreateLinkedTokenSource(ct, job.Cancel.Token);
            ct = linked.Token;
        }
        using var linkedScope = linked;
        if (job != null) await job.WaitIfPausedAsync(ct);
        ct.ThrowIfCancellationRequested();

        _log.LogInformation("Running {Exe} {Args}", exe, string.Join(' ', psi.ArgumentList));
        try
        {
            proc.Start();
        }
        catch (Win32Exception ex)
        {
            throw new InvalidOperationException(
                $"Could not start '{exe}'. Check this path in appsettings.json (Studio section). Details: {ex.Message}", ex);
        }

        ChildProcessGuard.Add(proc);   // ends with the website, never left running on its own
        proc.BeginOutputReadLine();
        proc.BeginErrorReadLine();

        int pid = proc.Id;
        AllRunning[pid] = proc;
        if (job != null)
        {
            job.Running[pid] = proc;
            if (job.Paused) ProcessControl.SuspendTree(proc);   // paused just while it was starting
        }
        try
        {
            // the time limit counts only the time the job is not paused
            var active = TimeSpan.Zero;
            var last = DateTime.UtcNow;
            var exit = proc.WaitForExitAsync(ct);
            while (true)
            {
                var done = await Task.WhenAny(exit, Task.Delay(1000, CancellationToken.None));
                if (done == exit)
                {
                    await exit;   // throws when cancelled
                    break;
                }
                var now = DateTime.UtcNow;
                if (job is not { Paused: true }) active += now - last;
                last = now;
                if (active > timeout)
                {
                    try { proc.Kill(entireProcessTree: true); } catch { /* already gone */ }
                    throw new TimeoutException($"'{Path.GetFileName(exe)}' did not finish within {timeout.TotalMinutes:0} minutes.");
                }
            }
        }
        catch (OperationCanceledException)
        {
            try { proc.Kill(entireProcessTree: true); } catch { /* already gone */ }
            throw;
        }
        finally
        {
            job?.Running.TryRemove(pid, out _);
            AllRunning.TryRemove(pid, out _);
        }

        proc.WaitForExit(); // flush the last output lines
        return new ToolResult(proc.ExitCode, string.Join(Environment.NewLine, tail));
    }

    public static string LastLines(string text, int count = 6) =>
        string.Join(" | ", text.Split('\n').Select(l => l.Trim()).Where(l => l.Length > 0).TakeLast(count));
}
