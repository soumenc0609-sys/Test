<#
.SYNOPSIS
  Makes the deployment package of Animated Video Studio: one ZIP that installs the website on IIS on this or
  another Windows PC (that PC needs no .NET SDK and no source code).

.DESCRIPTION
  No Administrator rights needed. Steps:
    1. dotnet publish (Release) into dist\AnimatedVideoStudio-<version>\app
    2. adds the installer scripts (deploy\*.ps1, install-tools.ps1, enable-phone-mic.ps1) and docs\DEPLOYMENT.md
    3. -WithReferences: also the reference videos (reference*.mp4, for Compare) - about 380 MB more
    4. checks the package: every file the website needs is there, and the published website really starts and
       answers (on a free port, with its own temporary data folder and the SQLite database, so nothing is written to
       your real videos or to Animation_DB)
    5. dist\AnimatedVideoStudio-<version>.zip  (-NoZip: only the folder)

  On the target PC: unzip, then in an Administrator PowerShell:
      powershell -ExecutionPolicy Bypass -File .\install-on-iis.ps1

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\make-package.ps1
  powershell -ExecutionPolicy Bypass -File .\make-package.ps1 -WithReferences
#>
param(
    [string]$Version = (Get-Date -Format "yyyy.M.d.HHmm"),
    [string]$OutDir = "",
    [switch]$WithReferences,
    [switch]$NoZip,
    [switch]$SkipSmokeTest
)

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
if (-not $OutDir) { $OutDir = Join-Path $root "dist" }
$name = "AnimatedVideoStudio-$Version"
$pkg = Join-Path $OutDir $name
$app = Join-Path $pkg "app"

function Step($text) { Write-Host "`n== $text" -ForegroundColor Cyan }

if (Test-Path $pkg) { Remove-Item -Recurse -Force $pkg }
New-Item -ItemType Directory -Force -Path $app | Out-Null

Step "1. Publishing version $Version"
dotnet publish "$root\AnimatedVideoStudio.csproj" -c Release -o $app "-p:Version=$Version" -p:UseAppHost=false --nologo -v:minimal
if ($LASTEXITCODE -ne 0) { throw "dotnet publish failed" }
# never ship this PC's data or settings in the package
foreach ($x in @("App_Data", "logs", "appsettings.Development.json", "appsettings.Production.json")) {
    $p = Join-Path $app $x
    if (Test-Path $p) { Remove-Item -Recurse -Force $p }
}
Get-ChildItem $app -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force
# the database connection in appsettings.json names THIS PC's SQL Server: the package carries an empty one -
# install-on-iis.ps1 writes the target PC's server into appsettings.Production.json (kept on updates)
$settings = Join-Path $app "appsettings.json"
$json = Get-Content $settings -Raw -Encoding UTF8 | ConvertFrom-Json
$json.Studio.DatabaseConnection = ""
[IO.File]::WriteAllText($settings, ($json | ConvertTo-Json -Depth 20), (New-Object Text.UTF8Encoding($false)))

Step "2. Installer scripts and documents"
Copy-Item "$root\deploy\install-on-iis.ps1", "$root\deploy\backup-studio.ps1" $pkg
Copy-Item "$root\install-tools.ps1", "$root\enable-phone-mic.ps1" $pkg
Copy-Item "$root\docs\DEPLOYMENT.md" (Join-Path $pkg "README-DEPLOYMENT.md")
if ($WithReferences) {
    Step "3. Reference videos (for Compare)"
    $refDir = Join-Path $pkg "references"
    New-Item -ItemType Directory -Force -Path $refDir | Out-Null
    Get-ChildItem $root -Filter "reference*.mp4" | ForEach-Object { Copy-Item $_.FullName $refDir; Write-Host "  $($_.Name)" }
}

