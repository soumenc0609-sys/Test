using AnimatedVideoStudio.Models;
using AnimatedVideoStudio.Services;
using Microsoft.AspNetCore.Hosting;
using Microsoft.Extensions.FileProviders;
using Microsoft.Extensions.Logging.Abstractions;
using Microsoft.Extensions.Options;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>Phase 5 extras: 🎭 feeling in the voices, ⏺ your own voice per line, head nods on stressed syllables.</summary>
public sealed class ProsodyTests
{
    [Theory]
    [InlineData("sad", "sad")]
    [InlineData("Whisper", "whisper")]
    [InlineData("दुखी", "sad")]
    [InlineData("ফিসফিস", "whisper")]
    [InlineData("गुस्सा", "angry")]
    [InlineData("wave", null)]
    [InlineData("", null)]
    public void Tone_words_in_three_languages(string word, string? tone) => Assert.Equal(tone, Prosody.ToneOf(word));

    [Fact]
    public void Feelings_change_speed_pitch_and_loudness_the_right_way()
    {
        var sad = Prosody.Emotion("sad");
        Assert.True(sad.Rate < 0 && sad.Pitch < 0 && sad.Volume < 0);
        var whisper = Prosody.Emotion("whisper");
        Assert.True(whisper.Volume <= -40);
        var shout = Prosody.Emotion("shout");
        Assert.True(shout.Volume >= 25 && shout.Pitch > 0);
        Assert.Equal((0, 0, 0), Prosody.Emotion(""));
        Assert.Equal((0, 0, 0), Prosody.Emotion("unknown"));
        Assert.Equal("sad", Prosody.ToneFromAction("cry"));
        Assert.Equal("angry", Prosody.ToneFromAction("angry"));
        Assert.Null(Prosody.ToneFromAction("walk"));
    }

    [Fact]
    public void A_recording_marker_is_taken_out_of_the_text()
    {
        var (text, rec) = Prosody.TakeRecording("Hello there!  {rec:0123456789abcdef}");
        Assert.Equal(("Hello there!", "0123456789abcdef"), (text, rec));
        Assert.Equal(("Plain line", (string?)null), Prosody.TakeRecording("Plain line"));
        Assert.Null(Prosody.TakeRecording("Bad {rec:../../x}").Recording);       // only a real id
        Assert.False(Prosody.IsRecordingId("../etc"));
    }

    /// <summary>a mono 16-bit voice: quiet speech with loud syllables at the given seconds</summary>
    private static WavUtil.Pcm Voice(double seconds, params double[] loudAt)
    {
        const int rate = 44100;
        int n = (int)(seconds * rate);
        var data = new byte[n * 2];
        for (int i = 0; i < n; i++)
        {
            double t = i / (double)rate;
            double amp = 2500;                                         // ordinary speaking level
            foreach (var p in loudAt) amp += 7000 * Math.Exp(-Math.Pow((t - p) / 0.05, 2));   // stressed syllable
            if (t < 0.1 || t > seconds - 0.1) amp = 0;                 // silence at the ends
            var v = (short)(amp * Math.Sin(2 * Math.PI * 180 * t));
            data[i * 2] = (byte)(v & 0xff);
            data[i * 2 + 1] = (byte)((v >> 8) & 0xff);
        }
        return new WavUtil.Pcm(rate, 1, 16, data);
    }

    [Fact]
    public void Nods_land_on_the_stressed_syllables()
    {
        var nods = Prosody.NodTimes(Voice(4.0, 0.8, 2.2, 3.3));
        Assert.Equal(3, nods.Count);
        Assert.InRange(nods[0], 0.7, 0.9);
        Assert.InRange(nods[1], 2.1, 2.3);
        Assert.InRange(nods[2], 3.2, 3.4);
        Assert.Empty(Prosody.NodTimes(Voice(3.0)));                   // flat speech: no nods
        // two stresses close together: one nod (at least 0.9 s apart)
        Assert.Single(Prosody.NodTimes(Voice(2.0, 0.8, 1.2)));
        // a short line: at most one
        Assert.True(Prosody.NodTimes(Voice(1.2, 0.4, 0.9)).Count <= 1);
    }

    private static StoryPlan Plan(string script)
    {
        var dir = Path.Combine(Path.GetTempPath(), "avs-pros-" + Guid.NewGuid().ToString("N")[..8]);
        var opts = Options.Create(new StudioOptions { WorkFolder = Path.Combine(dir, "w"), OutputFolder = Path.Combine(dir, "v") });
        var store = new CharacterStore(new StudioPaths(opts, new TestEnv(dir)), NullLogger<CharacterStore>.Instance);
        return ScenePlanner.Plan(new VideoRequest { Script = script }, store);
    }

    [Fact]
    public void Scripts_carry_feeling_movement_and_recording_per_line()
    {
        var p = Plan("[cast=Raju, Tuni]\nRaju (wave, whisper): Come here, quietly. {rec:0123456789abcdef}\n" +
                     "Tuni (sad): I lost my doll.\nRaju: Haha, look at that!\nNarrator (calm): And so the day ended.");
        var l = p.Scenes[0].Lines;
        Assert.Equal(("whisper", "wave", "0123456789abcdef", "Come here, quietly."), (l[0].Tone, l[0].Action, l[0].Recording, l[0].Text));
        Assert.Equal("sad", l[1].Tone);
        Assert.Equal("cry", l[1].Action);                           // a sad line is also played as crying
        Assert.Equal(("laugh", "happy"), (l[2].Action, l[2].Tone)); // laughter in the words → laughing, sounds happy
        Assert.Equal(("calm", (string?)null), (l[3].Tone, l[3].Recording));
    }

    private sealed class TestEnv : IWebHostEnvironment
    {
        public TestEnv(string root)
        {
            ContentRootPath = WebRootPath = root;
            ContentRootFileProvider = WebRootFileProvider = new NullFileProvider();
        }

        public string ApplicationName { get; set; } = "tests";
        public IFileProvider ContentRootFileProvider { get; set; }
        public string ContentRootPath { get; set; }
        public string EnvironmentName { get; set; } = "Development";
        public string WebRootPath { get; set; }
        public IFileProvider WebRootFileProvider { get; set; }
    }
}
