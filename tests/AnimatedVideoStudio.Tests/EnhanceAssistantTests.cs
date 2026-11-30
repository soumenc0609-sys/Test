using System.Diagnostics;
using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>🩺 The video enhancement assistant: the rules, merging the chosen fixes, and the per-scene corrections
/// really changing only their own time span (real ffmpeg).</summary>
public sealed class EnhanceAssistantTests
{
    private static AssistScene Scene(int i, double a, double b, string place, string time, double bright, double contrast = 0.15,
        double warmth = 0.02, double sharp = 0.03, double detail = 0.06, Dictionary<string, double>? layers = null, int cast = 2) =>
        new(i, a, b, place, time, cast, new Dictionary<string, double>
        {
            ["brightness"] = bright, ["contrast"] = contrast, ["warmth"] = warmth, ["sharpness"] = sharp, ["detail"] = detail,
            ["startBrightness"] = bright, ["endBrightness"] = bright,
        }, layers);

    private static readonly Dictionary<string, double?> QuietAudio = new() { ["lufs"] = -14.2, ["truePeak"] = -1.6 };

    [Fact]
    public void Darkness_is_judged_by_the_time_of_day()
    {
        var f = EnhanceAssistant.Rules(new()
        {
            Scene(0, 0, 5, "village", "day", 0.22),     // a day scene at 0.22: too dark
            Scene(1, 5, 10, "forest", "night", 0.16),   // a night scene at 0.16: fine (dark on purpose)
            Scene(2, 10, 15, "forest", "night", 0.06),  // … but 0.06 is too dark even for night
        }, QuietAudio, 1080, false, true, "bangla2d", false);
        var dark = f.Where(x => x.Kind == "dark").ToList();
        Assert.Equal(new[] { 0, 2 }, dark.SelectMany(x => x.Scenes).OrderBy(x => x).ToArray());
        var fix = dark[0].Fix!.SceneFixes.Single();
        Assert.Equal((0, 5), (fix.Start, fix.End));                    // only that scene
        Assert.True(fix.Brightness > 0 && fix.Gamma > 1);
        Assert.Equal("color-wheels", dark[0].GuideId);
        Assert.Equal(2.5, dark[0].PreviewAt);
    }

    [Fact]
    public void Characters_against_the_place_from_the_layers()
    {
        var darkChars = new Dictionary<string, double> { ["coverage"] = 0.1, ["charBrightness"] = 0.15, ["ringBrightness"] = 0.2, ["contrast"] = 0.05, ["charWarmth"] = 0.05, ["ringWarmth"] = 0.0 };
        var blend = new Dictionary<string, double> { ["coverage"] = 0.1, ["charBrightness"] = 0.45, ["ringBrightness"] = 0.43, ["contrast"] = 0.02, ["charWarmth"] = 0.05, ["ringWarmth"] = 0.04 };
        var pasted = new Dictionary<string, double> { ["coverage"] = 0.1, ["charBrightness"] = 0.6, ["ringBrightness"] = 0.15, ["contrast"] = 0.45, ["charWarmth"] = 0.2, ["ringWarmth"] = -0.05 };
        var fine = new Dictionary<string, double> { ["coverage"] = 0.1, ["charBrightness"] = 0.5, ["ringBrightness"] = 0.3, ["contrast"] = 0.2, ["charWarmth"] = 0.06, ["ringWarmth"] = 0.03 };
        var f = EnhanceAssistant.Rules(new()
        {
            Scene(0, 0, 4, "room", "night", 0.2, layers: darkChars),
            Scene(1, 4, 8, "village", "day", 0.45, layers: blend),
            Scene(2, 8, 12, "forest", "night", 0.2, layers: pasted),
            Scene(3, 12, 16, "field", "day", 0.45, layers: fine),
        }, QuietAudio, 1080, false, true, "bangla2d", true);
        Assert.Contains(f, x => x.Kind == "characters-dark" && x.Scenes.SequenceEqual(new[] { 0 }) && x.Severity == "problem");
        Assert.Contains(f, x => x.Kind == "characters-blend" && x.Scenes.SequenceEqual(new[] { 1 }));
        Assert.Contains(f, x => x.Kind == "lighting-mismatch" && x.Scenes.SequenceEqual(new[] { 2 }) && x.Fix is null);  // Resolve only – said so
        Assert.DoesNotContain(f, x => x.Scenes.Contains(3) && x.Kind.StartsWith("characters"));
    }

