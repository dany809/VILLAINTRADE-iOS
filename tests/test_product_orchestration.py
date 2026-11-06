"""Product regressions. Isolated workspaces; no broker/provider execution."""
import asyncio
import time
import uuid
from types import SimpleNamespace

import pytest
from test_final_api import app, client, login
from vtcore.ecosystem import Command
from vtcore.runtime import Runtime


@pytest.mark.asyncio
async def test_desktop_emergency_is_not_queued_behind_slow_configuration(client, app, monkeypatch):
    runtime=app.state.runtime
    entered,release=asyncio.Event(),asyncio.Event()
    async def slow_start(*args):
        entered.set()
        await release.wait()
        return {'monitoring':True}
    monkeypatch.setattr(runtime,'start',slow_start)
    async with client:
        headers=await login(client,two_factor=True)
        pending=asyncio.create_task(client.post('/api/final/agents/start',headers=headers,json={}))
        await asyncio.wait_for(entered.wait(),1)
        try:
            result=await asyncio.wait_for(client.post('/api/final/emergency',headers=headers,json={'enabled':True}),1)
            assert result.status_code==200
            assert runtime.gateway.status()['emergency_engaged'] is True
            assert not pending.done()
        finally:
            release.set()
            await pending


@pytest.mark.asyncio
async def test_mobile_emergency_interrupts_slow_command_preserving_replay(client, app, monkeypatch):
    runtime=app.state.runtime;service=app.state.ecosystem
    entered,release=asyncio.Event(),asyncio.Event()
    async def slow_start(*args):
        entered.set();await release.wait();return {'monitoring':True}
    monkeypatch.setattr(runtime,'start',slow_start)
    async with client:
        headers=await login(client,two_factor=True);token=headers['Authorization'][7:]
        pending=asyncio.create_task(service.command(Command(operation='agents.start',expected_version=0),str(uuid.uuid4()),token))
        await asyncio.wait_for(entered.wait(),1)
        key=str(uuid.uuid4());stop=Command(operation='emergency.enable',expected_version=0)
        try:
            first=await asyncio.wait_for(service.command(stop,key,token),1)
            assert first.status_code==200 and runtime.gateway.status()['emergency_engaged']
            assert not pending.done()
            again=await service.command(stop,key,token)
            assert b'"replayed":true' in again.body
        finally:
            release.set();await pending
        assert service.version()==2


@pytest.mark.asyncio
async def test_invalid_emergency_body_is_validation_error_not_server_fault(client):
    async with client:
        headers=await login(client)
        for content in ('{bad','[]','null'):
            response=await client.post('/api/final/emergency',headers={**headers,'Content-Type':'application/json'},content=content)
            assert response.status_code==422


@pytest.mark.asyncio
async def test_snapshot_work_does_not_block_health_endpoint(client,app,monkeypatch):
    import threading
    entered,release=threading.Event(),threading.Event()
    original=app.state.runtime.state
    def slow_state():
        entered.set();release.wait(5);return original()
    monkeypatch.setattr(app.state.runtime,'state',slow_state)
    async with client:
        headers=await login(client)
        pending=asyncio.create_task(client.get('/api/final/state',headers=headers))
        await asyncio.wait_for(asyncio.to_thread(entered.wait),1)
        try:
            response=await asyncio.wait_for(client.get('/api/final/health'),1)
            assert response.status_code==200 and not pending.done()
        finally:
            release.set();assert (await pending).status_code==200


def test_snapshot_validates_journal_once_and_never_caches_integrity(tmp_path,monkeypatch):
    runtime=Runtime(tmp_path);calls=[]
    original=runtime.store.verify_journal
    def verify():calls.append(1);return original()
    monkeypatch.setattr(runtime.store,'verify_journal',verify)
    assert runtime.state()['health']['audit_integrity']
    assert len(calls)==1
    runtime.store.event('fixture',{})
    with runtime.store.db() as db:db.execute("UPDATE final_journal SET payload='tampered'")
    assert not runtime.state()['health']['audit_integrity']
    assert len(calls)==2


@pytest.mark.asyncio
async def test_account_loop_syncs_broker_and_wallet_without_touching_archived_simulation(tmp_path,monkeypatch):
    runtime=Runtime(tmp_path);calls=[];observed=asyncio.Event()
    runtime.paper.configure({'enabled':True})
    before=runtime.paper.state()
    async def sync_account():calls.append('broker')
    async def sync_wallet():calls.append('wallet');observed.set()
    def forbidden(*a,**k):raise AssertionError('Archived simulated positions must not be mutated by live monitoring')
    monkeypatch.setattr(runtime,'sync_account',sync_account)
    monkeypatch.setattr(runtime,'sync_phantom',sync_wallet)
    monkeypatch.setattr(runtime.paper,'mark',forbidden)
    task=asyncio.create_task(runtime._account_loop())
    try:
        await asyncio.wait_for(observed.wait(),1)
        assert sorted(calls)==['broker','wallet']
        assert runtime.paper.state()==before
    finally:
        task.cancel();await asyncio.gather(task,return_exceptions=True)


@pytest.mark.asyncio
async def test_empty_watchlist_conversation_uses_no_invented_market(tmp_path,monkeypatch):
    runtime=Runtime(tmp_path);runtime.store.set('watchlist',[]);contexts=[]
    async def infer(self,role,context,*,budget=None):
        contexts.append(context)
        return {'answer':'No market evidence','evidence_refs':[],'limitations':['No instrument selected']}
    monkeypatch.setattr('vtcore.agents.ModelProvider.infer',infer)
    await runtime.discuss('Explain readiness',agent='Alpha')
    assert contexts[0]['asset']['symbol']=='unselected'
    assert not any(e['path'].startswith('quote.') and e['availability']=='available' for e in contexts[0]['evidence'])
    assert contexts[0]['evidence_time']['freshness_verified'] is False
    assert runtime.store.events()[-1]['kind']=='council_result'

@pytest.mark.asyncio
async def test_consumed_paper_signal_does_not_repeat_six_model_calls(tmp_path,monkeypatch):
    from test_runtime_stabilization import signal,quote,approvals,WATCH,Feed
    runtime=Runtime(tmp_path);runtime.paper.configure({'enabled':True})
    setup=signal();observation=quote()
    order=runtime.paper.prepare(setup,observation,'crypto','FIXTURE')
    runtime.paper.submit(order,approvals(),observation)
    async def forbidden(*args):raise AssertionError('Consumed setup must not consume model quota')
    monkeypatch.setattr(runtime.network,'analyze',forbidden)
    result=await runtime.paper_scan(WATCH,quote(),setup,Feed(),{})
    assert result['ai_deferred']=='Setup already recorded in the paper ledger'
    assert len(runtime.paper.state()['positions'])==1
