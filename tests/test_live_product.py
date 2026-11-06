"""Live-only control contracts. All broker/model observations are isolated doubles.

No test connects to an external account or submits a financial transaction.
"""
import asyncio
import copy
import time

import pytest
from test_ecosystem_api import app, client, auth, command
from vtcore.execution import GatewayError
from vtcore.live import digest
from vtcore.runtime import Runtime
from vtcore.security import SecurityError

WATCH={'market':'stocks','symbol':'#Intel','timeframe':'5m'}


class ReadOnlyBroker:
    source='metatrader5-terminal'
    def __init__(self, *, costs=True, mode=1):
        self.costs=costs;self.mode=mode;self.sends=0
    async def account(self):
        return {'source':self.source,'account_id':'ISOLATED-ACCOUNT','currency':'USD','timestamp':time.time(),
                'equity':10000.,'balance':10000.,'free_margin':9000.}
    async def positions(self):return []
    async def history(self):return []
    async def quote(self,market,symbol):
        return {'market':market,'symbol':symbol,'bid':99.99,'ask':100.01,'price':100.,'source':self.source,
                'timestamp':time.time(),'timestamp_verified':True,'executable':True}
    async def instrument(self,symbol):
        return {'source':self.source,'timestamp':time.time(),'provider_symbol':symbol,'unit_size':1.,'unit_step':.01,
                'min_units':.01,'max_units':100.,'quote_currency':'USD','account_currency':'USD','execution_mode':self.mode}
    async def preflight(self,order):
        return {'source':self.source,'timestamp':time.time(),'costs_verified':self.costs,'expected_cost':.2 if self.costs else None,
                'margin_verified':True,'margin_required':10.,'unit_size':1.,'quote_currency':'USD'}
    async def execute(self,*args,**kwargs):
        self.sends+=1
        raise AssertionError('A readiness or control test must never submit an order')


def connect_fixture(runtime,monkeypatch,broker=None):
    broker=broker or ReadOnlyBroker()
    runtime.broker=broker
    runtime.store.set('connected_provider','mt5')
    runtime._account_snapshot({'source':broker.source,'account_id':'ISOLATED-ACCOUNT','currency':'USD','timestamp':time.time(),
        'equity':10000.,'balance':10000.,'free_margin':9000.},[])
    config={'provider':'ollama','model':'isolated-structured-fixture'}
    monkeypatch.setattr(runtime,'ai_config',lambda:copy.deepcopy(config))
    runtime.store.set('ai_provider_test',{'provider':config['provider'],'model':config['model'],
        'all_six_models_responded':True,'structured_output_valid':True,'configuration_hash':digest(config),'tested_at':time.time()})
    return broker


@pytest.mark.asyncio
async def test_readiness_reports_real_cost_and_execution_capability_gaps(client,app,monkeypatch):
    runtime=app.state.runtime
    broker=connect_fixture(runtime,monkeypatch,ReadOnlyBroker(costs=False,mode=2))
    async with client:
        h=await auth(client)
        result=await client.get('/api/final/live/readiness',headers=h,params=WATCH)
        assert result.status_code==200
        body=result.json()
        assert not body['ready']
        assert {'LIVE_COSTS_UNVERIFIED','LIVE_PRICE_BOUND_UNSUPPORTED'} <= {b['code'] for b in body['blockers']}
        attempted=await client.post('/api/final/live/start',headers=h,json={**WATCH,'acknowledge_live':True,'readiness_revision':runtime.live.readiness_revision(WATCH)})
        assert attempted.status_code==409 and attempted.json()['started'] is False
        assert broker.sends==0 and not runtime.gateway.execution_enabled and not runtime.live.state()['active']
        assert runtime.gateway.status()['bootstrap_order_lock']


