<#
.SYNOPSIS
  Installs everything Animated Video Studio needs and writes the paths into appsettings.json.

.DESCRIPTION
  Safe to run again at any time: tools that are already installed are skipped.
  Administrator rights (the Windows UAC prompt) are requested only when something must be installed.

    Required : .NET 10 SDK, Python 3.12 (all users), edge-tts, Blender 4.5 LTS, ffmpeg
    Optional : Rhubarb Lip Sync (better mouth movement)
    Realistic: MPFB (MakeHuman for Blender) + the free CC0 MakeHuman asset packs (skins, eyes, hair, clothes,
               lip-sync visemes, face units) - needed only for the "Realistic people" video type.
               Installed into <ToolsDir>\BlenderExtensions so the desktop AND the IIS app pool use the same copy.
    -WithIis : also the .NET 10 Hosting Bundle, and read access for IIS to the tools folder
    -RealisticOnly : install only MPFB + the asset packs. Needs NO Administrator rights (the website runs this
               by itself, also under IIS, when the folder is writable)

  The website runs this script by itself (status bar -> "Install missing tools", or automatically
  at startup), and start-website.cmd runs it before starting the website.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\install-tools.ps1
  powershell -ExecutionPolicy Bypass -File .\install-tools.ps1 -WithIis
  powershell -ExecutionPolicy Bypass -File .\install-tools.ps1 -CheckOnly
