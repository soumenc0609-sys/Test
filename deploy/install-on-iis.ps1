<#
.SYNOPSIS
  Installs (or updates) Animated Video Studio on IIS from the deployment package. Run it in the unzipped package
  folder, in an Administrator PowerShell:

      powershell -ExecutionPolicy Bypass -File .\install-on-iis.ps1
      powershell -ExecutionPolicy Bypass -File .\install-on-iis.ps1 -SqlServer ".\SQLEXPRESS" -Port 8085
      powershell -ExecutionPolicy Bypass -File .\install-on-iis.ps1 -UseSqlite          # no SQL Server on this PC
      powershell -ExecutionPolicy Bypass -File .\install-on-iis.ps1 -Rollback           # back to the version before

.DESCRIPTION
  Safe to run again (an update = the same command with a newer package). It:
    1. turns on IIS (+ Application Initialization) when missing, and installs the tools (install-tools.ps1 -WithIis:
       .NET 10 Hosting Bundle, Python, edge-tts, Blender, ffmpeg ...) unless -SkipTools
    2. stops the website - a video being made waits and continues after the update (its voices and drawn frames
       are kept) - and keeps a copy of the running version for -Rollback
    3. copies the new version; your videos, characters and settings (App_Data, appsettings.Production.json) are never
       touched
    4. this PC's settings go into appsettings.Production.json (made once, kept on updates): the SQL Server database
    5. app pool: no idle stop, no timed recycling, NO overlapping recycling (two copies of the website would draw
       the same video twice), 2 minutes to finish cleanly on a stop, always running + preload (videos waiting after a
       restart continue without anybody opening the page)
    6. the app pool may write App_Data, and may use the SQL Server database (login + db_owner on Animation_DB;
       the database is created when missing)
    7. the reference videos of the package go to App_Data\references (for Compare)
    8. starts it and checks it: the page loads, the right version answers, the database is the SQL Server one (not
       the SQLite fallback), App_Data is writable
#>
param(
    [string]$SiteName = "AnimatedVideoStudio",
    [int]$Port = 8085,
    [string]$Target = "C:\inetpub\AnimatedVideoStudio",
    [string]$SqlServer = ".\SQLEXPRESS",
    [string]$Database = "Animation_DB",
    [switch]$UseSqlite,
    [string]$AppPoolUser = "",          # a Windows account instead of IIS AppPool\<site> (e.g. to use the graphics card)
    [string]$AppPoolPassword = "",
    [switch]$SkipTools,
    [switch]$OpenFirewall,              # let other PCs / phones in the home network open the site
    [int]$HttpsPort = 8443,
    [switch]$NoHttps,
    [switch]$Rollback
)

$ErrorActionPreference = "Stop"
$here = $PSScriptRoot
$app = Join-Path $here "app"
$previous = "$Target.previous"
$pool = "IIS AppPool\$SiteName"

function Step($text) { Write-Host "`n== $text" -ForegroundColor Cyan }
function Warn($text) { Write-Host "  ! $text" -ForegroundColor Yellow }

$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw "Please run this script in an Administrator PowerShell."
}
if (-not $Rollback -and -not (Test-Path (Join-Path $app "AnimatedVideoStudio.dll"))) {
    throw "No website in '$app'. Run this script in the unzipped package folder (made by make-package.ps1)."
}
$pkgInfo = if (Test-Path (Join-Path $here "package.json")) { Get-Content (Join-Path $here "package.json") -Raw | ConvertFrom-Json } else { $null }

# ------------------------------------------------------------------------------------------- 1. IIS + tools
Step "1. IIS and the tools"
$features = @("IIS-WebServerRole", "IIS-WebServer", "IIS-DefaultDocument", "IIS-StaticContent", "IIS-HttpErrors",
    "IIS-RequestFiltering", "IIS-ApplicationInit", "IIS-ManagementConsole")
$off = @($features | Where-Object { (Get-WindowsOptionalFeature -Online -FeatureName $_).State -ne "Enabled" })
if ($off.Count -gt 0) {
    Write-Host "  turning on: $($off -join ', ')"
    Enable-WindowsOptionalFeature -Online -FeatureName $off -All -NoRestart | Out-Null
}
Import-Module WebAdministration
if (-not $SkipTools -and -not $Rollback) {
    & (Join-Path $here "install-tools.ps1") -WithIis -IisSitePath $Target -Unattended
    if ($LASTEXITCODE -ne 0) { Warn "Some tools are missing - the website's status bar shows which." }
}

# ------------------------------------------------------------------------------------------- 2. stop + keep the old version
$poolPath = "IIS:\AppPools\$SiteName"
$sitePath = "IIS:\Sites\$SiteName"
if ((Test-Path $poolPath) -and (Get-WebAppPoolState -Name $SiteName).Value -ne "Stopped") {
    Step "2. Stopping the website (a video being made continues after the update)"
    Stop-WebAppPool -Name $SiteName
    for ($i = 0; $i -lt 150 -and (Get-WebAppPoolState -Name $SiteName).Value -ne "Stopped"; $i++) { Start-Sleep -Seconds 1 }
}