@pytest.mark.asyncio
async def test_successful_controls_use_exact_subject_fresh_auth_stop_and_never_resume(client,app,monkeypatch):
    runtime=app.state.runtime
    broker=connect_fixture(runtime,monkeypatch)
    evaluated=asyncio.Event();release=asyncio.Event()
    async def evaluate(watch):
        assert watch==WATCH
        evaluated.set();await release.wait()
        return {'published':False,'reviewed':False}
    monkeypatch.setattr(runtime.signals,'_evaluate',evaluate)
    async with client:
        h=await auth(client)
        missing=await client.post('/api/final/live/start',headers=h,json=WATCH)
        assert missing.status_code==409 and not runtime.live.state()['active']
        started=await client.post('/api/final/live/start',headers=h,json={**WATCH,'acknowledge_live':True,'readiness_revision':runtime.live.readiness_revision(WATCH)})
        assert started.status_code==200,started.text
        await asyncio.wait_for(evaluated.wait(),2)
        state=runtime.live.state()
        assert state['active'] and state['subject']==WATCH and 0 < state['expires_at']-time.time() <=300
        second=await client.post('/api/final/live/start',headers=h,json={**WATCH,'acknowledge_live':True,'readiness_revision':runtime.live.readiness_revision(WATCH)})
        assert second.status_code==409
        stopped=await command(client,h,'live.stop',version=0)  # Stop bypasses stale revisions.
        assert stopped.status_code==200 and not stopped.json()['result']['active']
        release.set();await runtime.live.drain()
        assert broker.sends==0 and not runtime.gateway.execution_enabled
        restored=Runtime(runtime.data_dir)
        assert not restored.live.state()['active'] and not restored.gateway.execution_enabled
        assert restored.store.get('live:grant') is None
        assert not restored.gateway.status()['emergency_engaged']
        assert (await client.post('/api/v1/live/start',headers=h,json={**WATCH,'acknowledge_live':True,'readiness_revision':runtime.live.readiness_revision(WATCH)})).status_code in (404,405)


@pytest.mark.asyncio
async def test_stop_wins_while_start_readiness_is_pending(client,app,monkeypatch):
    runtime=app.state.runtime;broker=connect_fixture(runtime,monkeypatch)
    waiting=asyncio.Event();release=asyncio.Event();real=broker.preflight
    async def blocked(order):waiting.set();await release.wait();return await real(order)
    monkeypatch.setattr(broker,'preflight',blocked)
    async with client:
        h=await auth(client)
        task=asyncio.create_task(client.post('/api/final/live/start',headers=h,json={**WATCH,'acknowledge_live':True,'readiness_revision':runtime.live.readiness_revision(WATCH)}))
        await asyncio.wait_for(waiting.wait(),2)
        # The Stop endpoint must bypass the long operation's ecosystem lock.
        stopped=await asyncio.wait_for(client.post('/api/final/live/stop',headers=h,json={}),1)
        assert stopped.status_code==200 and not stopped.json()['active']
        release.set()
        response=await task
        assert response.status_code==409 and not runtime.gateway.execution_enabled and broker.sends==0


@pytest.mark.asyncio
async def test_retired_simulation_is_not_in_active_state_and_private_history_is_unchanged(client,app):
    runtime=app.state.runtime
    old=runtime.paper
    old.configure({'enabled':True})
    with old.db() as db:
        before={t:[tuple(r) for r in db.execute('SELECT * FROM '+t)] for t in ('final_paper_config','final_paper_account','final_paper_positions','final_paper_journal')}
    async with client:
        h=await auth(client)
        for url,method,payload in [('/api/final/paper','get',None),('/api/v1/paper','get',None),('/api/final/paper/config','put',{'enabled':True}),('/api/final/paper/positions/old/close','post',{})]:
            options={'headers':h}
            if payload is not None:options['json']=payload
            assert (await getattr(client,method)(url,**options)).status_code==410
        assert (await command(client,h,'paper.configure',{'config':{'enabled':True}})).status_code==422
        for url in ('/api/final/state','/api/v1/sync/snapshot'):
            body=(await client.get(url,headers=h)).json();state=body.get('state',body)
            assert 'paper' not in state and 'paper_enabled' not in state['health'] and state['live']['mode']=='LIVE'
        with old.db() as db:
            after={t:[tuple(r) for r in db.execute('SELECT * FROM '+t)] for t in before}
        assert before==after
        assert not runtime.gateway.execution_enabled


