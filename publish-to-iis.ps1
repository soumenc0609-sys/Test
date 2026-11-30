<#
  Publishes Animated Video Studio to IIS on THIS PC: makes the deployment package (make-package.ps1) and installs it
  with the same installer that is used on other PCs (deploy\install-on-iis.ps1). Run from an Administrator PowerShell:

      powershell -ExecutionPolicy Bypass -File .\publish-to-iis.ps1
      powershell -ExecutionPolicy Bypass -File .\publish-to-iis.ps1 -Port 8090 -Target D:\Sites\VideoStudio
      powershell -ExecutionPolicy Bypass -File .\publish-to-iis.ps1 -SqlServer "RISHAN_PC\SQLEXPRESS"

  Your videos, characters and settings in the site's App_Data / appsettings.Production.json are kept on every update.
  Then open http://localhost:8085. See docs\DEPLOYMENT.md.
#>
param(
    [string]$SiteName = "AnimatedVideoStudio",
    [int]$Port = 8085,
    [string]$Target = "C:\inetpub\AnimatedVideoStudio",
    [string]$SqlServer = ".\SQLEXPRESS",
    [string]$Database = "Animation_DB",
    [switch]$UseSqlite,
    [int]$HttpsPort = 8443,      # https address for the phone / tab microphone (enable-phone-mic.ps1)
    [switch]$NoHttps,
    [switch]$WithReferences,     # also copy the reference videos (Compare) into the site's App_Data\references
    [switch]$SkipTools
)

$ErrorActionPreference = "Stop"
$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw "Please run this script as Administrator."
}

$version = Get-Date -Format "yyyy.M.d.HHmm"
& "$PSScriptRoot\make-package.ps1" -Version $version -NoZip -WithReferences:$WithReferences
if (-not $?) { throw "Making the package failed." }

$install = @{
    SiteName = $SiteName; Port = $Port; Target = $Target; HttpsPort = $HttpsPort
    NoHttps = $NoHttps; SkipTools = $SkipTools; UseSqlite = $UseSqlite
}
# only pass the database when asked: an existing appsettings.Production.json keeps its setting otherwise
if ($PSBoundParameters.ContainsKey("SqlServer")) { $install.SqlServer = $SqlServer }
if ($PSBoundParameters.ContainsKey("Database")) { $install.Database = $Database }
& "$PSScriptRoot\dist\AnimatedVideoStudio-$version\install-on-iis.ps1" @install
exit $LASTEXITCODE