# robocopy: 0-7 = success, 8+ = failure. App_Data (videos, characters, database file, jobs) and this PC's settings
# are never copied over or deleted.
function Copy-Site($from, $to) {
    robocopy $from $to /MIR /XD App_Data logs /XF appsettings.Production.json /NFL /NDL /NJH /NJS /NP /R:3 /W:2 | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "Copying $from -> $to failed (robocopy $LASTEXITCODE)" }
}

if ($Rollback) {
    if (-not (Test-Path (Join-Path $previous "AnimatedVideoStudio.dll"))) { throw "There is no earlier version in $previous." }
    Step "3. Going back to the earlier version"
    Copy-Site $previous $Target
} else {
    if (Test-Path (Join-Path $Target "AnimatedVideoStudio.dll")) {
        Write-Host "  keeping the running version in $previous (for -Rollback)"
        Copy-Site $Target $previous
    }
    # ------------------------------------------------------------------------------------------- 3. copy
    Step "3. Copying version $(if ($pkgInfo) { $pkgInfo.version } else { '?' }) to $Target"
    New-Item -ItemType Directory -Force -Path $Target | Out-Null
    Copy-Site $app $Target
}

# ------------------------------------------------------------------------------------------- 4. this PC's settings
Step "4. Settings of this PC (appsettings.Production.json)"
$prod = Join-Path $Target "appsettings.Production.json"
$conn = if ($UseSqlite) { "" } else { "Server=$SqlServer;Database=$Database;Integrated Security=True;TrustServerCertificate=True;Connect Timeout=10" }
if (Test-Path $prod) {
    $p = Get-Content $prod -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($PSBoundParameters.ContainsKey("SqlServer") -or $PSBoundParameters.ContainsKey("Database") -or $UseSqlite) {
        if (-not $p.Studio) { $p | Add-Member -NotePropertyName Studio -NotePropertyValue ([pscustomobject]@{}) }
        if ($p.Studio.PSObject.Properties["DatabaseConnection"]) { $p.Studio.DatabaseConnection = $conn }
        else { $p.Studio | Add-Member -NotePropertyName DatabaseConnection -NotePropertyValue $conn }
        [IO.File]::WriteAllText($prod, ($p | ConvertTo-Json -Depth 20), (New-Object Text.UTF8Encoding($false)))
        Write-Host "  database setting changed"
    } else {
        Write-Host "  kept (already there)"
        $conn = "$($p.Studio.DatabaseConnection)"
    }
} else {
    $p = [pscustomobject]@{ Studio = [pscustomobject]@{ DatabaseConnection = $conn } }
    [IO.File]::WriteAllText($prod, ($p | ConvertTo-Json -Depth 20), (New-Object Text.UTF8Encoding($false)))
    Write-Host "  made: database = $(if ($conn) { "$SqlServer / $Database" } else { 'SQLite file in App_Data' })"
}

# ------------------------------------------------------------------------------------------- 5. app pool + site
Step "5. App pool and website"
if (-not (Test-Path $poolPath)) { New-WebAppPool -Name $SiteName | Out-Null }
Set-ItemProperty $poolPath -Name managedRuntimeVersion -Value ""                        # ASP.NET Core
Set-ItemProperty $poolPath -Name startMode -Value "AlwaysRunning"
Set-ItemProperty $poolPath -Name processModel.idleTimeout -Value ([TimeSpan]::Zero)
Set-ItemProperty $poolPath -Name processModel.loadUserProfile -Value $true
Set-ItemProperty $poolPath -Name processModel.shutdownTimeLimit -Value ([TimeSpan]::FromMinutes(2))
Set-ItemProperty $poolPath -Name recycling.periodicRestart.time -Value ([TimeSpan]::Zero)
Set-ItemProperty $poolPath -Name recycling.disallowOverlappingRotation -Value $true
if ($AppPoolUser) {
    Set-ItemProperty $poolPath -Name processModel -Value @{ userName = $AppPoolUser; password = $AppPoolPassword; identityType = 3 }
    $pool = $AppPoolUser
    Write-Host "  app pool runs as $AppPoolUser"
}
if (-not (Test-Path $sitePath)) {
    New-Website -Name $SiteName -Port $Port -PhysicalPath $Target -ApplicationPool $SiteName | Out-Null
    Write-Host "  website made on port $Port"
}
Set-ItemProperty $sitePath -Name applicationDefaults.preloadEnabled -Value $true

