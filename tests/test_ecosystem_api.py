"""Versioned ecosystem security and synchronization, isolated local fixtures only."""
import asyncio
import importlib
import json
import sqlite3
import time
import uuid
import httpx
import pytest
from vtcore.security import totp_code

PASSWORD='ecosystem-fixture-password-2026'
@pytest.fixture
def app(tmp_path,monkeypatch):
    monkeypatch.setenv('VT_DATA_DIR',str(tmp_path/'module'))
    monkeypatch.setenv('VT_AI_PROVIDER','ollama');monkeypatch.setenv('VT_AI_MODEL','');monkeypatch.setenv('VT_AI_API_KEY','')
    monkeypatch.delenv('VT_REMOTE_ENABLED',raising=False);monkeypatch.delenv('VT_REMOTE_PROXY_SECRET',raising=False);monkeypatch.delenv('VT_REMOTE_ORIGINS',raising=False)
    return importlib.import_module('final_app').create_app(tmp_path/'app')
@pytest.fixture
def client(app):return httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1:8000')
async def auth(client,second_factor=True):
    initial=(await client.post('/api/final/auth/setup',json={'password':PASSWORD})).json()
    login=(await client.post('/api/final/auth/login',json={'password':PASSWORD})).json();headers={'Authorization':'Bearer '+login['token']}
    if second_factor:
        counter=int(time.time()//30)
        assert (await client.post('/api/final/auth/totp/confirm',headers=headers,json={'code':totp_code(initial['secret'],counter)})).status_code==200
        login=(await client.post('/api/v1/auth/login',json={'password':PASSWORD,'totp':totp_code(initial['secret'],counter+1)})).json()
        headers={'Authorization':'Bearer '+login['token']}
    return headers
async def command(client,headers,operation,payload=None,version=None,key=None):
    if version is None:version=(await client.get('/api/v1/sync/snapshot',headers=headers)).json()['version']
    return await client.post('/api/v1/sync/commands',headers={**headers,'Idempotency-Key':key or str(uuid.uuid4())},json={'operation':operation,'payload':payload or {},'expected_version':version})

@pytest.mark.asyncio
async def test_mobile_requires_enrolled_totp_and_never_exports_sensitive_routes(client):
    async with client:
        assert (await client.get('/api/v1/sync/snapshot')).status_code==401
        h=await auth(client,False)
        assert (await client.get('/api/v1/sync/snapshot',headers=h)).status_code==401
        assert (await command(client,h,'live.stop',version=0)).status_code==401
        assert (await client.post('/api/v1/auth/login',json={'password':PASSWORD,'totp':'000000'})).status_code==403
        for path in ('auth/setup','settings/ai','accounts/connect','proposals/test/approve','emergency'):
            assert (await client.post('/api/v1/'+path,headers=h,json={})).status_code in (404,405)

@pytest.mark.asyncio
async def test_snapshot_reuses_authoritative_state_and_contract(client):
    async with client:
        h=await auth(client)
        snap=(await client.get('/api/v1/sync/snapshot',headers=h)).json()
        legacy=(await client.get('/api/final/state',headers=h)).json()
        assert len(snap['state']['agents'])==6 and snap['state']['account']==legacy['account']==None
        assert 'paper' not in snap['state'] and 'paper' not in legacy
        assert snap['state']['live']==legacy['live']
        assert snap['state']['live']['mode']=='LIVE' and snap['state']['live']['active'] is False
        assert snap['state']['live']['restart_resumes_trading'] is False
        assert snap['state']['research30']['expected_start_utc']=='2026-10-20T16:54:23Z'
        assert snap['capabilities']['mobile_live_order_submission'] is False
        contract=(await client.get('/api/v1/contract')).json()
        assert contract['prefix']=='/api/v1' and 'live.stop' in contract['capabilities']['commands']
        assert not {'paper.configure','paper.close','live.start','live.submit'} & set(contract['capabilities']['commands'])
        assert 'paper' not in contract['notifications']['categories']
        retired=await client.get('/api/v1/paper',headers=h)
        assert retired.status_code==410 and 'preserved' in retired.json()['detail']

@pytest.mark.asyncio
async def test_duplicate_message_and_key_payload_conflict(client,app):
    async with client:
        h=await auth(client);key=str(uuid.uuid4());payload={'message':'What is verified in this observation?','agent':'Alpha'}
        first=await command(client,h,'warroom.message',payload,key=key)
        assert first.status_code==200
        again=await command(client,h,'warroom.message',payload,key=key.upper())
        assert again.status_code==200 and again.json()['replayed'] is True
        messages=[e for e in app.state.runtime.store.events() if e['kind']=='user_message']
        assert len(messages)==1
        conflict=await command(client,h,'warroom.message',{'message':'different'},key=key)
        assert conflict.status_code==409 and conflict.json()['detail']['code']=='IDEMPOTENCY_CONFLICT'

@pytest.mark.asyncio
async def test_stale_revision_and_desktop_write_conflict(client):
    async with client:
        h=await auth(client);version=(await client.get('/api/v1/sync/snapshot',headers=h)).json()['version']
        config=(await client.get('/api/final/strategy',headers=h)).json()
        config['rr']=3.1
        saved=await client.put('/api/final/strategy',headers=h,json=config)
        assert saved.status_code==200 and saved.json()['rr']==3.1
        response=await command(client,h,'agents.stop',version=version)
        assert response.status_code==409 and response.json()['detail']['code']=='STATE_CONFLICT'
        assert (await command(client,h,'agents.stop')).status_code==200

@pytest.mark.asyncio
async def test_mobile_cannot_reset_emergency_or_bypass_live_execution(client):
    async with client:
        h=await auth(client)
        for op,payload in [('emergency.reset',{}),('live.submit',{}),('live.start',{'acknowledge_live':True}),('emergency.enable',{'enabled':False})]:
            assert (await command(client,h,op,payload)).status_code in (409,422)
        response=await command(client,h,'emergency.enable')
        assert response.status_code==200 and response.json()['result']['emergency_stop'] is True

@pytest.mark.asyncio
async def test_renew_rotates_and_logout_revokes(client,app):
    async with client:
        h=await auth(client);old=h['Authorization'][7:]
        result=await client.post('/api/v1/auth/renew',headers=h)
        assert result.status_code==200
        new=result.json();assert new['token']!=old and new['absolute_expires_at']<=time.time()+28800
        assert (await client.get('/api/v1/state',headers=h)).status_code==401
        h={'Authorization':'Bearer '+new['token']}
        assert (await client.get('/api/v1/state',headers=h)).status_code==200
        assert (await client.post('/api/v1/auth/logout',headers=h)).status_code==200
        assert (await client.get('/api/v1/state',headers=h)).status_code==401

@pytest.mark.asyncio
async def test_renew_cannot_extend_absolute_lifetime(client,app):
    async with client:
        h=await auth(client)
        with sqlite3.connect(app.state.runtime.db_path) as db:db.execute('UPDATE auth_sessions SET created=?',(time.time()-28801,))
        assert (await client.post('/api/v1/auth/renew',headers=h)).status_code==401

@pytest.mark.asyncio
async def test_uncertain_command_persists_pending_and_never_reexecutes(client,app,monkeypatch):
    async with client:
        h=await auth(client);service=app.state.ecosystem;calls=[];key=str(uuid.uuid4())
        async def fail(*args):calls.append(1);raise ConnectionError('PRIVATE_UPSTREAM_BODY_NEVER_RETURN')
        monkeypatch.setattr(service,'dispatch',fail)
        first=await command(client,h,'agents.stop',key=key)
        retry=await command(client,h,'agents.stop',key=key)
        assert first.status_code==retry.status_code==409 and len(calls)==1
        assert retry.json()['detail']['code']=='COMMAND_PENDING'
        assert 'PRIVATE_UPSTREAM' not in first.text
        from vtcore.ecosystem import Ecosystem
        app.state.ecosystem=Ecosystem(app.state.runtime)
        with app.state.runtime.store.db() as db:assert db.execute('SELECT state FROM ecosystem_commands WHERE key=?',(key,)).fetchone()[0]=='pending'

@pytest.mark.asyncio
async def test_proxy_explicit_opt_in_tls_secret_and_origin(client,monkeypatch):
    async with client:
        headers={'Origin':'capacitor://localhost','X-Forwarded-Proto':'https','X-VT-Proxy-Token':'p'*48}
        assert (await client.get('/api/v1/health',headers=headers)).status_code==403
        monkeypatch.setenv('VT_REMOTE_ENABLED','true');monkeypatch.setenv('VT_REMOTE_ORIGINS','capacitor://localhost');monkeypatch.setenv('VT_REMOTE_PROXY_SECRET','p'*48)
        assert (await client.get('/api/v1/health',headers=headers)).status_code==200
        assert (await client.get('/api/final/health',headers=headers)).status_code==403
        assert (await client.get('/api/v1/health',headers={**headers,'X-VT-Proxy-Token':'wrong'})).status_code==403
        assert (await client.get('/api/v1/health',headers={**headers,'X-Forwarded-Proto':'http'})).status_code==403
        assert (await client.get('/api/v1/health',headers={**headers,'Origin':'https://evil.example'})).status_code==403
        preflight=await client.options('/api/v1/sync/commands',headers={**headers,'Access-Control-Request-Method':'POST','Access-Control-Request-Headers':'Authorization,Idempotency-Key,Content-Type'})
        assert preflight.status_code==204 and preflight.headers['Access-Control-Allow-Origin']=='capacitor://localhost' and not preflight.content
        assert (await client.get('/api/v1/state',headers=headers)).status_code==401

@pytest.mark.asyncio
async def test_remote_peer_direct_is_denied_even_with_valid_proxy_headers(app,monkeypatch):
    monkeypatch.setenv('VT_REMOTE_ENABLED','true');monkeypatch.setenv('VT_REMOTE_PROXY_SECRET','p'*48)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app,client=('203.0.113.10',1234)),base_url='http://127.0.0.1:8000') as client:
        assert (await client.get('/api/v1/health',headers={'X-VT-Proxy-Token':'p'*48,'X-Forwarded-Proto':'https'})).status_code==403

