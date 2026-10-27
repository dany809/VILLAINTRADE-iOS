"""Synthetic offline checks. Never represent these as genuine Groq provider calls."""
import asyncio
from pathlib import Path
import sqlite3
import json

import httpx
import pytest
from fastapi import FastAPI

from warroom.engine import (
    AGENT_INFO, CHALLENGE, MAX_MODEL_CALLS, Journal, ProviderError, WarRoom,
    compact_snapshot, groq_reply,
)
from warroom import routes

MINT='7LDtJtRJgMej7aLhGEkoX438CJScs3hfVeS5iUV7pump'


def snapshot_report():
    return {'observed_at':'2026-10-20T18:37:41+00:00',
            'market':{'mint':MINT,'pair':'2' * 33, 'dex':'raydium','price_usd':'0.000002', 'liquidity_usd':'2200'},
            'agents':[{'name':name,'severity':'UNKNOWN','observation':name+' sees unverified data', 'blockers':['no audit']} for name in AGENT_INFO]}


async def fake_fetch(mint):
    assert mint==MINT
    return snapshot_report()


@pytest.mark.asyncio
async def test_six_genuine_callback_invocations_then_six_shared_replies(tmp_path):
    data=[]
    async def fake_model(**arg):
        data.append(arg)
        await asyncio.sleep(.003)
        return f"{arg['agent']} / {arg['phase']} quote needs checking fr."
    journal=Journal(tmp_path/'warroom.sqlite')
    manager=WarRoom(journal,fake_fetch,fake_model)
    rid=manager.start(MINT,'What is unknown?',api_key='secret-placeholder',model='model/name')
    assert len(rid)==32
    await manager._task
    room=journal.room(rid)
    assert room['state']=='complete' and room['model_calls']==MAX_MODEL_CALLS
    assert len(room['posts'])==12 and len(data)==12
    assert all(x['shared']=={} for x in data[:6])
    assert all(len(x['shared']['first_takes'])==6 for x in data[6:])
    assert data[6]['shared']['rebuttals']=={}
    assert len(data[7]['shared']['rebuttals'])==1
    assert [x['agent'] for x in room['posts'][:6]]==list(AGENT_INFO)
    assert all(x['reply_to']==CHALLENGE[x['agent']] for x in room['posts'][6:])
    assert rid in [x['id'] for x in journal.recent()]
    # Persistent journal survives object recreation, no credentials are written.
    assert len(Journal(journal.path).room(rid)['posts'])==12
    assert b'secret-placeholder' not in journal.path.read_bytes()


@pytest.mark.asyncio
async def test_rejects_two_simultaneous_rooms_and_bad_mints(tmp_path):
    blocker=asyncio.Event()
    async def fake_model(**kw):
        await blocker.wait()
        return 'reply'
    manager=WarRoom(Journal(tmp_path/'j.sqlite'),fake_fetch,fake_model)
    with pytest.raises(ValueError):manager.start('not_a_mint','',api_key='key',model='model/1')
    with pytest.raises(ProviderError) as e:manager.start(MINT,'',api_key='',model='model/1')
    assert e.value.code=='GROQ_NOT_CONFIGURED'
    rid=manager.start(MINT,'',api_key='key',model='model/1')
    with pytest.raises(ProviderError) as e:manager.start(MINT,'',api_key='key',model='model/1')
    assert e.value.code=='ROOM_ALREADY_RUNNING'
    assert manager.stop(rid)
    with pytest.raises(asyncio.CancelledError):await manager._task
    assert manager.journal.room(rid)['state']=='cancelled'
    assert not manager.stop(rid)


