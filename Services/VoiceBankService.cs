using System.Globalization;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace AnimatedVideoStudio.Services;

/// <summary>
/// 🎙 My voices: real voice samples (a man, a woman, a child, your own voice) kept in App_Data/voices/&lt;id&gt;/.
/// No AI anywhere - each sample is measured with plain signal maths (Renderer2D/voice_bank.py: pitch, speed,
/// tone colour) and then
///  • the studio voice (eSpeak NG, rules) speaks new text at the sample's speed, pitch and tone colour
///    (engine "myvoice"), for any kind of character (man / woman / boy / girl / old),
///  • your own real recordings (⏺ per line) are turned into the character's kind of voice by shifting pitch and
///    voice size (formants) with ffmpeg - the words and the way they are said stay real.
/// </summary>
public sealed class VoiceBankService
{
    public static readonly string[] Kinds = { "male", "female", "boy", "girl", "oldman", "oldwoman" };
    private static readonly JsonSerializerOptions Json = new() { WriteIndented = true };
    private readonly StudioPaths _paths;
    private readonly ToolLocator _tools;
    private readonly ToolRunner _run;
    private readonly object _gate = new();

    public VoiceBankService(StudioPaths paths, ToolLocator tools, ToolRunner run)
    {
        _paths = paths;
        _tools = tools;
        _run = run;
    }

    public string Dir => Path.Combine(Path.GetDirectoryName(_paths.OutputDir)!, "voices");
    private string Script => Path.Combine(Path.GetDirectoryName(_paths.Renderer2DScript)!, "voice_bank.py");
    private Dictionary<string, string> Env => new() { ["PYTHONPATH"] = _paths.PyLibDir, ["PYTHONNOUSERSITE"] = "1" };

    public sealed record Voice(string Id, string Name, string Kind, DateTime Created, double Seconds, JsonObject Profile)
    {
        public string SampleUrl => $"voices/{Id}/sample.mp3";
    }

    public static bool IsId(string? id) => !string.IsNullOrEmpty(id) && id.Length == 12 && id.All(char.IsAsciiHexDigitLower);

    public List<Voice> List()
    {
        var list = new List<Voice>();
        if (!Directory.Exists(Dir)) return list;
        foreach (var d in Directory.GetDirectories(Dir))
        {
            var v = Load(Path.GetFileName(d));
            if (v != null) list.Add(v);
        }
        return list.OrderBy(v => v.Created).ToList();
    }

    public Voice? Load(string id)
    {
        if (!IsId(id)) return null;
        var meta = Path.Combine(Dir, id, "voice.json");
        if (!File.Exists(meta)) return null;
        try
        {
            var o = JsonNode.Parse(File.ReadAllText(meta))!.AsObject();
            return new Voice(id, (string?)o["name"] ?? "Voice", (string?)o["kind"] ?? "male",
                (DateTime?)o["created"] ?? DateTime.MinValue, (double?)o["seconds"] ?? 0, o["profile"]!.AsObject());
        }
        catch (Exception ex) when (ex is JsonException or IOException or InvalidOperationException or NullReferenceException)
        {
            return null;
        }
    }

    public bool Delete(string id)
    {
        if (!IsId(id)) return false;
        var d = Path.Combine(Dir, id);
        if (!Directory.Exists(d)) return false;
        Directory.Delete(d, true);
        return true;
    }

    public bool Rename(string id, string? name, string? kind)
    {
        var v = Load(id);
        if (v == null) return false;
        Save(v with { Name = Clean(name) ?? v.Name, Kind = Kinds.Contains(kind) ? kind! : v.Kind });
        return true;
    }

    private void Save(Voice v)
    {
        var o = new JsonObject
        {
            ["name"] = v.Name, ["kind"] = v.Kind, ["created"] = v.Created, ["seconds"] = v.Seconds,
            ["profile"] = JsonNode.Parse(v.Profile.ToJsonString()),
        };
        lock (_gate) File.WriteAllText(Path.Combine(Dir, v.Id, "voice.json"), o.ToJsonString(Json));
    }

    private static string? Clean(string? s)
    {
        s = (s ?? "").Trim();
        if (s.Length == 0) return null;
        return s.Length > 40 ? s[..40] : s;
    }