@pytest.mark.asyncio
async def test_notifications_actual_journals_filters_and_no_push_claim(client,app):
    async with client:
        h=await auth(client)
        app.state.runtime.store.event('proposal_blocked',{'reason':'fixture boundary'})
        with app.state.runtime.paper.db() as db:db.execute('INSERT INTO final_paper_journal(timestamp,event,payload) VALUES(?,?,?)',(time.time(),'closed',json.dumps({'net_pnl':2,'simulated':True})))
        app.state.runtime.store.event('paper_order_recorded',{'simulated':True,'reason':'Preserved historical engineering fixture'})
        app.state.runtime.store.event('live_session_stopped',{'reason':'Recorded engineering stop; no financial transaction'})
        result=(await client.get('/api/v1/notifications',headers=h)).json()
        assert any(i['category']=='risk' for i in result['items'])
        assert any(i['kind']=='live_session_stopped' and i['category']=='system' for i in result['items'])
        assert all(i['id'].startswith('journal:') and i['source']=='backend-operational-journal' for i in result['items'])
        assert not any(i['kind']=='paper_order_recorded' or i.get('simulated') for i in result['items'])
        assert 'paper' not in result['preferences']
        assert result['push_delivery']=='not_configured'
        assert (await command(client,h,'notifications.configure',{'preferences':{'paper':False}})).status_code==422
        assert (await command(client,h,'notifications.configure',{'preferences':{'risk':False}})).status_code==200
        assert not any(i['category']=='risk' for i in (await client.get('/api/v1/notifications',headers=h)).json()['items'])
        after=(await client.get(f"/api/v1/notifications?cursor={result['cursor']}&paper_cursor={result['paper_cursor']}",headers=h)).json()
        assert after['items']==[]
        with app.state.runtime.paper.db() as db:
            rows=db.execute('SELECT event,payload FROM final_paper_journal').fetchall()
        assert len(rows)==1 and rows[0]['event']=='closed' and json.loads(rows[0]['payload'])=={'net_pnl':2,'simulated':True}


