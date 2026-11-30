using AnimatedVideoStudio.Services;
using Microsoft.Data.SqlClient;
using Xunit;

namespace AnimatedVideoStudio.Tests;

/// <summary>
/// The asset library on SQL Server (the production database Animation_DB). Runs only when STUDIO_SQLSERVER is set to a
/// server, e.g. RISHAN_PC\SQLEXPRESS: it creates its own throwaway database (never touches Animation_DB) and drops it.
/// </summary>
public sealed class SqlServerAssetLibraryTests : IDisposable
{
    private readonly string? _server = Environment.GetEnvironmentVariable("STUDIO_SQLSERVER");
    private readonly string _db = "Animation_DB_Test_" + Guid.NewGuid().ToString("N")[..8];
    private readonly string _dir = Path.Combine(Path.GetTempPath(), "avs-sqltests-" + Guid.NewGuid().ToString("N"));

    private string Cs(string db) => $"Server={_server};Database={db};Integrated Security=True;TrustServerCertificate=True;Connect Timeout=10";

    public void Dispose()
    {
        if (string.IsNullOrEmpty(_server)) return;
        SqlConnection.ClearAllPools();
        using var c = new SqlConnection(Cs("master"));
        c.Open();
        using var cmd = c.CreateCommand();
        cmd.CommandText = $"IF DB_ID(N'{_db}') IS NOT NULL BEGIN ALTER DATABASE [{_db}] SET SINGLE_USER WITH ROLLBACK IMMEDIATE; DROP DATABASE [{_db}]; END";
        cmd.ExecuteNonQuery();
        try { Directory.Delete(_dir, true); } catch { /* best effort */ }
    }

    [Fact]
    public void Versions_search_lock_and_archive_work_on_SQL_Server()
    {
        if (string.IsNullOrEmpty(_server)) return;      // no SQL Server configured for the tests
        using (var c = new SqlConnection(Cs("master")))
        {
            c.Open();
            using var cmd = c.CreateCommand();
            cmd.CommandText = $"CREATE DATABASE [{_db}]";
            cmd.ExecuteNonQuery();
        }
        var lib = AssetLibrary.ForSqlServer(Cs(_db), _dir);
        Assert.True(lib.UsesSqlServer);
        Assert.Equal(1, lib.Upsert("prop:cart", "prop", "Bullock cart", "a cart", "builtin", "cart", new { w = 1 }, new[] { "cart", "bullock" }));
        Assert.Equal(1, lib.Upsert("prop:cart", "prop", "Bullock cart", "a cart", "builtin", "cart", new { w = 1 }, new[] { "cart", "bullock" }));
        Assert.Equal(2, lib.Upsert("prop:cart", "prop", "Bullock cart", "a cart", "builtin", "cart", new { w = 2 }, new[] { "cart", "bullock" }));
        lib.Upsert("env:forest", "environment", "Forest", "dark trees at night", "builtin", "forest", new { }, new[] { "night" });

        Assert.Equal("prop:cart", lib.Search(query: "bullock").Items.Single().Id);
        Assert.Equal("env:forest", lib.Search(query: "dark trees").Items.Single().Id);
        Assert.Equal("env:forest", lib.Search(tag: "night").Items.Single().Id);
        Assert.Single(lib.Search(limit: 1, offset: 1).Items);             // paging (OFFSET / FETCH)
        Assert.Equal(new[] { 2, 1 }, lib.Get("prop:cart")!.Versions.Select(v => v.Version));
        Assert.Contains("bullock", lib.Get("prop:cart")!.Asset.Tags);

        Assert.True(lib.SetLocked("prop:cart", true));
        Assert.Equal(2, lib.Upsert("prop:cart", "prop", "Bullock cart", "a cart", "builtin", "cart", new { w = 3 }, new[] { "cart" }));
        lib.SetLocked("prop:cart", false);

        lib.Upsert("char:a", "character", "A", "", "user", "a", new { }, Array.Empty<string>());
        lib.ArchiveMissing("character", "user", Array.Empty<string>());
        Assert.Empty(lib.Search(type: "character").Items);
        lib.ArchiveMissing("character", "user", new[] { "char:a" });
        Assert.Single(lib.Search(type: "character").Items);
        Assert.Equal(1, lib.Counts()["character"]);

        // the schema is created only once: a second library on the same database works on the same data
        var again = AssetLibrary.ForSqlServer(Cs(_db), _dir);
        Assert.Equal(2, again.Get("prop:cart")!.Asset.Version);
    }
}
