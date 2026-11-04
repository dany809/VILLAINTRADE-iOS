"""Runtime recovery/serialization regressions; no external services are used."""
import asyncio
import math
import time
from types import SimpleNamespace

import pytest

import vtcore.brokers as brokers
import vtcore.runtime as runtime_module
from vtcore.runtime import Runtime
from vtcore.paper import PaperError
from vtcore.security import _connect


WATCH={'market':'crypto','symbol':'FIXTURE','timeframe':'5m'}


def quote(price=100):
    return {'price':price,'bid':price-.01,'ask':price+.01,'observed_at':time.time(),
            'source':'ENGINEERING_FIXTURE_ONLY','symbol':'FIXTURE'}


def signal():
    return {'valid':True,'side':'buy','entry':100,'stop_loss':95,'take_profit':115,
            'setup_id':'fixture-sweep','timestamp':time.time()-1}


def approvals():
    return [{'agent_id':i,'approved':True,'decision':'approve'} for i in range(1,7)]


class Feed:
    def __init__(self,price=100):
        self.price=price
        self.called=asyncio.Event()
    async def quote(self,*args):
        self.called.set()
        return quote(self.price)
    async def candles(self,*args):
        return [{'timestamp':time.time()-3600,'open':100,'high':101,'low':99,
                 'close':100,'volume':1}]


@pytest.mark.asyncio
@pytest.mark.parametrize('invalid', ['stale','future','nan','boolean','text'])
async def test_paper_rejects_stale_future_or_invalid_confirmations_before_ai(tmp_path,monkeypatch,invalid):
    runtime=Runtime(tmp_path)
    runtime.paper.configure({'enabled':True})
    result=signal()
    result['timestamp']={'stale':time.time()-601,'future':time.time()+3,
                         'nan':math.nan,'boolean':True,'text':'2026-10-28'}[invalid]
    async def forbidden(*args):
        raise AssertionError('Invalid confirmation must not call an AI provider')
    monkeypatch.setattr(runtime.network,'analyze',forbidden)
    response=await runtime.paper_scan(WATCH,quote(),result,Feed(),{})
    assert response['agents']==[]
    assert any('confirmation is stale' in reason for reason in response['blockers'])
    assert runtime.paper.state()['positions']==[]


@pytest.mark.asyncio
@pytest.mark.parametrize('changed', ['aged_out','clock_moved_backward'])
async def test_paper_rechecks_confirmation_after_consensus(tmp_path,monkeypatch,changed):
    runtime=Runtime(tmp_path)
    runtime.paper.configure({'enabled':True})
    clock=[time.time()]
    result=dict(signal(),timestamp=clock[0]-(590 if changed=='aged_out' else 1))
    monkeypatch.setattr(runtime_module,'time',SimpleNamespace(time=lambda:clock[0]))
    async def six_votes(context):
        assert context['execution_mode']=='PAPER_SIMULATION'
        # The setup and all quoted prices remain unchanged. Only wall-clock
        # freshness changes, within the existing 120-second analysis budget.
        clock[0]+=15 if changed=='aged_out' else -4
        return approvals()
    monkeypatch.setattr(runtime.network,'analyze',six_votes)
    monkeypatch.setattr(runtime_module,'analyze_strategy',lambda *args:dict(result))
    with pytest.raises(PaperError,match='setup changed during consensus'):
        await runtime.paper_scan(WATCH,quote(),result,Feed(),{})
    assert runtime.paper.state()['positions']==[]


@pytest.mark.asyncio
async def test_restart_monitors_and_exits_existing_paper_position_without_ai(tmp_path,monkeypatch):
    previous=Runtime(tmp_path)
    previous.paper.configure({'enabled':True})
    order=previous.paper.prepare(signal(),quote(),'crypto','FIXTURE')
    entered=previous.paper.submit(order,approvals(),quote())
    # Disabling new simulated entries must not abandon the existing position.
    previous.paper.configure({'enabled':False})
    previous.store.set('monitor_enabled',False)
    restored=Runtime(tmp_path)
    feed=Feed(94)
    monkeypatch.setattr(restored,'market_service',lambda:feed)
    async def forbidden(*args):
        raise AssertionError('Recovery must not generate AI analysis or live trades')
    monkeypatch.setattr(restored.network,'analyze',forbidden)
    monkeypatch.setattr(restored.gateway,'execute',forbidden)
    try:
        await restored.startup()
        await asyncio.wait_for(feed.called.wait(),timeout=2)
        for _ in range(50):
            state=restored.paper.state()
            if state['history']:break
            await asyncio.sleep(.01)
        assert restored.task is None
        assert restored.account_task and not restored.account_task.done()
        assert not state['positions']
        assert state['history'][0]['id']==entered['id']
        assert state['history'][0]['reason']=='stop_loss'
        assert state['statistics']['realized_net_pnl']<0
        assert restored.gateway.execution_enabled is False
    finally:
        await restored.shutdown()
    assert restored.account_task.done()


