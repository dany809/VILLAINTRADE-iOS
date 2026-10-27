[CmdletBinding()]
param([switch]$WithoutMT5)
$ErrorActionPreference='Stop'
$env:PYTHONUTF8='1'
$vtRoot=Split-Path -Parent $PSScriptRoot
function Assert-VtExit([string]$Step) { if ($LASTEXITCODE -ne 0) { throw "$Step failed. No installer is being claimed. Check the build output." } }
Push-Location $vtRoot
try {
 if (!(Get-Command npm -ErrorAction SilentlyContinue)) { throw 'Install official Node.js 22 or newer and reopen the build terminal.' }
 Push-Location (Join-Path $vtRoot 'apps\mobile')
 try { & npm ci; Assert-VtExit 'Mobile dependency install'; & npm test; Assert-VtExit 'Mobile tests'; & npm run build; Assert-VtExit 'Mobile build' } finally { Pop-Location }
 if ($WithoutMT5) { & (Join-Path $PSScriptRoot 'build-backend.ps1') } else { & (Join-Path $PSScriptRoot 'build-backend.ps1') -WithMT5 }
 Assert-VtExit 'Windows backend freeze'
 $vtPython=Join-Path $vtRoot '.venv-build\Scripts\python.exe'
 & $vtPython packaging/backend/smoke_sidecar.py --binary packaging/backend/dist/villaintrade-backend/villaintrade-backend.exe --report docs/WINDOWS_SIDECAR_SMOKE.json
 Assert-VtExit 'Actual Windows sidecar restart acceptance'
 Push-Location (Join-Path $vtRoot 'apps\desktop')
 try { & npm ci; Assert-VtExit 'Desktop dependency install'; & npm test; Assert-VtExit 'Desktop tests'; & npm run build:win; Assert-VtExit 'Windows installer packaging' } finally { Pop-Location }
 Write-Host 'Built apps\desktop\dist\VILLAINTRADE-Setup.exe. Review signing and native Windows acceptance before distribution.' -ForegroundColor Green
} catch { Write-Error $_; exit 1 } finally { Pop-Location }
