[CmdletBinding()]
param([Parameter(Mandatory=$true)][string]$ExistingPath,[switch]$CheckOnly,[switch]$SideBySide,[ValidateRange(1024,65535)][int]$Port=8000)
$ErrorActionPreference='Stop'
$env:PYTHONUTF8='1'
$env:PYTHONIOENCODING='utf-8'
$vtTarget=(Resolve-Path $ExistingPath).Path
$vtPython=Join-Path $vtTarget '.venv-final\Scripts\python.exe'
if (!(Test-Path $vtPython)) { throw 'The existing .venv-final Python was not found. Run this upgrade using an established installation.' }
Write-Host 'Stop the existing backend before upgrading. Custom conflicts will be reported without overwriting them.'
if (!$CheckOnly) {
    if ($SideBySide) {
        $vtReleases=Join-Path $vtTarget 'releases'
        New-Item -ItemType Directory -Force -Path $vtReleases | Out-Null
        $vtUser=[System.Security.Principal.WindowsIdentity]::GetCurrent().Name
        & icacls $vtReleases /inheritance:r /grant:r "${vtUser}:(OI)(CI)F" 'SYSTEM:(OI)(CI)F' /T /C | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'Could not secure staged release directory.' }
    }
    $vtBackups=Join-Path $vtTarget '.upgrade-backups'
    New-Item -ItemType Directory -Force -Path $vtBackups | Out-Null
    $vtIdentity=[System.Security.Principal.WindowsIdentity]::GetCurrent().Name
    & icacls $vtBackups /inheritance:r /grant:r "${vtIdentity}:(OI)(CI)F" 'SYSTEM:(OI)(CI)F' /T /C | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Could not secure backup directory. No source upgrade attempted.' }
}
$vtRunning=$false
try { $vtHealth=Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/final/health" -TimeoutSec 2; $vtRunning=$vtHealth.app -eq 'VILLAINTRADE' } catch {}
if ($vtRunning -and !$CheckOnly) { throw 'Stop the VILLAINTRADE backend with Ctrl+C before running the upgrade. No application source was changed.' }
$vtArgs=@( (Join-Path $PSScriptRoot 'upgrade_final.py'), '--target', $vtTarget )
if ($CheckOnly) { $vtArgs += '--check' }
if ($SideBySide) { $vtArgs += '--side-by-side' }
& $vtPython @vtArgs
if ($LASTEXITCODE -ne 0) { throw 'Upgrade did not complete. Existing source was preserved or rolled back. Read the local conflict/validation report.' }
