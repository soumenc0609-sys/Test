using AnimatedVideoStudio.Models;
using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>The settings measured on the reference videos (2026-11-23): frame rate and drawing rate per type, the
/// warning card / ending of the night stories, the logo corner, and the subtitles moved by the warning card.</summary>
public sealed class ReferenceMatchTests
{
    [Theory]
    [InlineData("bangla2d", 30)]
    [InlineData("folktale2d", 25)]
    [InlineData("comic2d", 25)]
    [InlineData("toon", 24)]
    public void FrameRateFollowsTheReference(string style, int fps) => Assert.Equal(fps, Catalog.ReferenceFps(style));

    [Fact]
    public void ComicIsDrawnOnTwos()
    {
        Assert.Equal("twos", Catalog.ReferenceStep("comic2d"));
        Assert.Equal("ones", Catalog.ReferenceStep("bangla2d"));
        Assert.Equal("ones", Catalog.ReferenceStep("folktale2d"));
    }

    [Fact]
    public void LogoCornerFollowsTheReference()
    {
        Assert.Equal("top-left", ChannelBrand.CornerFor("auto", "bangla2d"));
        Assert.Equal("top-right", ChannelBrand.CornerFor("auto", "folktale2d"));
        Assert.Equal("bottom-right", ChannelBrand.CornerFor("bottom-right", "bangla2d"));
    }

    [Fact]
    public void BookendsOnlyForScaryStoriesOnAuto()
    {
        var ghost = new VideoRequest { Script = "At midnight a ghost walked out of the old haunted house and the men screamed in fear of the spirit." };
        var comic = new VideoRequest { Script = "The king laughed at the clever jester in the royal court and gave him a gold coin." };
        var (gi, go) = VideoPipeline.WantsBookends(ghost);
        var (ci, co) = VideoPipeline.WantsBookends(comic);
        Assert.True(gi && go);
        Assert.False(ci || co);
        Assert.True(VideoPipeline.WantsBookends(new VideoRequest { Script = comic.Script, Disclaimer = "on", Outro = "off" }) is (true, false));
    }

    [Fact]
    public void BookendTextsInTheVideosLanguage()
    {
        Assert.Contains("সতর্কীকরণ", VideoPipeline.BookendTexts("bn-IN").Title);
        Assert.Contains("चेतावनी", VideoPipeline.BookendTexts("hi-IN").Title);
        Assert.Contains("warning", VideoPipeline.BookendTexts("en-IN").Title, StringComparison.OrdinalIgnoreCase);
    }

    [Fact]
    public void SubtitlesMoveWithTheWarningCard()
    {
        var dir = Path.Combine(Path.GetTempPath(), "avs_srt_" + Guid.NewGuid().ToString("N")[..8]);
        Directory.CreateDirectory(dir);
        try
        {
            var a = Path.Combine(dir, "a.srt");
            var b = Path.Combine(dir, "b.srt");
            File.WriteAllText(a, "1\n00:00:01,500 --> 00:00:03,250\nহ্যালো\n\n2\n00:59:58,000 --> 01:00:01,000\nx\n");
            VideoPipeline.ShiftSrt(a, b, 6.0);
            var moved = File.ReadAllText(b);
            Assert.Contains("00:00:07,500 --> 00:00:09,250", moved);
            Assert.Contains("01:00:04,000 --> 01:00:07,000", moved);
            Assert.Contains("হ্যালো", moved);
            VideoPipeline.ShiftSrt(b, a, -6.0);
            Assert.Contains("00:00:01,500 --> 00:00:03,250", File.ReadAllText(a));
        }
        finally { Directory.Delete(dir, true); }
    }
}