@pytest.mark.asyncio
async def test_real_emergency_remains_engaged_and_stop_never_liquidates(client,app,monkeypatch):
    runtime=app.state.runtime;broker=connect_fixture(runtime,monkeypatch)
    async with client:
        h=await auth(client)
        token=h['Authorization'].split(' ',1)[1]
        runtime.gateway.emergency_stop(token,True)
        result=await client.post('/api/final/live/start',headers=h,json={**WATCH,'acknowledge_live':True,'readiness_revision':runtime.live.readiness_revision(WATCH)})
        assert result.status_code==409
        assert any(b['code']=='LIVE_EMERGENCY_STOP' for b in result.json()['blockers'])
        await client.post('/api/final/live/stop',headers=h,json={})
        assert runtime.gateway.status()['emergency_engaged'] and broker.sends==0


@pytest.mark.asyncio
async def test_remembered_or_expired_auth_cannot_start(client,app,monkeypatch):
    runtime=app.state.runtime;connect_fixture(runtime,monkeypatch)
    async with client:
        h=await auth(client)
        token=h['Authorization'].split(' ',1)[1]
        session=runtime.security.verify(token)
        with runtime.store.db() as db:
            db.execute('UPDATE auth_sessions SET created=? WHERE hash=?',(time.time()-301,session['session_id']))
        r=await client.post('/api/final/live/start',headers=h,json={**WATCH,'acknowledge_live':True,'readiness_revision':runtime.live.readiness_revision(WATCH)})
        assert r.status_code in (401,403) and not runtime.gateway.execution_enabled
        assert (await client.post('/api/final/live/stop',headers=h,json={})).status_code==200


@pytest.mark.asyncio
async def test_changed_model_invalidates_real_provider_test(client,app,monkeypatch):
    runtime=app.state.runtime;connect_fixture(runtime,monkeypatch)
    old=runtime.ai_config()
    monkeypatch.setattr(runtime,'ai_config',lambda:{**old,'model':'other-model'})
    async with client:
        h=await auth(client)
        result=(await client.get('/api/final/live/readiness',headers=h,params=WATCH)).json()
        assert not result['ready'] and any(b['code']=='LIVE_AI_TEST_REQUIRED' for b in result['blockers'])


@pytest.mark.asyncio
async def test_failed_authorization_journal_cannot_leave_unlocked_gateway(client,app,monkeypatch):
    runtime=app.state.runtime;connect_fixture(runtime,monkeypatch)
    async with client:
        h=await auth(client)
        original=runtime.store.event
        def fail(kind,payload):
            if kind=='live_session_started':raise OSError('INJECTED_DISK_FAILURE')
            return original(kind,payload)
        monkeypatch.setattr(runtime.store,'event',fail)
        token=h['Authorization'].split(' ',1)[1]
        with pytest.raises(OSError):
            await runtime.live.start(WATCH,token,acknowledge_live=True,readiness_revision=runtime.live.readiness_revision(WATCH))
        assert not runtime.live.state()['active'] and not runtime.gateway.execution_enabled
        assert runtime.live._grant is None and runtime.live.task is None


@pytest.mark.asyncio
async def test_revoked_session_is_not_displayed_as_authorized_during_long_analysis(client,app,monkeypatch):
    runtime=app.state.runtime;connect_fixture(runtime,monkeypatch)
    entered=asyncio.Event();release=asyncio.Event()
    async def evaluate(watch):entered.set();await release.wait();return {'published':False}
    monkeypatch.setattr(runtime.signals,'_evaluate',evaluate)
    async with client:
        h=await auth(client);token=h['Authorization'].split(' ',1)[1]
        assert (await runtime.live.start(WATCH,token,acknowledge_live=True,readiness_revision=runtime.live.readiness_revision(WATCH)))['started']
        await asyncio.wait_for(entered.wait(),2)
        runtime.security.logout(token)
        assert runtime.live.state()['active'] is False
        runtime.live.stop(reason='Test cleanup');release.set();await runtime.live.drain()


