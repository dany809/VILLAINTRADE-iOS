[CmdletBinding()]
param([Parameter(Mandatory=$true)][string]$ExistingProject)
$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
$python=Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (!(Test-Path $python)) { throw 'Create .venv first: py -3.12 -m venv .venv' }
& $python (Join-Path $PSScriptRoot 'import_existing_state.py') $ExistingProject
if ($LASTEXITCODE -ne 0) { throw 'Import stopped. No original project files were changed.' }
