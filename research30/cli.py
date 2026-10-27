"""Local, read-only Research30 CLI with bounded polling and health reports."""
from __future__ import annotations
import argparse
import asyncio
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import shutil
import sys
import tempfile
from .core import Study, parse_time, iso
from .collector import scan_once
from .dashboard import build
from .maintenance import copy_offline

ROOT=Path(__file__).resolve().parent
# Original defaults retained for backwards compatibility with older manual calls.
DEFAULT_DB=ROOT/'local_data'/'study.sqlite'
DEFAULT_HTML=ROOT/'local_data'/'report.html'


def make_parser():
    p=argparse.ArgumentParser(prog='python -m research30.cli',description='Read-only educational market research. No wallet access.')
    p.add_argument('--db',default=str(DEFAULT_DB),help='SQLite research DB path (patched launcher uses LOCALAPPDATA)')
    p.add_argument('--html',default=str(DEFAULT_HTML),help='Static HTML status file')
    cmds=p.add_subparsers(dest='action',required=True)
    cmds.add_parser('start',help='Initialize if absent; never resets study start/end')
    add=cmds.add_parser('add-mint',help='Catalogue public Solana address only')
    add.add_argument('mint')
    scan=cmds.add_parser('scan-once',help='One read-only observation pass')
    scan.add_argument('--no-discovery',action='store_true')
    run=cmds.add_parser('run',help='Stay running while PC and terminal remain on')
    run.add_argument('--minutes',type=int,default=15,help='Minutes between scans (minimum 10)')
    run.add_argument('--no-discovery',action='store_true')
    cmds.add_parser('report',help='Generate offline report and summary')
    cmds.add_parser('doctor',help='Check database integrity and study dates without provider calls')
    return p


