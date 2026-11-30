using System.Data.Common;
using System.Globalization;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;
using AnimatedVideoStudio.Models;
using Microsoft.Data.SqlClient;
using Microsoft.Data.Sqlite;
using Microsoft.Extensions.Options;

namespace AnimatedVideoStudio.Services;

/// <summary>One reusable thing in the library (character, animal, bird, environment, prop, effect, animation, ...).</summary>
public sealed record AssetInfo(string Id, string Type, string Name, string Description, string Source, string Status,
    bool Locked, int Version, string RendererKey, string? Thumb, string UpdatedUtc, IReadOnlyList<string> Tags)
{
    /// <summary>🔖 The asset's own short code ("A7K2QM"): always the same for this asset, different from every other.
    /// Written in a story or in [props=A7K2QM] it means exactly this asset.</summary>
    public string Code => AssetLibrary.CodeOf(Id);
}

public sealed record AssetVersion(int Version, string SpecJson, string Note, string CreatedUtc);

public sealed record AssetDetail(AssetInfo Asset, IReadOnlyList<AssetVersion> Versions);

/// <summary>One asset a video used: the version it used and the asset's version today.</summary>
public sealed record ProjectAssetUse(string AssetId, string Name, string Type, int VersionUsed, int CurrentVersion, bool Locked,
    int Scenes)
{
    public bool ChangedSince => CurrentVersion != VersionUsed;
}

/// <summary>A video as a project: its scenes and the exact asset versions it used.</summary>
public sealed record ProjectInfo(string Id, string Title, string Language, string Style, string CreatedUtc, int SceneCount,
    IReadOnlyList<ProjectAssetUse> Assets);

/// <summary>A video that used an asset.</summary>
public sealed record AssetUse(string ProjectId, string Title, int Version, string CreatedUtc);

/// <summary>A scene of a recorded project.</summary>
public sealed record ProjectScene(int Index, string Background, string Time, string PlanJson);

/// <summary>
/// The permanent, reusable asset library (docs/ARCHITECTURE.md §5–6).
/// Metadata lives in the database <b>Animation_DB</b>: SQL Server (Studio:DatabaseConnection, e.g.
/// RISHAN_PC\SQLEXPRESS) or – when no SQL Server is configured or it cannot be reached – a SQLite file
/// (App_Data/Animation_DB.db). Asset files live in App_Data/assets/&lt;type&gt;/&lt;slug&gt;/v&lt;N&gt;/.
/// Every asset has a stable id ("char:laddu", "env:village", "prop:cart", "anim:walk" ...), tags for search,
/// immutable versions (a change writes version N+1, old versions stay) and an identity lock (a locked asset cannot be
/// changed until it is unlocked). The built-in catalogs and the user's characters are registered automatically.
/// </summary>
public sealed class AssetLibrary
{
    public const int SchemaVersion = 1;
    public const string DefaultDbName = "Animation_DB.db";

    public static readonly string[] Types =
        { "character", "animal", "bird", "environment", "prop", "effect", "animation", "voice", "sfx", "music" };

    private static readonly JsonSerializerOptions Json = new() { PropertyNamingPolicy = JsonNamingPolicy.CamelCase };
    private readonly string _cs;
    private readonly bool _sqlServer;
    private readonly object _writeLock = new();
    private readonly ILogger<AssetLibrary>? _log;

    /// <summary>Where the metadata is: the SQLite file, or "SQL Server: server / database".</summary>
    public string DbPath { get; }
    public bool UsesSqlServer => _sqlServer;
    public string AssetsDir { get; }

    /// <summary>The website's library: SQL Server when Studio:DatabaseConnection is set and reachable, else SQLite.</summary>
    public AssetLibrary(StudioPaths paths, IOptions<StudioOptions> options, ILogger<AssetLibrary> log)
    {
        _log = log;
        var dataDir = Path.GetDirectoryName(paths.OutputDir) ?? paths.OutputDir;
        AssetsDir = Path.Combine(dataDir, "assets");
        Directory.CreateDirectory(AssetsDir);
        _userTagsFile = Path.Combine(dataDir, "asset-tags.json");
        Current = this;
        var sql = options.Value.DatabaseConnection;
        if (!string.IsNullOrWhiteSpace(sql))
        {
            try
            {
                _sqlServer = true;
                _cs = sql;
                var b = new SqlConnectionStringBuilder(sql);
                DbPath = $"SQL Server: {b.DataSource} / {b.InitialCatalog}";
                EnsureSchema();
                _log.LogInformation("Asset library database: {Db}", DbPath);
                return;
            }
            catch (Exception ex)
            {
                _log.LogError(ex, "SQL Server database could not be used ({Conn}) - the asset library uses the SQLite file instead", Safe(sql));
            }
        }
        _sqlServer = false;
        DbPath = paths.DatabasePath;
        _cs = SqliteCs(PrepareSqliteFile(dataDir, DbPath, log));
        EnsureSchema();
        _log.LogInformation("Asset library database: SQLite {Db}", DbPath);
    }

    /// <summary>A SQLite library in any folder (tests use a temp folder); dbPath = the file (default
    /// &lt;dataDir&gt;/Animation_DB.db).</summary>
    public AssetLibrary(string dataDir, ILogger<AssetLibrary>? log = null, string? dbPath = null)
    {
        _log = log;
        Directory.CreateDirectory(dataDir);
        DbPath = dbPath ?? Path.Combine(dataDir, DefaultDbName);
        _cs = SqliteCs(PrepareSqliteFile(dataDir, DbPath, log));
        AssetsDir = Path.Combine(dataDir, "assets");
        Directory.CreateDirectory(AssetsDir);
        _userTagsFile = Path.Combine(dataDir, "asset-tags.json");
        EnsureSchema();
    }

    /// <summary>Makes this library the one the story planner asks for the user's words (tests; the website's own
    /// library is that from its start).</summary>
    public void UseForStories() => Current = this;

    /// <summary>A library on a SQL Server database (integration tests / tools).</summary>
    public static AssetLibrary ForSqlServer(string connectionString, string dataDir, ILogger<AssetLibrary>? log = null) =>
        new(connectionString, dataDir, log, true);

    private AssetLibrary(string connectionString, string dataDir, ILogger<AssetLibrary>? log, bool sqlServer)
    {
        _log = log;
        _sqlServer = sqlServer;
        _cs = connectionString;
        var b = new SqlConnectionStringBuilder(connectionString);
        DbPath = $"SQL Server: {b.DataSource} / {b.InitialCatalog}";
        AssetsDir = Path.Combine(dataDir, "assets");
        Directory.CreateDirectory(AssetsDir);
        EnsureSchema();
    }

    private static string SqliteCs(string file) =>
        new SqliteConnectionStringBuilder { DataSource = file, Cache = SqliteCacheMode.Shared, Pooling = true }.ToString();

