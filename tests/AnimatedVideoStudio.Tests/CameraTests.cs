using System.Diagnostics;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>Camera and staging (docs/ARCHITECTURE.md, Phase 6): runs the Python self-test of the 2D renderer -
/// long walks stay in the picture, animals stand apart, late entrances are shown on a wide shot, extreme close-ups,
/// walls indoors, a seamless repeating background and a camera without jumps.</summary>
public sealed class CameraTests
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
            while (dir is not null && !File.Exists(Path.Combine(dir.FullName, "Renderer2D", "camera_selftest.py"))) dir = dir.Parent;
            if (dir is not null) return Path.Combine(dir.FullName, "Renderer2D", "camera_selftest.py");
        }
        return "";
    }

    [Fact]
    public void Camera_and_staging_selftest_passes()
    {
        var py = FindPython();
        var script = Script();
        if (py is null || script.Length == 0) return;     // no Python on this machine: nothing to run
        var psi = new ProcessStartInfo(py) { RedirectStandardOutput = true, RedirectStandardError = true, UseShellExecute = false };
        psi.ArgumentList.Add("-X");
        psi.ArgumentList.Add("utf8");
        psi.ArgumentList.Add(script);
        psi.Environment["PYTHONHASHSEED"] = "0";
        using var p = Process.Start(psi)!;
        var output = p.StandardOutput.ReadToEnd() + p.StandardError.ReadToEnd();
        p.WaitForExit(180_000);
        Assert.True(p.ExitCode == 0, output);
        Assert.Contains("camera selftest: 0 failed", output);
    }
}
