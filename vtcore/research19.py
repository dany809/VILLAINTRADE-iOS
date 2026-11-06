"""Current-platform Research30 ownership, verified migration and supervision.

No study creation/reset and no order adapter. Only a pre-existing exact study
window can be resumed. The same OS lock is used by legacy observer run loops.
"""
from __future__ import annotations
import asyncio,hashlib,json,os,sqlite3,time,uuid
from contextlib import closing,contextmanager
from datetime import datetime,timezone
from pathlib import Path
from research30.core import Study,parse_time,iso
from research30.cli import _single_run_lock
from research30_resilient import service
from research30_resilient.outcomes import evaluate_sampled_outcomes
from .agents import ModelProvider,ModelUnavailable,ROLES

START='2026-10-20T16:54:23Z';END='2026-11-19T16:54:23Z'
LABELS=('STRONG THESIS','DEVELOPING THESIS','INSUFFICIENT EVIDENCE','BROKEN THESIS')
LEGACY_LABELS=dict(zip(('HIGH_INTEREST','BUILDING_THESIS','UNCONFIRMED','FADE_OR_AVOID'),LABELS))
class ResearchError(ValueError):pass

def connect_ro(path):return sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True,timeout=10)

def verify_existing(path,integrity=True):
    path=Path(path).expanduser().resolve()
    if not path.is_file():raise ResearchError('Original study.sqlite is unavailable. Select the existing Research30 journal; no new study was created.')
    with closing(connect_ro(path)) as db:
        deadline=time.monotonic()+30
        db.set_progress_handler(lambda:int(time.monotonic()>deadline),10000)
        tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {'study','tokens','observations','events'}<=tables:raise ResearchError('Selected file is not the initialized original Research30 schema; no reset was attempted.')
        row=db.execute('SELECT start_utc,end_utc,mode FROM study WHERE id=1').fetchone()
        if not row or row[2]!='READ_ONLY':raise ResearchError('Original READ_ONLY study metadata missing.')
        if parse_time(row[0])!=parse_time(START) or parse_time(row[1])!=parse_time(END):raise ResearchError('Study dates differ from the specified original experiment. Dates were preserved; review the selected file.')
        if integrity and db.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ResearchError('SQLite integrity check failed. Restore a verified backup before resuming.')
        count=db.execute('SELECT count(*) FROM observations').fetchone()[0]
        candidates=db.execute('SELECT count(*) FROM tokens').fetchone()[0]
        last=db.execute('SELECT max(seen_utc) FROM observations').fetchone()[0]
    return {'path':str(path),'start_utc':row[0],'end_utc':row[1],'mode':row[2],'observations':count,'candidates':candidates,'last_observation_utc':last,'integrity':'ok' if integrity else 'not_rechecked'}

def original_fingerprint(path):
    output={}
    deadline=time.monotonic()+60
    with closing(connect_ro(path)) as db:
        db.set_progress_handler(lambda:int(time.monotonic()>deadline),10000)
        for table in ('study','tokens','observations','events'):
            digest=hashlib.sha256();count=0
            for row in db.execute('SELECT * FROM '+table+' ORDER BY rowid'):
                if time.monotonic()>deadline:raise ResearchError('Study fingerprint exceeded its time budget; continuation was not started.')
                digest.update(json.dumps(row,ensure_ascii=False,separators=(',',':'),default=str).encode());count+=1
            output[table]={'count':count,'sha256':digest.hexdigest()}
    return output

def bounded_backup(path,backup,timeout_seconds=60):
    """Bound lock contention and copy time without releasing collector ownership."""
    deadline=time.monotonic()+timeout_seconds
    def progress(status,remaining,total):
        if time.monotonic()>deadline:raise ResearchError('Study backup exceeded its time budget; original journal was preserved.')
    try:
        with closing(sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True,timeout=min(.25,timeout_seconds))) as source,closing(sqlite3.connect(backup)) as destination:
            source.backup(destination,pages=256,progress=progress,sleep=.05)
    except BaseException:
        Path(backup).unlink(missing_ok=True)
        raise

class ExistingStudy(Study):
    def __init__(self,path):self.path=Path(path).resolve()
    @contextmanager
    def _db(self):
        db=sqlite3.connect(self.path.as_uri()+'?mode=rw',uri=True,timeout=15)
        try:
            with db:yield db
        finally:db.close()

