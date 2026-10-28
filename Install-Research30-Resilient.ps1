# Verify the integrated Research30 module in the current VILLAINTRADE release.
# This helper never installs into a legacy project or launches a second observer.
[CmdletBinding()]
param(
    [string]$ProjectRoot=$PSScriptRoot,
    [string]$ResearchDb,
    [switch]$SkipTests,
    [switch]$OpenDashboard,
    [ValidateRange(1024,65535)][int]$Port=8000
)
$ErrorActionPreference='Stop'
$env:PYTHONUTF8='1'
$env:PYTHONIOENCODING='utf-8'
$vtProject=(Resolve-Path -LiteralPath $ProjectRoot).Path
$vtPython=Join-Path $vtProject '.venv-final\Scripts\python.exe'
$vtConfig=Join-Path $vtProject '.env.final'
if (Test-Path -LiteralPath $vtConfig) {
    foreach ($vtLine in Get-Content -LiteralPath $vtConfig -Encoding UTF8) {
        if ($vtLine -match '^\s*VT_PYTHON_PATH\s*=\s*(.*?)\s*$') {
            $vtConfiguredPython=$Matches[1].Trim('"').Trim("'")
            if ($vtConfiguredPython) { $vtPython=$vtConfiguredPython }
        }
        if (!$ResearchDb -and $vtLine -match '^\s*VT_RESEARCH30_DB_PATH\s*=\s*(.*?)\s*$') {
            $ResearchDb=$Matches[1].Trim('"').Trim("'")
        }
    }
}
if (!$ResearchDb) { $ResearchDb=$env:VT_RESEARCH30_DB_PATH }
if (!$ResearchDb) {
    if (!$env:LOCALAPPDATA) { throw 'LOCALAPPDATA is unavailable. Pass -ResearchDb with the existing study.sqlite path.' }
    $ResearchDb=Join-Path $env:LOCALAPPDATA 'VILLAINTRADE\Research30\study.sqlite'
}
if (![IO.Path]::IsPathRooted($ResearchDb)) { $ResearchDb=Join-Path $vtProject $ResearchDb }
foreach ($vtRequired in @(
    (Join-Path $vtProject 'final_app.py'),
    (Join-Path $vtProject 'Start-Final.ps1'),
    (Join-Path $vtProject 'vtcore\research19.py'),
    (Join-Path $vtProject 'research30\core.py'),
    (Join-Path $vtProject 'research30\cli.py'),
    (Join-Path $vtProject 'research30_resilient\service.py'),
    $vtPython,$ResearchDb
)) {
    if (!(Test-Path -LiteralPath $vtRequired)) { throw "Current-release precheck failed: $vtRequired is missing. Use the newest integrated package; no source or study data was changed." }
}
$vtDb=(Resolve-Path -LiteralPath $ResearchDb).Path
$vtBackupRoot=Join-Path (Split-Path -Parent $vtDb) 'upgrade_backups'
$vtStamp=Get-Date -Format 'yyyyMMdd_HHmmss_ffff'
$vtBackup=Join-Path $vtBackupRoot ("integrated_research19_"+$vtStamp)
New-Item -ItemType Directory -Path $vtBackup -Force | Out-Null
# A backup can include private local study information; restrict its directory.
$vtIdentity=[Security.Principal.WindowsIdentity]::GetCurrent().Name
& icacls $vtBackup /inheritance:r /grant:r "${vtIdentity}:(OI)(CI)F" 'SYSTEM:(OI)(CI)F' /T /C | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Backup permissions could not be restricted. No study data or application source was modified.' }
$vtPreviousDb=$env:VT_R19_INSTALL_DB
$vtPreviousBackup=$env:VT_R19_INSTALL_BACKUP
$vtPreviousTests=$env:VT_R19_INSTALL_TEST_FILES
$env:VT_R19_INSTALL_DB=$vtDb
$env:VT_R19_INSTALL_BACKUP=Join-Path $vtBackup 'study.sqlite'
$vtVerifyCode=@'
"""Read-only preservation check shared by the Windows helper and offline tests."""
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
from research30.cli import _single_run_lock

