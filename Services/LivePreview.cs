using System.Globalization;
using AnimatedVideoStudio.Models;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// 👁 Look at a video while it is being made: the pictures the renderer has drawn so far are in the job's work folder
/// (frames/frame_00001.png …). The page shows the newest one and can play any drawn stretch as a small clip with the
/// voices, so a wrong character, place or lip movement is seen after a minute instead of after the whole render.
///   GET /api/jobs/{id}/live               what is drawn: total, count, newest frame, the drawn stretches
///   GET /api/jobs/{id}/live/frame/{n}     one drawn picture (PNG)
///   GET /api/jobs/{id}/live/clip?from=n   the drawn stretch that starts at / contains frame n as an MP4 (480p, sound)
/// Nothing here touches the render: it only reads finished pictures.
/// </summary>
public static class LivePreview
{
    private const int MaxClipSeconds = 60;

    /// <summary>The numbers of the whole pictures in a frames folder, in order.</summary>
    private static List<int> Drawn(string framesDir)
    {
        var list = new List<int>();
        if (!Directory.Exists(framesDir)) return list;
        var now = DateTime.UtcNow;
        foreach (var f in Directory.EnumerateFiles(framesDir, "frame_*.png"))
        {
            var name = Path.GetFileNameWithoutExtension(f);
            if (!int.TryParse(name.AsSpan(6), NumberStyles.None, CultureInfo.InvariantCulture, out int n)) continue;
            try
            {
                // a picture written a moment ago may still be half on disk: those are checked, older ones are whole
                if ((now - File.GetLastWriteTimeUtc(f)).TotalSeconds < 3 && !VideoPipeline.PngComplete(f)) continue;
            }
            catch (IOException) { continue; }
            list.Add(n);
        }
        list.Sort();
        return list;
    }

    private static List<int[]> Runs(List<int> drawn)
    {
        var runs = new List<int[]>();
        foreach (int n in drawn)
        {
            if (runs.Count > 0 && runs[^1][1] == n - 1) runs[^1][1] = n;
            else runs.Add(new[] { n, n });
        }
        return runs;
    }

    public static void MapLivePreview(this WebApplication app)
    {
        app.MapGet("/api/jobs/{id}/live", (string id, JobStore store, StudioPaths p) =>
        {
            if (!store.TryGet(id, out var job)) return Results.NotFound();
            var framesDir = Path.Combine(p.WorkDir, id, "frames");
            var drawn = Drawn(framesDir);
            int fps = Math.Max(1, job.Request.Fps);
            int newest = 0;
            if (drawn.Count > 0)
            {
                // the newest by time (two Blender processes draw two parts of the video at once)
                newest = drawn.Select(n => (n, T: File.GetLastWriteTimeUtc(Path.Combine(framesDir, $"frame_{n:00000}.png"))))
                    .OrderByDescending(x => x.T).First().n;
            }
            return Results.Ok(new
            {
                fps,
                count = drawn.Count,
                newest,
                sound = File.Exists(Path.Combine(p.WorkDir, id, "full.wav")),
                runs = Runs(drawn).Select(r => new { from = r[0], to = r[1] }),
            });
        });

        app.MapGet("/api/jobs/{id}/live/frame/{n:int}", (string id, int n, JobStore store, StudioPaths p) =>
        {
            if (!store.TryGet(id, out _) || n < 1 || n > 9_999_999) return Results.NotFound();
            var f = Path.Combine(p.WorkDir, id, "frames", $"frame_{n:00000}.png");
            if (!File.Exists(f) || !VideoPipeline.PngComplete(f)) return Results.NotFound();
            return Results.File(f, "image/png");
        });

        app.MapGet("/api/jobs/{id}/live/clip", async (string id, int? from, JobStore store, StudioPaths p, ToolLocator tools,
            ToolRunner run, CancellationToken ct) =>
        {
            if (!store.TryGet(id, out var job)) return Results.NotFound();
            var ffmpeg = tools.Ffmpeg;
            if (ffmpeg is null) return Results.BadRequest(new { error = "ffmpeg is not installed." });
            var work = Path.Combine(p.WorkDir, id);
            var framesDir = Path.Combine(work, "frames");
            var runs = Runs(Drawn(framesDir));
            if (runs.Count == 0) return Results.NotFound(new { error = "No picture is drawn yet." });
            int fps = Math.Max(1, job.Request.Fps);
            int want = from ?? runs[0][0];
            var r = runs.FirstOrDefault(x => x[0] <= want && want <= x[1]) ?? runs[0];
            int a = Math.Max(r[0], Math.Min(want, r[1]));
            int b = Math.Min(r[1], a + fps * MaxClipSeconds - 1);
            if (b - a + 1 < 2) return Results.NotFound(new { error = "Too few pictures yet – try again in a moment." });

            var liveDir = Path.Combine(work, "live");
            Directory.CreateDirectory(liveDir);
            var clip = Path.Combine(liveDir, $"clip_{a}_{b}.mp4");
            if (!File.Exists(clip))
            {
                foreach (var old in Directory.GetFiles(liveDir, "clip_*.mp4"))
                    try { File.Delete(old); } catch (IOException) { /* still being watched */ }
                var tmp = clip + ".tmp.mp4";
                var args = new List<string>
                {
                    "-y", "-v", "error", "-framerate", fps.ToString(CultureInfo.InvariantCulture),
                    "-start_number", a.ToString(CultureInfo.InvariantCulture), "-i", Path.Combine(framesDir, "frame_%05d.png"),
                };
                var wav = Path.Combine(work, "full.wav");
                bool sound = File.Exists(wav);
                if (sound)
                    args.AddRange(new[] { "-ss", ((a - 1) / (double)fps).ToString("0.###", CultureInfo.InvariantCulture), "-i", wav });
                args.AddRange(new[]
                {
                    "-frames:v", (b - a + 1).ToString(CultureInfo.InvariantCulture), "-vf", "scale=-2:480",
                    "-c:v", "libx264", "-preset", "ultrafast", "-crf", "26", "-pix_fmt", "yuv420p",
                });
                if (sound) args.AddRange(new[] { "-c:a", "aac", "-b:a", "96k", "-shortest" });
                args.AddRange(new[] { "-movflags", "+faststart", tmp });
                var res = await run.RunAsync(ffmpeg, args, work, null, TimeSpan.FromMinutes(3), ct);
                if (res.ExitCode != 0 || !File.Exists(tmp))
                    return Results.BadRequest(new { error = "The preview clip could not be made: " + ToolRunner.LastLines(res.OutputTail, 2) });
                File.Move(tmp, clip, true);
            }
            return Results.File(clip, "video/mp4", enableRangeProcessing: true);
        });
    }
}