@pytest.mark.asyncio
async def test_enabled_paper_restarts_account_monitor_without_enabling_ai(tmp_path):
    previous=Runtime(tmp_path)
    previous.paper.configure({'enabled':True})
    restored=Runtime(tmp_path)
    try:
        await restored.startup()
        assert restored.task is None
        assert restored.account_task and not restored.account_task.done()
        assert restored.store.get('monitor_enabled',False) is False
    finally:
        await restored.shutdown()


@pytest.mark.asyncio
@pytest.mark.parametrize('monitor_reason',['paper','broker'])
async def test_stopping_ai_keeps_existing_account_monitor_and_is_idempotent(tmp_path,monkeypatch,monitor_reason):
    runtime=Runtime(tmp_path)
    if monitor_reason=='paper':runtime.paper.configure({'enabled':True})
    else:runtime.broker=BrokerFixture()
    async def waiting():
        await asyncio.Event().wait()
    monkeypatch.setattr(runtime,'_loop',waiting)
    monkeypatch.setattr(runtime,'_account_loop',waiting)
    try:
        await runtime.start()
        analysis=runtime.task
        monitoring=runtime.account_task
        await asyncio.sleep(0)
        await runtime.stop()
        assert analysis.done()
        assert runtime.account_task is monitoring and not monitoring.done()
        assert runtime.store.get('monitor_enabled') is False
        await runtime.stop()
        assert runtime.account_task is monitoring and not monitoring.done()
        await runtime.start()
        assert runtime.account_task is monitoring
        assert runtime.task is not analysis
    finally:
        await runtime.shutdown()


class BrokerFixture:
    instances=[]
    def __init__(self,**credentials):
        from vtcore.mt5_time import MT5MarketClock
        self.market_timestamp_basis = credentials.get('market_timestamp_basis', 'utc')
        self.history_time_policy = credentials.get('history_time_policy', 'utc')
        self.time_policy = MT5MarketClock(self.market_timestamp_basis).setting
        self.identity='engineering-account-'+str(len(self.instances)+1)
        self.closed=False
        self.read_cancelled=False
        self.reading=0
        self.held=False
        self.entered=asyncio.Event()
        self.release=asyncio.Event()
        self.instances.append(self)
    async def account(self):
        self.reading+=1
        try:
            if self.held:
                self.entered.set()
                await self.release.wait()
            return {'account_id':self.identity,'source':'ENGINEERING_FIXTURE_ONLY',
                    'currency':'USD','timestamp':time.time(),'balance':10000,
                    'equity':10000,'free_margin':9000}
        except asyncio.CancelledError:
            self.read_cancelled=True
            raise
        finally:
            self.reading-=1
    async def positions(self):
        return []
    async def history(self):
        return []
    async def close(self):
        assert self.reading==0,'A terminal must not close during account polling'
        self.closed=True


@pytest.mark.asyncio
async def test_account_poll_replacement_and_disconnect_are_serialized(tmp_path,monkeypatch):
    BrokerFixture.instances=[]
    monkeypatch.setattr(brokers,'MT5Broker',BrokerFixture)
    runtime=Runtime(tmp_path)
    # Isolate explicit concurrent operations from background polling here.
    monkeypatch.setattr(runtime,'ensure_account_monitor',lambda:None)
    await runtime.connect('mt5',{'path':'ENGINEERING_FIXTURE_ONLY'})
    old=runtime.broker
    old.held=True
    sync=asyncio.create_task(runtime.sync_account())
    await asyncio.wait_for(old.entered.wait(),2)
    replacement=asyncio.create_task(runtime.connect('mt5',{'path':'OTHER_ENGINEERING_FIXTURE'}))
    await asyncio.sleep(.02)
    assert not replacement.done() and len(BrokerFixture.instances)==1
    disconnect=asyncio.create_task(runtime.disconnect())
    try:
        # Disconnect must cancel an awaitable stuck account poll, rather than
        # deadlock behind it. The fixture's finally block must complete before
        # any terminal close; a queued replacement still precedes disconnect.
        await asyncio.wait_for(disconnect,timeout=2)
        await asyncio.wait_for(asyncio.gather(sync,replacement),timeout=2)
    finally:
        old.release.set()
        for task in (sync,replacement,disconnect):
            if not task.done():task.cancel()
        await asyncio.gather(sync,replacement,disconnect,return_exceptions=True)
    assert old.read_cancelled is True and old.reading==0
    assert len(BrokerFixture.instances)==2
    assert all(instance.closed for instance in BrokerFixture.instances)
    assert runtime.broker is None
    assert runtime.store.get('account') is None
    assert runtime.store.get('positions')==[]
    assert runtime.security.credentials.get('broker.mt5') is None