    /// <summary>the first version of the library was called studio.db: move it (with its journal files)</summary>
    private static string PrepareSqliteFile(string dataDir, string dbPath, ILogger? log)
    {
        Directory.CreateDirectory(Path.GetDirectoryName(dbPath)!);
        var old = Path.Combine(dataDir, "studio.db");
        if (!File.Exists(dbPath) && File.Exists(old))
        {
            try
            {
                foreach (var ext in new[] { "", "-wal", "-shm" })
                    if (File.Exists(old + ext)) File.Move(old + ext, dbPath + ext);
                log?.LogInformation("Moved the asset library database {Old} to {New}", old, dbPath);
            }
            catch (Exception ex)
            {
                log?.LogWarning(ex, "Could not move {Old} to {New} - a new database is made", old, dbPath);
            }
        }
        return dbPath;
    }

    private static string Safe(string cs)
    {
        try
        {
            var b = new SqlConnectionStringBuilder(cs);
            if (!string.IsNullOrEmpty(b.Password)) b.Password = "***";
            return b.ConnectionString;
        }
        catch
        {
            return "(unreadable connection string)";
        }
    }

    private DbConnection Open()
    {
        if (_sqlServer)
        {
            var s = new SqlConnection(_cs);
            s.Open();
            return s;
        }
        var c = new SqliteConnection(_cs);
        c.Open();
        using var cmd = c.CreateCommand();
        cmd.CommandText = "PRAGMA foreign_keys = ON; PRAGMA busy_timeout = 5000;";
        cmd.ExecuteNonQuery();
        return c;
    }

    private static string Now() => DateTime.UtcNow.ToString("o", CultureInfo.InvariantCulture);

    /// <summary>the comma-joined tags of an asset (both databases)</summary>
    private string TagList(string alias) => _sqlServer
        ? $"(SELECT STRING_AGG(t.tag, ',') FROM asset_tags t WHERE t.asset_id={alias}.id)"
        : $"(SELECT group_concat(t.tag, ',') FROM asset_tags t WHERE t.asset_id={alias}.id)";

    // ------------------------------------------------------------------ schema
    private void EnsureSchema()
    {
        lock (_writeLock)
        {
            using var c = Open();
            if (_sqlServer)
            {
                foreach (var ddl in SqlServerSchema) Exec(c, null, ddl);
            }
            else
            {
                Exec(c, null, "PRAGMA journal_mode = WAL;");
                Exec(c, null, SqliteSchema);
            }
            if (Convert.ToInt64(ScalarObj(c, null, "SELECT COUNT(*) FROM schema_info"), CultureInfo.InvariantCulture) == 0)
                Exec(c, null, "INSERT INTO schema_info(version) VALUES (@v)", ("@v", SchemaVersion));
        }
    }

    private const string SqliteSchema = """
        CREATE TABLE IF NOT EXISTS schema_info (version INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS assets (
          id TEXT PRIMARY KEY, type TEXT NOT NULL, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
          source TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'approved', locked INTEGER NOT NULL DEFAULT 0,
          current_ver INTEGER NOT NULL DEFAULT 1, renderer_key TEXT NOT NULL DEFAULT '', thumb TEXT,
          created_utc TEXT NOT NULL, updated_utc TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS ix_assets_type ON assets(type);
        CREATE TABLE IF NOT EXISTS asset_tags (
          asset_id TEXT NOT NULL REFERENCES assets(id) ON DELETE CASCADE, tag TEXT NOT NULL, PRIMARY KEY (asset_id, tag));
        CREATE INDEX IF NOT EXISTS ix_tags_tag ON asset_tags(tag);
        CREATE TABLE IF NOT EXISTS asset_versions (
          asset_id TEXT NOT NULL REFERENCES assets(id) ON DELETE CASCADE, version INTEGER NOT NULL,
          spec_json TEXT NOT NULL, spec_hash TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', created_utc TEXT NOT NULL,
          PRIMARY KEY (asset_id, version));
        CREATE TABLE IF NOT EXISTS asset_files (
          asset_id TEXT NOT NULL REFERENCES assets(id) ON DELETE CASCADE, version INTEGER NOT NULL,
          role TEXT NOT NULL, path TEXT NOT NULL, sha1 TEXT NOT NULL, bytes INTEGER NOT NULL,
          PRIMARY KEY (asset_id, version, role, path));
        CREATE TABLE IF NOT EXISTS projects (id TEXT PRIMARY KEY, title TEXT, language TEXT, style TEXT, script TEXT,
          created_utc TEXT, updated_utc TEXT);
        CREATE TABLE IF NOT EXISTS scenes (project_id TEXT NOT NULL, idx INTEGER NOT NULL, background TEXT, time TEXT,
          plan_json TEXT, render_job TEXT, status TEXT, PRIMARY KEY (project_id, idx));
        CREATE TABLE IF NOT EXISTS asset_usage (project_id TEXT NOT NULL, scene_idx INTEGER NOT NULL,
          asset_id TEXT NOT NULL, version INTEGER NOT NULL, PRIMARY KEY (project_id, scene_idx, asset_id));
        CREATE TABLE IF NOT EXISTS qc_reports (job_id TEXT PRIMARY KEY, created_utc TEXT, report_json TEXT);
        """;

