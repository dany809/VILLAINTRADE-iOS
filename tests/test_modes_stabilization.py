"""Monitoring, explicit live grants and emergency boundaries; isolated fixtures."""
import importlib
import time
import uuid

import httpx
import pytest
import pytest_asyncio

from vtcore.execution import GatewayError
from vtcore.runtime import Runtime
from vtcore.security import _connect, totp_code

PASSWORD='mode-test-only-local-password-2026'


@pytest.fixture
def app(tmp_path,monkeypatch):
    monkeypatch.setenv('VT_DATA_DIR',str(tmp_path/'module-data'))
    monkeypatch.setenv('VT_AI_PROVIDER','ollama')
    monkeypatch.setenv('VT_AI_MODEL','')
    monkeypatch.setenv('VT_AI_API_KEY','')
    monkeypatch.setenv('VT_ENABLE_LIVE_EXECUTION','true')
    monkeypatch.delenv('VT_REMOTE_ENABLED',raising=False)
    monkeypatch.delenv('VT_REMOTE_PROXY_SECRET',raising=False)
    monkeypatch.delenv('VT_REMOTE_ORIGINS',raising=False)
    return importlib.import_module('final_app').create_app(tmp_path/'app')


@pytest_asyncio.fixture
async def client(app):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1:8000') as result:
        yield result
    await app.state.runtime.shutdown()


