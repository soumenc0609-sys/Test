using System.Collections.Concurrent;
using System.Globalization;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

using AnimatedVideoStudio.Models;

namespace AnimatedVideoStudio.Services;

/// <summary>What "✨ Improve this video" can change (every value at its default = unchanged).</summary>
public sealed class EnhanceOptions
{
    // ---- picture
    public double Brightness { get; set; }          // -0.5 … 0.5
    public double Contrast { get; set; } = 1;       // 0.5 … 2
    public double Saturation { get; set; } = 1;     // 0 … 3
    public double Gamma { get; set; } = 1;          // 0.5 … 2
    public int Warmth { get; set; }                 // -100 (cooler) … 100 (warmer)
    public string? Lut { get; set; }                // name of an uploaded .cube LUT
    public int Denoise { get; set; }                // 0 … 10
    public double Sharpen { get; set; }             // 0 … 2
    public bool Vignette { get; set; }
    public double FadeIn { get; set; }              // seconds
    public double FadeOut { get; set; }
    public double Speed { get; set; } = 1;          // 0.5 … 2
    public string Size { get; set; } = "same";      // same, 720p, 1080p, 1440p, 4k, shorts(-fill), square(-fill) – never bigger than the video
    public int Fps { get; set; }                    // 0 = same, 24, 25, 30, 60
    public string Quality { get; set; } = "good";   // best, good, small
    /// <summary>h264 (MP4, plays everywhere), h265 (MP4, smaller), prores (MOV ProRes 422 HQ master), dnxhr (MOV DNxHR HQ master)</summary>
    public string Codec { get; set; } = "h264";
    /// <summary>the 📤 Deliver profile chosen (only named in the summary; its settings are the fields themselves)</summary>
    public string? Profile { get; set; }
    public bool BurnSubtitles { get; set; }
    public double TrimStart { get; set; }           // seconds cut off at the start
    public double TrimEnd { get; set; }             // seconds cut off at the end
    public bool Stabilize { get; set; }             // steadier picture (shaky phone videos)
    public int Grain { get; set; }                  // 0 … 10 film grain
    // ---- sound
    public string Loudness { get; set; } = "youtube"; // off, youtube (-14 LUFS), podcast (-16), broadcast (-23)
    public bool VoiceClarity { get; set; }
    public double VoiceGain { get; set; }           // dB
    public double MusicGain { get; set; }           // dB
    public double Bass { get; set; }                // dB
    public double Treble { get; set; }              // dB
    public bool AudioDenoise { get; set; }
    public string Echo { get; set; } = "none";      // none, room, hall
    public string Compressor { get; set; } = "none"; // none, light, strong – evens out loud and quiet
    public bool Limiter { get; set; }               // no crackling peaks
    public bool Rumble { get; set; }                // cut rumble / wind / handling noise below 80 Hz
    public bool DeEss { get; set; }                 // softer sharp "s" sounds
    /// <summary>the 🎚 sound preset chosen (only named in the summary)</summary>
    public string? AudioPreset { get; set; }
    public string? Note { get; set; }               // your own name for this copy
    // ---- per scene (🩺 the enhancement assistant): corrections that apply only between a scene's start and end
    public List<SceneFix>? SceneFixes { get; set; }
    /// <summary>a short dip to black (0.4 s out, 0.4 s in) at these seconds – a softer change between very different scenes</summary>
    public List<double>? DipAt { get; set; }
    /// <summary>set by the website (an uploaded video without a sound track) – never from the page</summary>
    [System.Text.Json.Serialization.JsonIgnore] public bool NoAudio { get; set; }
}

/// <summary>A correction for one stretch of the video (numbers only - the website builds the filters from them).</summary>
public sealed class SceneFix
{
    public double Start { get; set; }
    public double End { get; set; }
    public double Brightness { get; set; }           // -0.3 … 0.3
    public double Contrast { get; set; } = 1;        // 0.7 … 1.5
    public double Saturation { get; set; } = 1;      // 0.5 … 1.5
    public double Gamma { get; set; } = 1;           // 0.7 … 1.5
    public int Warmth { get; set; }                  // -100 … 100
    public string? Lut { get; set; }                 // one of the LUTs (e.g. a colour preset) for this stretch only
}

/// <summary>
/// "✨ Improve this video": makes an improved copy of a finished video with ffmpeg (picture: colour, LUT, noise,
/// sharpness, size, speed, fades, subtitles – sound: voice clarity, levels, EQ, echo, loudness). With the separate
/// voice / music tracks of the DaVinci Resolve package the voices and the music are mixed again (music ducks under
/// the voices). Copies: videos/&lt;id&gt;.v1.mp4, .v2.mp4 … (+ .json with the settings). One at a time, with Cancel.
/// </summary>
public sealed class EnhanceService
{
    private readonly ToolRunner _run;
    private readonly ToolLocator _tools;
    private readonly StudioPaths _paths;
    private readonly ResolveExportService _resolve;
    private readonly ILogger<EnhanceService> _log;
    private readonly SemaphoreSlim _gate = new(1, 1);
    private readonly ConcurrentDictionary<string, Entry> _items = new();
    private static readonly CultureInfo Ci = CultureInfo.InvariantCulture;

