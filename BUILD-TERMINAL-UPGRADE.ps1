[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$root = $PSScriptRoot
$started = [DateTime]::UtcNow
$installer = Join-Path $root 'apps\desktop\dist\VILLAINTRADE-FINAL-Setup.exe'
$log = Join-Path $root ('terminal-build-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.log')

if (!(Test-Path (Join-Path $root 'scripts\Build-Windows.ps1'))) { throw 'Extract the complete source ZIP first.' }
if (!(Get-Command node -ErrorAction SilentlyContinue) -or !(Get-Command npm -ErrorAction SilentlyContinue)) {
    throw 'Install Node.js 22 or newer, then open a new PowerShell window.'
}
$nodeVersion = & node --version
if ($LASTEXITCODE -ne 0 -or [int]($nodeVersion.TrimStart('v').Split('.')[0]) -lt 22) { throw 'Node.js 22 or newer is required.' }
if (!(Get-Command py -ErrorAction SilentlyContinue)) { throw 'The Windows Python launcher and Python 3.12 x64 are required.' }
& py -3.12 -c 'import struct; assert struct.calcsize(chr(80))==8'
if ($LASTEXITCODE -ne 0) { throw 'Python 3.12 x64 is required by the existing backend build.' }

Write-Host 'Building source only. The installed application and backend-data folder will not be replaced by this helper.' -ForegroundColor Cyan
Write-Host 'Keep live automation disabled. The original test and native acceptance gates remain enabled.'
Push-Location $root
try {
    Start-Transcript -Path $log | Out-Null
    try {
        & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $root 'scripts\Build-Windows.ps1')
        $exitCode = $LASTEXITCODE
        if ($exitCode -ne 0) { throw "Windows build failed (exit $exitCode). Do not install an older EXE. Build log: $log" }
        if (!(Test-Path -LiteralPath $installer -PathType Leaf)) { throw 'Build returned success but the installer is missing.' }
        if ((Get-Item -LiteralPath $installer).LastWriteTimeUtc -lt $started.AddSeconds(-2)) { throw 'The installer predates this build. It is not accepted as a new result.' }
        Write-Host "NEW WINDOWS INSTALLER: $installer" -ForegroundColor Green
        Write-Host 'Before installing: fully quit VILLAINTRADE and take a private backup of the existing backend-data directory.'
        Write-Host 'Install over the existing desktop app using the same Windows account. Do not uninstall or run Install-Final.ps1.'
        Write-Host 'No installer has been executed automatically.'
        Get-FileHash -LiteralPath $installer -Algorithm SHA256 | Format-List
        & explorer.exe "/select,`"$installer`""
    } finally { Stop-Transcript | Out-Null }
} finally { Pop-Location }