def atomic_json(path:Path, value:dict):
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=path.parent,
                                         prefix='.health-',suffix='.tmp',delete=False) as f:
            json.dump(value,f,indent=2)
            f.flush()
            os.fsync(f.fileno())
            temp=Path(f.name)
        os.replace(temp,path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def _single_run_lock(path:Path):
    """Guard against concurrent collectors; Windows and POSIX supported."""
    import contextlib
    @contextlib.contextmanager
    def held():
        lockpath=path.parent/'research30.run.lock'
        lockpath.parent.mkdir(parents=True,exist_ok=True)
        with lockpath.open('a+b') as lock:
            try:
                if os.name=='nt':
                    import msvcrt
                    lock.seek(0)
                    lock.write(b'0') if lock.tell()==0 else None
                    lock.flush()
                    lock.seek(0)
                    msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
                else:
                    import fcntl
                    fcntl.flock(lock.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
            except (OSError,BlockingIOError):
                raise RuntimeError('Another Research30 collector is already running for this database') from None
            try:
                yield
            finally:
                if os.name=='nt':
                    lock.seek(0)
                    msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)
                else:
                    fcntl.flock(lock.fileno(),fcntl.LOCK_UN)
    return held()


async def loop(study:Study, minutes:int, discover:bool, html:Path):
    if minutes<10:
        raise ValueError('Polling less than 10 minutes is not supported')
    print('Observer running (read-only). Ctrl+C stops. Windows sleep pauses collection.',flush=True)
    consecutive_failures=0
    health_path=study.path.parent/'health.json'
    last_success=None
    if health_path.is_file():
        try:
            previous=json.loads(health_path.read_text(encoding='utf-8'))
            last_success=previous.get('last_success_utc')
        except (OSError,ValueError,TypeError):
            pass
    with _single_run_lock(study.path):
        while datetime.now(timezone.utc)<parse_time(study.metadata()['end_utc']):
            started=iso()
            try:
                stats=await scan_once(study,discover=discover)
                build(study,html)
                if stats['inserted']+stats['duplicate']>0:
                    last_success=iso()
                    consecutive_failures=0
                elif stats['missing']:
                    consecutive_failures+=1
                state='RUNNING' if stats['inserted']+stats['duplicate'] else 'NO_VALID_QUOTES'
                # Consistent daily database snapshot, kept outside OneDrive.
                backup_dir=study.path.parent/'automatic_backups'
                backup_path=backup_dir/('study_'+datetime.now(timezone.utc).strftime('%Y%m%d')+'.sqlite')
                if not backup_path.exists():
                    try:
                        copy_offline(study.path,backup_path)
                        for old in sorted(backup_dir.glob('study_????????.sqlite'))[:-7]:
                            old.unlink()
                    except (OSError,RuntimeError,sqlite3.DatabaseError):
                        study.log('BACKUP_FAILED','Local daily SQLite snapshot not completed')
                free_bytes=shutil.disk_usage(study.path.parent).free
                if free_bytes<500*1024*1024:
                    state='LOW_DISK'
                atomic_json(health_path,{'state':state,'last_attempt_utc':started,
                    'last_success_utc':last_success,'last_heartbeat_utc':iso(),
                    'consecutive_no_quote_scans':consecutive_failures,'stats':stats,
                    'free_disk_bytes':free_bytes,
                    'study_start_utc':study.metadata()['start_utc'],
                    'study_end_utc':study.metadata()['end_utc'],
                    'execution_enabled':False})
                print(json.dumps(stats),flush=True)
            except (OSError,ValueError,RuntimeError) as error:
                # A transient reporting failure must not silently end the 30-day process.
                # DB failures are not ignored: halt until the user checks integrity.
                if isinstance(error,sqlite3.DatabaseError):
                    raise
                consecutive_failures+=1
                study.log('SCAN_ERROR','Collector/report iteration failed (no trades)')
                atomic_json(health_path,{'state':'ERROR','last_attempt_utc':started,
                    'last_success_utc':last_success,'last_heartbeat_utc':iso(),
                    'consecutive_no_quote_scans':consecutive_failures,
                    'error_type':type(error).__name__, 'execution_enabled':False})
                print('Research iteration failed; next read-only retry is scheduled.',file=sys.stderr,flush=True)
            await asyncio.sleep(minutes*60)
    atomic_json(health_path,{'state':'COMPLETE','last_attempt_utc':iso(),
                             'study_end_utc':study.metadata()['end_utc'],
                             'execution_enabled':False})
    print('30-day research window reached; no further observations.',flush=True)


def main(argv=None):
    a=make_parser().parse_args(argv)
    try:
        if a.action in ('start','add-mint','scan-once','run'):
            raise RuntimeError('Use the newest integrated application Research30 controls. Standalone writers are disabled to avoid a competing observer; the original study is not reset.')
        if a.action in ('doctor','run') and not Path(a.db).is_file():
            raise RuntimeError('Existing study database is missing; refusing to create a replacement')
        from research30_resilient.cli import study_existing
        study=study_existing(a.db)
        if a.action=='start':
            print('Study initialized (existing dates retained): '+json.dumps(study.start()))
        elif a.action=='add-mint':
            print('Added to research catalog:',study.add_token(a.mint))
        elif a.action=='scan-once':
            print(json.dumps(asyncio.run(scan_once(study,discover=not a.no_discovery))))
        elif a.action=='run':
            if not study.metadata():
                raise RuntimeError('First run: python -m research30.cli start')
            asyncio.run(loop(study,a.minutes,not a.no_discovery,Path(a.html)))
        elif a.action=='report':
            print('Observational report:',json.dumps(study.summary(),indent=2))
        elif a.action=='doctor':
            health=study.health_check()
            print(json.dumps(health,indent=2))
            return 0 if (health['database_integrity']=='ok' and health['study_start_utc']
                         and health['study_end_utc']) else 3
        if a.action!='run':
            print('View local research report:',build(study,a.html))
    except KeyboardInterrupt:
        print('Read-only observer stopped. Research journal retained.')
    except (ValueError,RuntimeError,OSError,sqlite3.DatabaseError) as error:
        print('Research operation failed:',str(error),file=sys.stderr)
        return 2
    return 0

if __name__=='__main__':
    raise SystemExit(main())