# ------------------------------------------------------------------------------------------- 6. rights
Step "6. Rights (App_Data, database)"
$data = Join-Path $Target "App_Data"
New-Item -ItemType Directory -Force -Path $data | Out-Null
icacls $data /grant "${pool}:(OI)(CI)M" | Out-Null
icacls $Target /grant "${pool}:(OI)(CI)RX" | Out-Null
if ($conn) {
    try {
        $master = New-Object System.Data.SqlClient.SqlConnection "Server=$SqlServer;Database=master;Integrated Security=True;Connect Timeout=10"
        $master.Open()
        $q = $master.CreateCommand()
        $db = $Database.Replace("]", "]]"); $login = $pool.Replace("]", "]]")
        $q.CommandText = "IF DB_ID(N'$($Database.Replace("'", "''"))') IS NULL CREATE DATABASE [$db];" +
            "IF SUSER_ID(N'$($pool.Replace("'", "''"))') IS NULL CREATE LOGIN [$login] FROM WINDOWS;"
        [void]$q.ExecuteNonQuery()
        $master.ChangeDatabase($Database)
        $q.CommandText = "IF USER_ID(N'$($pool.Replace("'", "''"))') IS NULL CREATE USER [$login] FOR LOGIN [$login];" +
            "ALTER ROLE db_owner ADD MEMBER [$login];"
        [void]$q.ExecuteNonQuery()
        $master.Close()
        Write-Host "  $pool may use $SqlServer / $Database"
    } catch {
        Warn "Could not give the app pool access to the SQL Server database: $($_.Exception.Message)"
        Warn "The website then keeps its library in a SQLite file. Fix it in SQL Server Management Studio (as an administrator):"
        Warn "  CREATE LOGIN [$pool] FROM WINDOWS;  USE [$Database];  CREATE USER [$pool] FOR LOGIN [$pool];  ALTER ROLE db_owner ADD MEMBER [$pool];"
    }
}

# ------------------------------------------------------------------------------------------- 7. reference videos
$refs = Join-Path $here "references"
if ((Test-Path $refs) -and -not $Rollback) {
    Step "7. Reference videos (Compare)"
    robocopy $refs (Join-Path $data "references") *.mp4 /XO /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) { Warn "Copying the reference videos failed." } else { Write-Host "  in $data\references" }
}

# ------------------------------------------------------------------------------------------- 8. start + check
Step "8. Starting and checking"
if ((Get-WebAppPoolState -Name $SiteName).Value -ne "Started") { Start-WebAppPool -Name $SiteName }
if ((Get-WebsiteState -Name $SiteName).Value -ne "Started") { Start-Website -Name $SiteName }
if (-not $NoHttps -and (Test-Path (Join-Path $here "enable-phone-mic.ps1"))) {
    try { & (Join-Path $here "enable-phone-mic.ps1") -SiteName $SiteName -HttpsPort $HttpsPort -Target $Target }
    catch { Warn "https for the phone microphone was not set up: $($_.Exception.Message)" }
}
if ($OpenFirewall) {
    if (-not (Get-NetFirewallRule -DisplayName "Animated Video Studio ($Port)" -ErrorAction SilentlyContinue)) {
        New-NetFirewallRule -DisplayName "Animated Video Studio ($Port)" -Direction Inbound -Protocol TCP -LocalPort $Port -Action Allow -Profile Private | Out-Null
    }
    Write-Host "  firewall open for port $Port (private networks)"
}

$bindingPort = (Get-WebBinding -Name $SiteName -Protocol http | Select-Object -First 1).bindingInformation.Split(":")[1]
$url = "http://localhost:$bindingPort"
$about = $null
for ($i = 0; $i -lt 60 -and -not $about; $i++) {
    Start-Sleep -Seconds 2
    try { $about = Invoke-RestMethod "$url/api/about" -TimeoutSec 10 } catch { }
}
$problems = @()
if (-not $about) {
    $problems += "The website does not answer at $url. Look in Event Viewer -> Windows Logs -> Application (IIS AspNetCore Module), or set stdoutLogEnabled=""true"" in $Target\web.config."
} else {
    $page = try { Invoke-WebRequest "$url/" -UseBasicParsing -TimeoutSec 15 } catch { $null }
    if (-not $page -or $page.StatusCode -ne 200) { $problems += "The start page does not load." }
    if ($pkgInfo -and -not $Rollback -and $about.version -ne $pkgInfo.version) { $problems += "The website reports version $($about.version), the package is $($pkgInfo.version) (an old copy still running?)." }
    if (-not $about.dataWritable) { $problems += "The app pool may not write $data." }
    if ($about.sqlServerConfigured -and -not $about.usesSqlServer) {
        $problems += "The website could not log in to SQL Server and uses the SQLite file instead (see step 6)."
    }
    Write-Host ("  version {0} | {1} | database: {2} | {3} reference video(s) | {4} finished, {5} waiting video(s)" -f `
        $about.version, $about.identity, $about.database, $about.references, $about.videos.finished, $about.videos.waiting)
}
if ($problems) {
    $problems | ForEach-Object { Warn $_ }
    Write-Host "`nInstalled with problems (above). Run the script again after fixing them." -ForegroundColor Yellow
    exit 1
}
Write-Host "`nDone! Open $url" -ForegroundColor Green
if ($OpenFirewall) {
    $ip = (Get-NetIPAddress -AddressFamily IPv4 -PrefixOrigin Dhcp -ErrorAction SilentlyContinue | Select-Object -First 1).IPAddress
    if ($ip) { Write-Host "From other devices at home: http://${ip}:$bindingPort" }
}
Write-Host "Back up your videos and characters regularly:  .\backup-studio.ps1"