@pytest.mark.asyncio
async def test_retired_mobile_simulation_commands_preserve_archived_configuration(client,app):
    async with client:
        h=await auth(client)
        with app.state.runtime.paper.db() as db:
            before=[tuple(row) for row in db.execute('SELECT * FROM final_paper_config')]
        for operation,payload in [('paper.configure',{'enabled':True}),('paper.close',{'id':'archived-position'})]:
            response=await command(client,h,operation,payload)
            assert response.status_code==422
        with app.state.runtime.paper.db() as db:
            assert [tuple(row) for row in db.execute('SELECT * FROM final_paper_config')]==before
        assert app.state.runtime.gateway.execution_enabled is False
        assert app.state.runtime.live.state()['active'] is False


@pytest.mark.asyncio
async def test_mobile_live_stop_is_authenticated_urgent_idempotent_and_revision_independent(client,app,monkeypatch):
    async with client:
        h=await auth(client)
        stale=(await client.get('/api/v1/sync/snapshot',headers=h)).json()['version']
        config=(await client.get('/api/final/strategy',headers=h)).json();config['rr']=3.2
        assert (await client.put('/api/final/strategy',headers=h,json=config)).status_code==200
        current=(await client.get('/api/v1/sync/snapshot',headers=h)).json()['version']
        assert current>stale
        service=app.state.ecosystem;original=service.dispatch;entered=asyncio.Event();release=asyncio.Event()
        async def held(operation,payload,token):
            if operation=='agents.stop':
                entered.set();await release.wait()
            return await original(operation,payload,token)
        monkeypatch.setattr(service,'dispatch',held)
        original_stop=app.state.runtime.live.stop;calls=[]
        def stop(token=None,**kwargs):
            calls.append(token);return original_stop(token,**kwargs)
        monkeypatch.setattr(app.state.runtime.live,'stop',stop)
        blocked=asyncio.create_task(command(client,h,'agents.stop',version=current))
        try:
            await asyncio.wait_for(entered.wait(),5)
            key=str(uuid.uuid4())
            response=await asyncio.wait_for(command(client,h,'live.stop',version=stale,key=key),5)
            assert response.status_code==200 and response.json()['replayed'] is False
            assert not blocked.done() and len(calls)==1
            state=response.json()['result']
            assert state['mode']=='LIVE' and state['active'] is False and state['stop_closes_positions'] is False
            again=await command(client,h,'live.stop',version=stale,key=key)
            assert again.status_code==200 and again.json()['replayed'] is True and len(calls)==1
            conflict=await command(client,h,'live.stop',{'unexpected':True},version=stale,key=key)
            assert conflict.status_code==409 and conflict.json()['detail']['code']=='IDEMPOTENCY_CONFLICT'
        finally:
            release.set();await asyncio.wait_for(blocked,5)
        assert app.state.runtime.gateway.execution_enabled is False
        assert (await client.post('/api/v1/auth/logout',headers=h)).status_code==200
        assert (await command(client,h,'live.stop',version=stale,key=key)).status_code==401

