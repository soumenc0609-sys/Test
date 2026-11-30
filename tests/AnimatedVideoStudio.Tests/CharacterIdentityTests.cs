using AnimatedVideoStudio.Models;
using AnimatedVideoStudio.Services;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>Phase 3 – character identity: projects remember the exact character versions; a re-render draws them.</summary>
public sealed class CharacterIdentityTests : IDisposable
{
    private readonly string _dir = Path.Combine(Path.GetTempPath(), "avs-id-" + Guid.NewGuid().ToString("N"));

    public void Dispose()
    {
        Microsoft.Data.Sqlite.SqliteConnection.ClearAllPools();
        try { Directory.Delete(_dir, true); } catch { /* best effort */ }
    }

    [Fact]
    public void A_project_remembers_versions_and_reports_later_changes()
    {
        var lib = new AssetLibrary(_dir);
        lib.Upsert("char:raju", "character", "Raju", "", "user", "raju", new { name = "Raju", @base = "boy", top = "#3a8ee6" }, new[] { "boy" });
        lib.Upsert("env:village", "environment", "Village", "", "builtin", "village", new { background = "village" }, Array.Empty<string>());
        lib.RecordProject("job1", "Test", "hi-IN", "bangla2d", "Raju: hello",
            new[] { new ProjectScene(0, "village", "day", "{}"), new ProjectScene(1, "village", "night", "{}") },
            new[] { (0, "char:raju", 1), (1, "char:raju", 1), (0, "env:village", 1), (1, "env:village", 1) });

        var p = lib.GetProject("job1")!;
        Assert.Equal(2, p.SceneCount);
        var raju = p.Assets.Single(a => a.AssetId == "char:raju");
        Assert.Equal(1, raju.VersionUsed);
        Assert.Equal(2, raju.Scenes);
        Assert.False(raju.ChangedSince);

        // the character is changed after the video was made
        lib.Upsert("char:raju", "character", "Raju", "", "user", "raju", new { name = "Raju", @base = "boy", top = "#ff0000" }, new[] { "boy" });
        raju = lib.GetProject("job1")!.Assets.Single(a => a.AssetId == "char:raju");
        Assert.True(raju.ChangedSince);
        Assert.Equal(2, raju.CurrentVersion);

        // the pins for a re-render give the OLD look
        var pins = lib.PinsFor("job1");
        Assert.Equal(1, pins["raju"].Version);
        Assert.Contains("#3a8ee6", pins["raju"].SpecJson);

        Assert.Equal("job1", lib.UsageOf("char:raju").Single().ProjectId);
        Assert.Null(lib.GetProject("nope"));
    }

    [Fact]
    public void A_pinned_spec_becomes_the_character_used_for_the_video()
    {
        var current = new CharacterProfile { Id = "raju", Name = "Raju", Base = "boy", Top = "#ff0000", Builtin = true };
        var pin = new PinnedCharacter(1, """{"name":"Raju","base":"boy","top":"#3a8ee6","hair":"short","extras":["cap"],"voice":"boy","pitch":4}""");
        var used = ScenePlanner.FromPinned(current, pin)!;
        Assert.Equal("raju", used.Id);
        Assert.Equal("#3a8ee6", used.Top);
        Assert.Equal("short", used.Hair);
        Assert.Equal(new[] { "cap" }, used.Extras);
        Assert.Equal(4, used.Pitch);
        Assert.True(used.Builtin);
        Assert.Null(ScenePlanner.FromPinned(current, new PinnedCharacter(1, "not json")));
    }
}
