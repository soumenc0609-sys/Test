using AnimatedVideoStudio.Models;
using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>🗣 No word of the story is lost: a sentence with a colon is not a speaker's name, the text sent to the voice
/// service is clean, a line the service refuses is spoken in parts, and the subtitles follow the spoken words.</summary>
public sealed class NoLostWordsTests
{
    [Theory]
    [InlineData("রামু", "রামু")]
    [InlineData("রামু বলল", "রামু")]
    [InlineData("হরিদাস বললেন", "হরিদাস")]
    [InlineData("राजू ने कहा", "राजू")]
    [InlineData("Ramu said", "Ramu")]
    [InlineData("Narrator", "Narrator")]
    [InlineData("Old man", "Old man")]
    [InlineData("Ox 2", "Ox 2")]
    public void A_name_before_the_colon_is_the_speaker(string before, string expected) =>
        Assert.Equal(expected, ScenePlanner.SpeakerName(before));

    [Theory]
    [InlineData("তারপর সে বলল")]
    [InlineData("সেদিন রাতে হরিদাস বলল")]
    [InlineData("फिर उसने कहा")]
    [InlineData("Then she said")]
    public void A_sentence_before_the_colon_is_not_a_speaker(string before) =>
        Assert.Null(ScenePlanner.SpeakerName(before));

    [Fact]
    public void Text_for_the_voice_is_cleaned()
    {
        // zero-width space, BOM and emoji go; the zero-width non-joiner (used in Bengali spelling) stays
        var t = TtsService.CleanForSpeech("আমি\u200B বাড়ি 😀 ✨\uFEFF যা র\u200C্যাব");
        Assert.Equal("আমি বাড়ি যা র\u200C্যাব".Normalize(), t);
        // য় typed as one letter or as য + ় is the same text for the voice
        Assert.Equal(TtsService.CleanForSpeech("যায়\u09DF"), TtsService.CleanForSpeech("যায়\u09AF\u09BC"));
    }

    [Fact]
    public void A_refused_line_is_cut_into_sentences_then_clauses()
    {
        Assert.Equal(new[] { "সে বাড়ি গেল।", "মা ডাকল!", "কেউ নেই?" }, TtsService.SpeechParts("সে বাড়ি গেল। মা ডাকল! কেউ নেই?"));
        Assert.Equal(new[] { "সে বাড়ি গেল,", "তারপর ঘুমিয়ে পড়ল।" }, TtsService.SpeechParts("সে বাড়ি গেল, তারপর ঘুমিয়ে পড়ল।"));
        Assert.Single(TtsService.SpeechParts("চলো"));
    }

    [Fact]
    public void Subtitles_start_when_the_sentence_is_spoken_and_keep_every_word()
    {
        const string text = "সে বাড়ি গেল। তারপর মা ডাকল।";
        int second = text.IndexOf("তারপর", StringComparison.Ordinal);
        var line = new Line
        {
            Text = text, Start = 10, End = 14,
            // the second sentence is spoken late (a long pause after the first)
            Words = new List<WordTime> { new(0, 10.0), new(text.IndexOf("বাড়ি", StringComparison.Ordinal), 10.4), new(second, 12.9) },
        };
        var cues = VideoPipeline.SubtitleCues(line);
        Assert.Equal(2, cues.Count);
        Assert.Equal(10.0, cues[0].Start, 3);
        Assert.Equal(12.9, cues[1].Start, 3);
        Assert.Equal(14.0, cues[1].End, 3);
        Assert.Equal(text.Replace(" ", ""), string.Concat(cues.Select(c => c.Text)).Replace(" ", ""));
    }

    [Fact]
    public void Subtitles_without_word_times_keep_every_word()
    {
        const string text = "এক. দুই. তিন. চার... পাঁচ!";
        var cues = VideoPipeline.SubtitleCues(new Line { Text = text, Start = 0, End = 0.3 });
        Assert.Equal(text.Replace(" ", ""), string.Concat(cues.Select(c => c.Text)).Replace(" ", ""));
        Assert.All(cues, c => Assert.True(c.End > c.Start));
    }
}