@pytest.mark.asyncio
async def test_groq_provider_auth_and_replies_are_real_response_only(monkeypatch):
    payloads=[]
    def responder(request):
        payloads.append(request)
        assert request.url==httpx.URL('https://api.groq.com/openai/v1/chat/completions')
        assert request.headers['Authorization']=='Bearer secret-test'
        content=json.loads(request.content)
        assert 'private_key' not in json.dumps(content)
        return httpx.Response(200,json={'choices':[{'message':{'content':'Bro, liquidity is limited. No verified fill.'}}]})
    transport=httpx.MockTransport(responder)
    actual=httpx.AsyncClient
    monkeypatch.setattr(httpx,'AsyncClient',lambda *a,**kw:actual(transport=transport))
    answer=await groq_reply(agent='Bravo',phase='first_take',snapshot=compact_snapshot(snapshot_report()),
                            shared={},question='Any risks?',api_key='secret-test',model='model/name')
    assert 'liquidity' in answer and len(payloads)==1


@pytest.mark.asyncio
async def test_groq_provider_error_does_not_print_raw_body(monkeypatch):
    transport=httpx.MockTransport(lambda req:httpx.Response(429,text='PRIVATE SECRET FROM PROVIDER'))
    actual=httpx.AsyncClient
    monkeypatch.setattr(httpx,'AsyncClient',lambda *a,**kw:actual(transport=transport))
    with pytest.raises(ProviderError) as err:
        await groq_reply(agent='Alpha',phase='first_take',snapshot={},shared={},question='',api_key='secret',model='model/name')
    assert err.value.code=='GROQ_RATE_LIMIT'
    assert 'PRIVATE SECRET' not in str(err.value)


@pytest.mark.asyncio
async def test_provider_failure_stops_without_fake_messages(tmp_path):
    async def no_model(**kw):raise ProviderError('GROQ_UNAVAILABLE')
    manager=WarRoom(Journal(tmp_path/'j.sqlite'),fake_fetch,no_model)
    rid=manager.start(MINT,'',api_key='k',model='m1')
    await manager._task
    obj=manager.journal.room(rid)
    assert obj['state']=='failed' and obj['error']=='GROQ_UNAVAILABLE'
    assert obj['model_calls']==0 and obj['posts']==[]


@pytest.mark.asyncio
async def test_journal_restart_interrupts_pending_only(tmp_path):
    j=Journal(tmp_path/'j.sqlite')
    j.create('a'*32,MINT,'')
    j.update('a'*32,state='round_two')
    Journal(j.path)
    assert Journal(j.path).room('a'*32)['state']=='interrupted'


def test_snapshot_avoids_invented_authority_audit():
    r=compact_snapshot(snapshot_report())
    assert r['security_audit_performed'] is False
    assert r['executable_quote_verified'] is False
    assert r['provider_tick_timestamp_verified'] is False
    assert r['baseline_decision']=='HOLD'


def test_static_source_has_no_wallet_and_js_escapes_messages():
    root=Path(__file__).resolve().parents[2]
    for file in ('warroom/engine.py','warroom/routes.py','assets/warroom.js'):
        src=(root/file).read_text(encoding='utf-8')
        assert 'wallet.sign' not in src and 'swap/execute' not in src
    assert 'innerHTML' not in (root/'assets/warroom.js').read_text(encoding='utf-8')
    for f in ('warroom.js','warroom.css'):
        assert (root/'assets'/f).read_bytes()==(root/'public/assets'/f).read_bytes()
    assert (root/'index.html').read_bytes()==(root/'public/index.html').read_bytes()
    appcode=(root/'main.py').read_text(encoding='utf-8')
    assert 'app.include_router(warroom_router)' in appcode
    assert 'install_gate(app' in appcode