@pytest.mark.asyncio
async def test_saved_broker_reconnect_starts_read_only_polling_without_ai(tmp_path,monkeypatch):
    BrokerFixture.instances=[]
    monkeypatch.setattr(brokers,'MT5Broker',BrokerFixture)
    previous=Runtime(tmp_path)
    # Persist through the normal encrypted credential path, then simulate restart.
    monkeypatch.setattr(previous,'ensure_account_monitor',lambda:None)
    await previous.connect('mt5',{'path':'ENGINEERING_FIXTURE_ONLY'})
    await previous.shutdown()
    restored=Runtime(tmp_path)
    try:
        await restored.startup()
        assert restored.broker is not None
        assert restored.task is None
        assert restored.account_task and not restored.account_task.done()
        assert restored.store.get('account')['source']=='ENGINEERING_FIXTURE_ONLY'
        assert restored.gateway.execution_enabled is False
    finally:
        await restored.shutdown()


def corrupt_control_evidence(runtime,fault):
    """Tamper isolated persisted evidence; never patch a verifier to pass."""
    if fault=='operational_journal':
        runtime.store.event('engineering_fixture',{'valid':True})
        with runtime.store.db() as db:
            db.execute("UPDATE final_journal SET hash='tampered' WHERE id=(SELECT max(id) FROM final_journal)")
        assert not runtime.store.verify_journal()
    elif fault=='execution_audit':
        with _connect(runtime.db_path) as db:
            runtime.gateway._audit(db,'engineering_fixture')
            db.execute("UPDATE gate_events SET hash='tampered' WHERE seq=(SELECT max(seq) FROM gate_events)")
        assert not runtime.gateway.verify_audit()
    else:
        # A persisted uncertain live result must remain visible, never resolved
        # by simulated trading or by a new set of model approvals.
        with _connect(runtime.db_path) as db:
            db.execute("""INSERT INTO gate_proposals
                (id,fingerprint,created,expires,order_json,decisions_json,quote_json,
                 account_json,integrity,state,updated)
                VALUES('engineering-unknown','engineering-fingerprint',?,?,?,?,?,?,?,'unknown',?)""",
                (time.time(),time.time()+300,'{}','[]','{}','{}','fixture-only',time.time()))
        assert runtime.gateway.status()['unreconciled_orders']==1


@pytest.mark.asyncio
@pytest.mark.parametrize('fault',['operational_journal','execution_audit','unreconciled_result'])
@pytest.mark.parametrize('phase',['before_consensus','after_consensus'])
async def test_paper_faults_block_new_risk_while_existing_position_exit_remains_possible(tmp_path,monkeypatch,fault,phase):
    runtime=Runtime(tmp_path)
    runtime.paper.configure({'enabled':True})
    previous=runtime.paper.prepare(signal(),quote(),'crypto','FIXTURE')
    old=runtime.paper.submit(previous,approvals(),quote())
    candidate=dict(signal(),setup_id='new-engineering-sweep',entry=116,
                   stop_loss=110,take_profit=135)
    calls=[]
    async def six_votes(context):
        calls.append(context)
        if phase=='after_consensus':corrupt_control_evidence(runtime,fault)
        return approvals()
    monkeypatch.setattr(runtime.network,'analyze',six_votes)
    monkeypatch.setattr(runtime_module,'analyze_strategy',lambda *args:dict(candidate))
    if phase=='before_consensus':
        corrupt_control_evidence(runtime,fault)
        result=await runtime.paper_scan(WATCH,quote(116),candidate,Feed(116),{})
        assert calls==[]
        assert any(any(term in message.lower() for term in ('audit','fault','integrity','unreconciled'))
                   for message in result['blockers'])
    else:
        with pytest.raises(PaperError,match='(?i)audit|fault|integrity|unreconciled'):
            await runtime.paper_scan(WATCH,quote(116),candidate,Feed(116),{})
        assert len(calls)==1
    state=runtime.paper.state()
    assert not state['positions']
    assert len(state['history'])==1 and state['history'][0]['id']==old['id']
    assert state['history'][0]['reason']=='take_profit'
    if fault=='unreconciled_result':
        assert runtime.gateway.status()['unreconciled_orders']==1