    // SQL Server: the same tables (keys as NVARCHAR so they can be indexed), created only when missing
    private static readonly string[] SqlServerSchema =
    {
        "IF OBJECT_ID(N'dbo.schema_info') IS NULL CREATE TABLE dbo.schema_info (version INT NOT NULL)",
        """
        IF OBJECT_ID(N'dbo.assets') IS NULL CREATE TABLE dbo.assets (
          id NVARCHAR(200) NOT NULL PRIMARY KEY, type NVARCHAR(40) NOT NULL, name NVARCHAR(400) NOT NULL,
          description NVARCHAR(MAX) NOT NULL DEFAULT N'', source NVARCHAR(40) NOT NULL,
          status NVARCHAR(20) NOT NULL DEFAULT N'approved', locked INT NOT NULL DEFAULT 0, current_ver INT NOT NULL DEFAULT 1,
          renderer_key NVARCHAR(200) NOT NULL DEFAULT N'', thumb NVARCHAR(1000) NULL,
          created_utc NVARCHAR(40) NOT NULL, updated_utc NVARCHAR(40) NOT NULL)
        """,
        "IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'ix_assets_type') CREATE INDEX ix_assets_type ON dbo.assets(type)",
        """
        IF OBJECT_ID(N'dbo.asset_tags') IS NULL CREATE TABLE dbo.asset_tags (
          asset_id NVARCHAR(200) NOT NULL REFERENCES dbo.assets(id) ON DELETE CASCADE, tag NVARCHAR(100) NOT NULL,
          PRIMARY KEY (asset_id, tag))
        """,
        "IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'ix_tags_tag') CREATE INDEX ix_tags_tag ON dbo.asset_tags(tag)",
        """
        IF OBJECT_ID(N'dbo.asset_versions') IS NULL CREATE TABLE dbo.asset_versions (
          asset_id NVARCHAR(200) NOT NULL REFERENCES dbo.assets(id) ON DELETE CASCADE, version INT NOT NULL,
          spec_json NVARCHAR(MAX) NOT NULL, spec_hash NVARCHAR(40) NOT NULL, note NVARCHAR(400) NOT NULL DEFAULT N'',
          created_utc NVARCHAR(40) NOT NULL, PRIMARY KEY (asset_id, version))
        """,
        """
        IF OBJECT_ID(N'dbo.asset_files') IS NULL CREATE TABLE dbo.asset_files (
          asset_id NVARCHAR(200) NOT NULL REFERENCES dbo.assets(id) ON DELETE CASCADE, version INT NOT NULL,
          role NVARCHAR(40) NOT NULL, path NVARCHAR(400) NOT NULL, sha1 NVARCHAR(40) NOT NULL, bytes BIGINT NOT NULL,
          PRIMARY KEY (asset_id, version, role, path))
        """,
        """
        IF OBJECT_ID(N'dbo.projects') IS NULL CREATE TABLE dbo.projects (id NVARCHAR(100) NOT NULL PRIMARY KEY,
          title NVARCHAR(400), language NVARCHAR(20), style NVARCHAR(40), script NVARCHAR(MAX),
          created_utc NVARCHAR(40), updated_utc NVARCHAR(40))
        """,
        """
        IF OBJECT_ID(N'dbo.scenes') IS NULL CREATE TABLE dbo.scenes (project_id NVARCHAR(100) NOT NULL, idx INT NOT NULL,
          background NVARCHAR(100), time NVARCHAR(20), plan_json NVARCHAR(MAX), render_job NVARCHAR(100), status NVARCHAR(40),
          PRIMARY KEY (project_id, idx))
        """,
        """
        IF OBJECT_ID(N'dbo.asset_usage') IS NULL CREATE TABLE dbo.asset_usage (project_id NVARCHAR(100) NOT NULL,
          scene_idx INT NOT NULL, asset_id NVARCHAR(200) NOT NULL, version INT NOT NULL,
          PRIMARY KEY (project_id, scene_idx, asset_id))
        """,
        """
        IF OBJECT_ID(N'dbo.qc_reports') IS NULL CREATE TABLE dbo.qc_reports (job_id NVARCHAR(100) NOT NULL PRIMARY KEY,
          created_utc NVARCHAR(40), report_json NVARCHAR(MAX))
        """,
    };

    // ------------------------------------------------------------------ writing
    /// <summary>
    /// Registers an asset or brings it up to date. A new version is written only when the spec changed (so syncing
    /// the same built-ins on every start costs nothing). Returns the current version number.
    /// Locked assets are not changed (their metadata and spec stay as approved).
    /// </summary>
    public int Upsert(string id, string type, string name, string description, string source, string rendererKey,
        object spec, IEnumerable<string> tags, string? thumb = null, string note = "")
    {
        if (!Types.Contains(type)) throw new ArgumentException("Unknown asset type: " + type);
        if (!Regex.IsMatch(id, @"^[a-z]+:[\p{L}\p{N}_\-.]+$")) throw new ArgumentException("Bad asset id: " + id);
        var specJson = spec as string ?? JsonSerializer.Serialize(spec, Json);
        var hash = Convert.ToHexString(SHA1.HashData(Encoding.UTF8.GetBytes(specJson)))[..16];
        var now = Now();
        lock (_writeLock)
        {
            using var c = Open();
            using var tx = c.BeginTransaction();
            var curObj = ScalarObj(c, tx, "SELECT current_ver FROM assets WHERE id=@id", ("@id", id));
            var locked = Convert.ToInt64(ScalarObj(c, tx, "SELECT locked FROM assets WHERE id=@id", ("@id", id)) ?? 0L,
                CultureInfo.InvariantCulture) == 1;
            int version;
            if (curObj is null)
            {
                version = 1;
                Exec(c, tx, """
                    INSERT INTO assets(id,type,name,description,source,status,locked,current_ver,renderer_key,thumb,created_utc,updated_utc)
                    VALUES(@id,@type,@name,@desc,@src,'approved',0,1,@key,@thumb,@now,@now)
                    """, ("@id", id), ("@type", type), ("@name", name), ("@desc", description), ("@src", source),
                    ("@key", rendererKey), ("@thumb", (object?)thumb ?? DBNull.Value), ("@now", now));
                Exec(c, tx, "INSERT INTO asset_versions(asset_id,version,spec_json,spec_hash,note,created_utc) VALUES(@id,1,@spec,@h,@note,@now)",
                    ("@id", id), ("@spec", specJson), ("@h", hash), ("@note", note.Length > 0 ? note : "first version"), ("@now", now));
            }
            else if (locked)
            {
                // identity locked: only the thumbnail may be refreshed (it is drawn from the locked spec)
                version = Convert.ToInt32(curObj, CultureInfo.InvariantCulture);
                if (thumb is not null)
                    Exec(c, tx, "UPDATE assets SET thumb=@thumb WHERE id=@id", ("@id", id), ("@thumb", thumb));
                tx.Commit();
                return version;
            }
            else
            {
                version = Convert.ToInt32(curObj, CultureInfo.InvariantCulture);
                var lastHash = ScalarObj(c, tx, "SELECT spec_hash FROM asset_versions WHERE asset_id=@id AND version=@v",
                    ("@id", id), ("@v", version)) as string;
                if (lastHash != hash)
                {
                    version++;
                    Exec(c, tx, "INSERT INTO asset_versions(asset_id,version,spec_json,spec_hash,note,created_utc) VALUES(@id,@v,@spec,@h,@note,@now)",
                        ("@id", id), ("@v", version), ("@spec", specJson), ("@h", hash), ("@note", note.Length > 0 ? note : "changed"), ("@now", now));
                }
                Exec(c, tx, """
                    UPDATE assets SET updated_utc=CASE WHEN current_ver<>@v OR name<>@name OR description<>@desc THEN @now ELSE updated_utc END,
                      type=@type, name=@name, description=@desc, source=@src, renderer_key=@key,
                      thumb=COALESCE(@thumb, thumb), current_ver=@v
                    WHERE id=@id
                    """, ("@id", id), ("@type", type), ("@name", name), ("@desc", description), ("@src", source), ("@key", rendererKey),
                    ("@thumb", (object?)thumb ?? DBNull.Value), ("@v", version), ("@now", now));
            }
            Exec(c, tx, "DELETE FROM asset_tags WHERE asset_id=@id", ("@id", id));
            // (🏷 with the words the user typed for it by hand: they stay through every change)
            foreach (var t in NormalizeTags(tags.Append(type).Concat(UserTagsOf(id))))
                Exec(c, tx, "INSERT INTO asset_tags(asset_id,tag) VALUES(@id,@t)", ("@id", id), ("@t", t));
            tx.Commit();
            return version;
        }
    }

