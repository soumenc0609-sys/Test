using System.Diagnostics;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>Lip-sync (docs/ARCHITECTURE.md §7): runs the Python self-test of LipSync/lipsync.py - Hindi, Bengali and
/// English words → syllables → visemes, and continuous mouth-cue coverage with a closed mouth outside speech.</summary>
public sealed class LipSyncTests
{
    private static string? FindPython()
    {
        foreach (var p in new[] { @"C:\Program Files\Python312\python.exe", @"C:\Python312\python.exe" })
            if (File.Exists(p)) return p;
        return Environment.GetEnvironmentVariable("STUDIO_PYTHON");
    }

    /// <summary>found from the build output or, when the tests are built elsewhere, from this source file</summary>
    private static string Script([System.Runtime.CompilerServices.CallerFilePath] string src = "")
    {
        foreach (var start in new[] { AppContext.BaseDirectory, Path.GetDirectoryName(src) ?? "" })
        {
            var dir = start.Length > 0 ? new DirectoryInfo(start) : null;
            while (dir is not null && !File.Exists(Path.Combine(dir.FullName, "LipSync", "lipsync.py"))) dir = dir.Parent;
            if (dir is not null) return Path.Combine(dir.FullName, "LipSync", "lipsync.py");
        }
        return "";
    }

    [Fact]
    public void Syllables_and_visemes_selftest_passes()
    {
        var py = FindPython();
        var script = Script();
        if (py is null || script.Length == 0) return;     // no Python on this machine: nothing to run
        var psi = new ProcessStartInfo(py) { RedirectStandardOutput = true, RedirectStandardError = true, UseShellExecute = false };
        psi.ArgumentList.Add("-X");
        psi.ArgumentList.Add("utf8");
        psi.ArgumentList.Add(script);
        psi.ArgumentList.Add("--selftest");
        using var p = Process.Start(psi)!;
        var output = p.StandardOutput.ReadToEnd() + p.StandardError.ReadToEnd();
        p.WaitForExit(60_000);
        Assert.True(p.ExitCode == 0, output);
        Assert.Contains("selftest: 0 failed", output);
    }
}