    [Fact]
    public void Scenes_at_the_same_place_are_matched_and_hard_jumps_get_a_dip()
    {
        var f = EnhanceAssistant.Rules(new()
        {
            Scene(0, 0, 5, "village", "day", 0.50, warmth: 0.03),
            Scene(1, 5, 10, "village", "day", 0.36, warmth: 0.10),   // the same place and time, darker and warmer
            Scene(2, 10, 15, "village", "day", 0.49, warmth: 0.03),
            Scene(3, 15, 20, "forest", "night", 0.13),                // 0.49 → 0.13: a hard jump
        }, QuietAudio, 1080, false, true, "bangla2d", false);
        var match = f.Single(x => x.Kind == "inconsistent");
        var sf = match.Fix!.SceneFixes.Single();
        Assert.Equal(5, sf.Start);
        Assert.True(sf.Brightness > 0.05 && sf.Warmth < 0, $"{sf.Brightness} {sf.Warmth}");   // brighter, cooler towards the others
        var jump = f.Single(x => x.Kind == "abrupt-transition");
        Assert.Equal(new[] { 2, 3 }, jump.Scenes);
        Assert.Equal(15, jump.Fix!.DipAt.Single());
    }

    [Fact]
    public void Sound_rules_loudness_peaks_and_music_over_voices()
    {
        var day = new List<AssistScene> { Scene(0, 0, 5, "village", "day", 0.5) };
        Assert.Contains(EnhanceAssistant.Rules(day, new() { ["lufs"] = -9.5, ["truePeak"] = -0.2 }, 1080, false, true, "bangla2d", false),
            x => x.Kind == "loudness" && x.Fix!.Loudness);
        Assert.Contains(EnhanceAssistant.Rules(day, new() { ["lufs"] = -14, ["truePeak"] = -0.1 }, 1080, false, true, "bangla2d", false), x => x.Kind == "peak");
        var music = EnhanceAssistant.Rules(day, new() { ["lufs"] = -14, ["truePeak"] = -2, ["speechDb"] = -20, ["gapLoudDb"] = -23 }, 1080, true, true, "bangla2d", false)
            .Single(x => x.Kind == "music-covers-dialogue");
        Assert.Equal(-9, music.Fix!.MusicGain);                        // to ~12 dB under the voices: −20 − 12 − (−23)
        var louder = EnhanceAssistant.Rules(day, new() { ["lufs"] = -14, ["truePeak"] = -2, ["speechDb"] = -20, ["gapLoudDb"] = -13.6 }, 1080, true, true, "bangla2d", false)
            .Single(x => x.Kind == "music-covers-dialogue");
        Assert.Equal(-18, louder.Fix!.MusicGain);                       // (at most 18 dB)
        Assert.Contains("louder than", louder.Title);
        // no editing package (no separate music track): only clearer voices, and it says so
        var noStems = EnhanceAssistant.Rules(day, new() { ["lufs"] = -14, ["truePeak"] = -2, ["speechDb"] = -20, ["gapLoudDb"] = -23 }, 1080, true, false, "bangla2d", false)
            .Single(x => x.Kind == "music-covers-dialogue");
        Assert.Equal(0, noStems.Fix!.MusicGain);
        Assert.Contains("editing package", noStems.FixHere);
        // music well under the voices: nothing
        Assert.DoesNotContain(EnhanceAssistant.Rules(day, new() { ["lufs"] = -14, ["truePeak"] = -2, ["speechDb"] = -20, ["gapLoudDb"] = -34 }, 1080, true, true, "bangla2d", false),
            x => x.Kind == "music-covers-dialogue");
    }

    [Fact]
    public void A_good_video_gets_no_problems()
    {
        var f = EnhanceAssistant.Rules(new()
        {
            Scene(0, 0, 5, "village", "day", 0.48), Scene(1, 5, 10, "field", "day", 0.5), Scene(2, 10, 15, "village", "day", 0.47),
        }, QuietAudio, 1080, true, true, "bangla2d", false);
        Assert.DoesNotContain(f, x => x.Severity == "problem");
    }

