# Optional tailnet-only HTTPS ingress; never launches or publicly exposes a backend.
[CmdletBinding()]
param(
 [Parameter(Mandatory=$true)][string]$DataDirectory,
 [Parameter(Mandatory=$true)][string]$TailnetHostname,
 [ValidateRange(1024,65535)][int]$BackendPort=8000,
 [ValidateRange(1024,65535)][int]$ProxyPort=8463,
 [switch]$Disable
)
$ErrorActionPreference='Stop'
$vtData=(Resolve-Path -LiteralPath $DataDirectory).Path
if (!(Test-Path -LiteralPath (Join-Path $vtData 'villaintrade.sqlite'))) { throw 'Select the existing backend data folder shown by VILLAINTRADE desktop settings. No database will be created here.' }
if ($TailnetHostname -notmatch '^[A-Za-z0-9][A-Za-z0-9.-]*\.ts\.net$') { throw 'Enter this computer''s actual MagicDNS hostname ending in .ts.net, without a URL, path or port.' }
$vtConfig=Join-Path $vtData 'remote-access.json'
if ($Disable) {
 if (Test-Path -LiteralPath $vtConfig) {
  $vtExisting=Get-Content -LiteralPath $vtConfig -Raw -Encoding UTF8 | ConvertFrom-Json
  $vtExisting.enabled=$false
  $vtExisting | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $vtConfig -Encoding UTF8
 }
 Write-Host 'Remote backend access disabled in configuration. Restart VILLAINTRADE, and run tailscale serve reset separately to remove the ingress.'
 exit 0
}
$vtBytes=New-Object byte[] 48
$vtRandom=[Security.Cryptography.RandomNumberGenerator]::Create()
try { $vtRandom.GetBytes($vtBytes) } finally { $vtRandom.Dispose() }
$vtSecret=[Convert]::ToBase64String($vtBytes)
$vtRemote=@{enabled=$true;origins=@('capacitor://localhost');proxy_secret=$vtSecret}
# The secret is server-side only. It is never copied to the phone or app bundle.
$vtRemote | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $vtConfig -Encoding UTF8
$vtProxy=Join-Path $vtData 'Caddyfile.tailnet'
$vtCaddy=@"
# Match the inbound Tailscale hostname while binding ONLY to loopback.
:$ProxyPort {
    bind 127.0.0.1
    @mobile path /api/v1/*
    handle @mobile {
        reverse_proxy 127.0.0.1:$BackendPort {
            header_up Host 127.0.0.1:$BackendPort
            header_up -Forwarded
            header_up -X-Forwarded-For
            header_up X-Forwarded-Proto https
            header_up X-VT-Proxy-Token $vtSecret
        }
    }
    handle {
        respond "VILLAINTRADE: this route is not exposed" 404
    }
}
"@
[IO.File]::WriteAllText($vtProxy,$vtCaddy,(New-Object Text.UTF8Encoding($false)))
$vtIdentity=[Security.Principal.WindowsIdentity]::GetCurrent().Name
foreach ($vtFile in @($vtConfig,$vtProxy)) {
 & icacls $vtFile /inheritance:r /grant:r "${vtIdentity}:F" 'SYSTEM:F' /C | Out-Null
 if ($LASTEXITCODE -ne 0) { throw 'Private configuration permissions failed. Do not enable the proxy; repair permissions and rerun.' }
}
Write-Host 'Private backend configuration and Caddy ingress configuration created. No service was started.' -ForegroundColor Green
Write-Host 'Restart VILLAINTRADE so it reads its private remote configuration.'
Write-Host "Validate Caddy: caddy validate --config `"$vtProxy`" --adapter caddyfile"
Write-Host "Run Caddy: caddy run --config `"$vtProxy`" --adapter caddyfile"
Write-Host "Then enable tailnet-only HTTPS: tailscale serve --bg --https=443 http://127.0.0.1:$ProxyPort"
Write-Host "Phone backend URL: https://$TailnetHostname"
Write-Host 'Do not use Tailscale Funnel, port forwarding, or 0.0.0.0. Permit only your devices through tailnet ACLs.'