    public EnhanceService(ToolRunner run, ToolLocator tools, StudioPaths paths, ResolveExportService resolve,
        ILogger<EnhanceService> log)
    {
        _run = run;
        _tools = tools;
        _paths = paths;
        _resolve = resolve;
        _log = log;
    }

    private sealed class Entry
    {
        public string Id = "";
        public string State = "queued", Message = "Waiting…", JobId = "";
        public int Percent;
        public string? Url;
        public readonly CancellationTokenSource Cts = new();
    }

    public string LutDir => Path.Combine(Path.GetDirectoryName(_paths.OutputDir)!, "luts");

    public IEnumerable<string> Luts() =>
        Directory.Exists(LutDir) ? Directory.EnumerateFiles(LutDir, "*.cube").Select(Path.GetFileNameWithoutExtension).OfType<string>().Order() : [];

    /// <summary>saves an uploaded LUT: first as a temporary file, renamed to .cube only when complete – a cancelled
    /// upload never leaves a broken LUT in the list</summary>
    public async Task<string> SaveLutAsync(string fileName, Stream data, CancellationToken ct)
    {
        var name = Regex.Replace(Path.GetFileNameWithoutExtension(fileName), @"[^\w\- ]+", "_").Trim();
        if (name.Length == 0) name = "lut";
        Directory.CreateDirectory(LutDir);
        var tmp = Path.Combine(LutDir, name + "." + Guid.NewGuid().ToString("N")[..6] + ".part");
        try
        {
            await using (var fs = File.Create(tmp)) await data.CopyToAsync(fs, ct);
            File.Move(tmp, Path.Combine(LutDir, name + ".cube"), true);
            return name;
        }
        finally
        {
            try { if (File.Exists(tmp)) File.Delete(tmp); } catch (IOException) { }
        }
    }

    // a copy being made is kept on disk (App_Data/jobs/enhance-tasks/<id>.json: what to do + how far it is), so the page
    // finds it again after a refresh, and a copy cut off by a restart of the website is made again by itself
    private string TaskDir => Path.Combine(_paths.WorkDir, "enhance-tasks");
    private static bool IsId(string? id) => id is { Length: 12 } && id.All(char.IsAsciiHexDigitLower);

    public object? Get(string id)
    {
        if (!_items.TryGetValue(id, out var e))
        {
            if (!IsId(id)) return null;
            var file = Path.Combine(TaskDir, id + ".json");
            try
            {
                if (!File.Exists(file)) return null;
                var o = System.Text.Json.Nodes.JsonNode.Parse(File.ReadAllText(file))!.AsObject();
                var state = (string?)o["state"] ?? "error";
                if (state is "done" or "error" or "cancelled")
                    return new { state, percent = 100, message = (string?)o["message"] ?? "", url = (string?)o["url"], jobId = (string?)o["jobId"] };
                var opts = JsonSerializer.Deserialize<EnhanceOptions>(o["options"]!.ToJsonString(), JsonSerializerOptions.Web)!;
                var src = (string?)o["src"] ?? "";
                if (!File.Exists(src)) return null;
                var fresh = new Entry { Id = id, JobId = (string?)o["jobId"] ?? "", Message = "Starting again – the website was restarted…" };
                if (_items.TryAdd(id, fresh))
                {
                    _log.LogInformation("Improved copy {Id}: made again after a restart", id);
                    _ = Task.Run(() => RunAsync(fresh, fresh.JobId, src, (double?)o["duration"] ?? 0, opts));
                }
                _items.TryGetValue(id, out e);
            }
            catch (Exception ex) when (ex is IOException or JsonException or InvalidOperationException or NullReferenceException)
            {
                _log.LogWarning(ex, "Improved copy {Id} could not be found again", id);
                return null;
            }
            if (e is null) return null;
        }
        lock (e) return new { state = e.State, percent = e.Percent, message = e.Message, url = e.Url, jobId = e.JobId };
    }

    public IEnumerable<RunningTask> Running()
    {
        var list = new List<RunningTask>();
        foreach (var (id, e) in _items)
            lock (e)
                if (e.State is not ("done" or "error" or "cancelled"))
                    list.Add(new RunningTask("enhance", id, "✨ Improved copy", e.Percent, e.Message, "studio"));
        return list;
    }