    /// <summary>Sets the picture shown for an asset (built-in thumbnails are drawn later, in the background).</summary>
    public void SetThumb(string id, string? thumb)
    {
        lock (_writeLock)
        {
            using var c = Open();
            Exec(c, null, "UPDATE assets SET thumb=@t WHERE id=@id", ("@t", (object?)thumb ?? DBNull.Value), ("@id", id));
        }
    }

    /// <summary>Records a file of an asset version (an imported picture / song, its thumbnail).</summary>
    public void AddFile(string id, int version, string role, string relPath, string sha1, long bytes)
    {
        lock (_writeLock)
        {
            using var c = Open();
            var n = Convert.ToInt64(ScalarObj(c, null,
                "SELECT COUNT(*) FROM asset_files WHERE asset_id=@id AND version=@v AND role=@r AND path=@p",
                ("@id", id), ("@v", version), ("@r", role), ("@p", relPath)) ?? 0L, CultureInfo.InvariantCulture);
            if (n == 0)
                Exec(c, null, "INSERT INTO asset_files(asset_id,version,role,path,sha1,bytes) VALUES(@id,@v,@r,@p,@s,@b)",
                    ("@id", id), ("@v", version), ("@r", role), ("@p", relPath), ("@s", sha1), ("@b", bytes));
        }
    }

    public sealed record AssetFile(int Version, string Role, string Path, string Sha1, long Bytes);

    public IReadOnlyList<AssetFile> Files(string id)
    {
        using var c = Open();
        using var cmd = c.CreateCommand();
        cmd.CommandText = "SELECT version,role,path,sha1,bytes FROM asset_files WHERE asset_id=@id ORDER BY version DESC, role";
        Add(cmd, "@id", id);
        var list = new List<AssetFile>();
        using var r = cmd.ExecuteReader();
        while (r.Read())
            list.Add(new AssetFile(Convert.ToInt32(r.GetValue(0), CultureInfo.InvariantCulture), r.GetString(1), r.GetString(2),
                r.GetString(3), Convert.ToInt64(r.GetValue(4), CultureInfo.InvariantCulture)));
        return list;
    }

    /// <summary>Takes an asset out of the library (archived: hidden, its versions and files stay - videos that used
    /// it still name it) or brings it back.</summary>
    public bool SetArchived(string id, bool archived)
    {
        lock (_writeLock)
        {
            using var c = Open();
            return Exec(c, null, "UPDATE assets SET status=@s, updated_utc=@now WHERE id=@id",
                ("@s", archived ? "archived" : "approved"), ("@now", Now()), ("@id", id)) > 0;
        }
    }

    /// <summary>🧹 Takes every asset of one source out of the gallery (e.g. "scene" = the scenes kept after videos).</summary>
    public int ArchiveSource(string source)
    {
        lock (_writeLock)
        {
            using var c = Open();
            return Exec(c, null, "UPDATE assets SET status='archived', updated_utc=@now WHERE source=@s AND status<>'archived' AND locked=0",
                ("@s", source), ("@now", Now()));
        }
    }

    /// <summary>↺ Brings back the built-in entries that were removed from the gallery.</summary>
    public int RestoreBuiltins()
    {
        lock (_writeLock)
        {
            using var c = Open();
            return Exec(c, null, "UPDATE assets SET status='approved', updated_utc=@now WHERE source='builtin' AND status='archived'", ("@now", Now()));
        }
    }

    /// <summary>Gives an asset another name (its id, versions and files stay). False when there is no such asset.</summary>
    public bool Rename(string id, string name)
    {
        lock (_writeLock)
        {
            using var c = Open();
            return Exec(c, null, "UPDATE assets SET name=@n, updated_utc=@now WHERE id=@id",
                ("@n", name), ("@now", Now()), ("@id", id)) > 0;
        }
    }

    /// <summary>Active assets of one source (e.g. "import") with their current version's spec.</summary>
    public IReadOnlyList<(string Id, string Type, string Name, int Version, string SpecJson)> ActiveOfSource(string source)
    {
        using var c = Open();
        using var cmd = c.CreateCommand();
        cmd.CommandText = """
            SELECT a.id,a.type,a.name,a.current_ver,v.spec_json FROM assets a
            JOIN asset_versions v ON v.asset_id=a.id AND v.version=a.current_ver
            WHERE a.source=@s AND a.status<>'archived' ORDER BY a.name
            """;
        Add(cmd, "@s", source);
        var list = new List<(string, string, string, int, string)>();
        using var r = cmd.ExecuteReader();
        while (r.Read())
            list.Add((r.GetString(0), r.GetString(1), r.GetString(2), Convert.ToInt32(r.GetValue(3), CultureInfo.InvariantCulture), r.GetString(4)));
        return list;
    }

    /// <summary>Built-in assets of some types (id, renderer key, thumbnail) - for drawing their thumbnails.</summary>
    public IReadOnlyList<(string Id, string Type, string Key, string? Thumb)> Builtins(params string[] types)
    {
        using var c = Open();
        using var cmd = c.CreateCommand();
        cmd.CommandText = "SELECT id,type,renderer_key,thumb FROM assets WHERE source='builtin' AND status<>'archived'";
        var list = new List<(string, string, string, string?)>();
        using var r = cmd.ExecuteReader();
        while (r.Read())
            if (types.Contains(r.GetString(1)))
                list.Add((r.GetString(0), r.GetString(1), r.GetString(2), r.IsDBNull(3) ? null : r.GetString(3)));
        return list;
    }

    /// <summary>Locks (approves) or unlocks an asset's identity. Returns false when there is no such asset.</summary>
    public bool SetLocked(string id, bool locked)
    {
        lock (_writeLock)
        {
            using var c = Open();
            return Exec(c, null, "UPDATE assets SET locked=@l, updated_utc=@now WHERE id=@id",
                ("@l", locked ? 1 : 0), ("@now", Now()), ("@id", id)) > 0;
        }
    }

    public bool IsLocked(string id)
    {
        using var c = Open();
        return Convert.ToInt64(ScalarObj(c, null, "SELECT locked FROM assets WHERE id=@id", ("@id", id)) ?? 0L,
            CultureInfo.InvariantCulture) == 1;
    }

