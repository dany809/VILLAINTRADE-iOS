[CmdletBinding()]
param([switch]$WithMT5,[switch]$SkipTests)
$ErrorActionPreference = 'Stop'
$env:PYTHONUTF8='1'
$env:PYTHONIOENCODING='utf-8'
Set-Location $PSScriptRoot
function Assert-Exit([string]$Step) { if ($LASTEXITCODE -ne 0) { throw "$Step failed (exit $LASTEXITCODE). Review the error above and rerun this installer." } }
try {
    Write-Host 'VILLAINTRADE | Final integrated workspace installer' -ForegroundColor Cyan
    Write-Host 'Original archives are preserved under backups. No existing credential or research file is overwritten.'
    $vtPython = Join-Path $PSScriptRoot '.venv-final\Scripts\python.exe'
    if (!(Test-Path $vtPython)) {
        if (Get-Command py -ErrorAction SilentlyContinue) { & py -3.12 -m venv .venv-final }
        elseif (Get-Command python -ErrorAction SilentlyContinue) { & python -m venv .venv-final }
        else { throw 'Python was not found. Install 64-bit Python 3.12 from https://www.python.org/downloads/windows/ with the py launcher, then rerun.' }
        Assert-Exit 'Creating the Python virtual environment'
    }
    & $vtPython -c "import sys; assert (3,11) <= sys.version_info < (3,14), 'Use Python 3.11, 3.12, or 3.13; 3.12 is recommended.'"
    Assert-Exit 'Checking Python compatibility'
    & $vtPython -m pip install --upgrade pip
    Assert-Exit 'Updating pip'
    if (!(Test-Path 'requirements-final.txt')) { throw 'requirements-final.txt is missing. Extract the complete ZIP to a writable local folder.' }
    & $vtPython -m pip install -r requirements-final.txt
    Assert-Exit 'Installing dependencies'
    if ($WithMT5) {
        if (-not [Environment]::Is64BitProcess) { throw 'MetaTrader5 requires 64-bit Python and Windows.' }
        & $vtPython -m pip install MetaTrader5
        Assert-Exit 'Installing the official MetaTrader5 package'
        Write-Host 'Install and sign in to your broker-provided MetaTrader 5 terminal before connecting in the application.' -ForegroundColor Yellow
    }
    $vtData = Join-Path $PSScriptRoot 'data-final'
    if (!(Test-Path $vtData)) { New-Item -ItemType Directory -Path $vtData | Out-Null }
    # Restrict the credential vault and SQLite directory to this Windows user and SYSTEM.
    $vtIdentity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
    & icacls $vtData /inheritance:r /grant:r "${vtIdentity}:(OI)(CI)F" 'SYSTEM:(OI)(CI)F' /T /C | Out-Null
    Assert-Exit 'Restricting persistent data permissions'
    if (!(Test-Path '.env.final') -and (Test-Path '.env.final.example')) { Copy-Item '.env.final.example' '.env.final' }
    & $vtPython -m compileall -q vtcore final_app.py
    Assert-Exit 'Compiling the integrated backend'
    $env:VT_DATA_DIR = $vtData
    & $vtPython -c "from final_app import app; print('Persistent database and encrypted local vault initialized; no credentials or orders created.')"
    Assert-Exit 'Initializing the persistent database'
    if (!$SkipTests) {
        $vtFinalTests = @(Get-ChildItem -Path 'tests\test_final_*.py' -File | ForEach-Object { $_.FullName })
        $vtFinalTests += Join-Path $PSScriptRoot 'research30_resilient\tests'
        if (!$vtFinalTests.Count) { throw 'Final automated tests are missing from this package.' }
        $vtTestNames=@('VT_AI_PROVIDER','VT_AI_MODEL','VT_AI_API_KEY','VT_ENABLE_LIVE_EXECUTION','VT_RESEARCH30_DB_PATH')
        $vtBeforeTests=@{}
        foreach ($vtName in $vtTestNames) { $vtBeforeTests[$vtName]=[Environment]::GetEnvironmentVariable($vtName,'Process') }
        try {
            $env:VT_AI_PROVIDER='ollama'; $env:VT_AI_MODEL=''; $env:VT_AI_API_KEY=''; $env:VT_ENABLE_LIVE_EXECUTION='false'
            $env:VT_RESEARCH30_DB_PATH=Join-Path ([IO.Path]::GetTempPath()) ('no-live-research-'+[Guid]::NewGuid().ToString()+'.sqlite')
            & $vtPython -m pytest -q @vtFinalTests
            Assert-Exit 'Running the final automated tests'
        } finally {
            foreach ($vtName in $vtTestNames) { [Environment]::SetEnvironmentVariable($vtName,$vtBeforeTests[$vtName],'Process') }
        }
    }
    Write-Host "Installation complete. Start with: .\Start-Final.ps1" -ForegroundColor Green
    Write-Host 'Create your local administrator password and enroll an authenticator in the browser. Broker/API credentials are entered into the encrypted local vault through the UI.'
} catch {
    Write-Host "Installation stopped: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host 'Recovery: confirm network access, write permissions, Python version, and disk space; then rerun this script. Existing data is retained.' -ForegroundColor Yellow
    exit 1
}