@pytest.mark.asyncio
async def test_authenticated_endpoints_require_consent(monkeypatch,tmp_path):
    monkeypatch.setenv('API_ACCESS_KEY','shared-test-key')
    monkeypatch.setenv('GROQ_API_KEY','test-token-for-mock-only')
    monkeypatch.setenv('GROQ_MODEL','m123')
    # Use same FastAPI auth dependency as existing Solana routes, with synthetic model.
    j=Journal(tmp_path/'j.sqlite')
    async def ai(**kwargs):return 'Mock AI opinion (test only)'
    instance=WarRoom(j,fake_fetch,ai)
    monkeypatch.setattr(routes,'_instance',instance)
    app=FastAPI()
    app.include_router(routes.router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
        noauth=await client.get('/war-room/health');assert noauth.status_code==401
        hdr={'X-API-Key':'shared-test-key'}
        read=await client.get('/war-room/health',headers=hdr)
        assert read.status_code==200 and not read.json()['trades_enabled']
        failed=await client.post('/war-room/start',headers=hdr,json={'mint':MINT})
        assert failed.status_code==422
        started=await client.post('/war-room/start',headers=hdr,json={'mint':MINT,'share_public_evidence_with_groq':True})
        assert started.status_code==202
        rid=started.json()['id'];await instance._task
        complete=await client.get('/war-room/status/'+rid,headers=hdr)
        assert complete.json()['model_calls']==12
        assert (await client.get('/war-room/status/bad',headers=hdr)).status_code==404


def test_24h_api_budget_limit(tmp_path):
    j=Journal(tmp_path/'j.sqlite')
    # Simulate already recorded sessions from this hour; limit enforced even after restart.
    for i in range(3):j.create(str(i)*32,MINT,'')
    async def no_op(mint):return snapshot_report()
    manager=WarRoom(j,no_op,None)
    # Test before task creation without requiring a running event loop.
    with pytest.raises(ProviderError) as err:manager.start(MINT,'',api_key='k',model='m123')
    assert err.value.code=='HOURLY_LIMIT'

@pytest.mark.asyncio
async def test_full_security_gate_blocks_unauthenticated_and_requires_csrf(monkeypatch,tmp_path):
    import security_gate as gate
    from security_gate import install_gate, make_credentials, save_credentials, totp_code
    import time
    monkeypatch.setattr(gate,'CREDENTIAL_FILE',tmp_path/'auth.json')
    with gate._lock:
        gate._sessions.clear();gate._failures.clear();gate._last_totp_counter=-1
    secrets,totp=make_credentials('sufficiently long secure test password')
    save_credentials(secrets)
    monkeypatch.setenv('API_ACCESS_KEY','strong-test-key-only')
    monkeypatch.setenv('GROQ_API_KEY','fake-groq-test-key')
    monkeypatch.setenv('GROQ_MODEL','test-model')
    j=Journal(tmp_path/'isolated.sqlite')
    async def ai(**kwargs):return 'Test mock only'
    monkeypatch.setattr(routes,'_instance',WarRoom(j,fake_fetch,ai))
    app=FastAPI();app.include_router(routes.router)
    install_gate(app,lambda:'strong-test-key-only')
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app,client=('127.0.0.1',1337)),base_url='http://127.0.0.1:8000') as client:
        assert (await client.get('/war-room/health')).status_code==401
        login=await client.post('/secure/login',json={'password':'sufficiently long secure test password','totp':totp_code(totp,int(time.time()//30))},headers={'origin':'http://127.0.0.1:8000'})
        assert login.status_code==200
        assert (await client.get('/war-room/health')).status_code==200
        assert (await client.get('/ui/assets/warroom.js')).status_code==200
        consent={'mint':MINT,'share_public_evidence_with_groq':True}
        assert (await client.post('/war-room/start',json=consent,headers={'origin':'http://127.0.0.1:8000'})).status_code==403
        csrf=client.cookies.get('vt_csrf')
        headers={'origin':'http://127.0.0.1:8000','X-VT-CSRF':csrf}
        assert (await client.post('/war-room/start',json=consent,headers={**headers,'origin':'http://attacker.example'})).status_code==403
        accepted=await client.post('/war-room/start',json=consent,headers=headers)
        assert accepted.status_code==202,accepted.text
        await routes._instance._task
        got=await client.get('/war-room/status/'+accepted.json()['id'])
        assert got.status_code==200 and got.json()['model_calls']==12
    with gate._lock:
        gate._sessions.clear();gate._failures.clear();gate._last_totp_counter=-1