    /// <summary>Marks assets of a source that were not seen in the latest sync as archived (e.g. a deleted character)
    /// and brings back the ones that are there again (an "Undo" after a delete).</summary>
    public void ArchiveMissing(string type, string source, IReadOnlyCollection<string> seenIds)
    {
        lock (_writeLock)
        {
            using var c = Open();
            using var tx = c.BeginTransaction();
            var ids = new List<string>();
            using (var q = c.CreateCommand())
            {
                q.Transaction = tx;
                q.CommandText = "SELECT id FROM assets WHERE type=@t AND source=@s";
                Add(q, "@t", type);
                Add(q, "@s", source);
                using var r = q.ExecuteReader();
                while (r.Read()) ids.Add(r.GetString(0));
            }
            foreach (var id in ids.Where(i => !seenIds.Contains(i)))
                Exec(c, tx, "UPDATE assets SET status='archived', updated_utc=@now WHERE id=@id AND status<>'archived'", ("@id", id), ("@now", Now()));
            foreach (var id in ids.Where(seenIds.Contains))
                Exec(c, tx, "UPDATE assets SET status='approved' WHERE id=@id AND status='archived'", ("@id", id));
            tx.Commit();
        }
    }

    // ------------------------------------------------------------------ reading
    /// <summary>Search by words (name, description, tags – all words must match), type and tag. Archived assets are
    /// hidden unless asked for.</summary>
    public (IReadOnlyList<AssetInfo> Items, int Total) Search(string? query = null, string? type = null, string? tag = null,
        int limit = 60, int offset = 0, bool includeArchived = false)
    {
        limit = Math.Clamp(limit, 1, 500);
        offset = Math.Max(0, offset);
        var where = new List<string>();
        var ps = new List<(string, object)>();
        if (!includeArchived) where.Add("a.status <> 'archived'");
        if (!string.IsNullOrWhiteSpace(type)) { where.Add("a.type = @type"); ps.Add(("@type", type)); }
        if (!string.IsNullOrWhiteSpace(tag)) { where.Add("EXISTS (SELECT 1 FROM asset_tags t WHERE t.asset_id=a.id AND t.tag=@tag)"); ps.Add(("@tag", tag.Trim().ToLowerInvariant())); }
        var words = (query ?? "").ToLowerInvariant().Split(' ', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries).Take(8).ToArray();
        for (int i = 0; i < words.Length; i++)
        {
            where.Add($"(LOWER(a.name) LIKE @w{i} OR LOWER(a.description) LIKE @w{i} OR a.id LIKE @w{i} " +
                      $"OR EXISTS (SELECT 1 FROM asset_tags t WHERE t.asset_id=a.id AND t.tag LIKE @w{i}))");
            ps.Add(($"@w{i}", "%" + words[i].Replace("%", "").Replace("_", "").Replace("[", "") + "%"));
        }
        var w = where.Count > 0 ? "WHERE " + string.Join(" AND ", where) : "";
        using var c = Open();
        var total = Convert.ToInt32(ScalarObj(c, null, $"SELECT COUNT(*) FROM assets a {w}", ps.ToArray()), CultureInfo.InvariantCulture);
        var order = $"ORDER BY CASE a.type {string.Join(" ", Types.Select((t, i) => $"WHEN '{t}' THEN {i}"))} ELSE 99 END, " +
                    "CASE WHEN a.source='builtin' THEN 1 ELSE 0 END, LOWER(a.name)";
        var page = _sqlServer ? "OFFSET @offset ROWS FETCH NEXT @limit ROWS ONLY" : "LIMIT @limit OFFSET @offset";
        using var cmd = c.CreateCommand();
        cmd.CommandText = $"""
            SELECT a.id,a.type,a.name,a.description,a.source,a.status,a.locked,a.current_ver,a.renderer_key,a.thumb,a.updated_utc,
                   {TagList("a")}
            FROM assets a {w} {order} {page}
            """;
        foreach (var (k, v) in ps) Add(cmd, k, v);
        Add(cmd, "@limit", limit);
        Add(cmd, "@offset", offset);
        var list = new List<AssetInfo>();
        using var r = cmd.ExecuteReader();
        while (r.Read()) list.Add(ReadInfo(r));
        return (list, total);
    }

    public AssetDetail? Get(string id)
    {
        using var c = Open();
        AssetInfo? info = null;
        using (var cmd = c.CreateCommand())
        {
            cmd.CommandText = $"""
                SELECT a.id,a.type,a.name,a.description,a.source,a.status,a.locked,a.current_ver,a.renderer_key,a.thumb,a.updated_utc,
                       {TagList("a")}
                FROM assets a WHERE a.id=@id
                """;
            Add(cmd, "@id", id);
            using var r = cmd.ExecuteReader();
            if (r.Read()) info = ReadInfo(r);
        }
        if (info is null) return null;
        var versions = new List<AssetVersion>();
        using (var cmd = c.CreateCommand())
        {
            cmd.CommandText = "SELECT version,spec_json,note,created_utc FROM asset_versions WHERE asset_id=@id ORDER BY version DESC";
            Add(cmd, "@id", id);
            using var r = cmd.ExecuteReader();
            while (r.Read())
                versions.Add(new AssetVersion(Convert.ToInt32(r.GetValue(0), CultureInfo.InvariantCulture), r.GetString(1), r.GetString(2), r.GetString(3)));
        }
        return new AssetDetail(info, versions);
    }

    /// <summary>How many (non-archived) assets of each type.</summary>
    public IReadOnlyDictionary<string, int> Counts()
    {
        using var c = Open();
        using var cmd = c.CreateCommand();
        cmd.CommandText = "SELECT type, COUNT(*) FROM assets WHERE status<>'archived' GROUP BY type";
        var d = Types.ToDictionary(t => t, _ => 0);
        using var r = cmd.ExecuteReader();
        while (r.Read()) d[r.GetString(0)] = Convert.ToInt32(r.GetValue(1), CultureInfo.InvariantCulture);
        return d;
    }

    private static AssetInfo ReadInfo(DbDataReader r) => new(
        r.GetString(0), r.GetString(1), r.GetString(2), r.GetString(3), r.GetString(4), r.GetString(5),
        Convert.ToInt64(r.GetValue(6), CultureInfo.InvariantCulture) == 1, Convert.ToInt32(r.GetValue(7), CultureInfo.InvariantCulture),
        r.GetString(8), r.IsDBNull(9) ? null : r.GetString(9), r.GetString(10),
        r.IsDBNull(11) ? Array.Empty<string>() : r.GetString(11).Split(',', StringSplitOptions.RemoveEmptyEntries).OrderBy(t => t).ToArray());

    // ------------------------------------------------------------------ projects + character identity pinning (Phase 3)
    /// <summary>The asset's version today (null = not in the library).</summary>
    public int? CurrentVersion(string id)
    {
        using var c = Open();
        var o = ScalarObj(c, null, "SELECT current_ver FROM assets WHERE id=@id", ("@id", id));
        return o is null ? null : Convert.ToInt32(o, CultureInfo.InvariantCulture);
    }