    [Fact]
    public void Chosen_fixes_merge_into_one_copy()
    {
        var f = EnhanceAssistant.Rules(new()
        {
            Scene(0, 0, 5, "village", "day", 0.2), Scene(1, 5, 10, "haunted", "spooky", 0.14), Scene(2, 10, 15, "field", "day", 0.5, sharp: 0.005, detail: 0.01),
        }, new() { ["lufs"] = -9 }, 480, false, true, "bangla2d", false);
        var o = EnhanceAssistant.Merge(f);
        Assert.Contains(o.SceneFixes!, s => s.Lut == "AVS - Haunted atmosphere" && s.Start == 5);
        Assert.Contains(o.SceneFixes!, s => s.Start == 0 && s.Brightness > 0);
        Assert.Equal(0.6, o.Sharpen);
        Assert.Equal("youtube", o.Loudness);
        Assert.StartsWith("🩺", o.Note);
        Assert.Contains(f, x => x.Kind == "resolution" && x.Fix is null);   // 480p: said, not "fixed"
    }

    [Fact]
    public void Scene_filters_are_clamped_and_switched_on_only_for_their_time()
    {
        var o = new EnhanceOptions
        {
            SceneFixes = new() { new SceneFix { Start = 1, End = 2, Brightness = 5, Contrast = 9, Warmth = 500, Lut = "AVS - Moonlight" } },
            DipAt = new() { 3 },
        };
        var parts = EnhanceService.SceneFilters(o, (i, lut) => "scene1.cube");
        Assert.Contains(parts, p => p.StartsWith("eq=brightness=0.3:contrast=1.5") && p.EndsWith("enable='between(t,1,2)'"));
        Assert.Contains(parts, p => p.StartsWith("colorbalance=rm=0.25"));
        Assert.Contains(parts, p => p == "lut3d=file=scene1.cube:enable='between(t,1,2)'");
        Assert.Contains(parts, p => p.StartsWith("fade=t=out:st=2.6:d=0.4"));
    }

    private static string? Ffmpeg() => File.Exists(@"C:\Tools\ffmpeg\bin\ffmpeg.exe") ? @"C:\Tools\ffmpeg\bin\ffmpeg.exe" : null;

    /// <summary>mean brightness (0..255) of the frame at second t of a 4 s grey test video after the filters</summary>
    private static double MeanAt(string ffmpeg, string filters, double t)
    {
        var psi = new ProcessStartInfo(ffmpeg) { RedirectStandardOutput = true, RedirectStandardError = true, UseShellExecute = false };
        foreach (var a in new[] { "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=0x606060:s=64x36:r=25:d=4",
                     "-vf", filters + $",trim=start={t.ToString(System.Globalization.CultureInfo.InvariantCulture)}", "-frames:v", "1",
                     "-f", "rawvideo", "-pix_fmt", "gray", "-" })
            psi.ArgumentList.Add(a);
        using var p = Process.Start(psi)!;
        var e = p.StandardError.ReadToEndAsync();
        using var ms = new MemoryStream();
        p.StandardOutput.BaseStream.CopyTo(ms);
        p.WaitForExit(30_000);
        Assert.True(p.ExitCode == 0, e.Result);
        return ms.ToArray().Average(b => (double)b);
    }

    [Fact]
    public void A_scene_correction_changes_only_its_own_seconds()
    {
        var ffmpeg = Ffmpeg();
        if (ffmpeg is null) return;
        var o = new EnhanceOptions { SceneFixes = new() { new SceneFix { Start = 1, End = 2, Brightness = 0.2 } }, DipAt = new() { 3 } };
        var filters = string.Join(",", EnhanceService.SceneFilters(o, (_, _) => "x.cube"));
        double before = MeanAt(ffmpeg, filters, 0.5), during = MeanAt(ffmpeg, filters, 1.5), after = MeanAt(ffmpeg, filters, 2.4);
        double dip = MeanAt(ffmpeg, filters, 2.98), back = MeanAt(ffmpeg, filters, 3.6);
        Assert.InRange(during - before, 30, 80);               // brighter only inside 1–2 s
        Assert.InRange(Math.Abs(after - before), 0, 2);
        Assert.True(dip < before * 0.3, $"dip {dip}");          // nearly black at the change
        Assert.InRange(Math.Abs(back - before), 0, 2);          // and back after it
    }
}