    private void Persist(Entry e, string? src = null, double duration = 0, EnhanceOptions? o = null)
    {
        if (e.Id.Length == 0) return;
        try
        {
            Directory.CreateDirectory(TaskDir);
            var file = Path.Combine(TaskDir, e.Id + ".json");
            System.Text.Json.Nodes.JsonObject node;
            if (o is not null)
                node = new System.Text.Json.Nodes.JsonObject
                {
                    ["jobId"] = e.JobId, ["src"] = src, ["duration"] = duration,
                    ["options"] = System.Text.Json.Nodes.JsonNode.Parse(JsonSerializer.Serialize(o, JsonSerializerOptions.Web)),
                };
            else if (File.Exists(file)) node = System.Text.Json.Nodes.JsonNode.Parse(File.ReadAllText(file))!.AsObject();
            else return;
            lock (e)
            {
                node["state"] = e.State;
                node["message"] = e.Message;
                node["url"] = e.Url;
            }
            File.WriteAllText(file, node.ToJsonString());
            // old finished tasks go after a day
            foreach (var old in new DirectoryInfo(TaskDir).GetFiles("*.json").Where(x => x.LastWriteTimeUtc < DateTime.UtcNow.AddDays(-1)))
                try { old.Delete(); } catch (IOException) { }
        }
        catch (Exception ex) when (ex is IOException or JsonException or UnauthorizedAccessException)
        {
            _log.LogWarning(ex, "Could not keep the state of an improved copy");
        }
    }

    public bool Cancel(string id)
    {
        if (!_items.TryGetValue(id, out var e)) return false;
        lock (e)
        {
            if (e.State is "done" or "error" or "cancelled") return false;
            e.State = "cancelled";
            e.Message = "Cancelled.";
        }
        e.Cts.Cancel();
        return true;
    }

    private void Set(Entry e, string state, int pct, string msg)
    {
        string before;
        lock (e)
        {
            if (e.State == "cancelled") return;
            before = e.State;
            e.State = state;
            e.Percent = Math.Clamp(pct, 0, 100);
            e.Message = msg;
        }
        // only the changes of state go to disk (not every percent)
        if (before != state) Persist(e);
    }

    /// <param name="Playable">false for the ProRes / DNxHR editing masters (.mov): browsers can't play those – download them</param>
    public sealed record Version(int N, string Url, DateTime Created, string? Note, string? Summary, bool Playable = true, long Bytes = 0);

    /// <summary>the improved copies of a video, oldest first</summary>
    public List<Version> Versions(string jobId)
    {
        var list = new List<Version>();
        foreach (var f in Directory.EnumerateFiles(_paths.OutputDir, jobId + ".v*.*"))
        {
            var m = Regex.Match(Path.GetFileName(f), @"^" + Regex.Escape(jobId) + @"\.v(\d+)\.(mp4|mov)$");
            if (!m.Success) continue;
            int n = int.Parse(m.Groups[1].Value, Ci);
            string? note = null, summary = null;
            var meta = Path.ChangeExtension(f, ".json");
            if (File.Exists(meta))
            {
                try
                {
                    using var doc = JsonDocument.Parse(File.ReadAllText(meta));
                    note = doc.RootElement.TryGetProperty("note", out var nn) ? nn.GetString() : null;
                    summary = doc.RootElement.TryGetProperty("summary", out var ss) ? ss.GetString() : null;
                }
                catch (JsonException)
                {
                }
            }
            list.Add(new Version(n, $"videos/{Path.GetFileName(f)}?v={File.GetLastWriteTimeUtc(f).Ticks}", File.GetLastWriteTimeUtc(f),
                note, summary, f.EndsWith(".mp4", StringComparison.OrdinalIgnoreCase), new FileInfo(f).Length));
        }
        return list.OrderBy(x => x.N).ToList();
    }

    // an improved copy that is deleted waits an hour in a hidden trash folder ("↺ Undo" brings it back)
    private string VersionTrash => Path.Combine(_paths.OutputDir, ".trash", "copies");

    public bool DeleteVersion(string jobId, int n)
    {
        var f = CopyFile(_paths.OutputDir, jobId, n);
        if (f is null) return false;
        Directory.CreateDirectory(VersionTrash);
        foreach (var old in Directory.EnumerateFiles(VersionTrash))
            try { if (File.GetCreationTimeUtc(old) < DateTime.UtcNow.AddHours(-1)) File.Delete(old); } catch (IOException) { }
        foreach (var file in new[] { f, Path.ChangeExtension(f, ".json") }.Where(File.Exists))
        {
            var to = Path.Combine(VersionTrash, Path.GetFileName(file));
            try { File.Move(file, to, true); File.SetCreationTimeUtc(to, DateTime.UtcNow); }
            catch (IOException) { File.Delete(file); }   // still playing somewhere: deleted for good
        }
        return true;
    }