def test_websocket_auth_snapshot_event_resume_and_revocation(app):
    from fastapi.testclient import TestClient
    with TestClient(app) as client:
        initial=client.post('/api/final/auth/setup',json={'password':PASSWORD}).json()
        token=client.post('/api/final/auth/login',json={'password':PASSWORD}).json()['token'];counter=int(time.time()//30)
        client.post('/api/final/auth/totp/confirm',headers={'Authorization':'Bearer '+token},json={'code':totp_code(initial['secret'],counter)})
        token=client.post('/api/v1/auth/login',json={'password':PASSWORD,'totp':totp_code(initial['secret'],counter+1)}).json()['token']
        app.state.runtime.store.event('user_message',{'message':'fixture stream message'})
        with client.websocket_connect('/api/v1/events') as ws:
            ws.send_json({'token':token,'cursor':0})
            assert ws.receive_json()['type']=='snapshot'
            event=ws.receive_json();assert event['type']=='events' and event['events'][-1]['payload']['message']=='fixture stream message'
            ws.send_json({'type':'ping'});assert ws.receive_json()['type']=='heartbeat'
            app.state.runtime.security.logout(token);ws.send_json({'type':'ping'})
            with pytest.raises(Exception):ws.receive_json()


@pytest.mark.asyncio
async def test_completed_request_survives_app_reconstruction_and_old_revision(client,app):
    async with client:
        h=await auth(client);key=str(uuid.uuid4());payload={'message':'Persist this single research question'}
        first=await command(client,h,'warroom.message',payload,key=key)
        assert first.status_code==200
        rebuilt=importlib.import_module('final_app').create_app(app.state.runtime.data_dir)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=rebuilt),base_url='http://127.0.0.1:8000') as resumed:
            retry=await command(resumed,h,'warroom.message',payload,key=key,version=0)
            assert retry.status_code==200 and retry.json()['replayed'] is True
        assert len([e for e in app.state.runtime.store.events() if e['kind']=='user_message'])==1

