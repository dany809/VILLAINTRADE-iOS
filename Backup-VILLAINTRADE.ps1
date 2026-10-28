# Run on Windows with all VILLAINTRADE processes STOPPED.
# Creates a read-only-in-practice sibling folder. Never removes or changes originals.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)] [string]$ProjectRoot
)
$ErrorActionPreference = 'Stop'
$source = (Resolve-Path -LiteralPath $ProjectRoot).Path.TrimEnd('\')
if (-not (Test-Path -LiteralPath $source -PathType Container)) { throw 'ProjectRoot must be a folder.' }
$parent = Split-Path -Path $source -Parent
$leaf = Split-Path -Path $source -Leaf
$stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
$dest = Join-Path -Path $parent -ChildPath ('VILLAINTRADE_BACKUP_' + $stamp)
if (Test-Path -LiteralPath $dest) { throw 'Backup destination already exists.' }
[void](New-Item -ItemType Directory -Path $dest -ErrorAction Stop)
# Robocopy provides reliable recursive copying on Windows, including hidden files.
& robocopy.exe $source $dest /E /XJ /R:1 /W:1 /COPY:DAT /DCOPY:T /NFL /NDL /NP
$code = $LASTEXITCODE
if ($code -ge 8) { throw ('Robocopy failed with code ' + $code) }
$files = Get-ChildItem -LiteralPath $dest -File -Recurse -Force
$manifest = foreach ($file in $files) {
    $relative = $file.FullName.Substring($dest.Length).TrimStart('\')
    [pscustomobject]@{ file=$relative; bytes=$file.Length; sha256=(Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash }
}
$manifest | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath (Join-Path $dest 'SHA256_MANIFEST.json') -Encoding utf8
Write-Host ('Backup created: ' + $dest)
Write-Host ('Files backed up: ' + $files.Count)
Write-Warning 'Your local backup may contain .env, database and other secrets. KEEP IT PRIVATE.'