    public bool RestoreVersion(string jobId, int n)
    {
        var f = CopyFile(VersionTrash, jobId, n);
        if (f is null) return false;
        var dest = Path.Combine(_paths.OutputDir, Path.GetFileName(f));
        if (CopyFile(_paths.OutputDir, jobId, n) is not null) return false;   // a new copy took this number meanwhile
        File.Move(f, dest);
        var meta = Path.ChangeExtension(f, ".json");
        if (File.Exists(meta)) File.Move(meta, Path.ChangeExtension(dest, ".json"), true);
        return true;
    }

    public string Start(string jobId, double durationSeconds, EnhanceOptions o) =>
        StartFile(jobId, Path.Combine(_paths.OutputDir, jobId + ".mp4"), durationSeconds, o);

    /// <summary>any video file (e.g. one uploaded in the 🎬 DaVinci Resolve tab); the copies are named &lt;key&gt;.vN.mp4</summary>
    public string StartFile(string jobId, string src, double durationSeconds, EnhanceOptions o)
    {
        if (!File.Exists(src)) throw new ArgumentException("This video has no finished MP4.");
        if (_tools.Ffmpeg is null) throw new ToolMissingException("ffmpeg");
        if (durationSeconds > 0 && o.TrimStart + o.TrimEnd >= durationSeconds - 0.5)
            throw new ArgumentException("Cutting that much would leave nothing of the video – cut less at the start / end.");
        if (!string.IsNullOrEmpty(o.Lut) && !File.Exists(Path.Combine(LutDir, o.Lut + ".cube")))
            throw new ArgumentException("The LUT \"" + o.Lut + "\" was not found – upload it again.");
        foreach (var f in o.SceneFixes ?? new List<SceneFix>())
            if (!string.IsNullOrEmpty(f.Lut) && (f.Lut.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0 || !File.Exists(Path.Combine(LutDir, f.Lut + ".cube"))))
                throw new ArgumentException("The LUT \"" + f.Lut + "\" was not found.");
        if ((o.SceneFixes?.Count ?? 0) > 200 || (o.DipAt?.Count ?? 0) > 100) throw new ArgumentException("Too many scene corrections.");
        var id = Guid.NewGuid().ToString("N")[..12];
        var e = new Entry { Id = id, JobId = jobId, State = "running" };
        _items[id] = e;
        Persist(e, src, durationSeconds, o);
        _ = Task.Run(() => RunAsync(e, jobId, src, durationSeconds, o));
        return id;
    }

    private static string F(double v) => v.ToString("0.###", Ci);

    /// <summary>
    /// The filters of the per-scene corrections and dips (every value clamped; a LUT is copied by
    /// <paramref name="lutFile"/>, which returns the name to use). Each filter is switched on only for its time
    /// span (ffmpeg "enable"), so the rest of the video is untouched.
    /// </summary>
    public static List<string> SceneFilters(EnhanceOptions o, Func<int, string, string> lutFile)
    {
        var list = new List<string>();
        int i = 0;
        foreach (var f in o.SceneFixes ?? new List<SceneFix>())
        {
            i++;
            double a = Math.Max(0, f.Start), b = Math.Max(a + 0.04, f.End);
            var on = $"enable='between(t,{F(a)},{F(b)})'";
            if (f.Brightness != 0 || f.Contrast != 1 || f.Saturation != 1 || f.Gamma != 1)
                list.Add($"eq=brightness={F(Math.Clamp(f.Brightness, -0.3, 0.3))}:contrast={F(Math.Clamp(f.Contrast, 0.7, 1.5))}:" +
                         $"saturation={F(Math.Clamp(f.Saturation, 0.5, 1.5))}:gamma={F(Math.Clamp(f.Gamma, 0.7, 1.5))}:{on}");
            if (f.Warmth != 0)
            {
                double k = Math.Clamp(f.Warmth, -100, 100) / 100.0 * 0.25;
                list.Add($"colorbalance=rm={F(k)}:bm={F(-k)}:rh={F(k * 0.5)}:bh={F(-k * 0.5)}:{on}");
            }
            if (!string.IsNullOrEmpty(f.Lut))
                list.Add($"lut3d=file={lutFile(i, f.Lut)}:{on}");
        }
        foreach (var x in o.DipAt ?? new List<double>())
        {
            double s = Math.Max(0, x - 0.4);
            list.Add($"fade=t=out:st={F(s)}:d=0.4:enable='between(t,{F(s)},{F(x)})'");
            list.Add($"fade=t=in:st={F(x)}:d=0.4:enable='between(t,{F(x)},{F(x + 0.4)})'");
        }
        return list;
    }

