using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

public class VoiceTests
{
    [Fact]
    public void Azure_reads_the_same_voice_as_edge_and_escapes_the_text()
    {
        var ssml = TtsService.AzureSsml("Raju & Tuni <run>", "bn-IN", "girl", 0, 0, 0);
        Assert.Contains("bn-IN-TanishaaNeural", ssml);
        Assert.Contains("xml:lang=\"bn-IN\"", ssml);
        Assert.Contains("Raju &amp; Tuni &lt;run&gt;", ssml);
        Assert.Contains("pitch=\"+24Hz\"", ssml);   // (a girl's voice gets most of its sound from Prosody.SweetFilter)
    }

    [Fact]
    public void Every_voice_engine_says_what_it_may_be_used_for()
    {
        foreach (var e in new[] { "studio", "myvoice", "edge", "azure", "google" })
            Assert.Contains(TtsService.Engines, x => x.Engine == e && x.Licence.Length > 20);
        // the free Edge voices are not marked as safe for monetised videos
        Assert.False(TtsService.Engines.Single(x => x.Engine == "edge").SafeForMonetised);
    }

    [Theory]
    [InlineData("0123456789ab", true)]
    [InlineData("../../etc/pa", false)]
    [InlineData("0123456789AB", false)]
    [InlineData("", false)]
    public void Voice_ids_cannot_point_outside_the_voices_folder(string id, bool ok) =>
        Assert.Equal(ok, VoiceBankService.IsId(id));

    [Fact]
    public void The_studio_voice_is_softened_with_plain_filters_only() =>
        Assert.DoesNotContain("arnndn", TtsService.StudioVoiceFilter);   // no neural-network denoiser
}
