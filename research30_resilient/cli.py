"""Supervised Research30 CLI. Keeps 30-day study timestamps exactly as stored."""
from __future__ import annotations
import argparse
import asyncio
from datetime import datetime, timezone
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from research30.core import Study, parse_time, iso
from research30.cli import _single_run_lock, atomic_json
from .service import scan_once, latest_theses
from .historical import replay_saved_evidence
from .dashboard import render


def parser():
    p=argparse.ArgumentParser(prog='python -m research30_resilient.cli')
    p.add_argument('--db',required=True)
    p.add_argument('--html',required=True)
    subs=p.add_subparsers(dest='action',required=True)
    run=subs.add_parser('run',help='Supervise collection subprocesses; never submit orders')
    run.add_argument('--minutes',type=int,default=15)
    subs.add_parser('scan-once',help='One bounded read-only scan')
    subs.add_parser('doctor',help='Check existing study without changing it')
    subs.add_parser('report',help='Regenerate static research dashboard')
    subs.add_parser('rebuild-theses',help='Rank original saved observations without changing them or requesting quotes')
    return p


def study_existing(filename):
    p=Path(filename).expanduser().resolve()
    if not p.is_file(): raise RuntimeError('Existing study.sqlite not found; refusing to create/reset it')
    # Reject uninitialized journals before constructing Study (which migrates schema).
    with closing(sqlite3.connect(f'file:{p.as_posix()}?mode=ro',uri=True)) as db:
        tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {'study','tokens','observations','events'} <= tables:
            raise RuntimeError('Not an initialized Research30 database')
        study=db.execute('SELECT start_utc,end_utc,mode FROM study WHERE id=1').fetchone()
        if not study or study[2]!='READ_ONLY': raise RuntimeError('Not a read-only initialized Research30 study')
        if db.execute('PRAGMA quick_check').fetchone()[0]!='ok':
            raise RuntimeError('Research database integrity failed')
    from vtcore.research_view import SnapshotStudy
    class ExistingReadOnly(Study):
        def __init__(self,path):self.path=path
        from contextlib import contextmanager
        @contextmanager
        def _db(self):
            with closing(sqlite3.connect(self.path.as_uri()+'?mode=ro',uri=True)) as connection:yield connection
    return ExistingReadOnly(p)


class Heartbeat:
    def __init__(self,study):
        self.path=study.path.parent/'health.json'
        self.meta=study.metadata()
        self.state='STARTING'
        self.last_attempt=None
        self.last_success=None
        self.stats={}
        self.last_error=None
        self.started_monotonic=time.monotonic()
        self.stop=threading.Event()
        self.lock=threading.RLock()
        try:
            before=json.loads(self.path.read_text(encoding='utf-8'))
            self.last_success=before.get('last_success_utc')
        except (OSError,ValueError,TypeError): pass
    def update(self,**kw):
        with self.lock:
            for k,v in kw.items(): setattr(self,k,v)
            self.write()
    def write(self):
        # Write is mutex-protected; other thread never observes partial file.
        with self.lock:
            try: disk=shutil.disk_usage(self.path.parent).free
            except OSError: disk=None
            if self.last_success:
                try: hours=round((datetime.now(timezone.utc)-parse_time(self.last_success)).total_seconds()/3600,2)
                except (ValueError,TypeError): hours=None
            else: hours=None
            atomic_json(self.path,{
                'state':self.state,'last_attempt_utc':self.last_attempt,
                'last_success_utc':self.last_success,
                'last_heartbeat_utc':iso(),'source_errors':self.stats.get('source_errors',{}),
                'stats':self.stats,'last_error':self.last_error,
                'hours_since_last_valid_quote':hours,'free_disk_bytes':disk,
                'study_start_utc':self.meta['start_utc'],
                'study_end_utc':self.meta['end_utc'],
                'execution_enabled':False,'research_version':'19',
            })
    def tick(self):
        while not self.stop.wait(20):
            try: self.write()
            except OSError: pass


def _kill_tree(process):
    if process.poll() is not None: return
    if os.name=='nt':
        # Python virtualenv shims can launch children on Windows.
        subprocess.run(['taskkill','/PID',str(process.pid),'/T','/F'],
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=20,check=False)
    else: process.kill()
    try: process.wait(timeout=10)
    except subprocess.TimeoutExpired: pass


