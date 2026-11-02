[CmdletBinding()]
param([switch]$WithoutMT5)
$ErrorActionPreference='Stop'
$env:PYTHONUTF8='1'
$env:VT_ENABLE_LIVE_EXECUTION='false'
if ($WithoutMT5) { throw 'This stabilization release requires the official MetaTrader5 SDK. Build without -WithoutMT5 to preserve supported HFM connectivity.' }
$vtRoot=Split-Path -Parent $PSScriptRoot
function Assert-VtExit([string]$Step) { if ($LASTEXITCODE -ne 0) { throw "$Step failed. No installer is being claimed. Check the build output." } }
Push-Location $vtRoot
try {
 & node --test tests/test_terminal_indicators.cjs
 Assert-VtExit 'Terminal indicator regression tests'
 if (!(Get-Command npm -ErrorAction SilentlyContinue)) { throw 'Install official Node.js 22 or newer and reopen the build terminal.' }
 Push-Location (Join-Path $vtRoot 'apps\mobile')
 try { & npm ci; Assert-VtExit 'Mobile dependency install'; & npm run test:dependencies; Assert-VtExit 'Mobile dependency compatibility'; & npm test; Assert-VtExit 'Mobile tests'; & npm run build; Assert-VtExit 'Mobile build'; & npm audit; Assert-VtExit 'Mobile dependency audit' } finally { Pop-Location }
 & (Join-Path $PSScriptRoot 'build-backend.ps1') -WithMT5
 Assert-VtExit 'Windows backend freeze'
 $vtPython=Join-Path $vtRoot '.venv-build\Scripts\python.exe'
 & $vtPython -m pytest -q tests research30/tests warroom/tests research30_resilient/tests --junitxml=windows-backend-tests.xml
 Assert-VtExit 'Complete Windows backend regression suite'
 & $vtPython packaging/backend/smoke_sidecar.py --binary packaging/backend/dist/villaintrade-backend/villaintrade-backend.exe --report docs/WINDOWS_SIDECAR_SMOKE.json
 Assert-VtExit 'Actual Windows sidecar restart acceptance'
 Push-Location (Join-Path $vtRoot 'apps\desktop')
 try {
  & npm ci; Assert-VtExit 'Desktop dependency install'
  & npm test; Assert-VtExit 'Desktop tests'
  & npm audit; Assert-VtExit 'Desktop dependency audit'
  $vtNativeNames=@('VT_PYTHON','VT_INSTALLED_EXECUTABLE','VT_NATIVE_E2E_WORKSPACE','VT_NATIVE_E2E_REPORT')
  $vtNativeBefore=@{}
  foreach ($vtName in $vtNativeNames) { $vtNativeBefore[$vtName]=[Environment]::GetEnvironmentVariable($vtName,'Process');[Environment]::SetEnvironmentVariable($vtName,$null,'Process') }
  try {
   $env:VT_PYTHON=$vtPython
   & node test/electron-smoke.cjs; Assert-VtExit 'Actual native desktop and backend acceptance'
  } finally { foreach ($vtName in $vtNativeNames) { [Environment]::SetEnvironmentVariable($vtName,$vtNativeBefore[$vtName],'Process') } }
  & npm run build:win; Assert-VtExit 'Windows installer packaging'
 } finally { Pop-Location }
 Write-Host 'Built apps\desktop\dist\VILLAINTRADE-FINAL-Setup.exe. Review signing and native Windows acceptance before distribution.' -ForegroundColor Green
} catch { Write-Error $_; exit 1 } finally { Pop-Location }