    /// <summary>a new sample: cleaned (silence cut, rumble out, even level), measured, kept</summary>
    public async Task<Voice> AddAsync(Stream audio, string fileName, string? name, string? kind, CancellationToken ct)
    {
        var ffmpeg = _tools.Ffmpeg ?? throw new InvalidOperationException("ffmpeg is not installed yet (see the status bar).");
        var py = _tools.Python ?? throw new InvalidOperationException("Python is not installed yet (see the status bar).");
        var id = Guid.NewGuid().ToString("N")[..12];
        var dir = Path.Combine(Dir, id);
        Directory.CreateDirectory(dir);
        var ok = false;
        try
        {
            var up = Path.Combine(dir, "upload" + SafeExt(fileName));
            await using (var fs = File.Create(up)) await audio.CopyToAsync(fs, ct);
            var wav = Path.Combine(dir, "sample.wav");
            var r = await _run.RunAsync(ffmpeg, new[]
            {
                "-y", "-hide_banner", "-loglevel", "error", "-i", up, "-vn", "-t", "120",
                "-af", "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.08," +
                       "areverse,silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.15,areverse," +
                       "highpass=f=70,loudnorm=I=-18:TP=-2:LRA=11",
                "-ac", "1", "-ar", "44100", "-c:a", "pcm_s16le", wav,
            }, dir, null, TimeSpan.FromMinutes(3), ct);
            File.Delete(up);
            if (r.ExitCode != 0 || !File.Exists(wav) || new FileInfo(wav).Length < 44100)
                throw new InvalidOperationException("The sample could not be read (or it was silent / shorter than a second).");
            await _run.RunAsync(ffmpeg, new[] { "-y", "-hide_banner", "-loglevel", "error", "-i", wav, "-c:a", "libmp3lame", "-b:a", "96k",
                Path.Combine(dir, "sample.mp3") }, dir, null, TimeSpan.FromMinutes(1), ct);
            var a = await _run.RunAsync(py, new[] { "-s", Script, "analyse", wav }, dir, null, TimeSpan.FromMinutes(2), ct, Env);
            var line = a.OutputTail.Split('\n').Select(l => l.Trim()).LastOrDefault(l => l.StartsWith("PROFILE ", StringComparison.Ordinal));
            if (a.ExitCode != 0 || line == null)
                throw new InvalidOperationException(VoiceError(a.OutputTail) ?? "The sample could not be measured.");
            var profile = JsonNode.Parse(line[8..])!.AsObject();
            var guess = (string?)profile["guessKind"] ?? "male";
            var v = new Voice(id, Clean(name) ?? Path.GetFileNameWithoutExtension(fileName), Kinds.Contains(kind) ? kind! : guess,
                DateTime.UtcNow, (double?)profile["seconds"] ?? 0, profile);
            Save(v);
            ok = true;
            return v;
        }
        finally
        {
            if (!ok) try { Directory.Delete(dir, true); } catch (IOException) { }
        }
    }

    private static string SafeExt(string name)
    {
        var e = Path.GetExtension(name ?? "").ToLowerInvariant();
        return e is ".wav" or ".mp3" or ".m4a" or ".ogg" or ".webm" or ".flac" or ".aac" or ".opus" or ".mp4" ? e : ".bin";
    }

    private static string? VoiceError(string tail) =>
        tail.Split('\n').Select(l => l.Trim()).LastOrDefault(l => l.StartsWith("VOICE-ERROR", StringComparison.Ordinal))?[12..];

    /// <summary>
    /// The sample for a kind of character: the same kind, else the same family (man / woman / child), else the
    /// first one (moved to the wanted kind).
    /// </summary>
    public Voice? Pick(string voiceType, string? preferId = null)
    {
        var all = List();
        if (all.Count == 0) return null;
        if (IsId(preferId) && all.FirstOrDefault(v => v.Id == preferId) is { } p) return p;
        string Family(string k) => k is "female" or "oldwoman" ? "w" : k is "boy" or "girl" ? "c" : "m";
        return all.FirstOrDefault(v => v.Kind == voiceType)
               ?? all.FirstOrDefault(v => Family(v.Kind) == Family(voiceType))
               ?? all.FirstOrDefault(v => Family(v.Kind) != "c" && Family(voiceType) == "c")
               ?? all[0];
    }

    /// <summary>a short fingerprint of the samples in use (so made voice lines are made again when they change)</summary>
    public string Fingerprint(string voiceType) => Pick(voiceType) is { } v ? v.Id + v.Kind : "none";

