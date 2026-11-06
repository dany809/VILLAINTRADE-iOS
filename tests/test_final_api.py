"""HTTP integration tests with isolated databases; no financial transactions."""
import asyncio
import importlib
import json
import sqlite3
import time

import httpx
import pytest


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("VT_DATA_DIR", str(tmp_path / "module-data"))
    monkeypatch.delenv("VT_ENABLE_LIVE_EXECUTION", raising=False)
    module = importlib.import_module("final_app")
    return module.create_app(tmp_path / "test-data")


@pytest.fixture
def client(app):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000")


async def login(client, two_factor=False):
    from vtcore.security import totp_code
    password = "testing-local-admin-password-2026"
    setup = (await client.post("/api/final/auth/setup", json={"password": password})).json()
    response = await client.post("/api/final/auth/login", json={"password": password})
    token = response.json()["token"]
    headers = {"Authorization": "Bearer " + token}
    if two_factor:
        counter = int(time.time() // 30)
        response = await client.post("/api/final/auth/totp/confirm", headers=headers, json={"code": totp_code(setup["secret"], counter)})
        assert response.status_code == 200
        assert (await client.get("/api/final/state", headers=headers)).status_code == 401
        response = await client.post("/api/final/auth/login", json={"password": password, "totp": totp_code(setup["secret"], counter + 1)})
        assert response.status_code == 200
        headers = {"Authorization": "Bearer " + response.json()["token"]}
    return headers


@pytest.mark.asyncio
async def test_setup_login_totp_emergency_logout(client, app):
    async with client:
        assert (await client.get("/api/final/health")).json()["setup_required"] is True
        headers = await login(client, two_factor=True)
        state = (await client.get("/api/final/state", headers=headers)).json()
        assert state["health"]["emergency_stop"] is True
        assert state["account"] is None
        assert state["performance"]["realized_net_pnl"] is None
        assert len(state["agents"]) == 6
        assert (await client.post("/api/final/emergency", headers=headers, json={"enabled": False})).status_code == 200
        assert app.state.runtime.gateway.status()["emergency_stop"] is False
        assert (await client.post("/api/final/auth/logout", headers=headers)).status_code == 200
        assert (await client.get("/api/final/state", headers=headers)).status_code == 401


@pytest.mark.asyncio
async def test_private_endpoints_require_session(client):
    async with client:
        for path in ("state", "warroom", "strategy", "audit", "settings/ai", "auth/sessions"):
            assert (await client.get("/api/final/" + path)).status_code == 401
        assert (await client.post("/api/final/agents/start", json={})).status_code == 401


@pytest.mark.asyncio
async def test_validation_does_not_echo_secrets(client):
    async with client:
        secret = "private-value-do-not-echo"
        response = await client.post("/api/final/auth/login", json={"password": secret, "unexpected": secret})
        assert response.status_code == 422
        assert secret not in response.text


@pytest.mark.asyncio
async def test_origin_and_peer_and_host_checks(client, app):
    async with client:
        assert (await client.post("/api/final/auth/setup", headers={"Origin": "https://malicious.example"}, json={"password": "strong-password-in-local-tests"})).status_code == 403
        assert (await client.get("/api/final/health", headers={"Host": "evil.example"})).status_code == 400
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=("203.0.113.5", 5555)), base_url="http://127.0.0.1:8000") as remote:
        assert (await remote.get("/api/final/health")).status_code == 403


@pytest.mark.asyncio
async def test_setup_once_and_pending_totp_recovery(client):
    async with client:
        headers = await login(client)
        response = await client.post("/api/final/auth/totp/enroll", headers=headers)
        assert response.status_code == 200 and response.json()["secret"]
        response = await client.post("/api/final/auth/setup", json={"password": "different-admin-password-2026"})
        assert response.status_code == 401


@pytest.mark.asyncio
async def test_strategy_persistence_and_invalid_bounds(client, app):
    async with client:
        headers = await login(client)
        response = await client.put("/api/final/strategy", headers=headers, json={"rr": 3.1, "min_rr": 2.0})
        assert response.status_code == 200
        assert app.state.runtime.store.get("strategy")["rr"] == 3.1
        assert (await client.put("/api/final/strategy", headers=headers, json={"risk_fraction": 100})).status_code == 422


@pytest.mark.asyncio
async def test_ai_vault_no_key_echo_or_audit_leak(client, app):
    async with client:
        headers = await login(client)
        key = "sk-engineering-secret-fixture-not-real"
        response = await client.post("/api/final/settings/ai", headers=headers, json={"provider": "openai", "model": "test-model", "api_key": key})
        assert response.status_code == 200 and key not in response.text
        assert app.state.runtime.security.credentials.get("ai")["api_key"] == key
        assert key not in (await client.get("/api/final/state", headers=headers)).text
        assert key not in (await client.get("/api/final/audit", headers=headers)).text
        assert key.encode() not in app.state.runtime.db_path.read_bytes()


