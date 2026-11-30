using System.Text.RegularExpressions;
using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>🎚 sound presets and 📤 Deliver profiles: every value they set is a real control of both ✨ Improve forms
/// (and of the Editing Studio's engine), the profiles the spec asks for are there, and no size enlarges a video.</summary>
public sealed class DeliverTests
{
    private static string Root([System.Runtime.CompilerServices.CallerFilePath] string src = "")
    {
        var dir = new DirectoryInfo(Path.GetDirectoryName(src)!);
        while (dir is not null && !File.Exists(Path.Combine(dir.FullName, "wwwroot", "index.html"))) dir = dir.Parent;
        return dir!.FullName;
    }

    /// <summary>the control names inside one form of the page</summary>
    private static HashSet<string> FormFields(string id)
    {
        var html = File.ReadAllText(Path.Combine(Root(), "wwwroot", "index.html"));
        int a = html.IndexOf($"id=\"{id}\"", StringComparison.Ordinal);
        Assert.True(a > 0, id);
        int b = html.IndexOf("</form>", a, StringComparison.Ordinal);
        return Regex.Matches(html[a..b], "name=\"(\\w+)\"").Select(m => m.Groups[1].Value).ToHashSet();
    }

    [Theory]
    [InlineData("rvForm")]
    [InlineData("enhForm")]
    public void Every_preset_and_profile_value_is_a_control_of_the_form(string form)
    {
        var fields = FormFields(form);
        foreach (var p in DeliverCatalog.AudioPresets)
            foreach (var k in p.V.Keys)
            {
                Assert.Contains(k, fields);
                Assert.Contains(k, DeliverCatalog.SoundFields);
            }
        foreach (var p in DeliverCatalog.Profiles)
            foreach (var k in p.V.Keys)
                Assert.Contains(k, fields);
        foreach (var k in new[] { "profile", "audioPreset", "codec", "compressor", "limiter", "rumble", "deEss" })
            Assert.Contains(k, fields);
        // the size / codec values the profiles use are options of the form's selects
        var html = File.ReadAllText(Path.Combine(Root(), "wwwroot", "index.html"));
        foreach (var p in DeliverCatalog.Profiles)
        {
            Assert.Contains($"value=\"{p.V["size"]}\"", html);
            Assert.Contains($"value=\"{p.V["codec"]}\"", html);
        }
    }

    [Fact]
    public void The_spec_profiles_are_there_and_none_enlarges()
    {
        var names = DeliverCatalog.Profiles.Select(p => p.Name).ToList();
        foreach (var n in new[] { "YouTube 1080p", "YouTube 1440p", "YouTube 4K", "Shorts / Reels / TikTok", "Instagram square", "WhatsApp / small file",
                     "TV broadcast (25 fps)", "Editing master – ProRes 422 HQ", "Editing master – DNxHR HQ" })
            Assert.Contains(n, names);
        Assert.Contains(DeliverCatalog.Profiles, p => (string)p.V["codec"] == "prores" && p.Studio.Codec == "prores");
        Assert.Equal(-23, DeliverCatalog.Profiles.Single(p => p.Id == "broadcast").Studio.Loudness);
        // the size filters only ever shrink: min(…) of the video's own size everywhere
        Assert.Contains("min(iw,1080)", EnhanceService.Fit(1080, 1920));
        Assert.Contains("min(ih,1920)", EnhanceService.Fit(1080, 1920));
        Assert.Contains("min(iw,1080)", EnhanceService.Fill(9, 16, 1080));
        var src = File.ReadAllText(Path.Combine(Root(), "Services", "EnhanceService.cs"));
        Assert.DoesNotContain("scale=-2:2160:", src);
        Assert.DoesNotContain("scale=-2:1920,", src);
        Assert.Contains("min(ih,{h})", src);
    }

    [Fact]
    public void Clip_sound_presets_use_the_engine_settings()
    {
        var engine = File.ReadAllText(Path.Combine(Root(), "Renderer2D", "studio_engine.py"));
        foreach (var p in DeliverCatalog.ClipAudioPresets)
            foreach (var k in p.Audio.Keys)
                Assert.Matches($"(au\\.get\\(\"{k}\"\\)|num\\(au, \"{k}\"|au\\.get\\(\"{k}\"\\) or)", engine);
    }

    [Fact]
    public void Copies_of_every_file_type_are_numbered_together()
    {
        var dir = Path.Combine(Path.GetTempPath(), "avs-copies-" + Guid.NewGuid().ToString("N")[..6]);
        Directory.CreateDirectory(dir);
        try
        {
            Assert.Equal(1, EnhanceService.NextCopyNumber(dir, "job"));
            File.WriteAllText(Path.Combine(dir, "job.v1.mp4"), "");
            File.WriteAllText(Path.Combine(dir, "job.v2.mov"), "");
            Assert.Equal(3, EnhanceService.NextCopyNumber(dir, "job"));
            Assert.EndsWith("job.v2.mov", EnhanceService.CopyFile(dir, "job", 2));
            Assert.Null(EnhanceService.CopyFile(dir, "job", 3));
        }
        finally
        {
            Directory.Delete(dir, true);
        }
    }
}
