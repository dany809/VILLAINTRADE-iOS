[CmdletBinding()]
param([string]$Python='py',[switch]$WithMT5,[switch]$SkipTests)
$ErrorActionPreference='Stop'
$env:PYTHONUTF8='1'
$vtRoot=Split-Path -Parent $PSScriptRoot
Push-Location $vtRoot
try {
    if ($Python -eq 'py') {
        & py -3.12 -m venv .venv-build
        if ($LASTEXITCODE -ne 0) { throw 'Python 3.12 x64 is required.' }
        $vtPython=Join-Path $vtRoot '.venv-build\Scripts\python.exe'
    } else { $vtPython=$Python }
    & $vtPython -m pip install -r requirements-final.txt -r packaging/backend/requirements-build.txt
    if ($LASTEXITCODE -ne 0) { throw 'Build dependency installation failed.' }
    if ($WithMT5) {
        & $vtPython -m pip install 'MetaTrader5==5.0.6231'
        if ($LASTEXITCODE -ne 0) { throw 'Official MetaTrader5 binding installation failed. Use supported Windows x64/Python and verify the pinned SDK release.' }
    }
    $vtArgs=@('scripts/build-backend.py')
    if ($SkipTests) { $vtArgs+='--skip-tests' }
    & $vtPython @vtArgs
    if ($LASTEXITCODE -ne 0) { throw 'Backend freeze failed; no Windows build is claimed.' }
} finally { Pop-Location }
