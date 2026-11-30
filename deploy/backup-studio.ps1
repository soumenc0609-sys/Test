<#
.SYNOPSIS
  Backs up what you made with Animated Video Studio: videos, characters, stories, the asset library, the quality
  reports - the website's App_Data folder - and the SQL Server database Animation_DB.

      powershell -ExecutionPolicy Bypass -File .\backup-studio.ps1
      powershell -ExecutionPolicy Bypass -File .\backup-studio.ps1 -Site "E:\...\AnimatedVideoStudio" -Out "F:\Backups\Studio"

.DESCRIPTION
  * files: copied into <Out>\files (the first time everything, later only what is new or changed - quick). Left out:
    temporary job folders, the recycle bin, downloaded programs and speech models (they are downloaded again)
  * database: a full SQL Server backup <Out>\db\<Database>-<date>.bak; the newest -Keep backups are kept.
    (With the SQLite library the database file is inside App_Data and is copied with the files.)
  No Administrator rights needed when you may read the site folder and are allowed to back up the database.

  Restore (docs/DEPLOYMENT.md, "Restore"): stop the website, copy <Out>\files back into the site's App_Data, and
  RESTORE DATABASE [Animation_DB] FROM DISK = '<the .bak>' WITH REPLACE in SQL Server Management Studio.
#>
param(
    [string]$Site = "C:\inetpub\AnimatedVideoStudio",
    [string]$Out = (Join-Path ([Environment]::GetFolderPath("MyDocuments")) "AnimatedVideoStudio-backup"),
    [int]$Keep = 10,
    [switch]$SkipDatabase
)

$ErrorActionPreference = "Stop"
$data = Join-Path $Site "App_Data"
if (-not (Test-Path $data)) { throw "No App_Data in '$Site'. Give the website folder with -Site." }
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"

Write-Host "== Files: $data -> $Out\files" -ForegroundColor Cyan
$files = Join-Path $Out "files"
New-Item -ItemType Directory -Force -Path $files | Out-Null
# /MIR: the backup copy matches the site (a video you deleted also goes from the backup - the database backups keep
# the history); left out: temp + downloadable folders
robocopy $data $files /MIR /XD jobs .trash pylibs whisper-models BlenderExtensions python compare resolve-zips /XF install.cancel *.tmp `
    /NFL /NDL /NJH /NP /R:2 /W:2 | Select-String -Pattern "^\s*(Dirs|Files|Bytes)\s*:" | ForEach-Object { "  " + $_.Line.Trim() }
if ($LASTEXITCODE -ge 8) { throw "Copying the files failed (robocopy $LASTEXITCODE)." }

if (-not $SkipDatabase) {
    # the site's own setting: appsettings.Production.json (made by install-on-iis.ps1), else appsettings.json
    $conn = ""
    foreach ($f in @("appsettings.Production.json", "appsettings.json")) {
        $p = Join-Path $Site $f
        if ((Test-Path $p) -and -not $conn) {
            $j = Get-Content $p -Raw -Encoding UTF8 | ConvertFrom-Json
            if ($j.Studio -and $j.Studio.PSObject.Properties["DatabaseConnection"]) { $conn = "$($j.Studio.DatabaseConnection)" }
        }
    }
    if (-not $conn) {
        Write-Host "== Database: the SQLite library (App_Data\Animation_DB.db) is in the files above" -ForegroundColor Cyan
    } else {
        $b = New-Object System.Data.SqlClient.SqlConnectionStringBuilder $conn
        $db = $b.InitialCatalog
        Write-Host "== Database: $($b.DataSource) / $db" -ForegroundColor Cyan
        $dbDir = Join-Path $Out "db"
        New-Item -ItemType Directory -Force -Path $dbDir | Out-Null
        $c = New-Object System.Data.SqlClient.SqlConnection $conn
        $c.Open()
        try {
            # SQL Server writes the backup itself (as its service account): let that account write the folder
            $q = $c.CreateCommand()
            $account = $null
            try { $q.CommandText = "SELECT TOP 1 service_account FROM sys.dm_server_services WHERE servicename LIKE 'SQL Server (%'"; $account = $q.ExecuteScalar() } catch { }
            if (-not $account) {
                $inst = if ($b.DataSource -match "\\(.+)$") { $Matches[1] } else { "MSSQLSERVER" }
                $account = if ($inst -eq "MSSQLSERVER") { "NT Service\MSSQLSERVER" } else { "NT Service\MSSQL`$$inst" }
            }
            icacls $dbDir /grant "${account}:(OI)(CI)M" | Out-Null
            $bak = Join-Path $dbDir "$db-$stamp.bak"
            $q.CommandTimeout = 600
            $q.CommandText = "BACKUP DATABASE [$($db.Replace(']', ']]'))] TO DISK = @f WITH COPY_ONLY, INIT, CHECKSUM, NAME = N'Animated Video Studio backup'"
            [void]$q.Parameters.AddWithValue("@f", $bak)
            [void]$q.ExecuteNonQuery()
            $q.Parameters.Clear()
            $q.CommandText = "RESTORE VERIFYONLY FROM DISK = @f WITH CHECKSUM"
            [void]$q.Parameters.AddWithValue("@f", $bak)
            [void]$q.ExecuteNonQuery()
            Write-Host ("  {0}  ({1:N1} MB, checked)" -f $bak, ((Get-Item $bak).Length / 1MB))
        } finally { $c.Close() }
        Get-ChildItem $dbDir -Filter "$db-*.bak" | Sort-Object Name -Descending | Select-Object -Skip $Keep | Remove-Item -Force
    }
}
Write-Host "`nBackup done: $Out" -ForegroundColor Green
