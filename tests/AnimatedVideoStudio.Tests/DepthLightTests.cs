using System.Diagnostics;
using System.Text.Json.Nodes;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>🎥 Depth &amp; light (BlenderScripts/depth_light.py): two small drawn frames go through Blender – the frames
/// come out, the camera really moves (parallax), the drawing keeps its brightness (the light calibration) and the
/// character stays on top of the place. Needs Blender + Python with Pillow on this PC (else nothing to run).</summary>
public sealed class DepthLightTests
{
    private static string Root([System.Runtime.CompilerServices.CallerFilePath] string src = "")
    {
        var dir = new DirectoryInfo(Path.GetDirectoryName(src)!);
        while (dir is not null && !File.Exists(Path.Combine(dir.FullName, "BlenderScripts", "depth_light.py"))) dir = dir.Parent;
        return dir?.FullName ?? throw new InvalidOperationException("BlenderScripts/depth_light.py not found");
    }

    private static string? Blender() => new[] { @"C:\Tools\Blender\blender.exe" }.FirstOrDefault(File.Exists) ?? Environment.GetEnvironmentVariable("STUDIO_BLENDER");
    private static string? Python() => new[] { @"C:\Program Files\Python312\python.exe" }.FirstOrDefault(File.Exists) ?? Environment.GetEnvironmentVariable("STUDIO_PYTHON");

    private static (int Code, string Out) Run(string exe, IEnumerable<string> args, int timeoutMs = 300_000)
    {
        var psi = new ProcessStartInfo(exe) { RedirectStandardOutput = true, RedirectStandardError = true, UseShellExecute = false };
        foreach (var a in args) psi.ArgumentList.Add(a);
        // the website's Python libraries are for its own Python only (Blender brings its own Python)
        if (!exe.EndsWith("blender.exe", StringComparison.OrdinalIgnoreCase))
        {
            psi.Environment["PYTHONPATH"] = Path.Combine(Root(), "App_Data", "pylibs");
            psi.Environment["PYTHONNOUSERSITE"] = "1";
        }
        using var p = Process.Start(psi)!;
        var o = p.StandardOutput.ReadToEndAsync();
        var e = p.StandardError.ReadToEndAsync();
        if (!p.WaitForExit(timeoutMs)) { p.Kill(true); return (-1, "timeout"); }
        return (p.ExitCode, o.Result + e.Result);
    }

    [Fact]
    public void Blender_turns_drawn_layers_into_a_moving_lit_set()
    {
        var blender = Blender();
        var py = Python();
        if (blender is null || py is null) return;
        var dir = Path.Combine(Path.GetTempPath(), "avs-depth-" + Guid.NewGuid().ToString("N")[..8]);
        var frames = Path.Combine(dir, "layers");
        Directory.CreateDirectory(frames);
        try
        {
            // the drawn layers: a sky / ground place with huts on the horizon, a red character, a lamp
            var make = Path.Combine(dir, "make.py");
            File.WriteAllText(make, """
                import json, os, sys
                from PIL import Image, ImageDraw
                d = sys.argv[1]
                for f in (1, 2):
                    bg = Image.new("RGB", (320, 180), (230, 170, 110))
                    g = ImageDraw.Draw(bg)
                    g.rectangle((0, 81, 320, 180), fill=(150, 120, 60))
                    for x in (40, 230):
                        g.rectangle((x, 55, x + 50, 88), fill=(90, 60, 40))
                    for x in range(0, 320, 20):
                        g.line((x, 120, x + 6, 175), fill=(60, 110, 40), width=2)
                    bg.save(os.path.join(d, "bg_%05d.jpg" % f), quality=95)
                    ch = Image.new("RGBA", (320, 180), (0, 0, 0, 0))
                    ImageDraw.Draw(ch).rectangle((145, 70, 175, 160), fill=(220, 30, 30, 255))
                    ch.save(os.path.join(d, "ch_%05d.png" % f))
                    json.dump({"floor": 0.45, "feet": 0.89, "interior": False, "time": "evening", "lights": [[0.7, 0.5, [255, 190, 90], 0.2]]},
                              open(os.path.join(d, "dp_%05d.json" % f), "w"))
                """.Replace("                ", ""));
            var mk = Run(py, [make, frames]);
            if (mk.Code != 0) return;            // no Pillow here
            var job = new JsonObject
            {
                ["framesDir"] = frames, ["outDir"] = Path.Combine(dir, "out"), ["width"] = 320, ["height"] = 180, ["fps"] = 2,
                ["from"] = 1, ["to"] = 2, ["totalFrames"] = 2,
                ["scenes"] = new JsonArray(new JsonObject { ["start"] = 0, ["end"] = 1, ["time"] = "evening" }),
                ["options"] = new JsonObject { ["move"] = "push", ["strength"] = 1.0, ["haze"] = 0.5, ["dof"] = 0.3, ["light"] = 0.5, ["lamps"] = true },
            };
            var jobPath = Path.Combine(dir, "depth.json");
            File.WriteAllText(jobPath, job.ToJsonString());
            var script = Path.Combine(Root(), "BlenderScripts", "depth_light.py");
            var r = Run(blender, ["-b", "--factory-startup", "--gpu-backend", "opengl", "--python-exit-code", "1", "-P", script, "--", jobPath, "EEVEE"]);
            if (r.Code != 0) r = Run(blender, ["-b", "--factory-startup", "--python-exit-code", "1", "-P", script, "--", jobPath, "CYCLES"]);
            Assert.True(r.Code == 0, r.Out.Length > 3000 ? r.Out[^3000..] : r.Out);
            var f1 = Path.Combine(dir, "out", "frame_00001.png");
            var f2 = Path.Combine(dir, "out", "frame_00002.png");
            Assert.True(File.Exists(f1) && File.Exists(f2));

            // measure: brightness kept (place), the character still red in the middle, the camera moved
            var measure = Path.Combine(dir, "measure.py");
            File.WriteAllText(measure, """
                import sys
                from PIL import Image, ImageStat, ImageChops
                a = Image.open(sys.argv[1]).convert("RGB"); b = Image.open(sys.argv[2]).convert("RGB"); src = Image.open(sys.argv[3]).convert("RGB")
                lum = lambda im: ImageStat.Stat(im.convert("L")).mean[0]
                mid = a.getpixel((160, 120))
                diff = ImageStat.Stat(ImageChops.difference(a, b).convert("L")).mean[0]
                print("%.1f %.1f %d %d %d %.2f" % (lum(a), lum(src), mid[0], mid[1], mid[2], diff))
                """.Replace("                ", ""));
            var m = Run(py, [measure, f1, f2, Path.Combine(frames, "bg_00001.jpg")]);
            Assert.True(m.Code == 0, m.Out);
            var v = m.Out.Trim().Split(' ').Select(x => double.Parse(x, System.Globalization.CultureInfo.InvariantCulture)).ToArray();
            double outLum = v[0], srcLum = v[1];
            Assert.InRange(outLum / srcLum, 0.7, 1.3);                 // the drawing's own brightness, give or take the light
            Assert.True(v[2] > 120 && v[3] < 110 && v[4] < 110, $"the character should be red in the middle, got {v[2]},{v[3]},{v[4]}");
            Assert.True(v[5] > 0.5, $"the camera should move between the frames (mean difference {v[5]})");
        }
        finally
        {
            try { Directory.Delete(dir, true); } catch (IOException) { }
        }
    }
}