def backup_and_migrate(path):
    meta=verify_existing(path);path=Path(path).resolve();before=original_fingerprint(path)
    directory=path.parent/'upgrade_backups';directory.mkdir(exist_ok=True)
    backup=directory/('integrated19_'+time.strftime('%Y%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:8]+'.sqlite')
    bounded_backup(path,backup)
    if verify_existing(backup)['integrity']!='ok' or original_fingerprint(backup)!=before:raise ResearchError('Backup verification failed; migration not attempted.')
    study=ExistingStudy(path);service.ensure_tables(path)
    with service.db_connect(path) as db:
        db.executescript('''CREATE TABLE IF NOT EXISTS research19_runtime(key TEXT PRIMARY KEY,value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS research19_gaps(id INTEGER PRIMARY KEY AUTOINCREMENT,start_utc TEXT NOT NULL,end_utc TEXT NOT NULL,reason TEXT NOT NULL,UNIQUE(start_utc,end_utc,reason));
        CREATE TABLE IF NOT EXISTS research19_ai(id INTEGER PRIMARY KEY AUTOINCREMENT,mint TEXT NOT NULL,observed_utc TEXT,created_utc TEXT NOT NULL,report_json TEXT NOT NULL);''')
    if original_fingerprint(path)!=before:raise ResearchError('Preservation check failed. Original table fingerprints changed; resume refused.')
    (backup.with_suffix('.json')).write_text(json.dumps({'verified':True,'study':meta,'original_tables':before,'original_rows_unchanged':True},indent=2),encoding='utf-8')
    return study,str(backup)

class Research19:
    def __init__(self,runtime):
        self.runtime=runtime;self.task=None;self.ai_task=None;self.lease=None;self.study=None;self.owner=uuid.uuid4().hex
        self._control=asyncio.Lock();self._generation=0;self.watchdog=None
        self.phase='NOT_STARTED';self.ai_error=None;self.last_error=None;self.interval=900;self.last_completed=None;self.last_valid=None;self.last_pulse=None;self.stats={};self.backup=None;self.replay_status={'complete':True,'not_started':True}
    @property
    def path(self):
        value=self.runtime.store.get('research19_path') or os.getenv('VT_RESEARCH30_DB_PATH') or os.getenv('RESEARCH30_DB_PATH')
        if value:return Path(value).expanduser().resolve()
        if os.getenv('LOCALAPPDATA'):return Path(os.environ['LOCALAPPDATA'])/'VILLAINTRADE'/'Research30'/'study.sqlite'
        return Path(__file__).resolve().parents[1]/'research30'/'local_data'/'study.sqlite'
    def _set(self,**values):
        for k,v in values.items():setattr(self,k,v)
        if not self.study:return
        record={'phase':self.phase,'owner':self.owner,'pid':os.getpid(),'last_heartbeat_utc':iso(),'last_completed_scan_utc':self.last_completed,'last_valid_quote_scan_utc':self.last_valid,'stats':self.stats,'error':self.last_error,'backup':self.backup,'collector_version':'19.2-integrated','protocol':'append-only aged-cohort recovery; original study window unchanged','historical_replay':self.replay_status}
        with service.db_connect(self.path) as db:db.execute("INSERT INTO research19_runtime VALUES('checkpoint',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(json.dumps(record,allow_nan=False),))
        self.last_pulse=time.time()
    def _gap(self,start,end,reason):
        if not start:return
        if parse_time(end)<=parse_time(start):return
        with service.db_connect(self.path) as db:db.execute('INSERT OR IGNORE INTO research19_gaps(start_utc,end_utc,reason) VALUES(?,?,?)',(start,end,reason))
    async def boot(self):
        if not self.watchdog or self.watchdog.done():self.watchdog=asyncio.create_task(self._watchdog(),name='research30-recovery-watchdog')
    async def _watchdog(self):
        while True:
            if self.runtime.store.get('research19_enabled',False) and (not self.task or self.task.done()) and time.time()<parse_time(END).timestamp():
                try:await self.start()
                except Exception as exc:
                    self.last_error='Research recovery blocked: '+type(exc).__name__
                    self.runtime.store.event('research19_recovery_blocked',{'error_type':type(exc).__name__})
            await asyncio.sleep(60)
    async def close(self):
        if self.watchdog:self.watchdog.cancel();await asyncio.gather(self.watchdog,return_exceptions=True);self.watchdog=None
        await self.pause(persist=False)
    async def start(self,path=None):
        async with self._control:return await self._start(path)
    async def _start(self,path=None):
        generation=self._generation
        if self.ai_task and not self.ai_task.done():raise ResearchError('Wait for the research council or pause it before changing collector ownership.')
        if time.time()>=parse_time(END).timestamp():raise ResearchError('The original study window has ended; its dates will not be extended or reset.')
        if self.task and not self.task.done():
            if path and Path(path).resolve()!=self.path:raise ResearchError('Pause the existing collector before selecting another journal.')
            return self.status()
        candidate=Path(path).expanduser().resolve() if path else self.path
        await asyncio.to_thread(verify_existing,candidate)
        lease=_single_run_lock(candidate)
        try:
            try:lease.__enter__()
            except RuntimeError:raise ResearchError('Another Research30 collector owns this journal. Stop or pause its original window before resuming here; no competing observer was started.') from None
            migration=asyncio.create_task(asyncio.to_thread(backup_and_migrate,candidate))
            try:study,backup=await asyncio.shield(migration)
            except asyncio.CancelledError:
                await asyncio.shield(migration)
                raise
        except BaseException:
            try:lease.__exit__(None,None,None)
            except (RuntimeError,OSError):pass
            raise
        try:
            self.runtime.store.set('research19_path',str(candidate));self.runtime.store.set('research19_enabled',True)
            self.lease=lease;self.study=study;self.backup=backup
            meta=verify_existing(candidate,False)
            self.last_valid=meta['last_observation_utc']
            await self._replay_batch(candidate)
            if meta['last_observation_utc'] and time.time()-parse_time(meta['last_observation_utc']).timestamp()>self.interval*3:self._gap(meta['last_observation_utc'],iso(),'recorded_observation_gap_before_resume')
            self._set(phase='STARTING',last_error=None)
            if generation!=self._generation:
                self.runtime.store.set('research19_enabled',False)
                self._set(phase='PAUSED')
                if self.lease:self.lease.__exit__(None,None,None);self.lease=None
                return self.status()
            self.task=asyncio.create_task(self._loop(),name='single-owner-research30')
            return self.status()
        except BaseException:
            if self.lease:self.lease.__exit__(None,None,None);self.lease=None
            self.runtime.store.set('research19_enabled',False)
            raise
    async def pause(self,persist=True):
        if persist:self._generation+=1
        async with self._control:return await self._pause(persist)
    async def _pause(self,persist=True):
        if persist:self.runtime.store.set('research19_enabled',False)
        if self.ai_task:
            self.ai_task.cancel();await asyncio.gather(self.ai_task,return_exceptions=True);self.ai_task=None
        if self.task:
            self.task.cancel();await asyncio.gather(self.task,return_exceptions=True);self.task=None
        if self.lease:self.lease.__exit__(None,None,None);self.lease=None
        return self.status()
    async def _heartbeat(self):
        while True:
            self._set();await asyncio.sleep(10)
    async def _replay_batch(self,path):
        from research30_resilient.historical import replay_saved_evidence
        replay=asyncio.create_task(asyncio.to_thread(replay_saved_evidence,path))
        try:self.replay_status=await asyncio.shield(replay)
        except asyncio.CancelledError:
            # The bounded writing thread must finish before ownership is freed.
            await asyncio.shield(replay)
            raise
    async def _loop(self):
        beat=asyncio.create_task(self._heartbeat());failures=0;next_scan=time.time()
        try:
            while time.time()<parse_time(END).timestamp():
                if not self.replay_status.get('complete',True) and not self.replay_status.get('error'):
                    try:await self._replay_batch(self.path)
                    except asyncio.CancelledError:raise
                    except Exception as exc:
                        self.replay_status={**self.replay_status,'error':type(exc).__name__}
                        self.runtime.store.event('research19_replay_blocked',{'error_type':type(exc).__name__})
                if time.time()<next_scan:
                    await asyncio.sleep(min(5,next_scan-time.time()));continue
                if time.time()-next_scan>self.interval*2:self._gap(iso(datetime.fromtimestamp(next_scan,timezone.utc)),iso(),'sleep_or_scheduler_collection_gap')
                self._set(phase='SCANNING',last_error=None)
                try:
                    await asyncio.wait_for(asyncio.to_thread(verify_existing,self.path),timeout=30)
                    previous=self.last_valid
                    stats=await asyncio.wait_for(service.scan_once(self.study,owner=self.owner),timeout=120)
                    stamp=iso();good=stats['inserted']+stats['duplicate']
                    self._set(stats=stats,last_completed=stamp,last_valid=stamp if good else self.last_valid,phase='RUNNING' if good else 'NO_VALID_QUOTES')
                    if good and previous and parse_time(stamp).timestamp()-parse_time(previous).timestamp()>self.interval*3:self._gap(previous,stamp,'collection_gap_no_synthetic_backfill')
                    failures=0 if good else failures+1
                    if good:
                        self._refresh_research_watchlist()
                        config=self.runtime.ai_config()
                        if ModelProvider(config).configured and time.time()-self.runtime.store.get('research19_last_auto_ai',0)>3600:
                            candidates=[t for t in self.theses() if t['detail'].get('classification') in ('STRONG THESIS','DEVELOPING THESIS') and time.time()-parse_time(t['scored_utc']).timestamp()<=3600]
                            if candidates and not (self.ai_task and not self.ai_task.done()):
                                self.queue_assessment(candidates[0]['mint']);self.runtime.store.set('research19_last_auto_ai',time.time())
                except asyncio.CancelledError:raise
                except Exception as exc:
                    failures+=1;self._set(phase='ERROR',last_error='Collection failed safely: '+type(exc).__name__)
                next_scan=time.time()+min(self.interval*4,self.interval*max(1,2**min(failures,2)))
        except asyncio.CancelledError:raise
        finally:
            beat.cancel();await asyncio.gather(beat,return_exceptions=True)
            try:self._set(phase='COMPLETE' if time.time()>=parse_time(END).timestamp() else 'PAUSED')
            except sqlite3.Error:pass
            if self.lease:self.lease.__exit__(None,None,None);self.lease=None
    def status(self):
        try:
            state=self._status();state['ai']={'running':bool(self.ai_task and not self.ai_task.done()),'error':self.ai_error};return state
        except Exception as exc:return {'available':False,'running':False,'phase':'RESEARCH_HEALTH_UNAVAILABLE','message':'Research health could not be read; no reset attempted.','error_type':type(exc).__name__,'path':str(self.path),'expected_start_utc':START,'expected_end_utc':END}
    def _status(self):
        try:meta=verify_existing(self.path,False)
        except (ResearchError,sqlite3.Error,ValueError) as exc:return {'available':False,'running':False,'phase':'JOURNAL_UNAVAILABLE','message':str(exc) if isinstance(exc,ResearchError) else 'Original journal could not be read; no reset attempted.','path':str(self.path),'expected_start_utc':START,'expected_end_utc':END,'study_created':False}
        checkpoint={};gaps=[]
        with closing(connect_ro(self.path)) as db:
            names={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if 'research19_runtime' in names:
                row=db.execute("SELECT value FROM research19_runtime WHERE key='checkpoint'").fetchone()
                if row:
                    try:
                        checkpoint=json.loads(row[0])
                        if not isinstance(checkpoint,dict):checkpoint={'phase':'CHECKPOINT_INVALID'}
                    except (ValueError,TypeError):checkpoint={'phase':'CHECKPOINT_INVALID'}
            if 'research19_gaps' in names:gaps=[dict(zip(('start_utc','end_utc','reason'),r)) for r in db.execute('SELECT start_utc,end_utc,reason FROM research19_gaps ORDER BY id DESC LIMIT 100')]
        heartbeat=checkpoint.get('last_heartbeat_utc')
        try:age=time.time()-parse_time(heartbeat).timestamp() if heartbeat else None
        except (ValueError,TypeError):age=None
        if age is not None and age< -2:age=None
        running=bool(self.task and not self.task.done());phase=checkpoint.get('phase','NOT_STARTED')
        if phase not in ('PAUSED','NOT_STARTED','COMPLETE') and (age is None or age>45):phase='STALE_OBSERVER'
        quote_age=time.time()-parse_time(meta['last_observation_utc']).timestamp() if meta['last_observation_utc'] else None
        if running and phase=='RUNNING' and (quote_age is None or quote_age>self.interval*3):phase='NO_RECENT_QUOTES'
        return {'expected_start_utc':START,'expected_end_utc':END,'available':True,'running':running,'collector_running_verified':running and age is not None and age<=45,'phase':phase,'metadata':meta,'health':checkpoint,'heartbeat_age_seconds':age,'last_quote_age_seconds':quote_age,'gaps':gaps,'enabled':self.runtime.store.get('research19_enabled',False),'owner_is_this_application':checkpoint.get('owner')==self.owner,'execution_authorized':False}
    def theses(self):
        try:
            verify_existing(self.path,False)
            rows=service.latest_theses(self.path,1000)
            for row in rows:
                row['detail'].setdefault('classification',LEGACY_LABELS.get(row['stance'],'INSUFFICIENT EVIDENCE'))
                row['detail'].setdefault('model_generated',False)
            return rows
        except (ResearchError,sqlite3.Error,ValueError,TypeError):return []
    def evidence(self,mint):
        for row in self.theses():
            if row['mint']==mint or 'pool:'+row['detail'].get('pair','')==mint:
                reports=self.assessments(row['mint'])
                latest=reports[0] if reports else None
                summary={k:latest.get(k) for k in ('classification','votes','disagreement','all_six_models_responded','created_utc')} if latest else None
                return {'mint':row['mint'],'scored_utc':row['scored_utc'],'rule_assessment':row['detail'],'model_generated':False,'ai_opinions_not_verified_facts':summary,'execution_authorized':False,'age_seconds':max(0,time.time()-parse_time(row['scored_utc']).timestamp()),'stale':time.time()-parse_time(row['scored_utc']).timestamp()>self.interval*2}
        return None
    def observations(self,mint):
        verify_existing(self.path,False)
        with closing(connect_ro(self.path)) as db:rows=db.execute('SELECT id,seen_utc,price_usd,liquidity_usd,pair,dex FROM observations WHERE mint=? ORDER BY seen_utc,id LIMIT 10000',(mint,)).fetchall()
        return [dict(zip(('observation_id','observed_utc','price_usd','liquidity_usd','pair','dex'),r)) for r in rows]
    def outcomes(self):
        verify_existing(self.path,False)
        return evaluate_sampled_outcomes(self.path)
    def _refresh_research_watchlist(self):
        if not self.runtime.store.get('monitor_enabled', False):return
        candidates=[r for r in self.theses() if r['detail'].get('classification')=='STRONG THESIS' and time.time()-parse_time(r['scored_utc']).timestamp()<=3600][:2]
        watch=[w for w in self.runtime.store.get('watchlist',[]) if w.get('source')!='research30']
        watch.extend({'market':'crypto','symbol':r['mint'],'timeframe':'5m','source':'research30'} for r in candidates if not any(w['symbol']==r['mint'] for w in watch))
        self.runtime.store.set('watchlist',watch)
    def queue_assessment(self,mint):
        if self._control.locked():raise ResearchError('Research ownership is changing; retry after the control operation completes.')
        if not self.evidence(mint):raise ResearchError('No persisted thesis evidence for this mint')
        with closing(connect_ro(self.path)) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='research19_ai'").fetchone():raise ResearchError('Start/resume Research30 once to verify its backup and migration before AI assessments.')
        if self.ai_task and not self.ai_task.done():raise ResearchError('A research council assessment is already running')
        self.ai_error=None;self.ai_task=asyncio.create_task(self._assessment_job(mint),name='research30-six-agent-council');return {'queued':True,'execution_authorized':False}
    async def _assessment_job(self,mint):
        lease=None
        try:
            if self.lease is None:lease=_single_run_lock(self.path);lease.__enter__()
            return await asyncio.wait_for(self._assess(mint),timeout=240)
        except asyncio.CancelledError:raise
        except Exception as exc:
            self.ai_error='Research assessment could not complete or persist: '+type(exc).__name__
            self.runtime.store.event('research19_ai_failed',{'mint':mint,'error_type':type(exc).__name__})
            return {'failed':True,'execution_authorized':False}
        finally:
            if lease:lease.__exit__(None,None,None)
    async def _assess(self,mint):
        path=self.path;evidence=self.evidence(mint);provider=ModelProvider(self.runtime.ai_config());findings=[]
        for index,(name,role) in enumerate(ROLES):
            context={'market':'crypto','symbol':mint,'research30':evidence,'preceding_research_agents':[{**{k:f.get(k) for k in ('agent_id','name','research_classification','confidence','evidence_keys')},'growth_summary':f.get('assessment',{}).get('growth_hypothesis','')[:240],'risk_summary':[x[:140] for x in f.get('assessment',{}).get('risks',[])[:3]]} for f in findings],'execution_ready':False,'strategy':{'valid':False},'research_scope':'Thesis research only; volatility and speculative risk are not automatic thesis rejection. Separate missing social/wallet evidence from measured market activity.'}
            instructions=role+' For this research assessment, put a JSON object in reason with exactly classification (STRONG THESIS, DEVELOPING THESIS, INSUFFICIENT EVIDENCE, BROKEN THESIS), growth_hypothesis, risks (list), invalidation (list), and uncertainty (list). Base claims only on supplied observations. These are research opinions, never orders.'
            try:
                result=await provider.infer(instructions,context);content=json.loads(result['reason'])
                if set(content)!={'classification','growth_hypothesis','risks','invalidation','uncertainty'} or content['classification'] not in LABELS or not isinstance(content['growth_hypothesis'],str) or any(not isinstance(content[k],list) or any(not isinstance(x,str) for x in content[k]) for k in ('risks','invalidation','uncertainty')):raise ValueError('Invalid research schema')
                finding={'agent_id':index+1,'name':name,'research_classification':content['classification'],'assessment':content,'reason':json.dumps(content,ensure_ascii=False),'confidence':result['confidence'],'evidence_keys':result['evidence_keys'],'model_generated':True}
            except (ModelUnavailable,ValueError,TypeError,KeyError) as exc:
                finding={'agent_id':index+1,'name':name,'research_classification':None,'model_generated':False,'reason':'Research model unavailable; no thesis opinion invented.','diagnostic_code':exc.code if isinstance(exc,ModelUnavailable) else 'AI_INVALID_RESPONSE'}
                if isinstance(exc,ModelUnavailable):finding['diagnostic']=exc.public();finding['reason']=exc.public()['message']
            finding.update(decision='research_only',approved=False,timestamp=time.time(),mint=mint,research_only=True)
            findings.append(finding);self.runtime.store.event('agent_message',finding)
            self.runtime.network.statuses[index]['last_decision']=finding;self.runtime.network.statuses[index]['status']='ready' if finding['model_generated'] else 'unavailable'
            await self.runtime.publish({'type':'agent_message','data':finding})
        votes={label:sum(f.get('research_classification')==label for f in findings) for label in LABELS}
        valid=sum(votes.values());winner=max(votes,key=votes.get)
        report={'mint':mint,'created_utc':iso(),'findings':findings,'votes':votes,'classification':winner if valid==6 and votes[winner]>=4 else None,'disagreement':len([n for n in votes.values() if n])>1,'all_six_models_responded':valid==6,'execution_authorized':False,'ai_opinions_not_verified_facts':True}
        with service.db_connect(path) as db:db.execute('INSERT INTO research19_ai(mint,observed_utc,created_utc,report_json) VALUES(?,?,?,?)',(mint,evidence['scored_utc'],iso(),json.dumps(report,allow_nan=False)))
        return report
    def assessments(self,mint=None):
        try:
            with closing(connect_ro(self.path)) as db:
                rows=db.execute('SELECT report_json FROM research19_ai '+('WHERE mint=? ' if mint else '')+'ORDER BY id DESC LIMIT 30',(mint,) if mint else ()).fetchall()
            return [json.loads(r[0]) for r in rows]
        except sqlite3.Error:return []

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--verify',action='store_true');p.add_argument('--db',required=True);args=p.parse_args()
    print(json.dumps(verify_existing(args.db),indent=2))