    /// <summary>The saved spec of one exact version (null = no such version).</summary>
    public string? GetSpec(string id, int version)
    {
        using var c = Open();
        return ScalarObj(c, null, "SELECT spec_json FROM asset_versions WHERE asset_id=@id AND version=@v",
            ("@id", id), ("@v", version)) as string;
    }

    /// <summary>
    /// Records a video as a project: its scenes and which version of every character / place / object each scene
    /// used. Called once per video (again for the same id replaces the old record).
    /// </summary>
    public void RecordProject(string id, string title, string language, string style, string script,
        IReadOnlyList<ProjectScene> scenes, IReadOnlyList<(int SceneIdx, string AssetId, int Version)> usage)
    {
        var now = Now();
        lock (_writeLock)
        {
            using var c = Open();
            using var tx = c.BeginTransaction();
            Exec(c, tx, "DELETE FROM asset_usage WHERE project_id=@p", ("@p", id));
            Exec(c, tx, "DELETE FROM scenes WHERE project_id=@p", ("@p", id));
            Exec(c, tx, "DELETE FROM projects WHERE id=@p", ("@p", id));
            Exec(c, tx, "INSERT INTO projects(id,title,language,style,script,created_utc,updated_utc) VALUES(@p,@t,@l,@s,@sc,@now,@now)",
                ("@p", id), ("@t", title), ("@l", language), ("@s", style), ("@sc", script), ("@now", now));
            foreach (var s in scenes)
                Exec(c, tx, "INSERT INTO scenes(project_id,idx,background,time,plan_json,render_job,status) VALUES(@p,@i,@b,@tm,@j,@p,'rendered')",
                    ("@p", id), ("@i", s.Index), ("@b", s.Background), ("@tm", s.Time), ("@j", s.PlanJson));
            foreach (var (si, aid, v) in usage.DistinctBy(u => (u.SceneIdx, u.AssetId)))
                Exec(c, tx, "INSERT INTO asset_usage(project_id,scene_idx,asset_id,version) VALUES(@p,@i,@a,@v)",
                    ("@p", id), ("@i", si), ("@a", aid), ("@v", v));
            tx.Commit();
        }
    }

    /// <summary>A recorded video with the asset versions it used and today's versions (null = not recorded, e.g.
    /// made before projects were recorded).</summary>
    public ProjectInfo? GetProject(string id)
    {
        using var c = Open();
        string title, language, style, created;
        using (var cmd = c.CreateCommand())
        {
            cmd.CommandText = "SELECT title, language, style, created_utc FROM projects WHERE id=@p";
            Add(cmd, "@p", id);
            using var r = cmd.ExecuteReader();
            if (!r.Read()) return null;
            title = r.IsDBNull(0) ? "" : r.GetString(0);
            language = r.IsDBNull(1) ? "" : r.GetString(1);
            style = r.IsDBNull(2) ? "" : r.GetString(2);
            created = r.IsDBNull(3) ? "" : r.GetString(3);
        }
        var sceneCount = Convert.ToInt32(ScalarObj(c, null, "SELECT COUNT(*) FROM scenes WHERE project_id=@p", ("@p", id)),
            CultureInfo.InvariantCulture);
        var list = new List<ProjectAssetUse>();
        using (var cmd = c.CreateCommand())
        {
            cmd.CommandText = """
                SELECT u.asset_id, a.name, a.type, MAX(u.version), a.current_ver, a.locked, COUNT(*)
                FROM asset_usage u JOIN assets a ON a.id = u.asset_id
                WHERE u.project_id=@p
                GROUP BY u.asset_id, a.name, a.type, a.current_ver, a.locked
                ORDER BY a.type, a.name
                """;
            Add(cmd, "@p", id);
            using var r = cmd.ExecuteReader();
            while (r.Read())
                list.Add(new ProjectAssetUse(r.GetString(0), r.GetString(1), r.GetString(2),
                    Convert.ToInt32(r.GetValue(3), CultureInfo.InvariantCulture), Convert.ToInt32(r.GetValue(4), CultureInfo.InvariantCulture),
                    Convert.ToInt64(r.GetValue(5), CultureInfo.InvariantCulture) == 1, Convert.ToInt32(r.GetValue(6), CultureInfo.InvariantCulture)));
        }
        return new ProjectInfo(id, title, language, style, created, sceneCount, list);
    }

    /// <summary>The videos that used an asset (newest first) with the version each used.</summary>
    public IReadOnlyList<AssetUse> UsageOf(string assetId, int limit = 50)
    {
        using var c = Open();
        using var cmd = c.CreateCommand();
        var top = _sqlServer ? $"TOP ({Math.Clamp(limit, 1, 500)})" : "";
        var lim = _sqlServer ? "" : $"LIMIT {Math.Clamp(limit, 1, 500)}";
        cmd.CommandText = $"""
            SELECT {top} p.id, p.title, MAX(u.version), p.created_utc
            FROM asset_usage u JOIN projects p ON p.id = u.project_id
            WHERE u.asset_id=@a
            GROUP BY p.id, p.title, p.created_utc
            ORDER BY p.created_utc DESC {lim}
            """;
        Add(cmd, "@a", assetId);
        var list = new List<AssetUse>();
        using var r = cmd.ExecuteReader();
        while (r.Read())
            list.Add(new AssetUse(r.GetString(0), r.IsDBNull(1) ? "" : r.GetString(1), Convert.ToInt32(r.GetValue(2), CultureInfo.InvariantCulture),
                r.IsDBNull(3) ? "" : r.GetString(3)));
        return list;
    }

    /// <summary>Stores (replaces) the quality report of a video (Phase 8).</summary>
    public void SaveQc(string jobId, string reportJson)
    {
        lock (_writeLock)
        {
            using var c = Open();
            using var tx = c.BeginTransaction();
            Exec(c, tx, "DELETE FROM qc_reports WHERE job_id=@j", ("@j", jobId));
            Exec(c, tx, "INSERT INTO qc_reports(job_id,created_utc,report_json) VALUES(@j,@now,@r)",
                ("@j", jobId), ("@now", Now()), ("@r", reportJson));
            tx.Commit();
        }
    }

    /// <summary>The quality report of a video as JSON (null = none).</summary>
    public string? GetQc(string jobId)
    {
        using var c = Open();
        return ScalarObj(c, null, "SELECT report_json FROM qc_reports WHERE job_id=@j", ("@j", jobId)) as string;
    }

    /// <summary>Re-render "with the same characters": character id → the version (+ saved spec) the video used.</summary>
    public Dictionary<string, PinnedCharacter> PinsFor(string projectId)
    {
        var pins = new Dictionary<string, PinnedCharacter>(StringComparer.OrdinalIgnoreCase);
        var p = GetProject(projectId);
        if (p is null) return pins;
        foreach (var a in p.Assets.Where(a => a.AssetId.StartsWith("char:", StringComparison.Ordinal)))
        {
            var spec = GetSpec(a.AssetId, a.VersionUsed);
            if (spec is not null) pins[a.AssetId["char:".Length..]] = new PinnedCharacter(a.VersionUsed, spec);
        }
        return pins;
    }

