<#
  Gives the IIS website an https:// address so the 🎤 microphone works from a phone / tab / other PC.

  Browsers only allow the microphone on https:// pages (or on this PC via localhost). On http://<PC address>
  they block it without even asking. This script (run once, as Administrator):
    1. makes a self-signed certificate for this PC's name and its network (LAN) addresses,
    2. adds an https binding (port 8443) to the IIS site,
    3. opens that port in the Windows firewall (private / domain networks only),
    4. tells the website its https port (App_Data\https.json), so the page links to it by itself,
    5. puts the certificate on the site (…/phone-certificate.cer) for phones that want to trust it.

      powershell -ExecutionPolicy Bypass -File .\enable-phone-mic.ps1
      powershell -ExecutionPolicy Bypass -File .\enable-phone-mic.ps1 -HttpsPort 9443

  Run it again when the PC gets a new network address (e.g. another Wi-Fi).
  On the phone: open https://<PC address>:8443/ , the browser warns that the certificate is self-made –
  choose "Advanced" › "Continue / Proceed". Then press 🎤: the browser asks for permission to use the microphone.
#>
param(
    [string]$SiteName = "AnimatedVideoStudio",
    [int]$HttpsPort = 8443,
    [string]$Target = "C:\inetpub\AnimatedVideoStudio"
)

$ErrorActionPreference = "Stop"

$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw "Please run this script as Administrator."
}
Import-Module WebAdministration
if (-not (Test-Path "IIS:\Sites\$SiteName")) {
    throw "The IIS site '$SiteName' does not exist yet. Run publish-to-iis.ps1 first."
}

# ---- 1. certificate for this PC's name + every LAN address
$hostName = [System.Net.Dns]::GetHostName()
$ips = @(Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
    Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" -and $_.PrefixOrigin -ne "WellKnown" } |
    Select-Object -ExpandProperty IPAddress -Unique)
$san = @("DNS=$hostName", "DNS=localhost") + ($ips | ForEach-Object { "IPAddress=$_" })
$friendly = "Animated Video Studio (phone microphone)"

# an older certificate of this script (other addresses) is replaced
Get-ChildItem Cert:\LocalMachine\My | Where-Object FriendlyName -eq $friendly | Remove-Item -ErrorAction SilentlyContinue
Write-Host "Making a certificate for: $($san -join ', ')"
$cert = New-SelfSignedCertificate -Subject "CN=$hostName" -FriendlyName $friendly `
    -TextExtension @("2.5.29.17={text}" + ($san -join "&")) `
    -CertStoreLocation Cert:\LocalMachine\My -KeyExportPolicy Exportable -NotAfter (Get-Date).AddYears(5)

# ---- 2. https binding on the site
$binding = Get-WebBinding -Name $SiteName -Protocol https -Port $HttpsPort
if (-not $binding) {
    Write-Host "Adding https on port $HttpsPort to the site $SiteName ..."
    New-WebBinding -Name $SiteName -Protocol https -Port $HttpsPort -IPAddress "*"
    $binding = Get-WebBinding -Name $SiteName -Protocol https -Port $HttpsPort
}
if (Test-Path "IIS:\SslBindings\0.0.0.0!$HttpsPort") { Remove-Item "IIS:\SslBindings\0.0.0.0!$HttpsPort" }
$binding.AddSslCertificate($cert.Thumbprint, "My")

# ---- 3. firewall (home / work networks only – never public Wi-Fi)
$rule = "Animated Video Studio https $HttpsPort"
if (-not (Get-NetFirewallRule -DisplayName $rule -ErrorAction SilentlyContinue)) {
    New-NetFirewallRule -DisplayName $rule -Direction Inbound -Protocol TCP -LocalPort $HttpsPort -Action Allow -Profile Private, Domain | Out-Null
}

# ---- 4. the website learns its https port (the 🎤 panel links to it)
$sitePath = (Get-Item "IIS:\Sites\$SiteName").physicalPath
if ($sitePath) { $Target = [Environment]::ExpandEnvironmentVariables($sitePath) }
$data = Join-Path $Target "App_Data"
New-Item -ItemType Directory -Force -Path $data | Out-Null
@{ port = $HttpsPort; addresses = $ips; host = $hostName } | ConvertTo-Json | Set-Content (Join-Path $data "https.json") -Encoding UTF8

# ---- 5. the certificate for phones that want to trust it (no warning page any more)
$www = Join-Path $Target "wwwroot"
if (Test-Path $www) { Export-Certificate -Cert $cert -FilePath (Join-Path $www "phone-certificate.cer") | Out-Null }

Write-Host ""
Write-Host "Done! On your phone / tab (same Wi-Fi) open:" -ForegroundColor Green
foreach ($ip in $ips) { Write-Host "   https://${ip}:$HttpsPort/" -ForegroundColor Green }
Write-Host "The browser warns once that the certificate is self-made: choose 'Advanced' > 'Continue'."
Write-Host "Then press the microphone button - the browser asks for permission to use the microphone."
