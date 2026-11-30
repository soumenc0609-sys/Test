using AnimatedVideoStudio.Models;
using AnimatedVideoStudio.Services;
using Microsoft.AspNetCore.Hosting;
using Microsoft.Extensions.FileProviders;
using Microsoft.Extensions.Logging.Abstractions;
using Microsoft.Extensions.Options;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>Asset library (docs/ARCHITECTURE.md §5–6): schema, versions, search, identity lock, sync.</summary>
public sealed class AssetLibraryTests : IDisposable
{
    private readonly string _dir = Path.Combine(Path.GetTempPath(), "avs-tests-" + Guid.NewGuid().ToString("N"));

    public void Dispose()
    {
        Microsoft.Data.Sqlite.SqliteConnection.ClearAllPools();
        try { Directory.Delete(_dir, true); } catch { /* best effort */ }
    }

    private AssetLibrary NewLibrary() => new(_dir);

    [Fact]
    public void Creates_database_and_counts_every_type()
    {
        var lib = NewLibrary();
        Assert.True(File.Exists(lib.DbPath));
        var counts = lib.Counts();
        foreach (var t in AssetLibrary.Types) Assert.Equal(0, counts[t]);
    }

    [Fact]
    public void Same_spec_keeps_the_version_a_changed_spec_adds_one()
    {
        var lib = NewLibrary();
        Assert.Equal(1, lib.Upsert("prop:cart", "prop", "Bullock cart", "a cart", "builtin", "cart", new { w = 1 }, new[] { "cart" }));
        Assert.Equal(1, lib.Upsert("prop:cart", "prop", "Bullock cart", "a cart", "builtin", "cart", new { w = 1 }, new[] { "cart" }));
        Assert.Equal(2, lib.Upsert("prop:cart", "prop", "Bullock cart", "a cart", "builtin", "cart", new { w = 2 }, new[] { "cart" }));
        var d = lib.Get("prop:cart")!;
        Assert.Equal(2, d.Asset.Version);
        Assert.Equal(new[] { 2, 1 }, d.Versions.Select(v => v.Version));
        Assert.Contains("\"w\":1", d.Versions[1].SpecJson);     // the old version is kept unchanged
    }

    [Fact]
    public void Search_by_words_type_and_tag()
    {
        var lib = NewLibrary();
        lib.Upsert("env:forest", "environment", "Forest", "dark trees at night", "builtin", "forest", new { }, new[] { "night", "trees" });
        lib.Upsert("env:village", "environment", "Village", "huts and palms", "builtin", "village", new { }, new[] { "day" });
        lib.Upsert("animal:dog", "animal", "Dog", "a village dog", "builtin", "dog", new { }, new[] { "pet" });

        Assert.Equal(2, lib.Search(query: "village").Total);                         // name + description
        Assert.Single(lib.Search(query: "village", type: "environment").Items);
        Assert.Equal("env:forest", lib.Search(tag: "night").Items.Single().Id);
        Assert.Equal("env:forest", lib.Search(query: "dark trees").Items.Single().Id); // every word must match
        Assert.Empty(lib.Search(query: "spaceship").Items);
    }

    [Fact]
    public void A_locked_asset_keeps_its_identity()
    {
        var lib = NewLibrary();
        lib.Upsert("char:raju", "character", "Raju", "boy", "user", "raju", new { hair = "short" }, new[] { "boy" });
        Assert.True(lib.SetLocked("char:raju", true));
        Assert.True(lib.IsLocked("char:raju"));
        var v = lib.Upsert("char:raju", "character", "Raju", "boy", "user", "raju", new { hair = "spiky" }, new[] { "boy" });
        Assert.Equal(1, v);
        Assert.Contains("short", lib.Get("char:raju")!.Versions.Single().SpecJson);
        lib.SetLocked("char:raju", false);
        Assert.Equal(2, lib.Upsert("char:raju", "character", "Raju", "boy", "user", "raju", new { hair = "spiky" }, new[] { "boy" }));
    }

    [Fact]
    public void Missing_user_assets_are_archived_and_come_back()
    {
        var lib = NewLibrary();
        lib.Upsert("char:a", "character", "A", "", "user", "a", new { }, Array.Empty<string>());
        lib.Upsert("char:b", "character", "B", "", "user", "b", new { }, Array.Empty<string>());
        lib.ArchiveMissing("character", "user", new[] { "char:a" });
        Assert.Equal(new[] { "char:a" }, lib.Search(type: "character").Items.Select(i => i.Id));
        Assert.Equal(2, lib.Search(type: "character", includeArchived: true).Total);
        lib.ArchiveMissing("character", "user", new[] { "char:a", "char:b" });
        Assert.Equal(2, lib.Search(type: "character").Total);
    }

    [Fact]
    public void Database_is_Animation_DB_and_an_old_studio_db_is_moved_to_it()
    {
        Directory.CreateDirectory(_dir);
        var first = new AssetLibrary(_dir, null, Path.Combine(_dir, "studio.db"));
        first.Upsert("prop:well", "prop", "Well", "", "builtin", "well", new { }, Array.Empty<string>());
        Microsoft.Data.Sqlite.SqliteConnection.ClearAllPools();

        var lib = NewLibrary();
        Assert.Equal(AssetLibrary.DefaultDbName, Path.GetFileName(lib.DbPath));
        Assert.False(File.Exists(Path.Combine(_dir, "studio.db")));
        Assert.NotNull(lib.Get("prop:well"));        // the data came along
    }

    [Fact]
    public void Rejects_bad_ids_and_types()
    {
        var lib = NewLibrary();
        Assert.Throws<ArgumentException>(() => lib.Upsert("no-colon", "prop", "x", "", "user", "x", new { }, Array.Empty<string>()));
        Assert.Throws<ArgumentException>(() => lib.Upsert("prop:x", "spaceship", "x", "", "user", "x", new { }, Array.Empty<string>()));
    }

    [Fact]
    public void Sync_registers_the_built_in_catalogs_and_characters()
    {
        var store = NewCharacterStore();
        var lib = NewLibrary();
        lib.SyncBuiltins(store);
        var counts = lib.Counts();
        Assert.Equal(Catalog.AnimalBases.Length, counts["animal"]);
        Assert.Equal(Catalog.BirdBases.Length, counts["bird"]);
        Assert.Equal(Catalog.Props.Length, counts["prop"]);
        Assert.Equal(Catalog.Actions.Length, counts["animation"]);
        Assert.Equal(CharacterStore.Builtins.Count, counts["character"]);
        Assert.NotNull(lib.Get("char:laddu"));
        Assert.Equal("prop:cart", lib.Search(query: "bullock").Items.Single().Id);

        // a second sync with nothing changed writes no new versions
        lib.SyncBuiltins(store);
        Assert.Equal(1, lib.Get("char:laddu")!.Asset.Version);

        // a saved character change becomes version 2
        var laddu = store.Get("laddu")!;
        laddu.Top = "#112233";
        store.Save(laddu);
        lib.SyncCharacters(store);
        Assert.Equal(2, lib.Get("char:laddu")!.Asset.Version);
    }

    private CharacterStore NewCharacterStore()
    {
        var opts = Options.Create(new StudioOptions
        {
            WorkFolder = Path.Combine(_dir, "work"),
            OutputFolder = Path.Combine(_dir, "videos"),
        });
        var paths = new StudioPaths(opts, new TestEnv(_dir));
        return new CharacterStore(paths, NullLogger<CharacterStore>.Instance);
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
