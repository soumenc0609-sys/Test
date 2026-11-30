using System.Collections.Concurrent;
using System.Globalization;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;

using AnimatedVideoStudio.Models;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// 🎁 Clips tab: short clips made entirely by the studio's own code (Renderer2D/clips.py) to add to your videos:
///  • 🔔 "Subscribe · Like · Share": your logo (or initials) + channel name, a Subscribe button that is clicked and
///    turns "subscribed", a bell, a like and a share button - drawn icons (not YouTube's logo), with a sweet
///    synthesised sound; your own extra sounds can be laid on top. Downloads: see-through WebM (VP9 alpha), MOV
///    (ProRes 4444 alpha, for DaVinci Resolve) and MP4 on green.
///  • 📝 "Text to video": your text (e.g. "This video is for tutorial / educational purposes") as a video - a title
///    card and the sentences one after the other, optionally read by a voice (the 🗣 studio voice is your own).
/// Results go to App_Data/videos/clips/&lt;id&gt;/ (served under /videos/clips/…).
/// </summary>
public sealed class ClipsService
{
    private readonly StudioPaths _paths;
    private readonly ToolLocator _tools;
    private readonly ToolRunner _run;
    private readonly TtsService _tts;
    private readonly ILogger<ClipsService> _log;
    private readonly ConcurrentDictionary<string, JsonObject> _tasks = new();
    private readonly SemaphoreSlim _one = new(1, 1);

    public ClipsService(StudioPaths paths, ToolLocator tools, ToolRunner run, TtsService tts, ILogger<ClipsService> log)
    {
        _paths = paths;
        _tools = tools;
        _run = run;
        _tts = tts;
        _log = log;
    }

    public string Root => Path.Combine(_paths.OutputDir, "clips");
    private string Script => Path.Combine(Path.GetDirectoryName(_paths.Renderer2DScript)!, "clips.py");

    private static bool IsId(string? id) => id is not null && Regex.IsMatch(id, @"^\d{8}-\d{6}-[0-9a-f]{6}$");

    /// <summary>
    /// The state of a clip. It is also kept on disk (state.json next to the clip), so after a refresh of the page or a
    /// restart of the website the page finds it again; a clip that was cut off by a restart is made again by itself
    /// from its saved request (request.json).
    /// </summary>
    public JsonObject? Get(string id)
    {
        if (_tasks.TryGetValue(id, out var t)) return (JsonObject)t.DeepClone();
        if (!IsId(id)) return null;
        var dir = Path.Combine(Root, id);
        try
        {
            var stateFile = Path.Combine(dir, "state.json");
            if (!File.Exists(stateFile)) return null;
            var s = JsonNode.Parse(File.ReadAllText(stateFile))!.AsObject();
            if ((string?)s["state"] != "running") { _tasks.TryAdd(id, s); return (JsonObject)s.DeepClone(); }
            var req = JsonNode.Parse(File.ReadAllText(Path.Combine(dir, "request.json")))!.AsObject();
            lock (_tasks)
            {
                if (_tasks.TryGetValue(id, out var again)) return (JsonObject)again.DeepClone();
                _log.LogInformation("Clip {Id}: made again after a restart", id);
                if ((string?)req["kind"] == "subscribe")
                {
                    Set(id, "running", 2, "Starting again – the website was restarted…");
                    var job = req["job"]!.AsObject();
                    _ = Task.Run(() => RunAsync(id, "subscribe", (JsonObject)job.DeepClone(), dir));
                }
                else StartText(req["o"]!.AsObject(), id);
            }
            return _tasks.TryGetValue(id, out var now) ? (JsonObject)now.DeepClone() : null;
        }
        catch (Exception ex) when (ex is IOException or JsonException or InvalidOperationException or NullReferenceException or ArgumentException)
        {
            _log.LogWarning(ex, "Clip {Id} could not be found again", id);
            return null;
        }
    }

    /// <summary>The finished clips, newest first (id, kind, the result with its files) - for the list on the Clips tab.</summary>
    public List<JsonObject> List()
    {
        var list = new List<JsonObject>();
        if (!Directory.Exists(Root)) return list;
        foreach (var dir in new DirectoryInfo(Root).GetDirectories().OrderByDescending(d => d.Name))
        {
            if (!IsId(dir.Name)) continue;
            try
            {
                var stateFile = Path.Combine(dir.FullName, "state.json");
                if (!File.Exists(stateFile)) continue;
                var s = JsonNode.Parse(File.ReadAllText(stateFile))!.AsObject();
                if ((string?)s["state"] != "done") continue;
                var reqFile = Path.Combine(dir.FullName, "request.json");
                string kind = File.Exists(reqFile) && (string?)JsonNode.Parse(File.ReadAllText(reqFile))?["kind"] == "subscribe" ? "subscribe" : "text";
                list.Add(new JsonObject { ["id"] = dir.Name, ["kind"] = kind, ["made"] = dir.CreationTime.ToString("yyyy-MM-dd HH:mm", CultureInfo.InvariantCulture),
                    ["result"] = s["result"]?.DeepClone() });
            }
            catch (Exception ex) when (ex is IOException or JsonException or InvalidOperationException or NullReferenceException)
            {
                // an unreadable clip folder is left out of the list
            }
            if (list.Count >= 60) break;
        }
        return list;
    }