def run(study,minutes,html):
    if not 10<=minutes<=120: raise ValueError('Expected 10-120 minutes between scans')
    health=Heartbeat(study)
    with _single_run_lock(study.path):
        replay=replay_saved_evidence(study.path)
        print('Saved evidence thesis replay:',json.dumps(replay),flush=True)
        render(study,html)
        watcher=threading.Thread(target=health.tick,daemon=True)
        watcher.start()
        try:
            while datetime.now(timezone.utc)<parse_time(health.meta['end_utc']):
                began=time.monotonic()
                health.update(state='SCANNING',last_attempt=iso(),last_error=None)
                args=[sys.executable,'-m','research30_resilient.cli',
                      '--db',str(study.path),'--html',str(html),'scan-once']
                proc=None
                try:
                    kwargs={}
                    if os.name=='nt': kwargs['creationflags']=subprocess.CREATE_NEW_PROCESS_GROUP
                    proc=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                                          text=True,encoding='utf-8',errors='replace',**kwargs)
                    try: out,err=proc.communicate(timeout=450)
                    except subprocess.TimeoutExpired:
                        _kill_tree(proc)
                        raise RuntimeError('SCAN_TIMEOUT_450S')
                    if proc.returncode!=0:
                        raise RuntimeError('SCAN_CHILD_FAILED: '+err.strip()[-280:])
                    result=json.loads(out.strip().splitlines()[-1])
                    if not isinstance(result,dict) or 'inserted' not in result:
                        raise RuntimeError('SCAN_CHILD_INVALID_RESULT')
                    good=result['inserted']+result['duplicate']
                    # 'duplicates' includes valid provider quotes, but does not
                    # create new observations within the same bucket.
                    health.update(state='RUNNING' if good else 'NO_VALID_QUOTES',stats=result,
                                  last_success=iso() if good else health.last_success)
                    print(json.dumps(result,ensure_ascii=False),flush=True)
                except (OSError,ValueError,RuntimeError) as exc:
                    health.update(state='ERROR',last_error=str(exc)[:300])
                    print('Research scan failed safely:',str(exc)[:300],file=sys.stderr,flush=True)
                finally:
                    if proc is not None and proc.poll() is None: _kill_tree(proc)
                # Keep the parent alive and heartbeat active even on errors.
                remaining=max(0,minutes*60-(time.monotonic()-began))
                health.update(state='SLEEPING' if health.state=='RUNNING' else health.state)
                while remaining>0:
                    seconds=min(10,remaining)
                    if health.stop.wait(seconds): break
                    remaining-=seconds
            health.update(state='COMPLETE')
        except KeyboardInterrupt:
            health.update(state='STOPPED_BY_USER')
        finally:
            health.stop.set()
            watcher.join(timeout=2)
    print('Research observer closed; original study dates and quotes retained.',flush=True)


def main(argv=None):
    a=parser().parse_args(argv)
    try:
        if a.action in ('run','scan-once','rebuild-theses'):
            raise RuntimeError('Use Research30 Start/Pause/Resume controls in the newest integrated VILLAINTRADE application. Standalone writers are disabled to prevent competing observers.')
        study=study_existing(a.db)
        meta=study.metadata()
        if a.action=='doctor':
            report=study.health_check()
            report['new_thesis_records']=len(latest_theses(study.path))
            report['study_dates_preserved']=True
            print(json.dumps(report,indent=2))
        elif a.action=='report':
            print('Report:',render(study,Path(a.html)))
        elif a.action=='rebuild-theses':
            print(json.dumps(replay_saved_evidence(study.path)))
            render(study,Path(a.html))
        elif a.action=='scan-once':
            data=asyncio.run(scan_once(study))
            render(study,Path(a.html))
            print(json.dumps(data,ensure_ascii=False))
        elif a.action=='run':
            run(study,a.minutes,Path(a.html))
    except (OSError,ValueError,RuntimeError,sqlite3.Error) as exc:
        print('RESEARCH19 ERROR:',str(exc),file=sys.stderr)
        return 2
    return 0

if __name__=='__main__': raise SystemExit(main())
