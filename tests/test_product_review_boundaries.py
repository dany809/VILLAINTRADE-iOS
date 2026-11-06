"""Independent review regressions using isolated sessions and corrupt fixtures."""
import asyncio
import json
import threading
import time
import uuid

import pytest
from fastapi import HTTPException
from test_final_api import app,client,login
from vtcore.ecosystem import Command
from vtcore.security import SecurityError


@pytest.mark.asyncio
async def test_urgent_mobile_stop_ignores_stale_version_but_not_auth_or_idempotency(client,app):
    runtime=app.state.runtime;service=app.state.ecosystem
    async with client:
        headers=await login(client,two_factor=True)
        service.bump()
        key=str(uuid.uuid4());body={'operation':'emergency.enable','payload':{},'expected_version':0}
        response=await client.post('/api/v1/sync/commands',headers={**headers,'Idempotency-Key':key},json=body)
        assert response.status_code==200 and runtime.gateway.status()['emergency_engaged']
        again=await client.post('/api/v1/sync/commands',headers={**headers,'Idempotency-Key':key},json=body)
        assert again.status_code==200 and again.json()['replayed']
        conflict=await client.post('/api/v1/sync/commands',headers={**headers,'Idempotency-Key':key},json={**body,'operation':'agents.stop'})
        assert conflict.status_code==409 and conflict.json()['detail']['code']=='IDEMPOTENCY_CONFLICT'
        invalid=await client.post('/api/v1/sync/commands',headers={'Idempotency-Key':str(uuid.uuid4())},json=body)
        assert invalid.status_code==401
        reset=await client.post('/api/v1/sync/commands',headers={**headers,'Idempotency-Key':str(uuid.uuid4())},json={**body,'operation':'emergency.reset'})
        assert reset.status_code==422 and runtime.gateway.status()['emergency_engaged']


@pytest.mark.asyncio
async def test_mobile_snapshot_rechecks_revocation_after_slow_read(client,app,monkeypatch):
    runtime=app.state.runtime;entered=threading.Event();release=threading.Event();original=runtime.state
    def slow():entered.set();assert release.wait(3);return original()
    monkeypatch.setattr(runtime,'state',slow)
    async with client:
        # Login enrollment also reads state. Keep the slow snapshot isolated.
        monkeypatch.setattr(runtime,'state',original)
        headers=await login(client,two_factor=True)
        monkeypatch.setattr(runtime,'state',slow)
        pending=asyncio.create_task(client.get('/api/v1/sync/snapshot',headers=headers))
        assert await asyncio.to_thread(entered.wait,2)
        try:
            assert (await client.post('/api/v1/auth/logout',headers=headers)).status_code==200
        finally:release.set()
        response=await pending
        assert response.status_code==401 and 'state' not in response.json()


@pytest.mark.asyncio
async def test_snapshot_watermarks_cannot_describe_old_state_as_a_new_revision(client,app,monkeypatch):
    runtime=app.state.runtime;service=app.state.ecosystem
    entered=threading.Event();release=threading.Event();original=runtime.state
    def slow():
        state=original();entered.set();assert release.wait(3);return state
    async with client:
        headers=await login(client,two_factor=True)
        initial_version=service.version();initial_cursor=service.cursor()
        monkeypatch.setattr(runtime,'state',slow)
        pending=asyncio.create_task(client.get('/api/v1/sync/snapshot',headers=headers))
        assert await asyncio.to_thread(entered.wait,2)
        changed_at=time.time()
        try:
            runtime.store.set('strategy',{'rr':3})
            runtime.store.event('fixture_change',{'meaning':'simulated concurrent state update'})
            service.bump()
        finally:release.set()
        response=await pending;assert response.status_code==200
        snapshot=response.json()
        assert snapshot['state']['strategy']['rr']!=3
        assert snapshot['version']==initial_version<service.version()
        assert snapshot['cursor']==initial_cursor<service.cursor()
        assert snapshot['server_time']<=changed_at


@pytest.mark.asyncio
async def test_queued_mobile_command_cannot_start_after_session_is_revoked(client,app,monkeypatch):
    runtime=app.state.runtime;service=app.state.ecosystem;called=[]
    async def dispatch(*args):called.append(args);return {'changed':True}
    monkeypatch.setattr(service,'dispatch',dispatch)
    async with client:
        headers=await login(client,two_factor=True);token=headers['Authorization'][7:]
        await service.lock.acquire()
        pending=asyncio.create_task(service.command(Command(operation='agents.start',expected_version=service.version()),str(uuid.uuid4()),token))
        await asyncio.sleep(.01)
        try:runtime.security.logout(token)
        finally:service.lock.release()
        with pytest.raises(SecurityError):await pending
        assert called==[]
        with runtime.store.db() as db:assert db.execute('SELECT COUNT(*) FROM ecosystem_commands').fetchone()[0]==0


@pytest.mark.asyncio
async def test_corrupt_journal_records_remain_visible_without_breaking_mobile_reads(client,app):
    runtime=app.state.runtime;service=app.state.ecosystem
    async with client:
        headers=await login(client,two_factor=True)
        runtime.store.event('agent_message',{'reason':'engineering fixture'})
        with runtime.store.db() as db:db.execute("UPDATE final_journal SET payload='PRIVATE CORRUPT BYTES' WHERE id=(SELECT MAX(id) FROM final_journal)")
        with runtime.paper.db() as db:db.execute("INSERT INTO final_paper_journal(timestamp,event,payload) VALUES(?,'simulated_exit','PRIVATE CORRUPT PAPER')",(time.time(),))
        streamed=service.events()
        assert streamed[-1]['kind']=='journal_payload_unavailable' and streamed[-1]['payload_valid'] is False
        assert runtime.store.events()[-1]['payload']==streamed[-1]['payload']
        response=await client.get('/api/v1/notifications',headers=headers)
        assert response.status_code==200
        data=response.json()
        assert data['data_integrity_attention_required'] and data['journal_payload_errors']==1
        assert {e['kind'] for e in data['items']} >= {'journal_payload_unavailable'}
        assert 'PRIVATE CORRUPT' not in response.text and not runtime.store.verify_journal()
        assert not any(e.get('source')=='backend-paper-journal' for e in data['items'])
        with runtime.paper.db() as db:
            assert db.execute('SELECT payload FROM final_paper_journal ORDER BY id DESC LIMIT 1').fetchone()[0]=='PRIVATE CORRUPT PAPER'
        snapshot=await client.get('/api/v1/sync/snapshot',headers=headers)
        assert snapshot.status_code==200 and snapshot.json()['state']['health']['audit_integrity'] is False
        after=await client.get(f"/api/v1/notifications?cursor={data['cursor']}&paper_cursor={data['paper_cursor']}",headers=headers)
        assert after.status_code==200 and after.json()['items']==[]
