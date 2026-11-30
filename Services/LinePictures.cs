using System.Security.Cryptography;
using System.Text.RegularExpressions;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// 📎 Pictures attached to a dialogue line (PNG / JPEG, one or several). While that line is spoken the video shows
/// exactly those pictures - the user's own files, not a redrawing - brought to life with a slow camera move on each
/// and a soft change from one to the next (Renderer2D/render2d.py, insert kind "image").
///   POST /api/linepics            form file "picture" → { id }
///   GET  /api/linepics/{id}       the picture (for the small preview on the line)
/// In the script a line carries them as "{img:id1,id2}" after its text (like "{rec:…}" for a recorded voice).
/// Files live in App_Data/linepics/&lt;id&gt;.png|.jpg and stay there, so a video can be made again later.
/// </summary>
public static class LinePictures
{
    public const long MaxBytes = 25L << 20;
    private static string? _dir;
    private static readonly Regex ImgRx = new(@"\{\s*img\s*:\s*([a-fA-F0-9,\s]{12,2000})\}", RegexOptions.Compiled);
    private static readonly Regex IdRx = new("^[a-f0-9]{16}$", RegexOptions.Compiled);

    public static void Init(string contentRoot)
    {
        _dir = Path.Combine(contentRoot, "App_Data", "linepics");
        try { Directory.CreateDirectory(_dir); } catch (Exception) { /* made on the first upload */ }
    }

