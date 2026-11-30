using System.Text;
using System.Text.Json;
using AnimatedVideoStudio.Models;

namespace AnimatedVideoStudio.Services;

/// <summary>One spoken line for the lip-sync: its own audio file, the text the voice read, the language and where it
/// starts in the whole soundtrack.</summary>
public sealed record LipLine(string Wav, string Text, string Language, double Start);

/// <summary>
/// Mouth shapes for the dialogue (docs/ARCHITECTURE.md §7).
///  1. Text-driven, audio-timed lip-sync (LipSync/lipsync.py): the exact text of every line is turned into syllables
///     (Hindi Devanagari, Bengali and English rules) and visemes, timed on the line's own audio (speech spans,
///     faster-whisper word timestamps when available, m/b/p closures snapped to the loudness dips). The mouth rests
///     in every pause and exactly when a line ends.
///  2. Fallback: Rhubarb Lip Sync on the whole soundtrack ("phonetic" recognizer).
///  3. Last fallback (in the renderers): mouth movement from the voice loudness.
/// Both produce the same Rhubarb-style cue file (A–H, X), which the 2D and 3D renderers draw.
/// </summary>
public sealed class LipSyncService
{
    private readonly ToolRunner _run;
    private readonly ToolLocator _tools;
    private readonly StudioPaths _paths;

    public LipSyncService(ToolRunner run, ToolLocator tools, StudioPaths paths)
    {
        _run = run;
        _tools = tools;
        _paths = paths;
    }

    /// <summary>The lip-sync for a video: text-driven first, Rhubarb if that fails. Returns the cue file or null.</summary>
    public async Task<string?> AnalyzeAsync(IReadOnlyList<LipLine> lines, double totalSeconds, string fullWav, string workDir,
        VideoJob job, CancellationToken ct)
    {
        if (lines.Count > 0)
        {
            var textCues = await TryTextDrivenAsync(lines, totalSeconds, workDir, job, ct);
            if (textCues is not null) return textCues;
        }
        return await TryAnalyzeAsync(fullWav, workDir, job, ct);
    }

    /// <summary>Text-driven, audio-timed visemes (see the class comment). Null when Python / the script is missing or
    /// it fails.</summary>
    public async Task<string?> TryTextDrivenAsync(IReadOnlyList<LipLine> lines, double totalSeconds, string workDir,
        VideoJob job, CancellationToken ct)
    {
        var python = _tools.Python;
        if (python is null || !File.Exists(_paths.LipSyncScript)) return null;
        var manifest = Path.Combine(workDir, "lipsync_lines.json");
        var outJson = Path.Combine(workDir, "mouth_cues_text.json");
        await File.WriteAllTextAsync(manifest, JsonSerializer.Serialize(new
        {
            total = totalSeconds,
            lines = lines.Select(l => new { wav = l.Wav, text = l.Text, lang = l.Language, start = l.Start }),
        }), new UTF8Encoding(false), ct);
        var env = new Dictionary<string, string>
        {
            ["PYTHONPATH"] = _paths.PyLibDir, ["PYTHONNOUSERSITE"] = "1", ["PYTHONIOENCODING"] = "utf-8",
            ["STUDIO_WHISPER_DIR"] = _paths.WhisperModels, ["HF_HOME"] = _paths.WhisperModels, ["HF_HUB_OFFLINE"] = "1",
        };
        try
        {
            int done = 0;
            var r = await _run.RunAsync(python, new[] { "-s", _paths.LipSyncScript, manifest, outJson, "--no-whisper" }, workDir, line =>   // (no AI model: syllable rules + the voice's own loudness; also about 20× faster)
            {
                if (line.StartsWith("LIPSYNC ", StringComparison.Ordinal) && !line.StartsWith("LIPSYNC done", StringComparison.Ordinal))
                    job.Update(24, "Lip-sync: matching every syllable to the voice", $"{++done} of {lines.Count} line(s)");
            }, TimeSpan.FromMinutes(20), ct, env);
            if (r.ExitCode != 0 || !File.Exists(outJson))
            {
                job.AddLog("Text-driven lip-sync failed, trying Rhubarb: " + ToolRunner.LastLines(r.OutputTail, 3));
                return null;
            }
            job.AddLog("👄 " + Describe(outJson));
            return outJson;
        }
        catch (Exception ex) when (ex is not OperationCanceledException)
        {
            job.AddLog("Text-driven lip-sync could not run, trying Rhubarb: " + ex.Message);
            return null;
        }
    }

    /// <summary>A one-line summary of the lip-sync measurements for the job log.</summary>
    public static string Describe(string cueJson)
    {
        try
        {
            using var doc = JsonDocument.Parse(File.ReadAllText(cueJson));
            var s = doc.RootElement.GetProperty("report").GetProperty("summary");
            var methods = string.Join(", ", s.GetProperty("methods").EnumerateArray().Select(m => m.GetString()));
            var mbp = s.GetProperty("mbp_offset_ms");
            var late = s.GetProperty("mouth_open_after_speech_s").GetDouble();
            return $"Lip-sync from the text + voice timing ({methods}): {s.GetProperty("cues").GetInt32()} mouth shapes, " +
                   $"{s.GetProperty("cues_per_second").GetDouble():0.#} per second" +
                   (mbp.ValueKind == JsonValueKind.Number ? $", lips close on m/b/p within {mbp.GetDouble():0} ms of the sound" : "") +
                   (late > 0.02 ? $", mouth open {late:0.00} s after a line ends (should be 0)" : ", mouth closes when each line ends") + ".";
        }
        catch
        {
            return "Lip-sync from the text + voice timing.";
        }
    }

    /// <summary>Rhubarb on the whole soundtrack (fallback).</summary>
    public async Task<string?> TryAnalyzeAsync(string wavPath, string workDir, VideoJob job, CancellationToken ct)
    {
        var rhubarb = _tools.Rhubarb;
        if (rhubarb is null)
        {
            job.AddLog(_tools.RhubarbDisabled
                ? "Rhubarb is turned off – using volume-based mouth movement."
                : "Rhubarb is not installed – using volume-based mouth movement instead.");
            return null;
        }

        var outJson = Path.Combine(workDir, "mouth_cues.json");
        try
        {
            // Rhubarb needs its "res" folder, so it runs from its own folder
            var r = await _run.RunAsync(rhubarb,
                new[] { "-f", "json", "-r", "phonetic", "-o", outJson, wavPath },
                Path.GetDirectoryName(rhubarb), null, TimeSpan.FromMinutes(30), ct);

            if (r.ExitCode == 0 && File.Exists(outJson))
            {
                job.AddLog("Lip-sync mouth shapes created with Rhubarb.");
                return outJson;
            }
            job.AddLog("Rhubarb failed, using volume-based mouth movement: " + ToolRunner.LastLines(r.OutputTail, 3));
        }
        catch (Exception ex) when (ex is not OperationCanceledException)
        {
            job.AddLog("Rhubarb could not run, using volume-based mouth movement: " + ex.Message);
        }
        return null;
    }
}