EXPECTED_START = datetime(2026,10,20,16,54,23,tzinfo=timezone.utc)
EXPECTED_END = datetime(2026,11,19,16,54,23,tzinfo=timezone.utc)

def logical_fingerprint(connection):
    schema = list(connection.execute("SELECT type,name,tbl_name,sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY type,name"))
    tables = [r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
    digest = hashlib.sha256(json.dumps(schema,ensure_ascii=False,separators=(',',':')).encode('utf-8'))
    counts = {}
    def encode(value):
        if isinstance(value,bytes): return {'blob_hex':value.hex()}
        raise TypeError('Unsupported SQLite value')
    for name in tables:
        quoted = '"'+name.replace('"','""')+'"'
        columns = [r[1] for r in connection.execute('PRAGMA table_info('+quoted+')')]
        order = ','.join('"'+c.replace('"','""')+'"' for c in columns)
        counts[name]=0
        digest.update(name.encode('utf-8'))
        for row in connection.execute('SELECT * FROM '+quoted+(' ORDER BY '+order if order else '')):
            canonical=[{'sqlite_float':v.hex()} if isinstance(v,float) and not math.isfinite(v) else v for v in row]
            digest.update(json.dumps(canonical,ensure_ascii=False,separators=(',',':'),default=encode,allow_nan=False).encode('utf-8'))
            digest.update(b'\n')
            counts[name]+=1
    return {'sha256':digest.hexdigest(),'row_counts':counts}

def verify_backup(source,destination):
    source=Path(source).expanduser().resolve()
    destination=Path(destination).expanduser().resolve()
    if not source.is_file(): raise RuntimeError('Existing study.sqlite was not found; no study will be created.')
    if destination.exists(): raise RuntimeError('Backup destination already exists; refusing to overwrite it.')
    if source==destination: raise RuntimeError('Source and backup must differ.')
    with _single_run_lock(source):
        with closing(sqlite3.connect(source.as_uri()+'?mode=ro',uri=True,timeout=20)) as original:
            original.execute('PRAGMA query_only=ON')
            if original.execute('PRAGMA integrity_check').fetchone()[0]!='ok': raise RuntimeError('Original database integrity check failed.')
            tables={r[0] for r in original.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {'study','tokens','observations','events'}<=tables: raise RuntimeError('Existing file is not an initialized Research30 journal.')
            original.execute('BEGIN')
            metadata=original.execute('SELECT start_utc,end_utc,mode FROM study WHERE id=1').fetchone()
            if not metadata or metadata[2]!='READ_ONLY': raise RuntimeError('The original study metadata is missing or incompatible.')
            start=datetime.fromisoformat(metadata[0].replace('Z','+00:00'))
            end=datetime.fromisoformat(metadata[1].replace('Z','+00:00'))
            if start.tzinfo is None or end.tzinfo is None or start!=EXPECTED_START or end!=EXPECTED_END:
                raise RuntimeError('Study dates differ from the required original experiment. Refusing to reset or rewrite them.')
            before=logical_fingerprint(original)
            destination.parent.mkdir(parents=True,exist_ok=True)
            try:
                with closing(sqlite3.connect(str(destination),timeout=20)) as backup:
                    original.backup(backup)
                with closing(sqlite3.connect(destination.as_uri()+'?mode=ro',uri=True,timeout=20)) as backup:
                    if backup.execute('PRAGMA integrity_check').fetchone()[0]!='ok': raise RuntimeError('Backup integrity check failed.')
                    after=logical_fingerprint(backup)
                    if after!=before: raise RuntimeError('Backup content/schema verification failed.')
                    if backup.execute('SELECT start_utc,end_utc,mode FROM study WHERE id=1').fetchone()!=metadata: raise RuntimeError('Backup metadata does not match.')
            except BaseException:
                destination.unlink(missing_ok=True)
                raise
    return {'backup_verified':True,'original_start_utc':metadata[0],'original_end_utc':metadata[1],
            'mode':metadata[2],'logical_sha256':before['sha256'],'row_counts':before['row_counts'],
            'source_modified':False,'observer_started':False}

if __name__=='__main__':
    report=verify_backup(os.environ['VT_R19_INSTALL_DB'],os.environ['VT_R19_INSTALL_BACKUP'])
    target=Path(os.environ['VT_R19_INSTALL_BACKUP']).parent/'verification.json'
    target.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2))