    /// <summary>🗑 Deletes a finished clip with its files. False when it is still being made or is not there.</summary>
    public bool Delete(string id)
    {
        if (!IsId(id)) return false;
        if (_tasks.TryGetValue(id, out var t) && (string?)t["state"] == "running") return false;
        var dir = Path.Combine(Root, id);
        if (!Directory.Exists(dir)) return false;
        try { Directory.Delete(dir, true); }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            _log.LogWarning(ex, "Clip {Id} could not be deleted", id);
            return false;
        }
        _tasks.TryRemove(id, out _);
        return true;
    }

    public IEnumerable<RunningTask> Running()
    {
        foreach (var (id, t) in _tasks)
            if ((string?)t["state"] == "running")
                yield return new RunningTask("clip", id, "🔔 Clip", (int?)t["percent"] ?? 0, (string?)t["message"] ?? "", "clips");
    }

    /// <summary>⏹ marks a running clip (or all of them: id null) as stopped; its tools are ended by ToolRunner.KillAll</summary>
    public int Stop(string? id = null)
    {
        int n = 0;
        foreach (var (tid, t) in _tasks)
            if ((id is null || tid == id) && (string?)t["state"] == "running")
            {
                t["state"] = "error";
                t["message"] = "Stopped by you.";
                n++;
            }
        return n;
    }

    private void SaveRequest(string dir, JsonObject request)
    {
        try { Directory.CreateDirectory(dir); File.WriteAllText(Path.Combine(dir, "request.json"), request.ToJsonString()); }
        catch (IOException ex) { _log.LogWarning(ex, "Could not keep the clip request"); }
    }

    private static string Font(bool bold)
    {
        var dir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows), "Fonts");
        var f = Path.Combine(dir, bold ? "NirmalaB.ttf" : "Nirmala.ttc");
        if (!File.Exists(f)) f = Path.Combine(dir, "Nirmala.ttc");
        if (!File.Exists(f)) f = Path.Combine(dir, "arial.ttf");
        return f.Replace('\\', '/');
    }

    private static (int W, int H) Size(string? aspect) => aspect switch
    {
        "portrait" => (1080, 1920),
        "square" => (1080, 1080),
        _ => (1920, 1080),
    };

    private void Set(string id, string state, int percent, string message, JsonObject? result = null)
    {
        var t = new JsonObject { ["id"] = id, ["state"] = state, ["percent"] = percent, ["message"] = message };
        if (result is not null) t["result"] = result;
        _tasks[id] = t;
        try
        {
            var dir = Path.Combine(Root, id);
            if (Directory.Exists(dir)) File.WriteAllText(Path.Combine(dir, "state.json"), t.ToJsonString());
        }
        catch (IOException) { }
    }

    /// <summary>🔔 starts a Subscribe animation. <paramref name="logo"/> and the extra sounds are files already saved
    /// in the clip's folder (made by the endpoint).</summary>
    public string StartSubscribe(JsonObject o, string id, string? logo, List<(string File, double Start, int Volume)> sounds)
    {
        var (w, h) = Size(o["aspect"]?.GetValue<string>());
        var dir = Path.Combine(Root, id);
        string Str(string k, string d, int max) { var v = (o[k]?.GetValue<string>() ?? d).Trim(); return v.Length > max ? v[..max] : v; }
        var accent = Str("accent", "#e53935", 7);
        if (!Regex.IsMatch(accent, "^#[0-9a-fA-F]{6}$")) accent = "#e53935";
        var job = new JsonObject
        {
            ["out"] = dir, ["ffmpeg"] = _tools.Ffmpeg, ["fps"] = 30, ["width"] = w, ["height"] = h,
            ["seconds"] = Math.Clamp(o["seconds"]?.GetValue<double>() ?? 6, 4, 12),
            ["channel"] = Str("channel", "My Channel", 40), ["tagline"] = Str("tagline", "", 60), ["logo"] = logo,
            ["accent"] = accent,
            ["labels"] = new JsonObject { ["subscribe"] = Str("subscribeLabel", "SUBSCRIBE", 24), ["subscribed"] = Str("subscribedLabel", "SUBSCRIBED", 24) },
            ["position"] = Str("position", "bottom-left", 16),
            // 📐 "fit" (the usual): the clip is only as big as the animation itself, to lay on any video; "full": the
            // whole frame of the chosen shape with the animation in its corner
            ["frame"] = (o["aspect"]?.GetValue<string>() ?? "fit") is "landscape" or "portrait" or "square" ? "full" : "fit",
            ["parts"] = new JsonObject
            {
                ["bell"] = o["bell"]?.GetValue<bool>() ?? true, ["like"] = o["like"]?.GetValue<bool>() ?? true,
                ["share"] = o["share"]?.GetValue<bool>() ?? true,
            },
            ["sound"] = Str("sound", "sweet", 8), ["volume"] = Math.Clamp(o["volume"]?.GetValue<int>() ?? 100, 0, 200),
            ["extraSounds"] = new JsonArray(sounds.Select(s => (JsonNode)new JsonObject
                { ["file"] = s.File, ["start"] = s.Start, ["volume"] = s.Volume }).ToArray()),
            ["font"] = Font(false), ["fontBold"] = Font(true),
        };
        SaveRequest(dir, new JsonObject { ["kind"] = "subscribe", ["job"] = job.DeepClone() });
        Set(id, "running", 2, "Drawing the animation…");
        _ = Task.Run(() => RunAsync(id, "subscribe", job, dir));
        return id;
    }

    /// <summary>📝 starts a text video (with a voice-over when a voice engine is chosen)</summary>
    public string StartText(JsonObject o, string? resumeId = null)
    {
        var id = resumeId ?? NewId();
        var (w, h) = Size(o["aspect"]?.GetValue<string>());
        var dir = Path.Combine(Root, id);
        Directory.CreateDirectory(dir);
        if (resumeId is null) SaveRequest(dir, new JsonObject { ["kind"] = "text", ["o"] = o.DeepClone() });
        var title = (o["title"]?.GetValue<string>() ?? "").Trim();
        var text = (o["text"]?.GetValue<string>() ?? "").Trim();
        if (title.Length > 120) title = title[..120];
        if (text.Length > 3000) text = text[..3000];
        var sentences = Regex.Split(text, @"(?<=[।.!?])\s+|\n+").Select(s => s.Trim()).Where(s => s.Length > 0).Take(40).ToList();
        if (title.Length == 0 && sentences.Count == 0) throw new ArgumentException("Write a title or some text first.");
        var theme = o["theme"]?.GetValue<string>() ?? "tutorial";
        var engine = o["voice"]?.GetValue<string>() ?? "none";
        var language = o["language"]?.GetValue<string>() ?? "bn-IN";
        var voiceType = o["voiceType"]?.GetValue<string>() == "male" ? "male" : "female";
        Set(id, "running", 2, engine == "none" ? "Drawing the video…" : "Making the voice…");
        _ = Task.Run(async () =>
        {
            try
            {
                var secs = new List<double>();
                string? audio = null;
                double audioSecs = 0;
                if (engine is "studio" or "edge" or "google" or "azure" or "myvoice" or "indicparler")
                {
                    var mp3s = new List<string>();
                    for (int i = 0; i < sentences.Count; i++)
                    {
                        var mp3 = Path.Combine(dir, $"voice_{i:00}.mp3");
                        await _tts.SynthesizeAsync(sentences[i], language, voiceType, engine, mp3, m => _log.LogInformation("{M}", m), CancellationToken.None);
                        mp3s.Add(mp3);
                        secs.Add(await DurationAsync(mp3));
                        Set(id, "running", 2 + 20 * (i + 1) / Math.Max(1, sentences.Count), $"Voice {i + 1} of {sentences.Count}…");
                    }
                    // the lines at the moments the video shows them (same timing as clips.py: title 2.4 s, 0.35 s gaps)
                    double t = title.Length > 0 ? 2.4 : 0.0;
                    var args = new List<string> { "-y", "-hide_banner", "-loglevel", "error" };
                    var chains = new List<string>();
                    for (int i = 0; i < mp3s.Count; i++)
                    {
                        args.AddRange(new[] { "-i", mp3s[i] });
                        chains.Add($"[{i}:a]aformat=sample_rates=44100:channel_layouts=mono,adelay={(int)(t * 1000)}:all=1[a{i}]");
                        t += secs[i] + 0.35;
                    }
                    audioSecs = t;
                    audio = Path.Combine(dir, "voice.wav");
                    var graph = string.Join(";", chains) + ";" + string.Concat(Enumerable.Range(0, mp3s.Count).Select(i => $"[a{i}]")) +
                                $"amix=inputs={mp3s.Count}:normalize=0,alimiter=limit=0.95[out]";
                    args.AddRange(new[] { "-filter_complex", graph, "-map", "[out]", audio });
                    var r = await _run.RunAsync(_tools.Ffmpeg!, args, dir, null, TimeSpan.FromMinutes(5), CancellationToken.None);
                    if (r.ExitCode != 0) throw new InvalidOperationException("The voice could not be put together: " + ToolRunner.LastLines(r.OutputTail, 2));
                    foreach (var m in mp3s) try { File.Delete(m); File.Delete(Path.ChangeExtension(m, ".txt")); } catch (IOException) { }
                }
                var job = new JsonObject
                {
                    ["out"] = dir, ["ffmpeg"] = _tools.Ffmpeg, ["fps"] = 30, ["width"] = w, ["height"] = h, ["theme"] = theme,
                    ["title"] = title,
                    ["sentences"] = new JsonArray(sentences.Select((s, i) => (JsonNode)new JsonObject
                        { ["text"] = s, ["seconds"] = i < secs.Count ? secs[i] : 0 }).ToArray()),
                    ["audio"] = audio, ["audioSeconds"] = audioSecs, ["font"] = Font(false), ["fontBold"] = Font(true),
                };
                await RunAsync(id, "text", job, dir);
            }
            catch (Exception ex)
            {
                _log.LogWarning(ex, "Text clip failed");
                Set(id, "error", 100, ex is ArgumentException or ToolMissingException ? ex.Message : "The video could not be made: " + ex.Message);
            }
        });
        return id;
    }

    public static string NewId() => DateTime.Now.ToString("yyyyMMdd-HHmmss", CultureInfo.InvariantCulture) + "-" + Guid.NewGuid().ToString("N")[..6];

    public string NewFolder(string id)
    {
        var d = Path.Combine(Root, id);
        Directory.CreateDirectory(d);
        return d;
    }

    private async Task RunAsync(string id, string kind, JsonObject job, string dir)
    {
        await _one.WaitAsync();
        try
        {
            var py = _tools.Python ?? throw new ToolMissingException("Python");
            var jobFile = Path.Combine(dir, "job.json");
            await File.WriteAllTextAsync(jobFile, job.ToJsonString());
            JsonObject? done = null;
            var env = new Dictionary<string, string> { ["PYTHONPATH"] = _paths.PyLibDir, ["PYTHONNOUSERSITE"] = "1" };
            var r = await _run.RunAsync(py, new[] { "-s", Script, kind, jobFile }, dir, line =>
            {
                var m = Regex.Match(line ?? "", @"^CLIP (\d+)$");
                if (m.Success) Set(id, "running", Math.Max(22, int.Parse(m.Groups[1].Value)), kind == "text" ? "Drawing the video…" : "Drawing the animation…");
                else if ((line ?? "").StartsWith("CLIP-DONE ", StringComparison.Ordinal)) done = JsonNode.Parse(line![10..]) as JsonObject;
            }, TimeSpan.FromMinutes(20), CancellationToken.None, env);
            if (r.ExitCode != 0 || done is null)
            {
                var err = r.OutputTail.Split('\n').Select(l => l.Trim()).LastOrDefault(l => l.StartsWith("CLIP-ERROR", StringComparison.Ordinal));
                throw new InvalidOperationException(err is not null ? err[11..] : ToolRunner.LastLines(r.OutputTail, 3));
            }
            var files = new JsonObject();
            foreach (var kv in done["files"] as JsonObject ?? new JsonObject())
                files[kv.Key] = $"videos/clips/{id}/{kv.Value!.GetValue<string>()}";
            // only the results stay (the job, the sound pieces and the text pictures are working files)
            foreach (var f in new[] { "job.json", "sound.wav", "sound_mix.wav", "voice.wav" }) try { File.Delete(Path.Combine(dir, f)); } catch (IOException) { }
            try { Directory.Delete(Path.Combine(dir, "_text"), true); } catch (IOException) { }
            Set(id, "done", 100, "Ready", new JsonObject { ["kind"] = kind, ["files"] = files, ["seconds"] = done["seconds"]?.DeepClone() });
        }
        catch (Exception ex)
        {
            _log.LogWarning(ex, "Clip failed");
            Set(id, "error", 100, ex is ToolMissingException ? ex.Message : "The clip could not be made: " + ex.Message);
        }
        finally
        {
            _one.Release();
        }
    }

    private async Task<double> DurationAsync(string file)
    {
        var probe = Path.Combine(Path.GetDirectoryName(_tools.Ffmpeg!)!, "ffprobe.exe");
        var r = await _run.RunAsync(probe, new[] { "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", file },
            null, null, TimeSpan.FromMinutes(1), CancellationToken.None);
        return double.TryParse(r.OutputTail.Trim().Split('\n').LastOrDefault(), NumberStyles.Float, CultureInfo.InvariantCulture, out var d) ? d : 2.0;
    }
}