@pytest.mark.asyncio
async def test_broker_requires_2fa_and_rejects_unsupported_provider(client):
    async with client:
        headers = await login(client)
        assert (await client.post("/api/final/accounts/connect", headers=headers, json={"provider": "oanda", "credentials": {"token": "fixture", "account_id": "fixture"}})).status_code == 401
        assert (await client.post("/api/final/accounts/connect", headers=headers, json={"provider": "hfm-fake-api", "credentials": {}})).status_code == 422


@pytest.mark.asyncio
async def test_no_public_proposal_creation_or_model_approval_override(client):
    async with client:
        headers = await login(client)
        assert (await client.post("/api/final/proposals", headers=headers, json={"approved": True})).status_code == 404
        assert (await client.post("/api/final/proposals/fake/approve", headers=headers)).status_code == 409


@pytest.mark.asyncio
async def test_static_interface_security_headers_and_original_v11(client):
    async with client:
        response = await client.get("/")
        assert response.status_code == 200
        assert "v11-worlds.js" in response.text
        assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
        assert response.headers["cache-control"] == "no-store"
        assert (await client.get("/assets/final.js")).status_code == 200
        assert (await client.get("/assets/v11-worlds.js")).status_code == 200


@pytest.mark.asyncio
async def test_warroom_persistence_no_implicit_execution(client, app):
    async with client:
        headers = await login(client)
        response = await client.post("/api/final/warroom/message", headers=headers, json={"message": "Explain why the last analysis abstained."})
        assert response.status_code == 200
        assert response.json()["execution_authorized"] is False
        assert "Explain why" in (await client.get("/api/final/warroom", headers=headers)).text
        await asyncio.gather(*app.state.runtime.message_tasks)
        messages = app.state.runtime.store.events(100)
        assert sum(e["kind"] == "council_result" for e in messages) == 1
        assert all(e["payload"].get("execution_authorized") is False for e in messages if e["kind"] == "council_result")
        assert app.state.runtime.gateway.list_proposals() == []
        assert (await client.post("/api/final/warroom/message", headers=headers, json={"message": "private_key: secret"})).status_code == 422
        assert app.state.runtime.store.verify_journal()


@pytest.mark.asyncio
async def test_body_size_limit(client):
    async with client:
        response = await client.post("/api/final/auth/setup", content=b"x" * 1_048_577)
        assert response.status_code == 413


def test_durable_store_recovery_and_tamper_detection(tmp_path):
    from vtcore.store import Store
    path = tmp_path / "persist.sqlite"
    first = Store(path)
    first.set("saved", {"monitoring": True})
    first.event("start", {"symbol": "EUR_USD"})
    second = Store(path)
    assert second.get("saved") == {"monitoring": True}
    assert second.verify_journal()
    with sqlite3.connect(path) as db:
        db.execute("UPDATE final_journal SET payload='{}'")
    assert second.verify_journal() is False


def test_authenticated_websocket_and_revocation(app):
    from fastapi.testclient import TestClient
    from starlette.websockets import WebSocketDisconnect
    runtime = app.state.runtime
    runtime.security.setup("websocket-only-test-password")
    token = runtime.security.login("websocket-only-test-password")["token"]
    with TestClient(app) as client:
        with client.websocket_connect("/api/final/ws") as ws:
            ws.send_json({"token": token})
            assert ws.receive_json()["type"] == "state"
            ws.send_text("ping")
            assert ws.receive_json()["type"] == "heartbeat"
            runtime.security.logout(token)
            ws.send_text("ping")
            with pytest.raises(WebSocketDisconnect):
                ws.receive_json()

@pytest.mark.asyncio
async def test_feed_errors_and_history_share_safe_actionable_cause(client):
    async with client:
        headers=await login(client)
        for path in ('quote','candles'):
            r=await client.get('/api/final/markets/gold/'+path,params={'symbol':'XAUUSDr'},headers=headers)
            assert r.status_code==409 and r.json()['code']=='BROKER_REQUIRED' and r.json()['hint']
        r=await client.post('/api/final/research/backtest',headers=headers,json={'market':'gold','symbol':'XAUUSDr','timeframe':'5m','count':500})
        assert r.status_code==409 and r.json()['code']=='BROKER_REQUIRED'
        r=await client.get('/api/final/markets/forex/diagnostics',params={'symbol':'EURUSD'},headers=headers)
        assert not r.json()['checks']['quote']['ok'] and not r.json()['checks']['candles']['ok']
        assert r.json()['checks']['candles']['error']['code']=='BROKER_REQUIRED'

