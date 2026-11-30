using AnimatedVideoStudio.Models;
using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

public class SoundTests
{
    private static Scene S(string time, string bg = "village", string action = "", string tone = "") => new()
    {
        Time = time, Background = bg,
        Cast = { new CastMember { Id = "raju", Action = action } },
        Lines = { new Line { Text = "…", Tone = tone, Start = 0, End = 1 } },
    };

    [Theory]
    [InlineData("day", "village", "", "", "day")]
    [InlineData("night", "village", "", "", "night")]
    [InlineData("evening", "forest", "", "", "evening")]
    [InlineData("day", "village", "fight", "", "tense")]
    [InlineData("night", "haunted", "", "", "tense")]
    [InlineData("day", "village", "", "angry", "tense")]
    [InlineData("day", "village", "cry", "", "sad")]
    [InlineData("day", "village", "", "happy", "happy")]
    public void The_background_score_follows_the_mood_of_the_scene(string time, string bg, string action, string tone, string mood) =>
        Assert.Equal(mood, VideoPipeline.SceneMood(S(time, bg, action, tone)));

    [Theory]
    [InlineData("step")]
    [InlineData("step_in")]
    [InlineData("run_step")]
    [InlineData("land")]
    [InlineData("body")]
    [InlineData("sit")]
    [InlineData("hit")]
    [InlineData("clap")]
    [InlineData("swish")]
    public void Natural_sound_effects_are_made_and_stay_soft(string kind)
    {
        var s = SfxService.Make(kind, 24000, 3);
        Assert.NotEmpty(s);
        Assert.True(s.Max(Math.Abs) is > 0.01f and < 0.9f, $"{kind} peak {s.Max(Math.Abs)}");
        Assert.True(s.Length < 24000, "an effect is short");
    }

    [Fact]
    public void A_gathering_murmurs_softly_under_its_whole_scene()
    {
        var m = SfxService.Make("murmur", 24000, 3);
        Assert.Equal(3 * 24000, m.Length);
        // heard, but well under a voice
        Assert.True(m.Max(Math.Abs) is > 0.03f and < 0.25f, $"murmur peak {m.Max(Math.Abs)}");
        Assert.True(Math.Abs(m[0]) < 0.001f && Math.Abs(m[^1]) < 0.001f, "fades in and out");
        var scenes = new[]
        {
            new Scene { Start = 0, End = 6, Formation = "circle" },
            new Scene { Start = 6, End = 12 },
        };
        var ev = SfxService.Murmur(scenes);
        Assert.NotEmpty(ev);
        Assert.All(ev, e => Assert.True(e.Kind == "murmur" && e.T < 6));
    }

    [Fact]
    public void Footsteps_are_never_two_identical_copies() =>
        Assert.NotEqual(SfxService.Make("step", 24000, 1), SfxService.Make("step", 24000, 2));

    [Fact]
    public void The_music_follows_the_scene_and_the_look()
    {
        var talk = new Scene { Background = "village", Time = "day", Cast = { new CastMember { Id = "a", Action = "idle" } } };
        var court = new Scene { Background = "palace", Time = "day", Cast = { new CastMember { Id = "a", Action = "sit" } } };
        var chase = new Scene { Background = "field", Time = "day", Cast = { new CastMember { Id = "a", Action = "run" } } };
        var angry = new Scene { Background = "village", Time = "day", Cast = { new CastMember { Id = "a", Action = "angry" } } };
        var sad = new Scene { Background = "village", Time = "day", Cast = { new CastMember { Id = "a", Action = "cry" } } };
        // the bright cartoon looks: composed tunes that follow the story
        Assert.Equal("playful", VideoPipeline.SceneMood(talk, "comic2d"));
        Assert.Equal("royal", VideoPipeline.SceneMood(court, "comic2d"));
        Assert.Equal("chase", VideoPipeline.SceneMood(chase, "folktale2d"));
        Assert.Equal("sneaky", VideoPipeline.SceneMood(angry, "comic2d"));
        Assert.Equal("sad", VideoPipeline.SceneMood(sad, "comic2d"));
        // the story look: composed tunes by day (its quiet bed was too soft to hear), the quiet bed at night
        Assert.Equal("playful", VideoPipeline.SceneMood(talk, "bangla2d"));
        Assert.Equal("sneaky", VideoPipeline.SceneMood(angry, "bangla2d"));
        var nightTalk = new Scene { Background = "village", Time = "night", Cast = { new CastMember { Id = "a", Action = "idle" } } };
        Assert.Equal("night", VideoPipeline.SceneMood(nightTalk, "bangla2d"));
        // your own choice of music wins over the automatic one
        Assert.Equal("sad", VideoPipeline.SceneMood(talk, "comic2d", "sad"));
        Assert.Equal("playful", VideoPipeline.SceneMood(sad, "bangla2d", "playful"));
        Assert.Equal("royal", VideoPipeline.SceneMood(court, "comic2d", "auto"));
    }}