    /// <summary>W×H frame with the whole picture in the middle (made smaller when needed, never bigger) and a blurred,
    /// enlarged copy behind it</summary>
    public static string Fit(int w, int h) =>
        $"split[fa][fb];[fa]scale={w}:{h}:force_original_aspect_ratio=increase:flags=bilinear,crop={w}:{h},boxblur=24:2,eq=brightness=-0.08[fbg];" +
        $"[fb]scale='min(iw,{w})':'min(ih,{h})':force_original_aspect_ratio=decrease:flags=lanczos[ffg];[fbg][ffg]overlay=(W-w)/2:(H-h)/2";

    /// <summary>cut to the shape aw:ah from the middle at the video's own size, then made smaller to at most maxW wide
    /// (never bigger)</summary>
    public static string Fill(int aw, int ah, int maxW) =>
        $"crop='min(iw,ih*{aw}/{ah})':'min(ih,iw*{ah}/{aw})',scale='trunc(min(iw,{maxW})/2)*2':-2:flags=lanczos";

    private async Task RunAsync(Entry e, string jobId, string src, double duration, EnhanceOptions o)
    {
        var ct = e.Cts.Token;
        bool entered = false;
        string? outFile = null;
        var work = Path.Combine(_paths.WorkDir, "enhance-" + Guid.NewGuid().ToString("N")[..8]);
        try
        {
            await _gate.WaitAsync(ct);
            entered = true;
            Directory.CreateDirectory(work);
            int n = NextCopyNumber(_paths.OutputDir, jobId);
            outFile = Path.Combine(_paths.OutputDir, $"{jobId}.v{n}{(CodecOf(o) is "prores" or "dnxhr" ? ".mov" : ".mp4")}");

            double speed = Math.Clamp(o.Speed <= 0 ? 1 : o.Speed, 0.5, 2.0);
            o.TrimStart = Math.Max(0, o.TrimStart);
            o.TrimEnd = Math.Max(0, o.TrimEnd);
            double outDur = Math.Max(0.5, (duration - o.TrimStart - o.TrimEnd) / speed);
            var (args, summary) = BuildArgs(jobId, src, work, o, speed, outDur, outFile, duration);
            Set(e, "running", 1, "Making the improved copy…");
            var r = await _run.RunAsync(_tools.Ffmpeg!, args, work, line =>
            {
                // -progress pipe:1 → out_time_ms=…
                if (line.StartsWith("out_time_ms=", StringComparison.Ordinal) && long.TryParse(line.AsSpan(12), out var us))
                    Set(e, "running", (int)(99 * Math.Min(1.0, us / 1e6 / outDur)), $"{us / 1e6:0} of {outDur:0} s");
            }, TimeSpan.FromHours(3), ct);
            if (r.ExitCode != 0 || !File.Exists(outFile))
                throw new InvalidOperationException("ffmpeg could not make the copy: " + ToolRunner.LastLines(r.OutputTail, 3));
            File.WriteAllText(Path.ChangeExtension(outFile, ".json"),
                JsonSerializer.Serialize(new { note = o.Note, summary, settings = o, created = DateTime.UtcNow }), new UTF8Encoding(false));
            lock (e)
            {
                e.State = "done";
                e.Percent = 100;
                e.Message = "Ready: " + summary;
                e.Url = $"videos/{Path.GetFileName(outFile)}";
            }
            Persist(e);
        }
        catch (Exception) when (ct.IsCancellationRequested)
        {
            try { if (outFile != null && File.Exists(outFile)) File.Delete(outFile); } catch (IOException) { }
            Persist(e);
        }
        catch (Exception ex)
        {
            _log.LogWarning(ex, "Improve video failed");
            try { if (outFile != null && File.Exists(outFile)) File.Delete(outFile); } catch (IOException) { }
            Set(e, "error", 100, ex.Message);
        }
        finally
        {
            if (entered) _gate.Release();
            try { Directory.Delete(work, true); } catch (Exception) { /* temp */ }
        }
    }

