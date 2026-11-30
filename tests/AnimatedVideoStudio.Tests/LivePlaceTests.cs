using AnimatedVideoStudio.Models;
using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>
/// 🏞 Live places of the gallery (a painted place + time of day + objects, with the words that call for it): a scene
/// whose words name one is set there again - and what the user chose by hand still wins.
/// </summary>
[Collection("LivePlaces")]
public class LivePlaceTests : IDisposable
{
    private static readonly ScenePlanner.LivePlace Tea = new("Tea stall under thatch", "haat", "day",
        new[] { "stall", "bench" }, new[] { "tea stall", "চায়ের দোকান", "चाय की दुकान" });
    private static readonly ScenePlanner.LivePlace Burning = new("Burning ground by the river", "river", "evening",
        new[] { "campfire" }, new[] { "cremation ground", "শ্মশান", "श्मशान" });

    public LivePlaceTests() => ScenePlanner.LivePlaces = () => new[] { Tea, Burning };
    public void Dispose() => ScenePlanner.LivePlaces = null;

    private sealed class Env : Microsoft.AspNetCore.Hosting.IWebHostEnvironment
    {
        public Env(string root)
        {
            ContentRootPath = WebRootPath = root;
            ContentRootFileProvider = WebRootFileProvider = new Microsoft.Extensions.FileProviders.NullFileProvider();
        }

        public string ApplicationName { get; set; } = "tests";
        public Microsoft.Extensions.FileProviders.IFileProvider ContentRootFileProvider { get; set; }
        public string ContentRootPath { get; set; }
        public string EnvironmentName { get; set; } = "Development";
        public string WebRootPath { get; set; }
        public Microsoft.Extensions.FileProviders.IFileProvider WebRootFileProvider { get; set; }
    }

    private static Scene Plan(string script)
    {
        var dir = Path.Combine(Path.GetTempPath(), "avs-liveplace-" + Guid.NewGuid().ToString("N"));
        try
        {
            var opts = Microsoft.Extensions.Options.Options.Create(new StudioOptions
                { WorkFolder = Path.Combine(dir, "work"), OutputFolder = Path.Combine(dir, "videos") });
            var store = new CharacterStore(new StudioPaths(opts, new Env(dir)),
                Microsoft.Extensions.Logging.Abstractions.NullLogger<CharacterStore>.Instance);
            return ScenePlanner.Plan(new VideoRequest { Script = script }, store).Scenes[0];
        }
        finally
        {
            try { Directory.Delete(dir, true); } catch { /* best effort */ }
        }
    }

    [Theory]
    [InlineData("Narrator: The two friends sat at the tea stall and talked.", "haat")]
    [InlineData("Narrator: দুই বন্ধু চায়ের দোকানে বসে গল্প করছিল।", "haat")]
    [InlineData("Narrator: दोनों दोस्त चाय की दुकान पर बैठे थे।", "haat")]
    [InlineData("Narrator: রাতে তারা শ্মশানের দিকে গেল।", "river")]
    public void A_word_of_a_saved_place_sets_the_scene_there(string script, string place)
    {
        var s = Plan(script);
        Assert.Equal(place, s.Background);
    }

    [Fact]
    public void The_saved_place_brings_its_time_and_objects()
    {
        var s = Plan("Narrator: The two friends sat at the tea stall and talked.");
        Assert.Equal("day", s.Time);
        Assert.Contains(s.Props, p => p.Name == "stall");
        Assert.Contains(s.Props, p => p.Name == "bench");
    }

    [Fact]
    public void A_time_the_scene_says_itself_wins_over_the_saved_one()
    {
        var s = Plan("[time=night]\nNarrator: The two friends sat at the tea stall and talked.");
        Assert.Equal("haat", s.Background);
        Assert.Equal("night", s.Time);
    }

    [Fact]
    public void A_place_chosen_by_hand_wins()
    {
        var s = Plan("[bg=forest]\nNarrator: The two friends sat at the tea stall and talked.");
        Assert.Equal("forest", s.Background);
    }

    [Fact]
    public void The_place_can_be_asked_for_by_its_name()
    {
        var s = Plan("[bg=Tea stall under thatch]\nNarrator: They talked for a long time.");
        Assert.Equal("haat", s.Background);
        Assert.Contains(s.Props, p => p.Name == "stall");
    }

    [Fact]
    public void A_word_inside_another_word_is_not_the_place()
    {
        Assert.Null(ScenePlanner.LivePlaceFor(null, "He was installing a shelf."));          // "stall" is not "tea stall"
        Assert.Same(Tea, ScenePlanner.LivePlaceFor(null, "They met at the tea stalls near the road."));
    }

    [Fact]
    public void Without_saved_places_nothing_changes()
    {
        ScenePlanner.LivePlaces = null;
        Assert.Null(ScenePlanner.LivePlaceFor(null, "at the tea stall"));
    }
}

[CollectionDefinition("LivePlaces", DisableParallelization = true)]
public class LivePlacesCollection { }