@pytest.mark.asyncio
async def test_model_change_preserves_key_and_provider_change_does_not_reuse_it(client,app):
    async with client:
        headers=await login(client)
        r=await client.post('/api/final/settings/ai',headers=headers,json={'provider':'groq','model':'first','api_key':'TEST_GROQ_KEY'})
        assert r.status_code==200
        await client.post('/api/final/settings/ai',headers=headers,json={'provider':'groq','model':'second','api_key':''})
        assert app.state.runtime.ai_config()['api_key']=='TEST_GROQ_KEY'
        await client.post('/api/final/settings/ai',headers=headers,json={'provider':'openai','model':'third','api_key':''})
        assert app.state.runtime.ai_config()['api_key']==''
        await client.post('/api/final/settings/ai',headers=headers,json={'provider':'groq','model':'fourth','api_key':''})
        assert app.state.runtime.ai_config()['api_key']=='TEST_GROQ_KEY'
        assert 'TEST_GROQ_KEY' not in (await client.get('/api/final/state',headers=headers)).text

@pytest.mark.asyncio
async def test_retired_simulation_routes_preserve_every_archived_ledger_table(client,app):
    async with client:
        headers=await login(client)
        # Existing installation fixture, never a real quote or order. Even its
        # formerly enabled setting must remain preserved while public controls
        # are retired and the live workspace cannot consume the simulation.
        tables=('final_paper_config','final_paper_account','final_paper_positions',
                'final_paper_journal','final_paper_equity')
        with app.state.runtime.paper.db() as db:
            old=json.loads(db.execute('SELECT value FROM final_paper_config').fetchone()[0]);old['enabled']=True
            db.execute('UPDATE final_paper_config SET value=?',(json.dumps(old),))
            db.execute('INSERT INTO final_paper_positions(id,signal_id,state,order_json,entry,units,stop,target,entry_fee,mark,created) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                       ('archived-position','archived-signal','open',json.dumps({'market':'stocks','symbol':'ARCHIVED_FIXTURE','side':'buy','simulated':True}),100,1,99,103,.1,100,time.time()))
            db.execute('INSERT INTO final_paper_journal(timestamp,event,payload) VALUES(?,?,?)',
                       (time.time(),'opened',json.dumps({'id':'archived-position','simulated':True})))
            db.execute('INSERT INTO final_paper_equity(timestamp,equity) VALUES(?,?)',(time.time(),9999.9))
            before={table:[tuple(row) for row in db.execute('SELECT * FROM '+table+' ORDER BY rowid')] for table in tables}
        for method,path,payload in [('GET','/api/final/paper',None),
            ('PUT','/api/final/paper/config',{'enabled':True,'initial_balance':25000}),
            ('POST','/api/final/paper/positions/archived-position/close',{})]:
            response=await client.request(method,path,headers=headers,json=payload)
            assert response.status_code==410 and 'preserved' in response.json()['detail']
        state=(await client.get('/api/final/state',headers=headers)).json()
        assert 'paper' not in state and state['account'] is None
        assert state['live']['mode']=='LIVE' and state['live']['active'] is False
        assert app.state.runtime.gateway.execution_enabled is False
        with app.state.runtime.paper.db() as db:
            after={table:[tuple(row) for row in db.execute('SELECT * FROM '+table+' ORDER BY rowid')] for table in tables}
        assert after==before
        assert (await client.get('/api/final/paper')).status_code==401


@pytest.mark.asyncio
@pytest.mark.parametrize('two_factor',[False,True])
async def test_live_start_http_requires_acknowledgement_fresh_two_factor_and_readiness(client,app,two_factor):
    async with client:
        subject={'market':'stocks','symbol':'EXPLICIT_FIXTURE','timeframe':'5m','acknowledge_live':True}
        assert (await client.post('/api/final/live/start',json=subject)).status_code==401
        headers=await login(client,two_factor=two_factor)
        readiness=await client.get('/api/final/live/readiness',headers=headers,
                                   params={key:value for key,value in subject.items() if key!='acknowledge_live'})
        assert readiness.status_code==200 and readiness.json()['readiness_revision']
        subject['readiness_revision']=readiness.json()['readiness_revision']
        absent_ack=await client.post('/api/final/live/start',headers=headers,json={k:v for k,v in subject.items() if k!='acknowledge_live'})
        assert absent_ack.status_code==409
        response=await client.post('/api/final/live/start',headers=headers,json=subject)
        if not two_factor:
            assert response.status_code==401
        else:
            assert response.status_code==409 and response.json()['started'] is False
            assert 'LIVE_BROKER_REQUIRED' in {blocker['code'] for blocker in response.json()['blockers']}
            with sqlite3.connect(app.state.runtime.db_path) as db:
                db.execute('UPDATE auth_sessions SET created=?',(time.time()-301,))
            assert (await client.post('/api/final/live/start',headers=headers,json=subject)).status_code==401
        assert (await client.post('/api/v1/live/start',headers=headers,json=subject)).status_code==404
        assert app.state.runtime.live.state()['active'] is False
        assert app.state.runtime.gateway.execution_enabled is False
        assert app.state.runtime.gateway.list_proposals()==[]

@pytest.mark.asyncio
async def test_service_availability_does_not_expose_saved_keys(client,app):
    async with client:
        headers=await login(client)
        app.state.runtime.security.credentials.set('ai',{'provider':'groq','model':'fixture','api_key':'PRIVATE_TEST_KEY'})
        r=await client.get('/api/final/services/availability',headers=headers)
        assert r.status_code==200 and r.json()['ai']['key_saved'] is True
        assert 'PRIVATE_TEST_KEY' not in r.text
        assert isinstance(r.json()['mt5']['terminal_paths'],list)

@pytest.mark.asyncio
async def test_official_model_picker_uses_correct_key_and_redacts_response(client,app,monkeypatch):
    async with client:
        headers=await login(client);app.state.runtime.security.credentials.set('ai.groq',{'api_key':'GROQ_FIXTURE'})
        original=httpx.AsyncClient.__init__
        def request(r):
            assert str(r.url)=='https://api.groq.com/openai/v1/models'
            assert r.headers['authorization']=='Bearer GROQ_FIXTURE'
            return httpx.Response(200,json={'data':[{'id':'available-model'}]})
        def initialize(self,*a,**kw):
            if 'transport' not in kw:kw['transport']=httpx.MockTransport(request)
            original(self,*a,**kw)
        monkeypatch.setattr(httpx.AsyncClient,'__init__',initialize)
        r=await client.post('/api/final/settings/ai/models',headers=headers,json={'provider':'groq','api_key':''})
        assert r.status_code==200 and r.json()['models']==['available-model'] and 'GROQ_FIXTURE' not in r.text

@pytest.mark.asyncio
async def test_research30_missing_original_cannot_create_or_reset_experiment(client,app,tmp_path,monkeypatch):
    missing=tmp_path/'missing-original-study.sqlite';monkeypatch.setenv('VT_RESEARCH30_DB_PATH',str(missing))
    async with client:
        headers=await login(client)
        health=(await client.get('/api/final/health')).json();assert health['research30_integrated'] is True
        r=await client.get('/api/final/research30/state',headers=headers)
        assert r.status_code==200 and not r.json()['available'] and r.json()['theses']==[]
        r=await client.post('/api/final/research30/start',headers=headers,json={'path':str(missing)})
        assert r.status_code==409 and not missing.exists()
        assert app.state.runtime.gateway.list_proposals()==[]

@pytest.mark.asyncio
async def test_research_controls_preserve_exact_existing_journal(client,app,tmp_path,monkeypatch):
    from research30.core import Study,parse_time
    from vtcore.research19 import START,END,original_fingerprint
    path=tmp_path/'study.sqlite';study=Study(path);study.start(parse_time(START));before=original_fingerprint(path)
    async def no_network():await asyncio.Event().wait()
    monkeypatch.setattr(app.state.runtime.research19,'_loop',no_network)
    async with client:
        headers=await login(client)
        r=await client.post('/api/final/research30/start',headers=headers,json={'path':str(path)})
        assert r.status_code==200 and parse_time(r.json()['metadata']['end_utc'])==parse_time(END)
        r=await client.post('/api/final/research30/pause',headers=headers)
        assert r.status_code==200 and not r.json()['running']
        assert original_fingerprint(path)==before

@pytest.mark.asyncio
async def test_research_busy_owner_is_actionable_and_never_starts_a_second_collector(client,app,tmp_path):
    from research30.core import Study,parse_time
    from research30.cli import _single_run_lock
    from vtcore.research19 import START,original_fingerprint
    path=tmp_path/'study.sqlite';study=Study(path);study.start(parse_time(START));before=original_fingerprint(path)
    async with client:
        headers=await login(client)
        with _single_run_lock(path):
            r=await client.post('/api/final/research30/start',headers=headers,json={'path':str(path)})
            assert r.status_code==409 and 'Another Research30 collector' in r.json()['detail']
        assert original_fingerprint(path)==before
        assert not (path.parent/'upgrade_backups').exists()