Step "4. Checking the package"
$must = @(
    "app\AnimatedVideoStudio.dll", "app\web.config", "app\appsettings.json", "app\wwwroot\index.html",
    "app\wwwroot\js\app.js", "app\wwwroot\js\assets.js", "app\wwwroot\css\site.css",
    "app\Renderer2D\render2d.py", "app\Renderer2D\camera_selftest.py", "app\LipSync\lipsync.py",
    "app\BlenderScripts\make_cartoon.py", "app\BlenderScripts\make_realistic.py", "app\PhotoAnalysis\analyze_photo.py",
    "app\install-tools.ps1",
    "install-on-iis.ps1", "backup-studio.ps1", "install-tools.ps1", "enable-phone-mic.ps1", "README-DEPLOYMENT.md"
)
$missing = $must | Where-Object { -not (Test-Path (Join-Path $pkg $_)) }
if ($missing) { throw "The package is missing: $($missing -join ', ')" }
$leaked = Get-ChildItem $app -Recurse -File | Where-Object { $_.Extension -in ".mp4", ".db", ".bak" -or $_.FullName -like "*\App_Data\*" }
if ($leaked) { throw "The package contains data it must not: $($leaked.FullName -join ', ')" }
Write-Host "  all $($must.Count) required files present, no videos / databases inside"

if (-not $SkipSmokeTest) {
    # the published website starts and answers - in a temporary copy, with its own data folder and SQLite
    $tmp = Join-Path ([IO.Path]::GetTempPath()) ("avs-smoke-" + [Guid]::NewGuid().ToString("N").Substring(0, 8))
    Copy-Item $app $tmp -Recurse
    $l = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 0); $l.Start(); $port = $l.LocalEndpoint.Port; $l.Stop()
    # (the package's appsettings.json has no database server, so this copy uses a SQLite file in its own App_Data)
    $proc = $null
    try {
        # (started inside try: whatever goes wrong, finally stops it - no website left running in the background)
        $env:Studio__AutoInstallMissingTools = "false"
        $proc = Start-Process dotnet -ArgumentList "`"$tmp\AnimatedVideoStudio.dll`" --urls http://127.0.0.1:$port --contentRoot `"$tmp`"" `
            -WorkingDirectory $tmp -PassThru -WindowStyle Hidden
        Remove-Item Env:\Studio__AutoInstallMissingTools -ErrorAction SilentlyContinue
        $about = $null
        for ($i = 0; $i -lt 60 -and -not $about; $i++) {
            Start-Sleep -Milliseconds 500
            try { $about = Invoke-RestMethod "http://127.0.0.1:$port/api/about" -TimeoutSec 3 } catch { }
        }
        if (-not $about) { throw "The published website did not start (http://127.0.0.1:$port)." }
        $page = Invoke-WebRequest "http://127.0.0.1:$port/" -UseBasicParsing -TimeoutSec 10
        if ($page.StatusCode -ne 200 -or $page.Content -notmatch "js/app\.js") { throw "The start page did not load." }
        if ($about.version -ne $Version) { throw "The website reports version $($about.version), expected $Version." }
        if (-not $about.dataWritable) { throw "The website could not write its data folder." }
        Write-Host "  the published website starts: version $($about.version), database $($about.database), page OK"
    }
    finally {
        if ($proc) { Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue }
        Start-Sleep -Seconds 1
        Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
    }
}

@{ version = $Version; made = (Get-Date).ToString("s"); references = [bool]$WithReferences } |
    ConvertTo-Json | Set-Content (Join-Path $pkg "package.json") -Encoding UTF8

if (-not $NoZip) {
    Step "5. ZIP"
    $zip = Join-Path $OutDir "$name.zip"
    if (Test-Path $zip) { Remove-Item -Force $zip }
    Compress-Archive -Path (Join-Path $pkg "*") -DestinationPath $zip -CompressionLevel Optimal
    Write-Host ("  {0}  ({1:N0} MB)" -f $zip, ((Get-Item $zip).Length / 1MB))
}
Write-Host "`nPackage ready: $pkg" -ForegroundColor Green
Write-Host "On the target PC (Administrator PowerShell, in the unzipped folder):  powershell -ExecutionPolicy Bypass -File .\install-on-iis.ps1"
