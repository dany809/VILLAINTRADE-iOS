[CmdletBinding()]
param([ValidateRange(1024,65535)][int]$Port=8000)
$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
try { $null=Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/final/health" -Method Get -TimeoutSec 5 }
catch { Write-Error 'Start Start-Final.ps1 first, then rerun this command. Credentials are configured through the authenticated local UI.'; exit 1 }
Write-Host 'Opening the secure local workspace. Use Security to enroll TOTP and configure your AI provider; Wallet & Brokers stores broker credentials in the encrypted local vault.' -ForegroundColor Cyan
Write-Host 'Do not paste wallet recovery phrases, private signing keys, or passwords into War Room messages. Phantom requests its own user approval in the browser.' -ForegroundColor Yellow
Start-Process "http://127.0.0.1:$Port/"
