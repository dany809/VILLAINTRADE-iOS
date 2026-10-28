[CmdletBinding()]
param([ValidateRange(1024,65535)][int]$Port=8000,[switch]$RunTests)
$ErrorActionPreference='Stop'
$env:PYTHONUTF8='1'
$env:PYTHONIOENCODING='utf-8'
Set-Location $PSScriptRoot
$vtPython=Join-Path $PSScriptRoot '.venv-final\Scripts\python.exe'
Write-Host 'VILLAINTRADE | Local diagnostics (no financial transactions)' -ForegroundColor Cyan
Write-Host "Windows: $([Environment]::OSVersion.VersionString) | 64-bit: $([Environment]::Is64BitOperatingSystem)"
if (!(Test-Path $vtPython)) { Write-Host 'Virtual environment missing. Run Install-Final.ps1.' -ForegroundColor Red; exit 1 }
& $vtPython --version
& $vtPython -m pip check
if ($LASTEXITCODE -ne 0) { Write-Host 'Dependency conflicts found. Rerun Install-Final.ps1.' -ForegroundColor Red; exit 1 }
& $vtPython -c "import importlib.util; modules=['fastapi','uvicorn','httpx','cryptography','MetaTrader5']; print('\n'.join(m+': '+('installed' if importlib.util.find_spec(m) else 'not installed') for m in modules))"
$vtData=if ($env:VT_DATA_DIR) { $env:VT_DATA_DIR } else { Join-Path $PSScriptRoot 'data-final' }
Write-Host "Data directory exists: $(Test-Path $vtData)"
try {
    $vtHealth=Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/final/health" -Method Get -TimeoutSec 5
    Write-Host 'Backend: reachable' -ForegroundColor Green
    $vtHealth | ConvertTo-Json -Depth 4
} catch { Write-Host "Backend unavailable on port $Port. Start Start-Final.ps1 and retry." -ForegroundColor Yellow }
if ($RunTests) {
    $vtFinalTests = @(Get-ChildItem -Path 'tests\test_final_*.py' -File | ForEach-Object { $_.FullName })
    if (!$vtFinalTests.Count) { Write-Error 'Final automated tests are missing.'; exit 1 }
    & $vtPython -m pytest -q @vtFinalTests
    if ($LASTEXITCODE -ne 0) { Write-Host 'Automated tests failed. Preserve the output and see docs/ENGINEERING_REPORT.md.' -ForegroundColor Red; exit 1 }
}
Write-Host 'Diagnostics complete. Live broker authentication, Windows terminal execution, and profitability are not established by these checks.'