    /// <summary>new text spoken by the studio voice moved to a sample's speed, pitch and tone colour → MP3</summary>
    public async Task SpeakAsync(string text, string language, string voiceType, string outMp3, CancellationToken ct,
        int pitchAdj = 0, int rateAdj = 0, int volumeAdj = 0, string? sampleId = null, string? asType = null)
    {
        var v = Pick(voiceType, sampleId)
                ?? throw new InvalidOperationException("No voice sample yet – add one in the 🎙 My voices tab (or choose another voice engine).");
        var ffmpeg = _tools.Ffmpeg ?? throw new ToolMissingException("ffmpeg");
        var py = _tools.Python ?? throw new ToolMissingException("Python");
        var work = Path.GetDirectoryName(Path.GetFullPath(outMp3))!;
        var stem = Path.Combine(work, Path.GetFileNameWithoutExtension(outMp3));
        var prof = stem + ".profile.json";
        var txt = stem + ".vb.txt";
        var wav = stem + ".vb.wav";
        await File.WriteAllTextAsync(prof, v.Profile.ToJsonString(), ct);
        await File.WriteAllTextAsync(txt, text, new UTF8Encoding(false), ct);
        var lang = language.StartsWith("hi", StringComparison.Ordinal) ? "hi" : language.StartsWith("en", StringComparison.Ordinal) ? "en" : "bn";
        // the sample's own kind of voice when the character is that kind, else moved to the character's kind
        var target = asType ?? (voiceType == v.Kind ? "self" : Kinds.Contains(voiceType) ? voiceType : "self");
        var r = await _run.RunAsync(py, new[] { "-s", Script, "speak", wav, "--profile", prof, "--kind", v.Kind, "--as", target,
            "--lang", lang, "--file", txt, "--rate-adj", rateAdj.ToString(CultureInfo.InvariantCulture),
            "--pitch-adj", pitchAdj.ToString(CultureInfo.InvariantCulture), "--volume", Math.Clamp(100 + volumeAdj, 20, 200).ToString(CultureInfo.InvariantCulture) },
            work, null, TimeSpan.FromMinutes(3), ct, Env);
        var filter = Filter(r.OutputTail);
        if (r.ExitCode != 0 || filter == null || !File.Exists(wav))
            throw new InvalidOperationException("My voice could not speak a line: " + (VoiceError(r.OutputTail) ?? ToolRunner.LastLines(r.OutputTail, 2)));
        var c = await _run.RunAsync(ffmpeg, new[] { "-y", "-hide_banner", "-loglevel", "error", "-i", wav,
            "-af", filter + ",highpass=f=80,lowpass=f=7000,deesser=i=0.3,acompressor=threshold=-20dB:ratio=2:attack=8:release=120,loudnorm=I=-18:TP=-2",
            "-ar", "24000", "-ac", "1", "-c:a", "libmp3lame", "-b:a", "64k", outMp3 }, work, null, TimeSpan.FromMinutes(2), ct);
        foreach (var f in new[] { prof, txt, wav }) try { File.Delete(f); } catch (IOException) { }
        if (c.ExitCode != 0 || !File.Exists(outMp3))
            throw new InvalidOperationException("My voice could not be saved: " + ToolRunner.LastLines(c.OutputTail, 2));
    }

    /// <summary>
    /// A real recording turned into another kind of voice (man → girl, woman → old man …): pitch and formants are
    /// shifted, the length stays exactly the same (so the lip-sync fits). The recording's own kind is measured.
    /// Returns false (nothing written) when the recording already is that kind of voice.
    /// </summary>
    public async Task<bool> FitAsync(string inWav, string asType, string outWav, CancellationToken ct, int pitchAdj = 0)
    {
        if (!Kinds.Contains(asType)) return false;
        var ffmpeg = _tools.Ffmpeg ?? throw new ToolMissingException("ffmpeg");
        var py = _tools.Python ?? throw new ToolMissingException("Python");
        var work = Path.GetDirectoryName(Path.GetFullPath(outWav))!;
        var r = await _run.RunAsync(py, new[] { "-s", Script, "fit", inWav, "--as", asType, "--pitch-adj", pitchAdj.ToString(CultureInfo.InvariantCulture) },
            work, null, TimeSpan.FromMinutes(2), ct, Env);
        var filter = Filter(r.OutputTail);
        if (r.ExitCode != 0 || filter == null)
            throw new InvalidOperationException("The recording could not be changed: " + (VoiceError(r.OutputTail) ?? ToolRunner.LastLines(r.OutputTail, 2)));
        if (filter == "anull") return false;
        var c = await _run.RunAsync(ffmpeg, new[] { "-y", "-hide_banner", "-loglevel", "error", "-i", inWav, "-af", filter + ",loudnorm=I=-18:TP=-2",
            "-ac", "1", "-ar", "44100", "-c:a", "pcm_s16le", outWav }, work, null, TimeSpan.FromMinutes(2), ct);
        if (c.ExitCode != 0 || !File.Exists(outWav))
            throw new InvalidOperationException("The recording could not be changed: " + ToolRunner.LastLines(c.OutputTail, 2));
        return true;
    }

    private static string? Filter(string tail) =>
        tail.Split('\n').Select(l => l.Trim()).LastOrDefault(l => l.StartsWith("FILTER ", StringComparison.Ordinal))?[7..];
}