    // ------------------------------------------------------------------ helpers
    /// <summary>
    /// 🔖 The short code of an asset: "A" + five letters / digits worked out from its id - so it never changes, needs no
    /// storing, and every asset (also the ones made before codes existed) has one. No 0/O or 1/I/L in it, so it can be
    /// read aloud and typed without mistakes.
    /// </summary>
    public static string CodeOf(string id)
    {
        const string abc = "23456789ABCDEFGHJKMNPQRSTUVWXYZ";
        var h = SHA1.HashData(Encoding.UTF8.GetBytes(id ?? ""));
        ulong v = BitConverter.ToUInt64(h, 0);
        var code = new char[6];
        code[0] = 'A';
        for (int i = 1; i < 6; i++) { code[i] = abc[(int)(v % (ulong)abc.Length)]; v /= (ulong)abc.Length; }
        return new string(code);
    }

    // ------------------------------------------------------------------ 🏷 the user's own words for an asset
    // Kept in App_Data/asset-tags.json (asset id → words), apart from the library's own tags: the built-in assets and
    // the characters are written again at every start and every change (Upsert), which would wipe words typed by hand.
    // Upsert adds them back each time; the story planner asks for them here (UserTagsNow).
    private readonly string _userTagsFile = "";
    private Dictionary<string, List<string>>? _userTags;
    private readonly object _tagLock = new();

    /// <summary>The library the website runs with (for the story planner, which is plain static code).</summary>
    public static AssetLibrary? Current { get; private set; }

    /// <summary>asset id → the words the user gave it (empty when nothing was typed anywhere).</summary>
    public static IReadOnlyDictionary<string, List<string>> UserTagsNow() => Current?.UserTags() ?? new Dictionary<string, List<string>>();

    public IReadOnlyDictionary<string, List<string>> UserTags()
    {
        lock (_tagLock)
        {
            if (_userTags is not null) return _userTags;
            try
            {
                _userTags = File.Exists(_userTagsFile)
                    ? JsonSerializer.Deserialize<Dictionary<string, List<string>>>(File.ReadAllText(_userTagsFile)) ?? new()
                    : new();
            }
            catch (Exception ex) when (ex is IOException or JsonException) { _userTags = new(); }
            return _userTags;
        }
    }

    public IReadOnlyList<string> UserTagsOf(string id) => UserTags().TryGetValue(id, out var t) ? t : Array.Empty<string>();

    /// <summary>🏷 Sets the user's own words for ANY asset - one of theirs, a built-in object or place, a character.
    /// They stay through every later change of the asset.</summary>
    public bool SetUserTags(string id, IEnumerable<string> tags)
    {
        var mine = NormalizeTags(tags).ToList();
        List<string> before;
        lock (_tagLock)
        {
            UserTags();
            before = _userTags!.TryGetValue(id, out var b) ? b : new();
            if (mine.Count > 0) _userTags[id] = mine; else _userTags.Remove(id);
            try
            {
                File.WriteAllText(_userTagsFile, JsonSerializer.Serialize(_userTags, new JsonSerializerOptions
                    { WriteIndented = true, Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping }));
            }
            catch (IOException) { /* kept for this run; written at the next change */ }
        }
        var now = Get(id)?.Asset.Tags;
        if (now is null) return false;
        return SetTags(id, now.Where(t => !before.Contains(t)).Concat(mine));
    }

    /// <summary>🏷 The tags of an asset set by hand (the words of a story that should bring this asset in).</summary>
    public bool SetTags(string id, IEnumerable<string> tags)
    {
        lock (_writeLock)
        {
            using var c = Open();
            using var tx = c.BeginTransaction();
            var type = ScalarObj(c, tx, "SELECT type FROM assets WHERE id=@id", ("@id", id)) as string;
            if (type is null) return false;
            Exec(c, tx, "DELETE FROM asset_tags WHERE asset_id=@id", ("@id", id));
            foreach (var t in NormalizeTags(tags.Append(type)))
                Exec(c, tx, "INSERT INTO asset_tags(asset_id,tag) VALUES(@id,@t)", ("@id", id), ("@t", t));
            Exec(c, tx, "UPDATE assets SET updated_utc=@now WHERE id=@id", ("@id", id), ("@now", Now()));
            tx.Commit();
            return true;
        }
    }

    // (letters WITH their signs: a Bengali / Hindi word is letters and vowel signs - split at the signs, "নৌকা" fell
    // apart into single letters and was no tag at all)
    public static IEnumerable<string> NormalizeTags(IEnumerable<string> tags) =>
        tags.SelectMany(t => Regex.Split((t ?? "").ToLowerInvariant(), @"[^\p{L}\p{M}\p{N}]+"))
            .Where(t => t.Length >= 2 && !StopWords.Contains(t)).Distinct().Take(40);

    private static readonly HashSet<string> StopWords = new(StringComparer.Ordinal)
        { "the", "and", "with", "of", "in", "on", "to", "a", "an", "for", "like", "his", "her", "its", "at", "by", "or" };

    private static void Add(DbCommand cmd, string name, object value)
    {
        var p = cmd.CreateParameter();
        p.ParameterName = name;
        p.Value = value;
        cmd.Parameters.Add(p);
    }

    private static int Exec(DbConnection c, DbTransaction? tx, string sql, params (string, object)[] ps)
    {
        using var cmd = c.CreateCommand();
        cmd.Transaction = tx;
        cmd.CommandText = sql;
        foreach (var (k, v) in ps) Add(cmd, k, v);
        return cmd.ExecuteNonQuery();
    }

    private static object? ScalarObj(DbConnection c, DbTransaction? tx, string sql, params (string, object)[] ps)
    {
        using var cmd = c.CreateCommand();
        cmd.Transaction = tx;
        cmd.CommandText = sql;
        foreach (var (k, v) in ps) Add(cmd, k, v);
        var o = cmd.ExecuteScalar();
        return o is DBNull ? null : o;
    }

