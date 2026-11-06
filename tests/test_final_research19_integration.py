"""Original-window Research30 integration; fixtures, model and feeds are synthetic."""
import asyncio,json,sqlite3,time,threading
from datetime import datetime,timedelta,timezone
from decimal import Decimal
from pathlib import Path
import pytest
from research30.core import Study,parse_time
from research30.cli import _single_run_lock
from research.market_data import Evidence
from research30_resilient import service
from vtcore.research19 import START,END,ResearchError,verify_existing,backup_and_migrate,original_fingerprint
from vtcore.runtime import Runtime

MINT='A'*32;PAIR='B'*32

def fixture(path):
    study=Study(path);study.start(parse_time(START));study.add_token(MINT,now=parse_time(START)+timedelta(minutes=1))
    old=parse_time(START)+timedelta(hours=1)
    study.insert(evidence(old),now=old)
    return study

def evidence(when=None,price='.01'):
    return Evidence(mint=MINT,pair=PAIR,dex='raydium',observed_at=(when or datetime.now(timezone.utc)).isoformat(),source_url='MOCK_ENGINEERING_RESEARCH_ONLY',price_usd=Decimal(price),liquidity_usd=Decimal('160000'),volume_h24_usd=Decimal('190000'),volume_h1_usd=Decimal('65000'),change_h1_pct=Decimal('12'),change_h24_pct=Decimal('15'),buys_h1=80,sells_h1=30,pair_created_ms=None)

def test_verified_migration_keeps_original_clock_records_and_backup(tmp_path):
    path=tmp_path/'study.sqlite';fixture(path);before=original_fingerprint(path)
    study,backup=backup_and_migrate(path)
    assert verify_existing(backup)['integrity']=='ok'
    assert original_fingerprint(path)==before==original_fingerprint(backup)
    assert parse_time(study.metadata()['start_utc'])==parse_time(START)
    assert parse_time(study.metadata()['end_utc'])==parse_time(END)
    with sqlite3.connect(path) as db:assert db.execute('SELECT count(*) FROM research19_ai').fetchone()[0]==0

def test_wrong_or_missing_journal_is_not_created_or_reset(tmp_path):
    missing=tmp_path/'missing.sqlite'
    with pytest.raises(ResearchError):backup_and_migrate(missing)
    assert not missing.exists()
    path=tmp_path/'other.sqlite';study=Study(path);study.start(parse_time(START)+timedelta(days=1));before=path.read_bytes()
    with pytest.raises(ResearchError):backup_and_migrate(path)
    assert path.read_bytes()==before

def test_locked_snapshot_has_a_deadline_and_preserves_source(tmp_path):
    from vtcore.research19 import bounded_backup
    path=tmp_path/'study.sqlite';fixture(path);before=original_fingerprint(path)
    lock=sqlite3.connect(path);lock.execute('PRAGMA journal_mode=DELETE');lock.execute('BEGIN EXCLUSIVE')
    backup=tmp_path/'incomplete.sqlite';started=time.monotonic()
    try:
        with pytest.raises(ResearchError,match='time budget'):bounded_backup(path,backup,timeout_seconds=.03)
    finally:lock.rollback();lock.close()
    assert time.monotonic()-started<2
    assert not backup.exists() and original_fingerprint(path)==before

def test_empty_strong_thesis_set_removes_only_automatic_research_watch_entries(tmp_path,monkeypatch):
    runtime=Runtime(tmp_path/'app');runtime.paper.configure({'enabled':True});runtime.store.set('monitor_enabled',True)
    manual={'market':'crypto','symbol':'SOLUSD','timeframe':'5m','source':'research30-manual'}
    runtime.store.set('watchlist',[manual,{'market':'crypto','symbol':MINT,'timeframe':'5m','source':'research30'}])
    monkeypatch.setattr(runtime.research19,'theses',lambda:[])
    runtime.research19._refresh_research_watchlist()
    assert runtime.store.get('watchlist')==[manual]

@pytest.mark.asyncio
async def test_collector_continues_remaining_bounded_historical_replay(tmp_path,monkeypatch):
    from research30_resilient import historical
    path=tmp_path/'study.sqlite';fixture(path);runtime=Runtime(tmp_path/'app');calls=[]
    def replay(*a,**k):
        calls.append(1)
        return {'remaining':int(len(calls)==1),'complete':len(calls)>1}
    async def no_quotes(*a,**k):return {'inserted':0,'duplicate':0,'missing':1}
    monkeypatch.setattr(historical,'replay_saved_evidence',replay);monkeypatch.setattr(service,'scan_once',no_quotes)
    await runtime.research19.start(path)
    for _ in range(100):
        if runtime.research19.replay_status['complete']:break
        await asyncio.sleep(.01)
    assert len(calls)==2 and runtime.research19.replay_status['complete']
    await runtime.research19.pause()