async def auth(client):
    setup=await client.post('/api/final/auth/setup',json={'password':PASSWORD})
    assert setup.status_code==200
    login=await client.post('/api/final/auth/login',json={'password':PASSWORD})
    assert login.status_code==200
    initial={'Authorization':'Bearer '+login.json()['token']}
    counter=int(time.time()//30)
    enrolled=await client.post('/api/final/auth/totp/confirm',headers=initial,
                               json={'code':totp_code(setup.json()['secret'],counter)})
    assert enrolled.status_code==200
    confirmed=await client.post('/api/final/auth/login',json={
        'password':PASSWORD,'totp':totp_code(setup.json()['secret'],counter+1)})
    assert confirmed.status_code==200
    return {'Authorization':'Bearer '+confirmed.json()['token']}


class Broker:
    def __init__(self,**kwargs):
        from vtcore.mt5_time import MT5MarketClock
        self.market_timestamp_basis = kwargs.get('market_timestamp_basis', 'utc')
        self.history_time_policy = kwargs.get('history_time_policy', 'utc')
        self.time_policy = MT5MarketClock(self.market_timestamp_basis).setting
        self.closed=False
    async def account(self):
        return {'account_id':'ENGINEERING_ACCOUNT_ONLY','source':'ENGINEERING_BROKER_ONLY',
                'currency':'USD','timestamp':time.time(),'balance':10000,
                'equity':10000,'free_margin':9000}
    async def positions(self):return []
    async def history(self):return []
    async def close(self):self.closed=True


@pytest.fixture
def mocked_broker(monkeypatch):
    import vtcore.brokers as module
    monkeypatch.setattr(module,'MT5Broker',Broker)


def explicit_stops(runtime):
    return [event for event in runtime.gateway.events(1000) if event['kind']=='emergency_stop']


@pytest.mark.asyncio
async def test_bootstrap_lock_is_distinct_from_emergency_and_live_environment_cannot_enable_money(client,app):
    headers=await auth(client)
    health=(await client.get('/api/final/health')).json()
    state=(await client.get('/api/final/state',headers=headers)).json()
    gate=state['health']
    assert health['live_execution_enabled'] is False
    assert gate['live_execution_enabled'] is False
    assert gate['execution_locked'] is True
    assert gate['bootstrap_order_lock'] is True
    assert gate['emergency_engaged'] is False
    assert gate['emergency_reason'] is None
    assert explicit_stops(app.state.runtime)==[]
    # Neither an environment flag nor the old raw-proposal endpoint grants
    # authorization for a seven-agent live session.
    response=await client.post('/api/final/proposals/fixture/approve',headers=headers)
    assert response.status_code==409 and 'seven-agent' in response.text
    class ForbiddenBroker:
        def __getattr__(self,name):raise AssertionError('Live broker methods must not be called')
    with pytest.raises(GatewayError,match='locked'):
        await app.state.runtime.gateway.execute('fixture',headers['Authorization'][7:],ForbiddenBroker())


@pytest.mark.asyncio
async def test_normal_broker_connect_reconnect_and_restart_never_create_emergency(client,app,mocked_broker):
    headers=await auth(client)
    for _ in range(2):
        response=await client.post('/api/final/accounts/connect',headers=headers,
                                   json={'provider':'mt5','credentials':{}})
        assert response.status_code==200
        assert response.json()['synchronized'] is True
        gate=app.state.runtime.gateway.status()
        assert gate['emergency_engaged'] is False
        assert gate['execution_locked'] is True
        assert explicit_stops(app.state.runtime)==[]
    await app.state.runtime.shutdown()
    restored=Runtime(app.state.runtime.data_dir)
    try:
        await restored.startup()
        assert restored.broker is not None
        assert restored.account_task and not restored.account_task.done()
        assert restored.task is None
        assert restored.gateway.status()['emergency_engaged'] is False
        assert explicit_stops(restored)==[]
    finally:
        await restored.shutdown()


@pytest.mark.asyncio
async def test_genuine_stop_survives_success_failed_connect_disconnect_and_restart(client,app,mocked_broker,monkeypatch):
    headers=await auth(client)
    stopped=await client.post('/api/final/emergency',headers=headers,json={'enabled':True})
    assert stopped.status_code==200 and stopped.json()['emergency_engaged'] is True
    original_stop=explicit_stops(app.state.runtime)
    assert len(original_stop)==1
    connected=await client.post('/api/final/accounts/connect',headers=headers,
                                json={'provider':'mt5','credentials':{}})
    assert connected.status_code==200
    assert app.state.runtime.gateway.status()['emergency_engaged'] is True
    async def failed(self):
        raise ConnectionError('SENSITIVE_PROVIDER_DETAILS_NOT_FOR_LOGGING')
    monkeypatch.setattr(Broker,'account',failed)
    failed_response=await client.post('/api/final/accounts/connect',headers=headers,
                                     json={'provider':'mt5','credentials':{}})
    assert failed_response.status_code==503
    assert 'SENSITIVE_PROVIDER_DETAILS_NOT_FOR_LOGGING' not in failed_response.text
    assert app.state.runtime.gateway.status()['emergency_engaged'] is True
    assert len(explicit_stops(app.state.runtime))==1
    assert (await client.post('/api/final/accounts/disconnect',headers=headers)).status_code==200
    assert app.state.runtime.gateway.status()['emergency_engaged'] is True
    await app.state.runtime.shutdown()
    restored=Runtime(app.state.runtime.data_dir)
    try:
        await restored.startup()
        assert restored.gateway.status()['emergency_engaged'] is True
        assert len(explicit_stops(restored))==1
        assert restored.gateway.verify_audit()
    finally:
        await restored.shutdown()


@pytest.mark.asyncio
async def test_live_start_requires_emergency_reset_and_separate_readiness_while_mobile_only_stops(client,app):
    headers=await auth(client)
    watch={'market':'stocks','symbol':'#Intel','timeframe':'5m'}
    assert (await client.post('/api/final/emergency',headers=headers,json={'enabled':True})).status_code==200
    readiness=await client.get('/api/final/live/readiness',headers=headers,params=watch)
    assert readiness.status_code==200 and not readiness.json()['ready']
    assert 'LIVE_EMERGENCY_STOP' in {b['code'] for b in readiness.json()['blockers']}
    local=await client.post('/api/final/live/start',headers=headers,json={**watch,'acknowledge_live':True,
            'readiness_revision':readiness.json()['readiness_revision']})
    assert local.status_code==409 and not local.json()['started']
    assert 'LIVE_EMERGENCY_STOP' in {b['code'] for b in local.json()['blockers']}
    snapshot=await client.get('/api/v1/sync/snapshot',headers=headers)
    assert snapshot.status_code==200
    mobile=await client.post('/api/v1/sync/commands',headers={**headers,'Idempotency-Key':str(uuid.uuid4())},
                             json={'operation':'live.start','payload':{**watch,'acknowledge_live':True},
                                   'expected_version':snapshot.json()['version']})
    assert mobile.status_code==422  # Mobile has no command that enables money.
    # Removed simulation endpoints cannot provide an alternate activation path.
    assert (await client.put('/api/final/paper/config',headers=headers,json={'enabled':True})).status_code==410
    assert app.state.runtime.gateway.status()['emergency_engaged'] is True
    assert app.state.runtime.gateway.execution_enabled is False
    reset=await client.post('/api/final/emergency',headers=headers,json={'enabled':False})
    assert reset.status_code==200 and reset.json()['emergency_engaged'] is False
    # Reset only clears the explicit intervention. Unconfigured providers and
    # a missing broker still block Start; no fake readiness or background work.
    readiness=(await client.get('/api/final/live/readiness',headers=headers,params=watch)).json()
    started=await client.post('/api/final/live/start',headers=headers,json={**watch,'acknowledge_live':True,
            'readiness_revision':readiness['readiness_revision']})
    assert started.status_code==409 and not started.json()['started']
    assert {'LIVE_AI_TEST_REQUIRED','LIVE_BROKER_REQUIRED'} <= {b['code'] for b in started.json()['blockers']}
    assert app.state.runtime.gateway.execution_enabled is False
    assert app.state.runtime.live.task is None


@pytest.mark.asyncio
async def test_remembered_session_cannot_reset_emergency_or_connect_sensitive_accounts(client,app):
    headers=await auth(client)
    assert (await client.post('/api/final/emergency',headers=headers,json={'enabled':True})).status_code==200
    enrollment=await client.post('/api/final/auth/device/enroll',headers=headers)
    assert enrollment.status_code==200
    unlocked=await client.post('/api/final/auth/device/unlock',json={'device_token':enrollment.json()['device_token']})
    assert unlocked.status_code==200
    remembered={'Authorization':'Bearer '+unlocked.json()['token']}
    assert (await client.get('/api/final/state',headers=remembered)).status_code==200
    assert (await client.post('/api/final/emergency',headers=remembered,json={'enabled':False})).status_code==401
    assert (await client.post('/api/final/accounts/connect',headers=remembered,
                              json={'provider':'mt5','credentials':{}})).status_code==401
    assert (await client.post('/api/final/live/start',headers=remembered,
                              json={'market':'forex','symbol':'EURUSD','timeframe':'5m','acknowledge_live':True})).status_code==401
    assert app.state.runtime.gateway.status()['emergency_engaged'] is True
    assert (await client.post('/api/final/auth/logout',headers=remembered)).status_code==200
    assert (await client.post('/api/final/auth/device/unlock',json={'device_token':enrollment.json()['device_token']})).status_code==401


@pytest.mark.asyncio
async def test_audit_fault_is_a_system_fault_and_cannot_be_hidden_as_normal_monitoring(client,app):
    headers=await auth(client)
    # Create an ordinary audited event, then corrupt its hash in the isolated DB.
    app.state.runtime.gateway.invalidate_pending(headers['Authorization'][7:],'fixture')
    with _connect(app.state.runtime.db_path) as db:
        db.execute("UPDATE gate_events SET hash='tampered' WHERE seq=(SELECT min(seq) FROM gate_events)")
    state=(await client.get('/api/final/state',headers=headers)).json()
    assert state['health']['audit_integrity'] is False
    assert state['health']['system_fault'] is True
    assert state['health']['emergency_engaged'] is False
    assert state['health']['execution_locked'] is True