@pytest.mark.asyncio
async def test_seven_agent_signal_to_confirmed_mock_execution_and_restart_dedup(tmp_path,monkeypatch):
    """Exercise the real council/Scout/controller/gateway with a mock broker."""
    import types
    import vtcore.agents as agents
    from test_signals import setup as signal_setup, WATCH as signal_watch
    from vtcore.execution import Gateway
    from vtcore.security import totp_code
    runtime,scanner,model=signal_setup.__wrapped__(tmp_path,monkeypatch)
    runtime.gateway.create_proposal=types.MethodType(Gateway.create_proposal,runtime.gateway)
    monkeypatch.setattr(agents,'ModelProvider',lambda config:model)
    cfg=runtime.ai_config()
    runtime.store.set('ai_provider_test',{'provider':cfg['provider'],'model':cfg['model'],'all_six_models_responded':True,
        'structured_output_valid':True,'configuration_hash':digest(cfg),'tested_at':time.time()})
    credentials=runtime.security.setup('ISOLATED-LIVE-TEST-PASSWORD')
    login=runtime.security.login('ISOLATED-LIVE-TEST-PASSWORD')
    tick=int(time.time()//30)
    runtime.security.enable_totp(login['token'],totp_code(credentials['secret'],tick))
    token=runtime.security.login('ISOLATED-LIVE-TEST-PASSWORD',totp_code(credentials['secret'],tick+1))['token']
    sends=[]
    async def execute(order,*,authorization_check=None):
        assert authorization_check() is True
        sends.append(copy.deepcopy(order))
        return {'status':'filled','source':'ENGINEERING_FIXTURE_ONLY','timestamp':time.time(),
                'broker_order_id':'FIXTURE-ORDER-1','client_id':order['client_id'],'symbol':order['symbol'],
                'side':order['side'],'filled_units':order['units'],'filled_price':100.01}
    monkeypatch.setattr(runtime.broker,'execute',execute,raising=False)
    from test_signals import quote as signal_quote
    async def broker_quote(market,symbol):return signal_quote({'market':market,'symbol':symbol})
    monkeypatch.setattr(runtime.broker,'quote',broker_quote,raising=False)
    result=await runtime.live.start(signal_watch,token,acknowledge_live=True,readiness_revision=runtime.live.readiness_revision(signal_watch))
    assert result['started'],result
    await asyncio.wait_for(runtime.live.task,5)
    assert len(sends)==1,runtime.live.state()
    assert not runtime.live.state()['active'] and not runtime.gateway.execution_enabled
    records=runtime.gateway.list_proposals()
    assert len(records)==1 and records[0]['state']=='filled'
    assert len(records[0]['decisions'])==6
    signal=scanner.detail(records[0]['order']['signal_id'])
    assert signal['approval_count']==7 and signal['mode']=='LIVE_RESEARCH'
    assert runtime.gateway.verify_audit() and runtime.store.verify_journal()
    with runtime.store.db() as db:
        assert db.execute("SELECT count(*) FROM final_state WHERE key LIKE 'live:setup:%'").fetchone()[0]==1
    restored=Runtime(runtime.data_dir)
    assert not restored.live.state()['active'] and restored.gateway.list_proposals()[0]['state']=='filled'
    # Same setup cannot be submitted twice even under a new explicit grant.
    result=await runtime.live.start(signal_watch,token,acknowledge_live=True,readiness_revision=runtime.live.readiness_revision(signal_watch))
    assert result['started']
    for _ in range(20):
        if runtime.live.task.done():break
        await asyncio.sleep(.01)
    runtime.live.stop(token);await runtime.live.drain()
    assert len(sends)==1


@pytest.mark.asyncio
async def test_stop_invalidates_start_queued_before_controller_entry(client,app,monkeypatch):
    runtime=app.state.runtime;broker=connect_fixture(runtime,monkeypatch)
    async with client:
        h=await auth(client)
        ready=(await client.get('/api/final/live/readiness',headers=h,params=WATCH)).json()
        assert ready['ready']
        await app.state.ecosystem.lock.acquire()
        request=asyncio.create_task(client.post('/api/final/live/start',headers=h,json={**WATCH,'acknowledge_live':True,'readiness_revision':ready['readiness_revision']}))
        try:
            await asyncio.sleep(.02)
            assert not request.done()
            stopped=await asyncio.wait_for(client.post('/api/final/live/stop',headers=h,json={}),1)
            assert stopped.status_code==200
        finally:
            app.state.ecosystem.lock.release()
        response=await request
        assert response.status_code==409 and 'Readiness changed' in response.text
        assert not runtime.live.state()['active'] and not runtime.gateway.execution_enabled and broker.sends==0
        restored=Runtime(runtime.data_dir)
        assert ready['readiness_revision']!=restored.live.readiness_revision(WATCH)