@pytest.mark.asyncio
async def test_exclusive_collector_pause_immediately_and_original_dates(tmp_path,monkeypatch):
    path=tmp_path/'study.sqlite';fixture(path);runtime=Runtime(tmp_path/'app')
    async def sleeping():await asyncio.Event().wait()
    monkeypatch.setattr(runtime.research19,'_loop',sleeping)
    await runtime.research19.start(path)
    with pytest.raises(RuntimeError):
        with _single_run_lock(path):pass
    await runtime.research19.pause()
    with _single_run_lock(path):pass
    assert not runtime.research19.status()['running']
    assert parse_time(verify_existing(path)['start_utc'])==parse_time(START)

@pytest.mark.asyncio
async def test_pause_during_thread_migration_cannot_launch_late_collector(tmp_path,monkeypatch):
    import vtcore.research19 as module
    path=tmp_path/'study.sqlite';fixture(path);runtime=Runtime(tmp_path/'app')
    entered=threading.Event();release=threading.Event();real=module.backup_and_migrate
    def slow(p):entered.set();assert release.wait(5);return real(p)
    monkeypatch.setattr(module,'backup_and_migrate',slow)
    start=asyncio.create_task(runtime.research19.start(path))
    assert await asyncio.to_thread(entered.wait,3)
    stop=asyncio.create_task(runtime.research19.pause());await asyncio.sleep(.01)
    assert not stop.done();release.set();await asyncio.gather(start,stop)
    assert not runtime.research19.status()['running'] and not runtime.store.get('research19_enabled')
    with _single_run_lock(path):pass

@pytest.mark.asyncio
async def test_missing_quotes_are_reported_not_a_healthy_collector(tmp_path,monkeypatch):
    path=tmp_path/'study.sqlite';fixture(path);runtime=Runtime(tmp_path/'app')
    async def empty(*a,**k):return {'inserted':0,'duplicate':0,'missing':1,'source_errors':{'NETWORK':1}}
    monkeypatch.setattr(service,'scan_once',empty)
    await runtime.research19.start(path)
    for _ in range(100):
        if runtime.research19.stats:break
        await asyncio.sleep(.01)
    state=runtime.research19.status();assert state['phase']=='NO_VALID_QUOTES'
    assert state['gaps'] and state['metadata']['observations']==1
    await runtime.research19.pause()

@pytest.mark.asyncio
async def test_corrupt_checkpoint_degrades_health_without_reset(tmp_path):
    path=tmp_path/'study.sqlite';fixture(path);backup_and_migrate(path);runtime=Runtime(tmp_path/'app');runtime.store.set('research19_path',str(path))
    with sqlite3.connect(path) as db:db.execute("INSERT INTO research19_runtime VALUES('checkpoint','[]')")
    state=runtime.research19.status();assert state['available'] and not state['collector_running_verified']
    assert state['metadata']['observations']==1

@pytest.mark.asyncio
async def test_six_research_models_are_genuine_separate_opinions_not_order_votes(tmp_path,monkeypatch):
    import vtcore.research19 as module
    path=tmp_path/'study.sqlite';study=fixture(path);backup_and_migrate(path)
    now=datetime.now(timezone.utc);study.insert(evidence(now),now=now);service.record_thesis(path,MINT,evidence(now),now)
    runtime=Runtime(tmp_path/'app');runtime.store.set('research19_path',str(path))
    class Provider:
        calls=[]
        def __init__(self,config):pass
        async def infer(self,role,context):
            Provider.calls.append((role,context));assert context['research30']['mint']==MINT
            return {'decision':'abstain','confidence':.7,'reason':json.dumps({'classification':'STRONG THESIS','growth_hypothesis':'Synthetic research test only','risks':['Unverified holders'],'invalidation':['Participation falls'],'uncertainty':['No actual model call']}),'evidence_keys':['research30']}
    monkeypatch.setattr(module,'ModelProvider',Provider)
    runtime.research19.queue_assessment(MINT);result=await runtime.research19.ai_task
    assert len(Provider.calls)==6 and result['all_six_models_responded']
    assert result['classification']=='STRONG THESIS' and result['execution_authorized'] is False
    assert all(f['decision']=='research_only' and f['approved'] is False for f in result['findings'])
    assert len(runtime.research19.assessments())==1
    assert runtime.gateway.list_proposals()==[]


def test_duplicate_thesis_uses_the_persisted_quote_not_an_unstored_price(tmp_path):
    path=tmp_path/'study.sqlite';study=fixture(path);service.ensure_tables(path)
    now=datetime.now(timezone.utc);original=evidence(now,price='.01');study.insert(original,now=now)
    newer=evidence(now+timedelta(seconds=1),price='.05');assert not study.insert(newer,now=now+timedelta(seconds=1))
    thesis=service.record_thesis(path,MINT,newer,now+timedelta(seconds=1))
    assert thesis['baseline_price_usd']==.01
    assert thesis['features']['liquidity_usd']==160000


def test_low_liquidity_is_not_automatic_broken_meme_thesis():
    from dataclasses import replace
    from research30_resilient.thesis import assess
    result=assess(replace(evidence(),liquidity_usd=Decimal('1000')),{'description':'Creator claim, not verified organic demand','historic_samples':4})
    assert result['classification']!='BROKEN THESIS' and result['execution_allowed'] is False
    assert result['evidence_domains']['verified_smart_money'] is None