@pytest.mark.asyncio
async def test_concurrent_identical_requests_execute_once(client,app):
    async with client:
        h=await auth(client);key=str(uuid.uuid4());version=(await client.get('/api/v1/sync/snapshot',headers=h)).json()['version']
        args=(client,h,'warroom.message',{'message':'Concurrent fixture'})
        results=await asyncio.gather(command(*args,key=key,version=version),command(*args,key=key,version=version))
        assert [r.status_code for r in results]==[200,200]
        assert sorted(r.json()['replayed'] for r in results)==[False,True]
        assert len([e for e in app.state.runtime.store.events() if e['kind']=='user_message'])==1

@pytest.mark.asyncio
async def test_invalid_cursor_and_idempotency_key_are_bounded(client):
    async with client:
        h=await auth(client)
        assert (await client.get('/api/v1/notifications?cursor='+str(2**100),headers=h)).status_code==422
        assert (await command(client,h,'agents.stop',key='not-a-uuid')).status_code==422
        assert (await command(client,h,'research.resume',{'path':'C:/replace/study.sqlite'})).status_code==422


@pytest.mark.asyncio
async def test_backtest_summaries_only_return_actual_persisted_sanitized_research(client,app):
    async with client:
        assert (await client.get('/api/v1/research/backtests')).status_code==401
        h=await auth(client)
        assert (await client.get('/api/v1/research/backtests',headers=h)).json()['items']==[]
        app.state.runtime.store.set('backtest:crypto:SOLUSD',{'mode':'historical_backtest','market':'crypto','symbol':'SOLUSD','source':'ENGINEERING_FIXTURE_ONLY','fetched_at':time.time(),'edge_established':False,'training':{'trades':[{'secret':'not-returned'}],'net_pnl':2},'out_of_sample':{'trades':[],'net_pnl':-1},'api_key':'NEVER_EXPOSE_TEST_MARKER'})
        app.state.runtime.store.set('backtest:forex:EUR_USD',['invalid','report'])
        result=await client.get('/api/v1/research/backtests',headers=h)
        data=result.json();assert len(data['items'])==1
        item=data['items'][0];assert item['market']=='crypto' and item['edge_established'] is False
        assert item['out_of_sample']['net_pnl']==-1 and 'trades' not in item['training']
        assert 'NEVER_EXPOSE_TEST_MARKER' not in result.text and 'not-returned' not in result.text