    /// <summary>Takes "{img:…}" out of a line's text: (the spoken text, the picture ids in order).</summary>
    public static (string Text, List<string> Ids) Take(string? text)
    {
        var ids = new List<string>();
        var t = text ?? "";
        foreach (Match m in ImgRx.Matches(t))
            foreach (var id in m.Groups[1].Value.Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries))
                if (IdRx.IsMatch(id.ToLowerInvariant()) && !ids.Contains(id.ToLowerInvariant()) && ids.Count < 12) ids.Add(id.ToLowerInvariant());
        return (ids.Count > 0 || ImgRx.IsMatch(t) ? Regex.Replace(ImgRx.Replace(t, " "), @"\s+", " ").Trim() : t, ids);
    }

    private static readonly Regex CamRx = new(@"\{\s*cam\s*:\s*([a-zA-Z]{2,10})\s*\}", RegexOptions.Compiled);
    // ("scene" = the picture is the place of the scene: the people of the line stand, move and speak in front of it)
    // ("redraw" = the usual way: the picture is redrawn as a cartoon and animated - everything in it is kept)
    public static readonly string[] Cameras = { "redraw", "ai", "reference", "auto", "whole", "in", "out", "left", "right", "scene" };

    /// <summary>
    /// Takes "{cam:…}" out of a line's text: how the camera shows the line's pictures - auto (angles: the whole
    /// picture, then in on its parts), whole (the whole picture all the time), in, out, left, right.
    /// </summary>
    public static (string Text, string Camera) TakeCamera(string? text)
    {
        var t = text ?? "";
        var m = CamRx.Match(t);
        // nothing chosen = "reference": the picture is not shown itself - the scene the studio draws takes its time of
        // day, its light and colours and its mist from it. "angles" = show the picture itself with a moving camera.
        // nothing chosen = "redraw": the picture is redrawn as a cartoon drawing (everything in it stays) and that
        // drawing is animated; the people who speak act inside it
        // (🤖 only when the user switched AI on in ⚙ Settings and saved a key: the AI reads the picture and the studio
        // draws the scene itself - "ai"; a picture the AI cannot read falls back to "redraw" in the planner)
        var usual = PictureAi.Enabled ? "ai" : "redraw";
        if (!m.Success) return (t, usual);
        var cam = m.Groups[1].Value.ToLowerInvariant();
        if (cam == "angles") cam = "auto";
        return (Regex.Replace(CamRx.Replace(t, " "), @"\s+", " ").Trim(), Cameras.Contains(cam) ? cam : usual);
    }

    /// <summary>📐 What the picture reader found in an attached picture (Renderer2D/picread.py - colours and layout, no AI).</summary>
    public sealed record Reading(string Time, string? Place, IReadOnlyList<(string Name, string Pos)> Props, string Summary);

    /// <summary>Set by Program.cs: where Python is, and the reader script.</summary>
    public static Func<string?>? Python;
    public static string? ReaderScript;
    private static readonly System.Collections.Concurrent.ConcurrentDictionary<string, Reading?> Readings = new();

    /// <summary>
    /// The reading of a picture: made once (about half a second), kept next to the picture as &lt;id&gt;.read.json. Null
    /// when the picture cannot be read (no Python, a broken file) - then nothing is taken from it.
    /// </summary>
    public static Reading? ReadingOf(string id) => Readings.GetOrAdd(id, static i =>
    {
        try
        {
            var pic = PathOf(i);
            if (pic is null) return null;
            var jsonPath = Path.Combine(Path.GetDirectoryName(pic)!, i + ".read.json");
            string? json = File.Exists(jsonPath) && File.GetLastWriteTimeUtc(jsonPath) >= ReaderTime() ? File.ReadAllText(jsonPath) : null;
            if (json is null)
            {
                var py = Python?.Invoke();
                if (py is null || ReaderScript is null || !File.Exists(ReaderScript)) return null;
                var psi = new System.Diagnostics.ProcessStartInfo(py)
                {
                    RedirectStandardOutput = true, RedirectStandardError = true, UseShellExecute = false, CreateNoWindow = true,
                };
                psi.ArgumentList.Add(ReaderScript);
                psi.ArgumentList.Add(pic);
                using var p = System.Diagnostics.Process.Start(psi)!;
                var err = p.StandardError.ReadToEndAsync();
                json = p.StandardOutput.ReadToEnd().Trim();
                if (!p.WaitForExit(30000)) { try { p.Kill(true); } catch (Exception) { /* gone */ } return null; }
                if (json.Length == 0 || !json.StartsWith('{')) return null;
                try { File.WriteAllText(jsonPath, json); } catch (IOException) { /* read again next time */ }
            }
            using var doc = System.Text.Json.JsonDocument.Parse(json);
            var r = doc.RootElement;
            if (r.TryGetProperty("error", out _)) return null;
            var props = new List<(string, string)>();
            foreach (var e in r.GetProperty("props").EnumerateArray())
                props.Add((e.GetProperty("name").GetString() ?? "", e.GetProperty("pos").GetString() ?? "auto"));
            return new Reading(r.GetProperty("time").GetString() ?? "day",
                r.TryGetProperty("place", out var pl) && pl.ValueKind == System.Text.Json.JsonValueKind.String ? pl.GetString() : null,
                props, r.GetProperty("summary").GetString() ?? "");
        }
        catch (Exception)
        {
            return null;
        }
    });

    private static readonly System.Collections.Concurrent.ConcurrentDictionary<string, Reading?> FileReadings = new();

    /// <summary>
    /// 📐 The reading of ANY picture file (a reference picture found on the internet): what Renderer2D/picread.py sees
    /// in it - time of day, kind of place, trees / water / houses / lamps and on which side. Made once, kept next to
    /// the picture as &lt;name&gt;.read.json. Null when it cannot be read.
    /// </summary>
    public static Reading? ReadingOfFile(string path) => FileReadings.GetOrAdd(path, static pic =>
    {
        try
        {
            if (!File.Exists(pic)) return null;
            var jsonPath = Path.ChangeExtension(pic, ".read.json");
            string? json = File.Exists(jsonPath) && File.GetLastWriteTimeUtc(jsonPath) >= ReaderTime() ? File.ReadAllText(jsonPath) : null;
            if (json is null)
            {
                var py = Python?.Invoke();
                if (py is null || ReaderScript is null || !File.Exists(ReaderScript)) return null;
                var psi = new System.Diagnostics.ProcessStartInfo(py)
                {
                    RedirectStandardOutput = true, RedirectStandardError = true, UseShellExecute = false, CreateNoWindow = true,
                };
                psi.ArgumentList.Add(ReaderScript);
                psi.ArgumentList.Add(pic);
                using var p = System.Diagnostics.Process.Start(psi)!;
                var err = p.StandardError.ReadToEndAsync();
                json = p.StandardOutput.ReadToEnd().Trim();
                if (!p.WaitForExit(30000)) { try { p.Kill(true); } catch (Exception) { /* gone */ } return null; }
                if (json.Length == 0 || !json.StartsWith('{')) return null;
                try { File.WriteAllText(jsonPath, json); } catch (IOException) { /* read again next time */ }
            }
            using var doc = System.Text.Json.JsonDocument.Parse(json);
            var r = doc.RootElement;
            if (r.TryGetProperty("error", out _)) return null;
            var props = new List<(string, string)>();
            foreach (var e in r.GetProperty("props").EnumerateArray())
                props.Add((e.GetProperty("name").GetString() ?? "", e.GetProperty("pos").GetString() ?? "auto"));
            return new Reading(r.GetProperty("time").GetString() ?? "day",
                r.TryGetProperty("place", out var pl) && pl.ValueKind == System.Text.Json.JsonValueKind.String ? pl.GetString() : null,
                props, r.GetProperty("summary").GetString() ?? "");
        }
        catch (Exception)
        {
            return null;
        }
    });

    private static readonly System.Collections.Concurrent.ConcurrentDictionary<string, string?> Toons = new();

    /// <summary>
    /// 🎨 The picture redrawn as a cartoon drawing (Renderer2D/linepics.py "toon": flat colours + ink lines; the whole
    /// picture, nothing left out). Made once, kept as &lt;id&gt;.toon.png. Falls back to the picture itself.
    /// </summary>
    public static string? ToonOf(string id) => Toons.GetOrAdd(id, static i =>
    {
        var pic = PathOf(i);
        if (pic is null) return null;
        try
        {
            var script = ReaderScript is null ? null : Path.Combine(Path.GetDirectoryName(ReaderScript)!, "linepics.py");
            var outPath = Path.Combine(Path.GetDirectoryName(pic)!, i + ".toon.png");
            if (File.Exists(outPath) && script is not null && File.Exists(script) && File.GetLastWriteTimeUtc(outPath) >= File.GetLastWriteTimeUtc(script))
                return outPath;
            var py = Python?.Invoke();
            if (py is null || script is null || !File.Exists(script)) return pic;
            var psi = new System.Diagnostics.ProcessStartInfo(py)
            {
                RedirectStandardOutput = true, RedirectStandardError = true, UseShellExecute = false, CreateNoWindow = true,
            };
            foreach (var a in new[] { script, "toon", pic, outPath }) psi.ArgumentList.Add(a);
            using var p = System.Diagnostics.Process.Start(psi)!;
            var err = p.StandardError.ReadToEndAsync();
            var said = p.StandardOutput.ReadToEnd();
            if (!p.WaitForExit(120000)) { try { p.Kill(true); } catch (Exception) { /* gone */ } return pic; }
            return p.ExitCode == 0 && said.Contains("TOON: ok") && File.Exists(outPath) ? outPath : pic;
        }
        catch (Exception)
        {
            return pic;
        }
    });

    // (a newer reader reads the pictures again)
    private static DateTime ReaderTime() => ReaderScript is not null && File.Exists(ReaderScript) ? File.GetLastWriteTimeUtc(ReaderScript) : DateTime.MinValue;

    /// <summary>The file of an uploaded picture, or null when it is not there (any more).</summary>
    public static string? PathOf(string id)
    {
        if (_dir is null || !IdRx.IsMatch(id)) return null;
        foreach (var ext in new[] { ".png", ".jpg" })
        {
            var p = Path.Combine(_dir, id + ext);
            if (File.Exists(p)) return p;
        }
        return null;
    }

    /// <summary>
    /// 🎞 A frame of a reference video (somebody else's video, looked at as a guide) becomes a picture that can ONLY
    /// be a 📐 reference: it is marked with &lt;id&gt;.ref, and the planner never shows or redraws a marked picture.
    /// </summary>
    public static string? AddReferenceFrame(string jpgFile)
    {
        if (_dir is null || !File.Exists(jpgFile)) return null;
        Directory.CreateDirectory(_dir);
        var id = Convert.ToHexString(RandomNumberGenerator.GetBytes(8)).ToLowerInvariant();
        File.Copy(jpgFile, Path.Combine(_dir, id + ".jpg"));
        File.WriteAllText(Path.Combine(_dir, id + ".ref"), "frame of a reference video: reference only");
        return id;
    }

    /// <summary>
    /// 📚 A picture that came with a story from a story site (Services/StoryLibrary.cs) – kept under the id the story
    /// library gives it and marked reference-only like a frame of a reference video: never shown, never redrawn.
    /// Returns false when the bytes are not a PNG / JPEG picture.
    /// </summary>
    public static bool AddReferencePicture(string id, byte[] data, string from)
    {
        if (_dir is null || !IdRx.IsMatch(id) || data.Length is < 500 or > 12 << 20) return false;
        bool png = data[0] == 0x89 && data[1] == 0x50 && data[2] == 0x4E && data[3] == 0x47;
        bool jpg = data[0] == 0xFF && data[1] == 0xD8 && data[2] == 0xFF;
        if (!png && !jpg) return false;
        Directory.CreateDirectory(_dir);
        File.WriteAllBytes(Path.Combine(_dir, id + (png ? ".png" : ".jpg")), data);
        File.WriteAllText(Path.Combine(_dir, id + ".ref"), "picture of a story from a story site: reference only – " + from);
        return true;
    }

    /// <summary>
    /// 🖼 The place of one scene of a video the user copies (PhotoAnalysis/analyze_video.py "scene_plates": a frame of
    /// that scene with the people painted out) becomes a picture like one the user attached to a line: it may be the
    /// place of a scene ("{cam:scene}") and is then redrawn as a cartoon drawing. Returns its id, or null.
    /// </summary>
    public static string? AddScenePlate(string jpgFile)
    {
        if (_dir is null || !File.Exists(jpgFile)) return null;
        Directory.CreateDirectory(_dir);
        var id = Convert.ToHexString(RandomNumberGenerator.GetBytes(8)).ToLowerInvariant();
        File.Copy(jpgFile, Path.Combine(_dir, id + ".jpg"));
        return id;
    }

    public static bool IsReferenceFrame(string id) => _dir is not null && IdRx.IsMatch(id) && File.Exists(Path.Combine(_dir, id + ".ref"));

    public static void MapLinePictures(this WebApplication app)
    {
        app.MapPost("/api/linepics", async (HttpRequest http, CancellationToken ct) =>
        {
            if (!http.HasFormContentType) return Results.BadRequest(new { error = "Expected form data." });
            var form = await http.ReadFormAsync(ct);
            var file = form.Files["picture"];
            if (file is not { Length: > 0 }) return Results.BadRequest(new { error = "No picture was sent." });
            if (file.Length > MaxBytes) return Results.BadRequest(new { error = "The picture is larger than 25 MB – save it smaller first." });
            if (_dir is null) return Results.BadRequest(new { error = "The picture folder is not ready." });
            // what the file really is (not what its name says): PNG or JPEG only
            var head = new byte[8];
            await using var s = file.OpenReadStream();
            int n = await s.ReadAsync(head.AsMemory(0, 8), ct);
            bool png = n >= 8 && head[0] == 0x89 && head[1] == 0x50 && head[2] == 0x4E && head[3] == 0x47;
            bool jpg = n >= 3 && head[0] == 0xFF && head[1] == 0xD8 && head[2] == 0xFF;
            if (!png && !jpg) return Results.BadRequest(new { error = "Only PNG and JPEG pictures can be attached." });
            s.Position = 0;
            Directory.CreateDirectory(_dir);
            var id = Convert.ToHexString(RandomNumberGenerator.GetBytes(8)).ToLowerInvariant();
            await using (var fs = File.Create(Path.Combine(_dir, id + (png ? ".png" : ".jpg")))) await s.CopyToAsync(fs, ct);
            return Results.Ok(new { id });
        });

        app.MapGet("/api/linepics/{id}", (string id) =>
        {
            var p = PathOf(id.ToLowerInvariant());
            return p is null ? Results.NotFound() : Results.File(p, p.EndsWith(".png") ? "image/png" : "image/jpeg");
        });
    }
}