@pytest.mark.asyncio
async def test_archived_research_attribution_survives_strategy_replay_and_restart(tmp_path,monkeypatch):
    import runpy
    import vtcore.runtime as runtime_module
    path=tmp_path/'study.sqlite';study=fixture(path);backup_and_migrate(path)
    now=datetime.now(timezone.utc)
    with service.db_connect(path) as db:db.execute('INSERT INTO research19_profiles VALUES(?,?,?,?,?)',(MINT,'TEST_ONLY','Creator meme claim',json.dumps([{'url':'https://example.invalid'}]),START))
    q=evidence(now);study.insert(q,now=now);thesis=service.record_thesis(path,MINT,q,now)
    assert thesis['classification']=='STRONG THESIS'
    runtime=Runtime(tmp_path/'app');runtime.store.set('backtest:crypto:'+MINT,{'edge_established':True,'source':'SYNTHETIC_TEST'});runtime.store.set('research19_path',str(path));runtime.paper.configure({'enabled':True});runtime.store.set('monitor_enabled',True)
    runtime.research19._refresh_research_watchlist();watch=runtime.store.get('watchlist')[0]
    assert watch['source']=='research30' and watch['symbol']==MINT
    high,low=runpy.run_path('tests/test_final_strategy.py')['complete_setup']()
    end=int(time.time()//300)*300-300;start=end-37200
    for i,r in enumerate(high):r['timestamp']=start+i*3600
    for i,r in enumerate(low):r['timestamp']=start+21000+i*300
    class Feed:
        async def quote(self,*a):return {'timestamp':time.time(),'timestamp_verified':True,'symbol':MINT,'price':102.8,'bid':102.79,'ask':102.81,'observed_at':time.time(),'source':'MOCK_ENGINEERING_ONLY'}
        async def candles(self,market,symbol,timeframe,count):return high if timeframe=='1h' else low
    class Model:
        calls=0
        def __init__(self,config):pass
        async def infer(self,role,context,*,budget=None):
            from council_fixture import reply
            assert context['asset']['symbol']==MINT and context['execution_mode']=='PAPER_SIMULATION'
            Model.calls+=1
            return reply(context)
    monkeypatch.setattr(runtime,'market_service',lambda:Feed());monkeypatch.setattr(runtime_module,'ModelProvider',Model)
    async def no_live(*a,**k):raise AssertionError('Research-to-paper must never call a live gateway')
    monkeypatch.setattr(runtime.gateway,'execute',no_live)
    from vtcore.strategy import analyze_strategy, configuration
    cfg=configuration({'market':'crypto','higher_interval_seconds':3600,'lower_interval_seconds':300})
    result=await runtime.paper_scan(watch,await Feed().quote(),analyze_strategy(high,low,cfg),Feed(),cfg);assert result['strategy']['valid'] and Model.calls==8
    position=runtime.paper.state()['positions'][0];assert position['order']['research30']['mint']==MINT
    runtime.paper.mark('crypto',MINT,{'price':position['target']+1,'observed_at':time.time(),'source':'MOCK_ENGINEERING_ONLY'})
    recovered=Runtime(tmp_path/'app');assert recovered.paper.state()['history'][0]['order']['research30']['classification']=='STRONG THESIS'
    assert parse_time(verify_existing(path)['start_utc'])==parse_time(START)

@pytest.mark.asyncio
async def test_sleep_wallclock_gap_triggers_immediate_scan_and_persisted_gap(tmp_path,monkeypatch):
    import vtcore.research19 as module
    from types import SimpleNamespace
    path=tmp_path/'study.sqlite';fixture(path);study,_=backup_and_migrate(path);runtime=Runtime(tmp_path/'app');r=runtime.research19
    runtime.store.set('research19_path',str(path));r.study=study;r.lease=_single_run_lock(path);r.lease.__enter__();r._set(phase='STARTING')
    clock=[time.time()];real_sleep=asyncio.sleep;scans=[]
    monkeypatch.setattr(module,'time',SimpleNamespace(time=lambda:clock[0],monotonic=time.monotonic))
    monkeypatch.setattr(module,'iso',lambda dt=None:(dt or datetime.fromtimestamp(clock[0],timezone.utc)).isoformat())
    async def beat():await asyncio.Event().wait()
    async def sleep(seconds):clock[0]+=3600;await real_sleep(0)
    async def scan(*a,**k):
        scans.append(clock[0])
        if len(scans)==2:raise asyncio.CancelledError()
        return {'inserted':0,'duplicate':1,'missing':0}
    monkeypatch.setattr(r,'_heartbeat',beat);monkeypatch.setattr(module.asyncio,'sleep',sleep);monkeypatch.setattr(service,'scan_once',scan)
    with pytest.raises(asyncio.CancelledError):await r._loop()
    assert len(scans)==2 and scans[1]-scans[0]==3600
    with sqlite3.connect(path) as db:assert db.execute("SELECT count(*) FROM research19_gaps WHERE reason='sleep_or_scheduler_collection_gap'").fetchone()[0]==1
    assert r.lease is None