    // ------------------------------------------------------------------ sync with the built-in catalogs
    /// <summary>
    /// Registers every built-in thing the renderers can draw and every saved character (cheap when nothing changed).
    /// Called at start-up and after a character is saved / deleted.
    /// </summary>
    public void SyncBuiltins(CharacterStore characters)
    {
        var sw = System.Diagnostics.Stopwatch.StartNew();
        SyncCharacters(characters);
        foreach (var o in Catalog.AnimalBases)
            Upsert("animal:" + o.Id, "animal", o.Label, $"{o.Label} – drawn animal (2D + 3D), walks, runs, sits, sleeps, talks",
                "builtin", o.Id, new { @base = o.Id }, new[] { o.Id, o.Label, "animal" });
        foreach (var o in Catalog.BirdBases)
            Upsert("bird:" + o.Id, "bird", o.Label, $"{o.Label} – drawn bird, flies, flaps, hops, talks", "builtin", o.Id,
                new { @base = o.Id }, new[] { o.Id, o.Label, "bird" });
        foreach (var o in Catalog.Backgrounds.Where(b => b.Id is not ("plain" or "image")))
        {
            var tags = new List<string> { o.Id, o.Label, "day", "evening", "night" };
            if (o.Id is "room" or "school" or "palace" or "abandoned" or "eatinghouse" or "boatcabin") tags.Add("interior"); else tags.Add("exterior");
            if (o.Id is "palace" or "room" or "school") tags.Add("comic-set");
            Upsert("env:" + o.Id, "environment", o.Label, o.Label + " – painted procedurally in every style and time of day",
                "builtin", o.Id, new { background = o.Id }, tags);
        }
        foreach (var o in Catalog.Props)
            Upsert("prop:" + o.Id, "prop", o.Label, o.Label + " – can be placed left / right / front / back / far",
                "builtin", o.Id, new { prop = o.Id }, new[] { o.Id, o.Label });
        foreach (var o in Catalog.Actions)
            Upsert("anim:" + o.Id, "animation", o.Label, AnimationNote(o.Id), "builtin", o.Id, new { action = o.Id },
                new[] { o.Id, o.Label, o.Id is "fly" ? "bird" : "human" });
        foreach (var (id, name, desc, tags) in Effects)
            Upsert("fx:" + id, "effect", name, desc, "builtin", id, new { effect = id }, tags);
        foreach (var (id, desc) in SoundEffects)
            Upsert("sfx:" + id, "sfx", Cap(id.Replace('_', ' ')), desc, "builtin", id, new { sfx = id }, new[] { id, "sound", "effect" });
        foreach (var v in Catalog.Voices.Where(v => v.Id != "auto"))
            Upsert("voice:" + v.Id, "voice", v.Label, "Microsoft neural voice (edge-tts) in Hindi, Bengali and English, pitch / speed per character",
                "builtin", v.Id, new { voice = v.Id }, new[] { v.Id, v.Label, "hindi", "bengali", "english", "neural" });
        _log?.LogInformation("Asset library synced in {Ms} ms ({Db})", sw.ElapsedMilliseconds, DbPath);
    }

    /// <summary>Saved characters (built-in and the user's) → library, with a new version when the look changes.</summary>
    public void SyncCharacters(CharacterStore characters)
    {
        var seenUser = new List<string>();
        foreach (var ch in characters.All())
        {
            // named animals and birds (Kalu the dog) are characters with an identity too; the kind is a tag
            var id = "char:" + ch.Id;
            var type = Catalog.Has(Catalog.AnimalBases, ch.Base) ? "animal" : Catalog.Has(Catalog.BirdBases, ch.Base) ? "bird" : "person";
            var spec = new
            {
                ch.Name, @base = ch.Base, ch.Skin, ch.Top, ch.Bottom, ch.Accent, ch.HairColor, ch.Outfit, ch.Hair, ch.Extras,
                ch.Size, ch.Proportion, ch.Mood, ch.Photo, ch.BodyPhoto, ch.Model, ch.Voice, ch.Pitch, ch.Rate, ch.Description,
            };
            var tags = new List<string> { ch.Name, ch.Base, ch.Outfit ?? "", ch.Hair ?? "", type };
            tags.AddRange(ch.Extras ?? new List<string>());   // (the description is searched on its own, not tagged)
            var source = ch.Builtin && !ch.Modified ? "builtin" : "user";
            Upsert(id, "character", ch.Name, ch.Description ?? "", source, ch.Id, spec, tags, ch.PreviewUrl,
                ch.Builtin && !ch.Modified ? "" : "saved in the character editor");
            if (!ch.Builtin) seenUser.Add(id);
        }
        ArchiveMissing("character", "user", seenUser.Concat(characters.All().Where(c => c.Builtin).Select(c => "char:" + c.Id)).ToList());
    }

    private static string Cap(string s) => s.Length == 0 ? s : char.ToUpperInvariant(s[0]) + s[1..];

    private static string AnimationNote(string id) => id switch
    {
        "walk" or "run" or "enter" or "exit" => "Travel cycle: side-view walk / run with knees, arm swing and body bob; people moving together go the same way",
        "idle" => "Standing and talking: breathing, weight shift, blinking, eyes on the speaker, lip-sync and small hand gestures",
        "jump" or "celebrate" => "Anticipation crouch → take-off stretch → land and squash (+ boing / thud sounds)",
        "fall" => "Tip over with a whoosh, land flat with a bonk",
        "scared" => "Nervous clasped hands, head pulled in, trembling with shiver lines",
        "sit" => "Sits down (people on the ground / stool, animals sit or lie)",
        "read" => "Sits on a mat with an open book in both hands over the lap, head bowed, eyes on the page",
        _ => "Body animation preset used by the 2D and 3D renderers",
    };

    private static readonly (string Id, string Name, string Desc, string[] Tags)[] Effects =
    {
        ("fireflies", "Fireflies", "Drifting, blinking yellow-green lights over the grass in night / spooky outdoor scenes", new[] { "night", "insects", "glow" }),
        ("fog", "Fog", "Layered ground fog (spooky scenes, far distance haze)", new[] { "fog", "weather", "spooky" }),
        ("lampglow", "Lamp glow", "Soft warm glow around lamps, lanterns and windows at night", new[] { "light", "lamp", "night" }),
        ("moonlight", "Moon and stars", "Moon with a glow halo and stars in night skies", new[] { "night", "sky", "moon" }),
        ("ghosthalo", "Ghost halo", "Pale see-through ghost with a soft cold halo", new[] { "ghost", "glow", "spooky" }),
        ("shiver", "Shiver lines", "Trembling marks beside a scared character", new[] { "scared", "comic", "lines" }),
        ("sweat", "Sweat drop", "A nervous sweat drop on the forehead", new[] { "scared", "face" }),
        ("tears", "Tears", "Tears running down when crying", new[] { "cry", "face" }),
        ("campfire", "Campfire", "A burning campfire with flames (prop)", new[] { "fire", "flame", "light" }),
        ("dissolve", "Dissolve transition", "0.35 s cross-dissolve between scenes, fade in / out at the start and end", new[] { "transition" }),
    };

    private static readonly (string Id, string Desc)[] SoundEffects =
    {
        ("boing", "A spring on take-off (jumps)"), ("thud", "A body landing"), ("thud_heavy", "A heavy body landing"),
        ("bonk", "A hollow knock when someone falls"), ("whoosh", "Air rushing past"), ("zip", "Dashing off"),
        ("punch", "A short thump with a slap"), ("take", "The rising whistle of a fright"),
    };
}
