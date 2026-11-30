using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>✋ The hand sign a spoken line is said with (Services/HandSigns.cs).</summary>
public class HandSignsTests
{
    [Theory]
    [InlineData("চুপ! কেউ শুনে ফেলবে।", "quiet")]
    [InlineData("থামো, আর এক পা-ও এগিও না!", "stop")]
    [InlineData("এদিকে এসো খোকা।", "come")]
    [InlineData("শাবাশ! খুব ভালো করেছ।", "thumb")]
    [InlineData("আমাকে তিনটে আম দাও।", "three")]
    [InlineData("দুজন লোক এসেছিল।", "two")]
    [InlineData("পাঁচ টাকা লাগবে।", "five")]
    [InlineData("Stop! Do not go there.", "stop")]
    [InlineData("I will give you three days.", "three")]
    [InlineData("चुप रहो!", "quiet")]
    [InlineData("शाबाश बेटा!", "thumb")]
    public void The_words_choose_the_sign(string line, string sign) => Assert.Equal(sign, HandSigns.Of(line));

    [Theory]
    [InlineData("তিনি বাড়ি ফিরে এলেন।")]            // "তিনি" (he) is not "তিন" (three)
    [InlineData("চারদিকে অন্ধকার।")]                  // "all around" is not "four"
    [InlineData("একদিন এক রাজা ছিলেন।")]              // "a king" shows no finger
    [InlineData("রামু বাড়ি গেল।")]
    [InlineData("मुझे पानी दो।")]                      // "दो" = give
    public void Ordinary_words_show_no_sign(string line) => Assert.Equal("", HandSigns.Of(line));

    [Fact]
    public void The_first_sign_in_the_line_wins() => Assert.Equal("stop", HandSigns.Of("থামো! তিনটে কথা শোনো।"));
}
