from pathlib import Path
import hashlib
import time
import pytest
import httpx
from fastapi import FastAPI, Header
from security_gate import SecurityGate, install_gate, make_credentials, save_credentials, totp_code, _get_session
import security_gate as gate

@pytest.fixture(autouse=True)
def isolate(tmp_path, monkeypatch):
    monkeypatch.setattr(gate, 'CREDENTIAL_FILE', tmp_path / 'security.json')
    with gate._lock:
        gate._sessions.clear();gate._failures.clear();gate._last_totp_counter=-1
    yield
    with gate._lock:
        gate._sessions.clear();gate._failures.clear();gate._last_totp_counter=-1


def provision():
    data,secret=make_credentials('some sufficiently long test password')
    save_credentials(data)
    return secret


def create_app():
    app=FastAPI()
    @app.get('/private')
    def private(): return {'private':True}
    @app.post('/mutation')
    def mutation():return {'mutation':True}
    @app.get('/private-key-check')
    def key_check(x_api_key: str | None = Header(default=None)):
        return {'server_key_injected': x_api_key == 'random-secret-value-not-leaked'}
    install_gate(app,lambda:'random-secret-value-not-leaked')
    return app


def client(app,ip='127.0.0.1'):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=(ip,13000)),base_url='http://127.0.0.1:8000')


@pytest.mark.asyncio
async def test_every_route_denied_before_login():
    app=create_app()
    async with client(app) as c:
        r=await c.get('/private'); assert r.status_code==401
        r=await c.get('/ui/index.html'); assert r.status_code==303
        r=await c.get('/secure/status');assert r.status_code==200 and r.json()['configured'] is False
        r=await c.get('/docs');assert r.status_code==401

@pytest.mark.asyncio
async def test_mfa_csrf_logout():
    secret=provision();app=create_app()
    async with client(app) as c:
        code=totp_code(secret,int(time.time()//30))
        login=await c.post('/secure/login',json={'password':'some sufficiently long test password','totp':code},headers={'origin':'http://127.0.0.1:8000'})
        assert login.status_code==200, login.text
        assert 'httponly' in login.headers.get_list('set-cookie')[0].lower()
        assert 'samesite=strict' in login.headers.get_list('set-cookie')[0].lower()
        assert (await c.get('/private')).status_code==200
        assert (await c.get('/private-key-check')).json()=={'server_key_injected':True}
        assert (await c.post('/mutation',headers={'origin':'http://127.0.0.1:8000'})).status_code==403
        csrf=c.cookies.get('vt_csrf')
        assert csrf
        assert (await c.post('/mutation',headers={'origin':'http://127.0.0.1:8000','X-VT-CSRF':csrf})).status_code==200
        assert (await c.post('/mutation',headers={'origin':'http://attacker.example','X-VT-CSRF':csrf})).status_code==403
        assert (await c.post('/secure/logout',headers={'origin':'http://127.0.0.1:8000','X-VT-CSRF':csrf})).status_code==200
        assert (await c.get('/private')).status_code==401

@pytest.mark.asyncio
async def test_wrong_code_and_totp_replay_blocked():
    secret=provision();app=create_app();code=totp_code(secret,int(time.time()//30))
    async with client(app) as c:
        headers={'origin':'http://127.0.0.1:8000'}
        assert (await c.post('/secure/login',json={'password':'bad','totp':code},headers=headers)).status_code==401
        assert (await c.post('/secure/login',json={'password':'some sufficiently long test password','totp':'abcdef'},headers=headers)).status_code==401
        assert (await c.post('/secure/login',json={'password':'some sufficiently long test password','totp':code},headers=headers)).status_code==200
        assert (await c.post('/secure/login',json={'password':'some sufficiently long test password','totp':code},headers=headers)).status_code==401

@pytest.mark.asyncio
async def test_login_throttle_and_no_remote_access():
    provision();app=create_app()
    async with client(app) as c:
        headers={'origin':'http://127.0.0.1:8000'}
        for _ in range(5):
            assert (await c.post('/secure/login',json={'password':'bad','totp':'111111'},headers=headers)).status_code==401
        assert (await c.post('/secure/login',json={'password':'bad','totp':'111111'},headers=headers)).status_code==429
        assert (await c.get('/private',headers={'host':'hostile.example'})).status_code==403
    async with client(app,'192.168.1.99') as c:
        assert (await c.get('/login')).status_code==403


def test_password_verification_and_expiry():
    data,secret=make_credentials('an extremely long test passphrase!')
    assert gate.check_password('an extremely long test passphrase!',data)
    assert not gate.check_password('incorrect',data)
    token='random-session-token'
    key=hashlib.sha256(token.encode()).hexdigest()
    now=time.monotonic()
    gate._sessions[key]={'last_used':now-1300, 'absolute_expiry':now+50, 'csrf':'test'}
    assert _get_session(token,now=now) is None

@pytest.mark.asyncio
async def test_secure_assets_after_login_and_script_csp():
    seed=provision()
    app=create_app()
    async with client(app) as c:
        code=totp_code(seed,int(time.time()//30))
        assert (await c.post('/secure/login', json={'password':'some sufficiently long test password','totp':code},headers={'origin':'http://127.0.0.1:8000'})).status_code==200
        page=await c.get('/ui/index.html')
        assert page.status_code==200
        assert 'id="vt3d-command"' in page.text
        csp=page.headers['content-security-policy']
        assert "frame-ancestors 'none'" in csp
        assert 'sha256-' in csp and "script-src 'self'" in csp
        assert "'unsafe-inline'" not in csp.split('style-src')[0]
        assert (await c.get('/ui/assets/devnet_lab.js')).status_code==200

@pytest.mark.asyncio
async def test_websocket_denied():
    class App:
        async def __call__(self,scope,receive,send):
            raise AssertionError('Backend must not receive unaudited websockets')
    sent=[]
    async def send(data): sent.append(data)
    async def recv(): return {'type':'websocket.connect'}
    await SecurityGate(App(),lambda:'secret')({'type':'websocket','path':'/ws'},recv,send)
    assert sent==[{'type':'websocket.close','code':1008}]
