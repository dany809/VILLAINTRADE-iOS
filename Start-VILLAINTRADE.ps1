[CmdletBinding()]
param([ValidateSet('Start','Setup','Verify')][string]$Mode='Start')
$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
function Run-Python([string[]]$Arguments) {
    & $script:python @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Python operation failed (exit $LASTEXITCODE). Read the error above." }
}
if ($Mode -eq 'Setup') {
    if (!(Test-Path $python)) {
        & py -3.12 -m venv .venv
        if ($LASTEXITCODE -ne 0) { throw 'Install Python 3.12 with the Windows py launcher, then retry.' }
    }
    Run-Python @('-m','pip','install','-r','requirements-base.txt')
    if (!(Test-Path '.security_auth.json')) { Run-Python @('setup_security.py') }
    Write-Host 'Setup complete. Start with: .\Start-VILLAINTRADE.ps1' -ForegroundColor Green
    exit
}
if (!(Test-Path $python)) { throw 'Run .\Start-VILLAINTRADE.ps1 -Mode Setup first.' }
if ($Mode -eq 'Verify') {
    Run-Python @('-m','pytest','-q')
    exit
}
if (!(Test-Path '.security_auth.json')) { throw 'Login has not been enrolled. Run .\Start-VILLAINTRADE.ps1 -Mode Setup.' }
if (!(Test-Path '.env')) { throw 'Local .env missing. Restore your configuration before starting.' }
Write-Host 'VILLAINTRADE Desktop R1 | Live execution OFF' -ForegroundColor Yellow
Write-Host 'Open http://127.0.0.1:8000/login | Ctrl+C stops the server.'
Run-Python @('-m','uvicorn','main:app','--host','127.0.0.1','--port','8000')