    private (List<string> Args, string Summary) BuildArgs(string jobId, string src, string work, EnhanceOptions o,
        double speed, double outDur, string outFile, double duration)
    {
        bool trim = (o.TrimStart > 0 || o.TrimEnd > 0) && duration > 0;
        string trimV = trim ? $"trim=start={F(o.TrimStart)}:end={F(duration - o.TrimEnd)},setpts=PTS-STARTPTS" : "";
        string trimA = trim ? $"atrim=start={F(o.TrimStart)}:end={F(duration - o.TrimEnd)},asetpts=PTS-STARTPTS" : "";
        var said = new List<string>();
        var args = new List<string> { "-y", "-hide_banner", "-loglevel", "error", "-nostats", "-progress", "pipe:1", "-i", src };

        // ---- separate tracks (DaVinci Resolve package): voices + music mixed again
        var pkg = _resolve.PackageDir(jobId);
        var voiceFiles = Directory.Exists(Path.Combine(pkg, "voices"))
            ? Directory.EnumerateFiles(Path.Combine(pkg, "voices"), "*.wav").OrderBy(f => f, StringComparer.Ordinal).ToList() : new List<string>();
        var music = Path.Combine(pkg, "music.wav");
        bool remix = !o.NoAudio && voiceFiles.Count > 0 && (o.VoiceGain != 0 || o.MusicGain != 0 || o.VoiceClarity);
        int inputs = 1;
        if (remix)
        {
            foreach (var vf in voiceFiles) args.AddRange(new[] { "-i", vf });
            inputs += voiceFiles.Count;
            if (File.Exists(music)) { args.AddRange(new[] { "-i", music }); inputs++; }
        }

        var g = new StringBuilder();
        // ---- picture
        var v = new List<string>();
        if (o.Stabilize) { v.Add("deshake"); said.Add("steadier"); }
        string? subs = null;  // burned in after the resize (readable size, not inside the blurred background)
        if (o.BurnSubtitles)
        {
            var srt = Path.Combine(_paths.OutputDir, jobId + ".srt");
            if (File.Exists(srt))
            {
                File.Copy(srt, Path.Combine(work, "subs.srt"), true);   // (the filter runs in the temp folder: no path escaping)
                subs = "subtitles=subs.srt:force_style='FontName=Nirmala UI,FontSize=20,Outline=2,Shadow=1,MarginV=28'";
                said.Add("subtitles burned in");
            }
        }
        if (o.Brightness != 0 || o.Contrast != 1 || o.Saturation != 1 || o.Gamma != 1)
        {
            v.Add($"eq=brightness={F(Math.Clamp(o.Brightness, -0.5, 0.5))}:contrast={F(Math.Clamp(o.Contrast, 0.5, 2))}:" +
                  $"saturation={F(Math.Clamp(o.Saturation, 0, 3))}:gamma={F(Math.Clamp(o.Gamma, 0.5, 2))}");
            said.Add("colour");
        }
        if (o.Warmth != 0)
        {
            // warmer = more red / less blue in the mid tones (and the other way round)
            double k = Math.Clamp(o.Warmth, -100, 100) / 100.0 * 0.25;
            v.Add($"colorbalance=rm={F(k)}:bm={F(-k)}:rh={F(k * 0.5)}:bh={F(-k * 0.5)}");
            said.Add(o.Warmth > 0 ? "warmer" : "cooler");
        }
        if (!string.IsNullOrEmpty(o.Lut))
        {
            File.Copy(Path.Combine(LutDir, o.Lut + ".cube"), Path.Combine(work, "look.cube"), true);
            v.Add("lut3d=look.cube");
            said.Add("LUT " + o.Lut);
        }
        // 🩺 per scene: each correction only between its scene's start and end (original video times - before any trim / speed)
        var sceneParts = SceneFilters(o, (i, lut) =>
        {
            var name = $"scene{i}.cube";
            File.Copy(Path.Combine(LutDir, lut + ".cube"), Path.Combine(work, name), true);
            return name;
        });
        if (sceneParts.Count > 0)
        {
            v.AddRange(sceneParts);
            said.Add($"{o.SceneFixes?.Count ?? 0} scene correction(s)" + (o.DipAt is { Count: > 0 } ? $", {o.DipAt.Count} dip(s) to black" : ""));
        }
        if (o.Denoise > 0)
        {
            double d = Math.Clamp(o.Denoise, 0, 10);
            v.Add($"hqdn3d={F(d * 0.6)}:{F(d * 0.45)}:{F(d * 0.9)}:{F(d * 0.7)}");
            said.Add("noise removed");
        }
        if (o.Sharpen > 0)
        {
            v.Add($"unsharp=5:5:{F(Math.Clamp(o.Sharpen, 0, 2))}:5:5:0");
            said.Add("sharper");
        }
        if (o.Vignette)
        {
            v.Add("vignette=PI/5");
            said.Add("vignette");
        }
        if (o.Grain > 0)
        {
            v.Add($"noise=alls={Math.Clamp(o.Grain, 0, 10) * 2}:allf=t");
            said.Add("film grain");
        }
        // sizes only ever make a video smaller: blowing a 720p picture up to 4K adds no detail, only file size
        static string Cap(int h) => $"scale=-2:'min(ih,{h})':flags=lanczos";
        switch (o.Size)
        {
            case "720p": v.Add(Cap(720)); said.Add("720p (or smaller)"); break;
            case "1080p": v.Add(Cap(1080)); said.Add("1080p (or smaller)"); break;
            case "1440p": v.Add(Cap(1440)); said.Add("1440p (or smaller)"); break;
            case "4k": v.Add(Cap(2160)); said.Add("4K (or smaller)"); break;
            case "shorts":
                // 9:16 for Shorts / Reels: the whole picture in the middle, a blurred enlarged copy behind it
                // (cutting the sides would lose characters standing at the edges)
                v.Add(Fit(1080, 1920));
                said.Add("Shorts 9:16");
                break;
            case "shorts-fill":
                v.Add(Fill(9, 16, 1080));   // fills the screen, the sides are cut (at the video's own sharpness)
                said.Add("Shorts 9:16 (filled)");
                break;
            case "square": v.Add(Fit(1080, 1080)); said.Add("square"); break;
            case "square-fill": v.Add(Fill(1, 1, 1080)); said.Add("square (filled)"); break;
        }
        if (subs != null) v.Add(subs);   // (before any speed change: the subtitle times stay right)
        if (trim) { v.Add(trimV); said.Add("trimmed"); }   // (after the subtitles, which follow the original times)
        if (o.Fps is 24 or 25 or 30 or 60)
        {
            v.Add($"fps={o.Fps}");
            said.Add($"{o.Fps} fps");
        }
        if (Math.Abs(speed - 1) > 0.001)
        {
            v.Add($"setpts=PTS/{F(speed)}");
            said.Add($"speed ×{F(speed)}");
        }
        if (o.FadeIn > 0) v.Add($"fade=t=in:st=0:d={F(Math.Min(o.FadeIn, outDur / 2))}");
        if (o.FadeOut > 0) v.Add($"fade=t=out:st={F(Math.Max(0, outDur - o.FadeOut))}:d={F(Math.Min(o.FadeOut, outDur / 2))}");
        if (o.FadeIn > 0 || o.FadeOut > 0) said.Add("fades");
        var codec = CodecOf(o);
        v.Add(codec switch { "prores" => "format=yuv422p10le", "dnxhr" => "format=yuv422p", _ => "format=yuv420p" });
        g.Append("[0:v]").Append(string.Join(",", v)).Append("[vout]");
        var (crf, preset) = o.Quality switch { "best" => ("17", "slow"), "small" => ("27", "veryfast"), _ => ("20", "veryfast") };
        var venc = codec switch
        {
            "prores" => new[] { "-c:v", "prores_ks", "-profile:v", "3", "-vendor", "apl0" },
            "dnxhr" => new[] { "-c:v", "dnxhd", "-profile:v", "dnxhr_hq" },
            "h265" => new[] { "-c:v", "libx265", "-preset", preset == "slow" ? "slow" : "fast", "-crf", (int.Parse(crf, Ci) + 3).ToString(Ci), "-tag:v", "hvc1" },
            _ => new[] { "-c:v", "libx264", "-preset", preset, "-crf", crf },
        };
        if (codec != "h264") said.Add(codec switch { "prores" => "ProRes 422 HQ master", "dnxhr" => "DNxHR HQ master", _ => "H.265" });
        if (!string.IsNullOrEmpty(o.Profile)) said.Insert(0, "📤 " + o.Profile);
        if (!string.IsNullOrEmpty(o.AudioPreset) && !o.NoAudio) said.Insert(0, "🎚 " + o.AudioPreset);
        string[] tail = codec is "prores" or "dnxhr" ? [outFile] : ["-movflags", "+faststart", outFile];
        if (o.NoAudio)
        {
            args.AddRange(new[] { "-filter_complex", g.ToString(), "-map", "[vout]" });
            args.AddRange(venc);
            args.AddRange(tail);
            return (args, said.Count > 0 ? string.Join(", ", said) : "re-encoded");
        }
        g.Append(';');

        // ---- sound
        string bus;
        if (remix)
        {
            int nv = voiceFiles.Count;
            for (int i = 0; i < nv; i++) g.Append($"[{i + 1}:a]aformat=sample_rates=44100:channel_layouts=mono[vi{i}];");
            g.Append(string.Concat(Enumerable.Range(0, nv).Select(i => $"[vi{i}]")));
            g.Append($"amix=inputs={nv}:normalize=0,aformat=channel_layouts=stereo");
            if (o.VoiceClarity)
            {
                // clearer speech: cut rumble, remove hiss, a little presence, even level
                g.Append(",highpass=f=85,afftdn=nf=-28,equalizer=f=3200:t=q:w=1.2:g=3,acompressor=threshold=-20dB:ratio=3:attack=8:release=180:makeup=2");
                said.Add("clearer voices");
            }
            if (o.VoiceGain != 0) g.Append($",volume={F(Math.Clamp(o.VoiceGain, -20, 20))}dB");
            if (File.Exists(music))
            {
                g.Append(",asplit=2[vb][vk];");
                g.Append($"[{inputs - 1}:a]aformat=sample_rates=44100:channel_layouts=stereo,volume={F(Math.Clamp(o.MusicGain, -40, 12))}dB[mu];");
                g.Append("[mu][vk]sidechaincompress=threshold=0.02:ratio=5:attack=30:release=400[md];");
                g.Append("[vb][md]amix=inputs=2:normalize=0:duration=first[mix];");
                if (o.MusicGain != 0) said.Add($"music {(o.MusicGain > 0 ? "+" : "")}{F(o.MusicGain)} dB");
            }
            else
            {
                g.Append("[mix];");
            }
            if (o.VoiceGain != 0) said.Add($"voices {(o.VoiceGain > 0 ? "+" : "")}{F(o.VoiceGain)} dB");
            bus = "[mix]";
        }
        else
        {
            bus = "[0:a]";
            if (o.VoiceClarity)
            {
                g.Append("[0:a]highpass=f=85,equalizer=f=3200:t=q:w=1.2:g=3,acompressor=threshold=-20dB:ratio=2.5:attack=8:release=180[mix];");
                bus = "[mix]";
                said.Add("clearer voices");
            }
        }
        var a = new List<string>();
        if (trim) a.Add(trimA);
        if (o.Rumble) { a.Add("highpass=f=80"); said.Add("rumble cut"); }
        if (o.AudioDenoise) { a.Add("afftdn=nf=-25"); said.Add("less noise"); }
        if (o.DeEss) { a.Add("deesser=i=0.4:m=0.5:f=0.5"); said.Add("softer s-sounds"); }
        if (o.Bass != 0) { a.Add($"bass=g={F(Math.Clamp(o.Bass, -12, 12))}"); said.Add("bass"); }
        if (o.Treble != 0) { a.Add($"treble=g={F(Math.Clamp(o.Treble, -12, 12))}"); said.Add("treble"); }
        if (o.Echo == "room") { a.Add("aecho=0.8:0.6:35|55:0.22|0.15"); said.Add("room echo"); }
        else if (o.Echo == "hall") { a.Add("aecho=0.8:0.7:120|210:0.32|0.22"); said.Add("hall echo"); }
        if (o.Compressor == "light") { a.Add("acompressor=threshold=-20dB:ratio=2.5:attack=10:release=220:makeup=1.5"); said.Add("gentle compression"); }
        else if (o.Compressor == "strong") { a.Add("acompressor=threshold=-24dB:ratio=5:attack=5:release=150:makeup=3"); said.Add("strong compression"); }
        if (Math.Abs(speed - 1) > 0.001) a.Add($"atempo={F(speed)}");
        if (o.FadeIn > 0) a.Add($"afade=t=in:st=0:d={F(Math.Min(o.FadeIn, outDur / 2))}");
        if (o.FadeOut > 0) a.Add($"afade=t=out:st={F(Math.Max(0, outDur - o.FadeOut))}:d={F(Math.Min(o.FadeOut, outDur / 2))}");
        switch (o.Loudness)
        {
            case "youtube": a.Add("loudnorm=I=-14:TP=-1.5:LRA=11"); said.Add("YouTube loudness"); break;
            case "podcast": a.Add("loudnorm=I=-16:TP=-1.5:LRA=11"); said.Add("podcast loudness"); break;
            case "broadcast": a.Add("loudnorm=I=-23:TP=-2:LRA=15"); said.Add("broadcast loudness"); break;
        }
        if (o.Limiter) { a.Add("alimiter=limit=0.89:level=disabled"); said.Add("peak limiter"); }
        a.Add("aresample=48000");
        g.Append(bus).Append(string.Join(",", a)).Append("[aout]");

        args.AddRange(new[] { "-filter_complex", g.ToString(), "-map", "[vout]", "-map", "[aout]" });
        args.AddRange(venc);
        // masters keep the sound uncompressed (PCM), the delivery files use AAC
        args.AddRange(codec is "prores" or "dnxhr" ? ["-c:a", "pcm_s16le"] : ["-c:a", "aac", "-b:a", "192k"]);
        args.AddRange(tail);
        return (args, said.Count > 0 ? string.Join(", ", said) : "re-encoded");
    }

    public static string CodecOf(EnhanceOptions o) => o.Codec is "h265" or "prores" or "dnxhr" ? o.Codec : "h264";

    /// <summary>an improved copy's file: MP4, or MOV for the ProRes / DNxHR editing masters</summary>
    public static readonly string[] CopyExtensions = [".mp4", ".mov"];

    /// <summary>the next free copy number of a video (any of the copy file types)</summary>
    public static int NextCopyNumber(string outputDir, string jobId)
    {
        int n = 1;
        while (CopyExtensions.Any(e => File.Exists(Path.Combine(outputDir, $"{jobId}.v{n}{e}")))) n++;
        return n;
    }

    /// <summary>the file of copy n (null when there is none)</summary>
    public static string? CopyFile(string dir, string jobId, int n) =>
        CopyExtensions.Select(e => Path.Combine(dir, $"{jobId}.v{n}{e}")).FirstOrDefault(File.Exists);
}
