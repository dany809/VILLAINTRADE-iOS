[CmdletBinding()]
param([ValidateRange(1024,65535)][int]$Port=8000,[switch]$NoBrowser)
$ErrorActionPreference='Stop'
$env:PYTHONUTF8='1'
$env:PYTHONIOENCODING='utf-8'
Set-Location $PSScriptRoot
$vtPython=Join-Path $PSScriptRoot '.venv-final\Scripts\python.exe'
if (Test-Path '.env.final') {
    foreach ($line in Get-Content '.env.final' -Encoding UTF8) {
        if ($line -match '^\s*([A-Z][A-Z0-9_]*)\s*=\s*(.*?)\s*$' -and !$line.TrimStart().StartsWith('#')) {
            $vtName=$Matches[1]; $vtValue=$Matches[2].Trim('"').Trim("'")
            if ($vtName -like 'VT_*' -and $vtValue.Length -gt 0) { [Environment]::SetEnvironmentVariable($vtName,$vtValue,'Process') }
        }
    }
}
if ($env:VT_PYTHON_PATH) { $vtPython=$env:VT_PYTHON_PATH }
if (!(Test-Path $vtPython)) { Write-Error 'Python environment missing. Run Install-Final.ps1 or use a staged release with an existing .venv-final.'; exit 1 }
if (!$env:VT_DATA_DIR) { $env:VT_DATA_DIR=Join-Path $PSScriptRoot 'data-final' }
$env:VT_PORT=[string]$Port
Write-Host 'VILLAINTRADE | Secure local desktop workspace' -ForegroundColor Cyan
Write-Host "URL: http://127.0.0.1:$Port/"
Write-Host 'First startup initializes the persistent database. Ctrl+C stops the server; the next launch recovers recorded proposals and execution states.'
Write-Host 'Monitoring does not authorize trading. Every order requires unanimous agent approval and an authenticated two-factor user approval.' -ForegroundColor Yellow
if (!$NoBrowser) { Start-Process "http://127.0.0.1:$Port/" }
& $vtPython -m uvicorn final_app:app --host 127.0.0.1 --port $Port --log-level warning
if ($LASTEXITCODE -ne 0) { Write-Error "Backend stopped with exit $LASTEXITCODE. Run .\Diagnose-Final.ps1. Port $Port may be in use."; exit $LASTEXITCODE }
