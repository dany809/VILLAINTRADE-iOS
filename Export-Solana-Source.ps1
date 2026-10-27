# VILLAINTRADE read-only source exporter — no execution, no changes to originals.
# Run locally on Windows. Review the ZIP for embedded secrets before uploading.
[CmdletBinding()]
param([Parameter(Mandatory=$true)][string]$ProjectRoot)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath $ProjectRoot).Path.TrimEnd('\')
$parent = Split-Path -Parent $root
$stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
$dir = Join-Path $parent ('VILLAINTRADE_SOLANA_SOURCE_EXPORT_' + $stamp)
$zip = "$dir.zip"
$names = @(
  'solana_signer.py','solana_transaction_policy.py','solana_execution.py',
  'solana_swap.py','solana_trade_coordinator.py','solana_routes.py',
  'solana_agents.py','solana_ai_engine.py','main.py','solana_research_routes.py'
)
$excluded = '[\\/](\.venv|venv|node_modules|__pycache__|\.git|site-packages|dist|build|backups)[\\/]'
New-Item -ItemType Directory -Path $dir -ErrorAction Stop | Out-Null
$count = 0
try {
  $sources = Get-ChildItem -LiteralPath $root -Recurse -File -Filter '*.py' -ErrorAction Stop | Where-Object {
    $_.FullName -notmatch $excluded -and
    ($names -contains $_.Name -or $_.Name -like 'test_solana_*.py' -or $_.Name -eq 'test_api_auth.py')
  }
  foreach ($file in $sources) {
    $rel = $file.FullName.Substring($root.Length).TrimStart('\','/')
    $dest = Join-Path $dir $rel
    New-Item -ItemType Directory -Path (Split-Path -Parent $dest) -Force | Out-Null
    Copy-Item -LiteralPath $file.FullName -Destination $dest -ErrorAction Stop
    $count++
  }
  if ($count -eq 0) { throw 'No matching .py source files found. Check ProjectRoot. Do not send only __pycache__.' }
  $manifest = @(Get-ChildItem -LiteralPath $dir -Recurse -File | ForEach-Object {
    [pscustomobject]@{
      path=$_.FullName.Substring($dir.Length).TrimStart('\','/')
      bytes=$_.Length
      sha256=(Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash
    }
  })
  $manifest | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath (Join-Path $dir 'SHA256_MANIFEST.json') -Encoding utf8
  Compress-Archive -Path (Join-Path $dir '*') -DestinationPath $zip -CompressionLevel Optimal -ErrorAction Stop
  Write-Host ('Source files exported: ' + $count)
  Write-Host ('Export ZIP: ' + $zip)
  Write-Warning 'IMPORTANT: Inspect the .py source files for hardcoded keys/secrets and remove them from a SHARE COPY before uploading.'
  Write-Warning 'This script never copies .env, *.pyc, wallets, keypair JSON, databases or other binary data.'
} finally {
  # Keep folder for manual privacy inspection; delete it locally after checking the ZIP.
}