'@
try {
    Push-Location $vtProject
    try {
        $vtVerifyCode | & $vtPython -
        if ($LASTEXITCODE -ne 0) { throw 'Existing-study verification or backup failed. Stop the old collector gracefully if it owns the database. No study dates or application source were changed.' }
        $vtOldHealth=Join-Path (Split-Path -Parent $vtDb) 'health.json'
        if (Test-Path -LiteralPath $vtOldHealth) { Copy-Item -LiteralPath $vtOldHealth -Destination (Join-Path $vtBackup 'previous_health.json') }
        & $vtPython -m compileall -q vtcore research30_resilient
        if ($LASTEXITCODE -ne 0) { throw 'Current integrated Research30 Python compilation failed. The study backup is retained.' }
        if (!$SkipTests) {
            $vtTests=@(Get-ChildItem -Path 'tests\test_final_research19*.py' -File | ForEach-Object { $_.FullName })
            $vtTests+=Join-Path $vtProject 'research30_resilient\tests'
            $env:VT_R19_INSTALL_TEST_FILES=ConvertTo-Json -InputObject @($vtTests) -Compress
            $vtOfflineCode=@'
import json,os,subprocess,sys,tempfile
from pathlib import Path
files=json.loads(os.environ['VT_R19_INSTALL_TEST_FILES'])
with tempfile.TemporaryDirectory(prefix='vt-research19-install-tests-') as isolated:
    missing=str(Path(isolated)/'not-a-real-study.sqlite')
    env={**os.environ,'VT_AI_PROVIDER':'ollama','VT_AI_MODEL':'','VT_AI_API_KEY':'','VT_ENABLE_LIVE_EXECUTION':'false','VT_DATA_DIR':str(Path(isolated)/'app-data'),'VT_RESEARCH30_DB_PATH':missing,'RESEARCH30_DB_PATH':missing}
    result=subprocess.call([sys.executable,'-m','pytest','-q',*files],env=env)
raise SystemExit(result)
'@
            $vtOfflineCode | & $vtPython -
            if ($LASTEXITCODE -ne 0) { throw 'Offline Research30 regression tests failed. No collector was launched and the verified backup remains available.' }
        } else { Write-Warning 'Offline Research30 tests were explicitly skipped; no test pass is being claimed.' }
    } finally { Pop-Location }
    Write-Host "Existing Research30 study verified and safely backed up: $vtBackup" -ForegroundColor Green
    Write-Host 'No application source was overwritten. No standalone observer or financial order was started.'
    Write-Host 'Launch the current Start-Final.ps1, authenticate, then use the integrated Research30 controls to resume the original study.'
    Write-Host 'The app enforces collector ownership and retains the original start/end dates. Collection gaps are recorded, not fabricated.'
    if ($OpenDashboard) {
        $vtRunning=$false
        try { $vtHealth=Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/final/health" -TimeoutSec 3; $vtRunning=($vtHealth.app -eq 'VILLAINTRADE') -and ($vtHealth.research30_integrated -eq $true) } catch {}
        if ($vtRunning) { Start-Process "http://127.0.0.1:$Port/" }
        else { Write-Warning 'The integrated Research30 application is not running on this port. Stop any older backend and launch the newest Start-Final.ps1.' }
    }
} finally {
    [Environment]::SetEnvironmentVariable('VT_R19_INSTALL_DB',$vtPreviousDb,'Process')
    [Environment]::SetEnvironmentVariable('VT_R19_INSTALL_BACKUP',$vtPreviousBackup,'Process')
    [Environment]::SetEnvironmentVariable('VT_R19_INSTALL_TEST_FILES',$vtPreviousTests,'Process')
}