#>
[CmdletBinding()]
param(
    [string]$ToolsDir = "C:\Tools",
    [switch]$WithIis,
    [string]$IisSitePath = "C:\inetpub\AnimatedVideoStudio",
    [switch]$SkipRhubarb,
    [switch]$CheckOnly,
    [switch]$Unattended,
    [switch]$RealisticOnly,
    [switch]$SkipRealistic,
    [string]$ExtensionsDir = "",   # where MPFB + packs go (default: <ToolsDir>\BlenderExtensions); the website
                                   # passes its own App_Data\BlenderExtensions when it may not write to ToolsDir
    [string]$LogFile = "",
    # -NoAdmin: install only portable copies (zip downloads) into a folder this user may write to. Needs NO
    # Administrator rights, so the website runs it itself - also under IIS - after you press "Allow" on the setup page.
    #   python  = Python 3.12 (NuGet zip, no setup program) + edge-tts + Pillow
    #   ffmpeg, blender, rhubarb = the usual zip downloads
    [switch]$NoAdmin,
    [string]$Only = ""             # with -NoAdmin: comma-separated list of the parts above ("" = all of them)
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"   # Invoke-WebRequest is many times faster without the progress bar
try {
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
} catch { }

$ProjectDir = $PSScriptRoot
if (-not $LogFile) { $LogFile = Join-Path $ProjectDir "App_Data\install.log" }
New-Item -ItemType Directory -Force -Path (Split-Path $LogFile) | Out-Null
# live download status (file, bytes, total, speed) that the website shows as a speed / progress bar
$ProgressFile = Join-Path (Split-Path $LogFile) "install.progress.json"
# "Cancel" on the website creates this file; the installer stops at the next check (it also works when this
# window runs as Administrator, where the website itself is not allowed to end it)
$CancelFile = Join-Path (Split-Path $LogFile) "install.cancel"

# ---------------------------------------------------------------------------------- versions / downloads
$PythonVersion   = "3.12.10"     # last 3.12 release with a Windows installer
$BlenderSeries   = "4.5"         # LTS
$FfmpegUrl       = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
$RhubarbFallback = "https://github.com/DanielSWolf/rhubarb-lip-sync/releases/download/v1.14.0/Rhubarb-Lip-Sync-1.14.0-Windows.zip"

# Realistic people: MPFB (GPL-3.0, official Blender extension) + MakeHuman asset packs (CC0)
if (-not $ExtensionsDir) {
    $ExtensionsDir = Join-Path $ToolsDir "BlenderExtensions"          # BLENDER_USER_EXTENSIONS for every Blender run
}
$MpfbDir         = Join-Path $ExtensionsDir "user_default\mpfb"
$MpfbDataDir     = Join-Path $ExtensionsDir ".user\user_default\mpfb\data"   # = bpy.utils.extension_path_user("bl_ext.user_default.mpfb")\data
$MpfbFallbackUrl = "https://extensions.blender.org/download/sha256:c075b3e9b94b8e5556a5f03f4653602d02ea306de08126e8f55ed6dee28a2dad/add-on-mpfb-v2.0.18.zip"
$MpfbFallbackSha = "c075b3e9b94b8e5556a5f03f4653602d02ea306de08126e8f55ed6dee28a2dad"
# name, path under asset_packs or functional, size note. The mirrors are speed-tested; the fastest is used first.
$HumanPacks = @(
    @{ Name = "makehuman_system_assets"; Path = "asset_packs/makehuman_system_assets/makehuman_system_assets_cc0.zip"; Mb = 267 },
    @{ Name = "skins01";                 Path = "asset_packs/skins01/skins01_cc0.zip";                                 Mb = 99 },
    @{ Name = "skins02";                 Path = "asset_packs/skins02/skins02_cc0.zip";                                 Mb = 72 },
    @{ Name = "visemes01";               Path = "functional/visemes01.zip";                                            Mb = 1 },
    @{ Name = "faceunits01";             Path = "functional/faceunits01.zip";                                          Mb = 1 }
)
$PackMirrors = @("https://files.makehumancommunity.org/", "https://files2.makehumancommunity.org/")

# ---------------------------------------------------------------------------------- helpers
function Log([string]$Message, [string]$Color = "Gray") {
    $line = "{0:HH:mm:ss}  {1}" -f (Get-Date), $Message
    Write-Host $line -ForegroundColor $Color
    try { Add-Content -LiteralPath $LogFile -Value $line -Encoding UTF8 } catch { }
}

function Stop-IfCancelled {
    if (-not (Test-Path -LiteralPath $CancelFile)) { return }
    Remove-Item -LiteralPath $CancelFile -Force -ErrorAction SilentlyContinue
    Log ""
    Log "=== Cancelled by you - the installer stopped. ===" "Yellow"
    Log "What was already installed stays installed; press Install again later to continue." "Yellow"
    Write-Progress-File "" 0 0 0 $true
    exit 4
}

function Test-Admin {
    $p = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
    return $p.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

# Runs a program, sends its output to the log, never throws because of text on stderr (PowerShell 5.1 quirk)
function Invoke-Native([string]$Exe, [string[]]$ArgList, [switch]$Quiet) {
    $old = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $out = @(& $Exe @ArgList 2>&1 | ForEach-Object { "$_" })
        $code = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $old
    }
    if (-not $Quiet) {
        foreach ($l in $out) { if ($l.Trim()) { Log "    $l" "DarkGray" } }
    }
    return [pscustomobject]@{ Code = $code; Output = $out }
}

function Expand-Glob([string]$Pattern) {
    return @(Get-ChildItem -Path $Pattern -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | ForEach-Object { $_.FullName })
}

function First-Existing([string[]]$Candidates) {
    foreach ($c in $Candidates) {
        if ($c -and (Test-Path -LiteralPath $c -PathType Leaf)) { return $c }
    }
    return $null
}

function On-Path([string]$Exe, [switch]$AllowWindowsApps) {
    $cmds = @(Get-Command $Exe -CommandType Application -ErrorAction SilentlyContinue)
    foreach ($c in $cmds) {
        # WindowsApps\python.exe is only the Microsoft Store shortcut, not a real Python
        if (-not $AllowWindowsApps -and $c.Source -match '\\WindowsApps\\') { continue }
        return $c.Source
    }
    return $null
}

function Download([string]$Url, [string]$OutFile) {
    try {
        Download-Big $Url $OutFile 0 0   # progress + speed on the page, no minimum speed
        if (Test-Path $OutFile) { return }
    } catch {
        Log "  curl failed ($($_.Exception.Message)) - trying Invoke-WebRequest" "Yellow"
    }
    Invoke-WebRequest -Uri $Url -OutFile $OutFile -UseBasicParsing
}

function Write-Progress-File([string]$Name, [int64]$Bytes, [int64]$Total, [double]$Speed, [bool]$Done) {
    try {
        $json = @{ name = $Name; bytes = $Bytes; total = $Total; speed = [math]::Round($Speed); done = $Done } | ConvertTo-Json -Compress
        $tmp = "$ProgressFile.tmp"
        [IO.File]::WriteAllText($tmp, $json)
        Move-Item -LiteralPath $tmp -Destination $ProgressFile -Force
    } catch { }   # only for display
}

function Get-RemoteSize([string]$Url) {
    try {
        $r = Invoke-WebRequest -Uri $Url -Method Head -UseBasicParsing -TimeoutSec 20
        $len = $r.Headers["Content-Length"]
        if ($len -is [array]) { $len = $len[0] }
        if ($len) { return [int64]$len }
    } catch { }
    return [int64]0
}

function Expand-Zip([string]$Zip, [string]$Dest) {
    New-Item -ItemType Directory -Force -Path $Dest | Out-Null
    $tar = Join-Path $env:SystemRoot "System32\tar.exe"   # much faster than Expand-Archive
    if (Test-Path $tar) {
        $r = Invoke-Native $tar @("-xf", $Zip, "-C", $Dest) -Quiet
        if ($r.Code -eq 0) { return }
    }
    Expand-Archive -LiteralPath $Zip -DestinationPath $Dest -Force
}

# Downloads a zip and makes the folder that holds $ExeRelative become $Target. Returns the exe path.
function Install-FromZip([string]$Url, [string]$Target, [string]$ExeRelative) {
    New-Item -ItemType Directory -Force -Path $ToolsDir | Out-Null
    # temp folder on the same drive as the target, so Move-Item works
    $tmp = Join-Path $ToolsDir ("_download-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
    New-Item -ItemType Directory -Force -Path $tmp | Out-Null
    try {
        $zip = Join-Path $tmp "download.zip"
        Download $Url $zip
        $mb = [math]::Round((Get-Item $zip).Length / 1MB)
        Log "  Unpacking ($mb MB) ..."
        $x = Join-Path $tmp "x"
        Expand-Zip $zip $x
        $leaf = Split-Path $ExeRelative -Leaf
        $exe = Get-ChildItem -Path $x -Recurse -Filter $leaf | Where-Object { $_.Name -eq $leaf } | Select-Object -First 1
        if (-not $exe) { throw "$leaf was not found in the download." }
        $root = $exe.Directory.FullName
        $depth = $ExeRelative.Split('\').Count - 1
        for ($i = 0; $i -lt $depth; $i++) { $root = Split-Path $root }
        if (Test-Path -LiteralPath $Target) { Remove-Item -LiteralPath $Target -Recurse -Force }
        Move-Item -LiteralPath $root -Destination $Target
        return (Join-Path $Target $ExeRelative)
    } finally {
        Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
    }
}

function Winget-Install([string]$Id) {
    $wg = On-Path "winget.exe" -AllowWindowsApps
    if (-not $wg) { Log "  winget is not available on this PC." "Yellow"; return $false }
    Log "  winget install $Id"
    $r = Invoke-Native $wg @("install", "--id", $Id, "-e", "--silent", "--accept-package-agreements", "--accept-source-agreements")
    # -1978335189 = 0x8A15002B "already installed / no newer version"
    return ($r.Code -eq 0 -or $r.Code -eq -1978335189)
}

# ---------------------------------------------------------------------------------- detection
function Find-Dotnet10 {
    $d = On-Path "dotnet.exe"
    if (-not $d) { $d = First-Existing @("$env:ProgramFiles\dotnet\dotnet.exe") }
    if (-not $d) { return $null }
    $r = Invoke-Native $d @("--list-sdks") -Quiet
    if (@($r.Output | Where-Object { $_ -match '^10\.' }).Count -gt 0) { return $d }
    return $null
}

function Test-HostingBundle {
    $ancm = Test-Path "$env:ProgramFiles\IIS\Asp.Net Core Module\V2\aspnetcorev2.dll"
    $rt = @(Expand-Glob "$env:ProgramFiles\dotnet\shared\Microsoft.AspNetCore.App\10.*").Count -gt 0
    if ($ancm -and $rt) { return "$env:ProgramFiles\IIS\Asp.Net Core Module\V2" }
    return $null
}

function Find-Python {
    $c = @()
    $c += Expand-Glob "$env:ProgramFiles\Python3*\python.exe"
    $c += Expand-Glob "$ToolsDir\Python3*\python.exe"
    $c += Expand-Glob "$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe"
    $c += Expand-Glob "C:\Python3*\python.exe"
    $p = First-Existing $c
    if (-not $p) { $p = On-Path "python.exe" }
    return $p
}

function Find-EdgeTts([string]$Python) {
    $c = @()
    if ($Python) { $c += (Join-Path (Split-Path $Python) "Scripts\edge-tts.exe") }
    $c += Expand-Glob "$env:ProgramFiles\Python3*\Scripts\edge-tts.exe"
    $c += Expand-Glob "$env:LOCALAPPDATA\Programs\Python\Python3*\Scripts\edge-tts.exe"
    $c += Expand-Glob "$env:APPDATA\Python\Python3*\Scripts\edge-tts.exe"
    $p = First-Existing $c
    if (-not $p) { $p = On-Path "edge-tts.exe" }
    return $p
}

function Find-Blender {
    $c = @("$ToolsDir\Blender\blender.exe")
    $c += Expand-Glob "$env:ProgramFiles\Blender Foundation\Blender*\blender.exe"
    $c += Expand-Glob "$ToolsDir\blender-*\blender.exe"
    $p = First-Existing $c
    if (-not $p) { $p = On-Path "blender.exe" }
    return $p
}

function Find-Ffmpeg {
    $p = First-Existing @("$ToolsDir\ffmpeg\bin\ffmpeg.exe", "C:\ffmpeg\bin\ffmpeg.exe",
        "$env:ProgramFiles\ffmpeg\bin\ffmpeg.exe", "$env:LOCALAPPDATA\Microsoft\WinGet\Links\ffmpeg.exe")
    if (-not $p) { $p = On-Path "ffmpeg.exe" }
    return $p
}

function Find-Rhubarb {
    $c = @("$ToolsDir\Rhubarb-Lip-Sync\rhubarb.exe")
    $c += Expand-Glob "$ToolsDir\Rhubarb*\rhubarb.exe"
    $p = First-Existing $c
    if (-not $p) { $p = On-Path "rhubarb.exe" }
    return $p
}

function Find-Mpfb {
    $m = Join-Path $MpfbDir "blender_manifest.toml"
    if (Test-Path -LiteralPath $m) { return $MpfbDir }
    return $null
}

# Names of the asset packs that are not unpacked yet
function Get-MissingPacks {
    return @($HumanPacks | Where-Object { -not (Test-Path -LiteralPath (Join-Path $MpfbDataDir (".pack-" + $_.Name))) } | ForEach-Object { $_.Name })
}

function Test-Writable([string]$Dir) {
    try {
        New-Item -ItemType Directory -Force -Path $Dir | Out-Null
        $probe = Join-Path $Dir (".write-test-" + [guid]::NewGuid().ToString("N").Substring(0, 6))
        Set-Content -LiteralPath $probe -Value "ok" -Encoding ASCII
        Remove-Item -LiteralPath $probe -Force
        return $true
    } catch {
        return $false
    }
}

# MPFB from the official Blender extensions site (sha256 checked), unpacked as an extension of the
# "user_default" repository inside $ExtensionsDir. No Blender start and no Administrator rights needed.
function Install-Mpfb {
    $url = $MpfbFallbackUrl; $sha = $MpfbFallbackSha
    try {
        $list = Invoke-RestMethod -Uri "https://extensions.blender.org/api/v1/extensions/" -UseBasicParsing
        $e = @($list.data | Where-Object { $_.id -eq "mpfb" }) | Select-Object -First 1
        if ($e -and [version]$e.blender_version_min -le [version]"$BlenderSeries.0") {
            $url = $e.archive_url
            $sha = ("$($e.archive_hash)" -replace '^sha256:', '').ToLowerInvariant()
            Log "  Newest MPFB on extensions.blender.org: $($e.version)"
        }
    } catch {
        Log "  Extension list not reachable - using MPFB 2.0.18" "Yellow"
    }
    New-Item -ItemType Directory -Force -Path $ExtensionsDir | Out-Null
    $tmp = Join-Path $ExtensionsDir ("_download-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
    New-Item -ItemType Directory -Force -Path $tmp | Out-Null
    try {
        $zip = Join-Path $tmp "mpfb.zip"
        Download $url $zip
        $got = (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($sha -and $got -ne $sha) { throw "The MPFB download is damaged (checksum mismatch) - try again." }
        $x = Join-Path $tmp "x"
        Expand-Zip $zip $x
        $manifest = Get-ChildItem -Path $x -Recurse -Filter "blender_manifest.toml" | Select-Object -First 1
        if (-not $manifest) { throw "blender_manifest.toml not found in the MPFB download." }
        if (Test-Path -LiteralPath $MpfbDir) { Remove-Item -LiteralPath $MpfbDir -Recurse -Force }
        New-Item -ItemType Directory -Force -Path (Split-Path $MpfbDir) | Out-Null
        Move-Item -LiteralPath $manifest.Directory.FullName -Destination $MpfbDir
        Log "  MPFB installed in $MpfbDir"
    } finally {
        Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
    }
}

# Measures how fast a mirror sends data (downloads the first 2 MB, at most 20 s). Returns bytes/second, 0 = failed.
function Measure-Mirror([string]$Url, [string]$ProbeFile) {
    $curl = Join-Path $env:SystemRoot "System32\curl.exe"
    if (-not (Test-Path $curl)) { return 1 }
    try {
        $out = & $curl -s -L --fail -r 0-2097151 --connect-timeout 10 --max-time 20 -o $ProbeFile -w "%{http_code} %{speed_download}" $Url
        Remove-Item -LiteralPath $ProbeFile -Force -ErrorAction SilentlyContinue
        $parts = "$out".Trim().Split(" ")
        if ($parts.Count -ge 2 -and ($parts[0] -eq "200" -or $parts[0] -eq "206")) {
            return [double]::Parse($parts[1], [Globalization.CultureInfo]::InvariantCulture)
        }
    } catch { }
    return 0
}

# Big download with live speed / progress (website status bar + log), a too-slow guard and resume.
# $MinSpeed (bytes/s): give up when slower than this for 60 s (0 = never). Throws when it fails.
function Download-Big([string]$Url, [string]$OutFile, [double]$TotalMb, [int]$MinSpeed = 102400) {
    Log "  Downloading $Url"
    $curl = Join-Path $env:SystemRoot "System32\curl.exe"
    if (-not (Test-Path $curl)) { throw "curl.exe not found" }
    $name = [IO.Path]::GetFileName(([uri]$Url).AbsolutePath)
    $total = Get-RemoteSize $Url
    if ($total -le 0 -and $TotalMb -gt 0) { $total = [int64]($TotalMb * 1MB) }
    $errFile = "$OutFile.err"
    # -C - resumes a partial file (also when switching to the other mirror)
    $a = "-L --fail --silent --show-error --connect-timeout 30 --retry 3 --retry-delay 5 -C - "
    if ($MinSpeed -gt 0) { $a += "--speed-limit $MinSpeed --speed-time 60 " }
    $a += "-o `"$OutFile`" `"$Url`""
    $p = Start-Process -FilePath $curl -ArgumentList $a -NoNewWindow -PassThru -RedirectStandardError $errFile
    $null = $p.Handle   # keeps the exit code available after the process ends
    $t0 = Get-Date; $lastLog = $t0
    $samples = New-Object System.Collections.Generic.List[object]   # (time, bytes) for a ~6 s average speed
    $speed = 0.0; $bytes = [int64]0
    Write-Progress-File $name 0 $total 0 $false
    while (-not $p.HasExited) {
        Start-Sleep -Milliseconds 1500
        if (Test-Path -LiteralPath $CancelFile) {   # Cancel: stop the download at once
            try { $p.Kill() } catch { }
            Remove-Item -LiteralPath $errFile -Force -ErrorAction SilentlyContinue
            Stop-IfCancelled
        }
        if (Test-Path -LiteralPath $OutFile) { $bytes = (Get-Item -LiteralPath $OutFile).Length }
        $now = Get-Date
        $samples.Add(@($now, $bytes))
        while ($samples.Count -gt 2 -and ($now - $samples[0][0]).TotalSeconds -gt 6) { $samples.RemoveAt(0) }
        $dt = ($now - $samples[0][0]).TotalSeconds
        if ($dt -gt 0.5) { $speed = ($bytes - $samples[0][1]) / $dt }
        Write-Progress-File $name $bytes $total $speed $false
        if (($now - $lastLog).TotalSeconds -ge 10) {
            $tot = if ($total -gt 0) { "{0:N0} MB ({1:N0}%)" -f ($total / 1MB), [math]::Min(100, $bytes * 100.0 / $total) } else { "?" }
            Log ("  {0:N0} of {1} at {2:N1} MB/s" -f ($bytes / 1MB), $tot, ($speed / 1MB))
            $lastLog = $now
        }
    }
    $p.WaitForExit()
    $code = $p.ExitCode
    $err = ""
    if (Test-Path -LiteralPath $errFile) { $err = (Get-Content -LiteralPath $errFile -Raw); Remove-Item -LiteralPath $errFile -Force -ErrorAction SilentlyContinue }
    if (Test-Path -LiteralPath $OutFile) { $bytes = (Get-Item -LiteralPath $OutFile).Length }
    $secs = [math]::Max(0.1, ((Get-Date) - $t0).TotalSeconds)
    Write-Progress-File $name $bytes $total ($bytes / $secs) ($code -eq 0)
    if ($code -ne 0) { throw "download failed (curl exit code $code) $err".Trim() }
    Log ("  Downloaded {0:N0} MB in {1:N0} s ({2:N1} MB/s average)" -f ($bytes / 1MB), $secs, ($bytes / $secs / 1MB))
}

# The asset packs are plain zips that MPFB itself would unpack into its data folder ("install asset pack")
function Install-HumanPacks {
    New-Item -ItemType Directory -Force -Path $MpfbDataDir | Out-Null
    $mirrors = $PackMirrors
    foreach ($p in $HumanPacks) {
        Stop-IfCancelled
        $marker = Join-Path $MpfbDataDir (".pack-" + $p.Name)
        if (Test-Path -LiteralPath $marker) { continue }
        $tmp = Join-Path $ExtensionsDir ("_pack-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
        New-Item -ItemType Directory -Force -Path $tmp | Out-Null
        try {
            $zip = Join-Path $tmp ($p.Name + ".zip")
            # the MakeHuman mirrors differ a lot in speed (one can be 50x slower): use the fastest first
            if ($p.Mb -ge 20) {
                $speeds = @{}
                foreach ($m in $PackMirrors) { $speeds[$m] = Measure-Mirror ($m + $p.Path) (Join-Path $tmp "probe.bin") }
                $mirrors = @($PackMirrors | Sort-Object { - $speeds[$_] })
                Log ("  Mirror speed: " + (($PackMirrors | ForEach-Object { "{0} {1:N1} MB/s" -f ([uri]$_).Host, ($speeds[$_] / 1MB) }) -join ", "))
            }
            $ok = $false
            foreach ($m in $mirrors) {
                try { Download-Big ($m + $p.Path) $zip $p.Mb; $ok = $true; break }
                catch { Log "  $($m) failed: $($_.Exception.Message) - trying the next mirror" "Yellow" }
            }
            if (-not $ok) { throw "Could not download the asset pack $($p.Name) (about $($p.Mb) MB) from either MakeHuman mirror." }
            Log "  Unpacking $($p.Name) ..."
            Expand-Zip $zip $MpfbDataDir
            Set-Content -LiteralPath $marker -Value (Get-Date -Format o) -Encoding ASCII
        } finally {
            Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
}

function Install-Realistic {
    if (-not (Find-Mpfb)) { Install-Mpfb }
    Install-HumanPacks
}

# ---------------------------------------------------------------------------------- one tool each
function Install-Blender {
    $base = "https://download.blender.org/release/Blender$BlenderSeries/"
    $url = $null
    try {
        $html = (Invoke-WebRequest -Uri $base -UseBasicParsing).Content
        $rx = "blender-(" + [regex]::Escape($BlenderSeries) + "\.\d+)-windows-x64\.zip"
        $versions = @([regex]::Matches($html, $rx) | ForEach-Object { [version]$_.Groups[1].Value } | Sort-Object -Unique -Descending)
        if ($versions.Count -gt 0) { $url = $base + "blender-$($versions[0])-windows-x64.zip" }
    } catch {
        Log "  Could not read the Blender download list: $($_.Exception.Message)" "Yellow"
    }
    if ($url) {
        $exe = Install-FromZip $url (Join-Path $ToolsDir "Blender") "blender.exe"
        Log "  Installed $exe"
        return
    }
    if ($NoAdmin) { throw "The Blender download list could not be read. Check the internet connection and try again." }
    if (-not (Winget-Install "BlenderFoundation.Blender.LTS.$BlenderSeries")) {
        if (-not (Winget-Install "BlenderFoundation.Blender")) {
            throw "Download Blender $BlenderSeries LTS from https://www.blender.org/download/lts/"
        }
    }
}

function Install-Ffmpeg {
    try {
        $exe = Install-FromZip $FfmpegUrl (Join-Path $ToolsDir "ffmpeg") "bin\ffmpeg.exe"
        Log "  Installed $exe"
    } catch {
        if ($NoAdmin) { throw }
        Log "  Direct download failed ($($_.Exception.Message)) - trying winget" "Yellow"
        if (-not (Winget-Install "Gyan.FFmpeg.Essentials")) { throw "Download it from https://www.gyan.dev/ffmpeg/builds/" }
    }
}

function Install-Rhubarb {
    $url = $RhubarbFallback
    try {
        $rel = Invoke-RestMethod -Uri "https://api.github.com/repos/DanielSWolf/rhubarb-lip-sync/releases/latest" -UseBasicParsing
        $asset = @($rel.assets | Where-Object { $_.name -match 'Windows' -and $_.name -match '\.zip$' }) | Select-Object -First 1
        if ($asset) { $url = $asset.browser_download_url }
    } catch {
        Log "  GitHub API not reachable - using the known 1.14.0 download" "Yellow"
    }
    $exe = Install-FromZip $url (Join-Path $ToolsDir "Rhubarb-Lip-Sync") "rhubarb.exe"
    Log "  Installed $exe"
}

function Get-State {
    $py = Find-Python
    return @{
        Dotnet  = Find-Dotnet10
        Hosting = if ($WithIis) { Test-HostingBundle } else { "skip" }
        Python  = $py
        EdgeTts = Find-EdgeTts $py
        Blender = Find-Blender
        Ffmpeg  = Find-Ffmpeg
        Rhubarb = Find-Rhubarb
        Mpfb    = Find-Mpfb
        Packs   = @(Get-MissingPacks)
    }
}

function Get-Missing($s) {
    $m = @()
    if (-not $s.Dotnet) { $m += ".NET 10 SDK" }
    if ($WithIis -and -not $s.Hosting) { $m += ".NET Hosting Bundle" }
    if (-not $s.EdgeTts) {
        if (-not $s.Python) { $m += "Python" }
        $m += "edge-tts"
    } elseif ($WithIis -and $s.EdgeTts.StartsWith($env:USERPROFILE, [StringComparison]::OrdinalIgnoreCase)) {
        $m += "Python for all users (IIS can't use $($s.EdgeTts))"
    }
    if (-not $s.Blender) { $m += "Blender" }
    if (-not $s.Ffmpeg) { $m += "ffmpeg" }
    if (-not $s.Rhubarb -and -not $SkipRhubarb) { $m += "Rhubarb (optional)" }
    if (-not $SkipRealistic) {
        if (-not $s.Mpfb) { $m += "MPFB realistic humans" }
        if ($s.Packs.Count -gt 0) { $m += ("human asset packs: " + ($s.Packs -join ", ")) }
    }
    return $m
}

function Show-Summary($s) {
    Log ""
    Log "------------------------------------------------------------------" "Cyan"
    $rows = @(
        @(".NET 10 SDK", $s.Dotnet, $true),
        @("Python", $s.Python, (-not $s.EdgeTts)),
        @("edge-tts", $s.EdgeTts, $true),
        @("Blender", $s.Blender, $true),
        @("ffmpeg", $s.Ffmpeg, $true),
        @("Rhubarb Lip Sync", $s.Rhubarb, $false),
        @("MPFB (realistic)", $s.Mpfb, $false),
        @("Human asset packs", $(if ($s.Packs.Count -eq 0) { $MpfbDataDir } else { $null }), $false)
    )
    if ($WithIis) { $rows += , @(".NET Hosting Bundle", $s.Hosting, $true) }
    foreach ($r in $rows) {
        if ($r[1]) { Log ("  [ OK ]      {0,-20} {1}" -f $r[0], $r[1]) "Green" }
        elseif ($r[2]) { Log ("  [MISSING]   {0,-20}" -f $r[0]) "Red" }
        else { Log ("  [optional]  {0,-20} not installed" -f $r[0]) "Yellow" }
    }
    Log "------------------------------------------------------------------" "Cyan"
}

function Required-Missing($s) {
    return (-not $s.Dotnet) -or (-not $s.EdgeTts) -or (-not $s.Blender) -or (-not $s.Ffmpeg) -or ($WithIis -and -not $s.Hosting)
}

function Set-Json($obj, [string]$name, $value) {
    if ($obj.PSObject.Properties[$name]) {
        if ($obj.$name -ne $value) { $obj.$name = $value; return $true }
        return $false
    }
    $obj | Add-Member -NotePropertyName $name -NotePropertyValue $value
    return $true
}

function Update-AppSettings([string]$File, $s) {
    if (-not (Test-Path -LiteralPath $File)) { return }
    try {
        $json = Get-Content -LiteralPath $File -Raw -Encoding UTF8 | ConvertFrom-Json
        if (-not $json.Studio) { $json | Add-Member -NotePropertyName Studio -NotePropertyValue ([pscustomobject]@{}) }
        $changed = $false
        if ($s.EdgeTts) { if (Set-Json $json.Studio "EdgeTtsPath" $s.EdgeTts) { $changed = $true } }
        if ($s.Blender) { if (Set-Json $json.Studio "BlenderPath" $s.Blender) { $changed = $true } }
        if ($s.Ffmpeg)  { if (Set-Json $json.Studio "FfmpegPath" $s.Ffmpeg) { $changed = $true } }
        $rh = "$($json.Studio.RhubarbPath)".Trim().ToLowerInvariant()
        if ($s.Rhubarb -and @("off", "none", "disabled", "false", "no") -notcontains $rh) {
            if (Set-Json $json.Studio "RhubarbPath" $s.Rhubarb) { $changed = $true }
        }
        if (Set-Json $json.Studio "ToolsFolder" $ToolsDir) { $changed = $true }
        if ($s.Mpfb) { if (Set-Json $json.Studio "BlenderExtensionsFolder" $ExtensionsDir) { $changed = $true } }
        if ($changed) {
            $text = $json | ConvertTo-Json -Depth 20
            [IO.File]::WriteAllText($File, $text, (New-Object Text.UTF8Encoding($false)))
            Log "  Updated tool paths in $File" "Green"
        }
    } catch {
        Log "  Could not update $File : $($_.Exception.Message) (the website still finds the tools by itself)" "Yellow"
    }
}

# ---------------------------------------------------------------------------------- main
Log ""
Log "=== Animated Video Studio - checking required applications ===" "Cyan"
Remove-Item -LiteralPath $CancelFile -Force -ErrorAction SilentlyContinue   # an old "Cancel" does not stop this run
$state = Get-State
$missing = @(Get-Missing $state)

if ($CheckOnly -or $missing.Count -eq 0) {
    Show-Summary $state
    Update-AppSettings (Join-Path $ProjectDir "appsettings.json") $state
    if ($WithIis) { Update-AppSettings (Join-Path $IisSitePath "appsettings.json") $state }
    if (Required-Missing $state) {
        Log "Some required applications are missing. Run this script without -CheckOnly to install them." "Red"
        exit 1
    }
    Log "Everything is installed." "Green"
    exit 0
}

Log ("To install: " + ($missing -join ", ")) "Yellow"

# ---- realistic people only: no Administrator rights needed (also used by the website under IIS) ------
if ($RealisticOnly) {
    if (-not (Test-Writable $ExtensionsDir)) {
        Log "This user can't write to $ExtensionsDir." "Red"
        Log "Run once in an Administrator PowerShell in the project folder:  .\install-tools.ps1 -WithIis" "Red"
        Log "(that installs everything and lets the IIS app pool write there)." "Red"
        exit 3
    }
    $rfail = $null
    Log ""
    Log ">> Realistic people: MPFB + human asset packs (about 450 MB, only once)" "Cyan"
    try { Install-Realistic; Log "   Realistic people - done" "Green" }
    catch { $rfail = $_.Exception.Message; Log "   Realistic people - FAILED: $rfail" "Red" }
    $state = Get-State
    Show-Summary $state
    if ($rfail -or -not $state.Mpfb -or $state.Packs.Count -gt 0) { exit 1 }
    Log "Realistic people are ready. Reload the website page." "Green"
    exit 0
}

if (-not $NoAdmin -and -not (Test-Admin)) {
    Log "Administrator rights are needed - please click 'Yes' in the Windows prompt." "Yellow"
    $a = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$PSCommandPath`"",
           "-ToolsDir", "`"$ToolsDir`"", "-IisSitePath", "`"$IisSitePath`"", "-LogFile", "`"$LogFile`"", "-Unattended")
    if ($WithIis) { $a += "-WithIis" }
    if ($SkipRhubarb) { $a += "-SkipRhubarb" }
    if ($SkipRealistic) { $a += "-SkipRealistic" }
    try {
        $p = Start-Process -FilePath "powershell.exe" -ArgumentList ($a -join " ") -Verb RunAs -Wait -PassThru
    } catch {
        Log "The permission prompt was cancelled - nothing was installed." "Red"
        exit 2
    }
    if ($p.ExitCode -eq 4) { exit 4 }   # cancelled by you
    $state = Get-State
    Show-Summary $state
    Update-AppSettings (Join-Path $ProjectDir "appsettings.json") $state
    if (Required-Missing $state) { exit 1 }
    exit 0
}

# ---- we are Administrator: install what is missing ------------------------------------------------
$failed = New-Object System.Collections.ArrayList

function Step([string]$Name, [scriptblock]$Action) {
    Stop-IfCancelled   # (a setup program that is already running - winget, Python setup - is not cut off half-way)
    Log ""
    Log ">> $Name" "Cyan"
    try {
        & $Action
        Log "   $Name - done" "Green"
    } catch {
        Log "   $Name - FAILED: $($_.Exception.Message)" "Red"
        [void]$failed.Add($Name)
    }
    Stop-IfCancelled
}

New-Item -ItemType Directory -Force -Path $ToolsDir | Out-Null

# ---- -NoAdmin: portable copies only (the website's setup page; also works under IIS) -------------------
function Test-PythonModule([string]$Py, [string]$Module) {
    $r = Invoke-Native $Py @("-c", "import $Module") -Quiet
    return ($r.Code -eq 0)
}

function Pip-Install([string]$Py, [string[]]$Packages) {
    $r = Invoke-Native $Py (@("-m", "pip", "install", "--upgrade", "--disable-pip-version-check", "--no-warn-script-location") + $Packages)
    if ($r.Code -ne 0) { throw "pip install $($Packages -join ' ') failed (exit $($r.Code)). Check the internet connection." }
}

# Python from the official NuGet package: a plain zip with the full Python (no setup program, no admin rights)
function Install-PortablePython {
    $target = Join-Path $ToolsDir "Python312"
    $tmp = Join-Path $ToolsDir ("_download-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
    New-Item -ItemType Directory -Force -Path $tmp | Out-Null
    try {
        $pkg = Join-Path $tmp "python.zip"
        Download "https://www.nuget.org/api/v2/package/python/$PythonVersion" $pkg
        Log "  Unpacking Python ..."
        $x = Join-Path $tmp "x"
        Expand-Zip $pkg $x
        $tools = Join-Path $x "tools"
        if (-not (Test-Path -LiteralPath (Join-Path $tools "python.exe"))) { throw "python.exe was not found in the Python package." }
        if (Test-Path -LiteralPath $target) { Remove-Item -LiteralPath $target -Recurse -Force }
        Move-Item -LiteralPath $tools -Destination $target
    } finally {
        Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
    }
    $py = Join-Path $target "python.exe"
    Log "  Python is in $target - adding pip ..."
    $r = Invoke-Native $py @("-m", "ensurepip", "--upgrade", "--default-pip")
    if ($r.Code -ne 0) { throw "ensurepip failed (exit $($r.Code))." }
    return $py
}

if ($NoAdmin) {
    $want = @("python", "ffmpeg", "blender", "rhubarb")
    if ($Only) { $want = @($Only.Split(",") | ForEach-Object { $_.Trim().ToLowerInvariant() } | Where-Object { $_ }) }
    Log ("Portable install (no Administrator rights) into $ToolsDir : " + ($want -join ", ")) "Cyan"
    if (-not (Test-Writable $ToolsDir)) {
        Log "This user can't write to $ToolsDir - the website picks another folder; or run setup-iis.ps1 as Administrator." "Red"
        exit 3
    }

    if ($want -contains "python") {
        Step "Python + edge-tts + Pillow (portable)" {
            $py = Find-Python
            $edge = Find-EdgeTts $py
            # an existing Python is used only if this user may install packages into it (Program Files: no)
            if ($py -and -not (Test-Writable (Split-Path $py))) {
                Log "  $py can't be changed without Administrator rights - a private copy is installed instead." "Yellow"
                $py = $null; $edge = $null
            }
            if (-not $py) { $py = Install-PortablePython }
            Log "  Using $py"
            if (-not $edge) { Pip-Install $py @("edge-tts", "pillow") }
            elseif (-not (Test-PythonModule $py "PIL")) { Pip-Install $py @("pillow") }
        }
    }
    if ($want -contains "ffmpeg" -and -not $state.Ffmpeg) {
        Step "ffmpeg (portable)" {
            $exe = Install-FromZip $FfmpegUrl (Join-Path $ToolsDir "ffmpeg") "bin\ffmpeg.exe"
            Log "  Installed $exe"
        }
    }
    if ($want -contains "blender" -and -not $state.Blender) {
        Step "Blender $BlenderSeries LTS (portable)" {
            $base = "https://download.blender.org/release/Blender$BlenderSeries/"
            $html = (Invoke-WebRequest -Uri $base -UseBasicParsing).Content
            $rx = "blender-(" + [regex]::Escape($BlenderSeries) + "\.\d+)-windows-x64\.zip"
            $versions = @([regex]::Matches($html, $rx) | ForEach-Object { [version]$_.Groups[1].Value } | Sort-Object -Unique -Descending)
            if ($versions.Count -eq 0) { throw "No Blender $BlenderSeries download found on $base" }
            $exe = Install-FromZip ($base + "blender-$($versions[0])-windows-x64.zip") (Join-Path $ToolsDir "Blender") "blender.exe"
            Log "  Installed $exe"
        }
    }
    if ($want -contains "rhubarb" -and -not $state.Rhubarb) {
        Step "Rhubarb Lip Sync (portable)" {
            $url = $RhubarbFallback
            try {
                $rel = Invoke-RestMethod -Uri "https://api.github.com/repos/DanielSWolf/rhubarb-lip-sync/releases/latest" -UseBasicParsing
                $asset = @($rel.assets | Where-Object { $_.name -match 'Windows' -and $_.name -match '\.zip$' }) | Select-Object -First 1
                if ($asset) { $url = $asset.browser_download_url }
            } catch { Log "  GitHub API not reachable - using the known 1.14.0 download" "Yellow" }
            $exe = Install-FromZip $url (Join-Path $ToolsDir "Rhubarb-Lip-Sync") "rhubarb.exe"
            Log "  Installed $exe"
        }
    }

    $state = Get-State
    Show-Summary $state
    if ($failed.Count -gt 0) {
        Log "Not installed: $($failed -join ', '). See the messages above; press Allow again later to retry." "Red"
        exit 1
    }
    Log "Portable install finished. Reload the website page." "Green"
    exit 0
}

if (-not $state.Dotnet) {
    Step ".NET 10 SDK" {
        if (-not (Winget-Install "Microsoft.DotNet.SDK.10")) {
            throw "Install it from https://dotnet.microsoft.com/download/dotnet/10.0"
        }
    }
}

if ($WithIis -and -not $state.Hosting) {
    Step ".NET 10 Hosting Bundle (IIS)" {
        if (-not (Winget-Install "Microsoft.DotNet.HostingBundle.10")) {
            throw "Install it from https://dotnet.microsoft.com/download/dotnet/10.0 (Hosting Bundle)"
        }
        Log "  Restarting IIS so it loads the ASP.NET Core module ..."
        Invoke-Native "iisreset.exe" @() | Out-Null
    }
}

$needPython = (-not $state.EdgeTts -and -not $state.Python) -or
              ($WithIis -and (-not $state.Python -or $state.Python.StartsWith($env:USERPROFILE, [StringComparison]::OrdinalIgnoreCase)))
if ($needPython) {
    Step "Python $PythonVersion (for all users)" {
        $setup = Join-Path $env:TEMP "python-$PythonVersion-amd64.exe"
        Download "https://www.python.org/ftp/python/$PythonVersion/python-$PythonVersion-amd64.exe" $setup
        Log "  Installing Python silently ..."
        $p = Start-Process -FilePath $setup -ArgumentList "/quiet InstallAllUsers=1 PrependPath=1 Include_test=0" -Wait -PassThru
        Remove-Item $setup -Force -ErrorAction SilentlyContinue
        if ($p.ExitCode -ne 0 -and $p.ExitCode -ne 3010) { throw "Python setup exit code $($p.ExitCode)" }
    }
}

$edgeNeeded = (-not $state.EdgeTts) -or $needPython
if ($edgeNeeded) {
    Step "edge-tts (Microsoft neural voices)" {
        $py = First-Existing @("$env:ProgramFiles\Python312\python.exe")
        if (-not $py) { $py = Find-Python }
        if (-not $py) { throw "Python is not installed." }
        Log "  Using $py"
        $r = Invoke-Native $py @("-m", "pip", "install", "--upgrade", "--disable-pip-version-check", "--no-warn-script-location", "edge-tts", "pillow")
        if ($r.Code -ne 0) { throw "pip install edge-tts pillow failed (exit $($r.Code)). Check the internet connection." }
    }
}

# Pillow draws the "Bengali 2D story cartoon" style (no Blender needed for that style)
$pyForPillow = First-Existing @("$env:ProgramFiles\Python312\python.exe")
if (-not $pyForPillow) { $pyForPillow = Find-Python }
if ($pyForPillow) {
    Step "Pillow (draws the 2D story cartoon)" {
        $r = Invoke-Native $pyForPillow @("-m", "pip", "install", "--upgrade", "--disable-pip-version-check", "--no-warn-script-location", "pillow")
        if ($r.Code -ne 0) { throw "pip install pillow failed (exit $($r.Code)). Check the internet connection." }
    }
}

if (-not $state.Blender) {
    Step "Blender $BlenderSeries LTS" { Install-Blender }
}

if (-not $state.Ffmpeg) {
    Step "ffmpeg" { Install-Ffmpeg }
}

if (-not $state.Rhubarb -and -not $SkipRhubarb) {
    Step "Rhubarb Lip Sync (optional)" { Install-Rhubarb }
}

if (-not $SkipRealistic -and (-not $state.Mpfb -or $state.Packs.Count -gt 0)) {
    Step "Realistic people: MPFB + human asset packs (about 450 MB)" { Install-Realistic }
}

if ($WithIis) {
    Step "Let IIS write the realistic-people folder $ExtensionsDir" {
        # MPFB keeps its cache and logs there, and the website can update the packs itself
        New-Item -ItemType Directory -Force -Path $ExtensionsDir | Out-Null
        $r = Invoke-Native "icacls.exe" @($ExtensionsDir, "/grant", "*S-1-5-32-568:(OI)(CI)M")
        if ($r.Code -ne 0) { throw "icacls failed" }
    }
    Step "Let IIS read $ToolsDir" {
        # IIS_IUSRS (well-known SID S-1-5-32-568) contains every app pool identity
        $r = Invoke-Native "icacls.exe" @($ToolsDir, "/grant", "*S-1-5-32-568:(OI)(CI)RX")
        if ($r.Code -ne 0) { throw "icacls failed" }
    }
}

# ---- result --------------------------------------------------------------------------------------
$state = Get-State
Show-Summary $state
Update-AppSettings (Join-Path $ProjectDir "appsettings.json") $state
if ($WithIis) { Update-AppSettings (Join-Path $IisSitePath "appsettings.json") $state }

if (Required-Missing $state) {
    Log "Some required applications could not be installed: $($failed -join ', '). See the messages above." "Red"
    if ($Unattended) { Start-Sleep -Seconds 8 }
    exit 1
}
if ($failed.Count -gt 0) { Log "Optional parts failed: $($failed -join ', '). The website still works." "Yellow" }
Log "All required applications are installed. Reload the website page." "Green"
if ($Unattended) { Start-Sleep -Seconds 4 }
exit 0
