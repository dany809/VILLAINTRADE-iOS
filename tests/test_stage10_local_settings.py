"""Offline security + integration checks for local-settings UX (no external APIs)."""
from pathlib import Path
import importlib.util
import os
import re
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location('settings_under_test', ROOT/'local_settings.py')
s = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(s)


@pytest.fixture
def client(tmp_path, monkeypatch):
    (tmp_path/'.env.example').write_text('TRADING_ENABLED=false\nALLOW_WALLET_IMPORT=false\nAPI_ACCESS_KEY=REPLACE_WITH_RANDOM_LOCAL_SECRET\n')
    settings = {'API_ACCESS_KEY':'', 'GROQ_API_KEY':'', 'ZEROX_API_KEY':''}
    s.set_runtime_globals(settings, tmp_path)
    s._PAIRING.update(value='fake_very_long_test_setup_code_that_is_not_a_key', expires=10**10, tries=0)
    app = FastAPI()
    app.include_router(s.router)
    with TestClient(app,base_url='http://127.0.0.1:8000',client=('127.0.0.1',50001), headers={'Origin':'http://127.0.0.1:8000'}) as c:
        yield c, tmp_path, settings


def bootstrap(c, key='LONG_RANDOM_LOCAL_KEY_0123456789abcdef'):
    return c.post('/local-settings/bootstrap', json={
        'setup_code':'fake_very_long_test_setup_code_that_is_not_a_key',
        'new_access_key':key,
    })


def test_flow_from_blank_to_keys_and_backup(client, monkeypatch):
    c, tmp, runtime = client
    assert c.get('/local-settings/status').json()['setup_needed'] is True
    r=bootstrap(c)
    assert r.status_code == 200, r.text
    assert 'new_access_key' not in r.text
    assert 'LONG_RANDOM' not in r.text
    data=(tmp/'.env').read_text()
    assert 'API_ACCESS_KEY=LONG_RANDOM_LOCAL_KEY_0123456789abcdef' in data
    assert 'TRADING_ENABLED=false' in data
    assert bootstrap(c).status_code == 409
    assert c.post('/local-settings/providers', json={'groq_api_key':'gsk_EXAMPLE'},headers={'X-API-Key':'wrong'}).status_code == 401
    good={'X-API-Key':'LONG_RANDOM_LOCAL_KEY_0123456789abcdef'}
    response = c.post('/local-settings/providers',json={
      'groq_api_key':'gsk_SAMPLE_TEST_12345',
      'zerox_api_key':'ZEROX_TEST_KEY',
      'jupiter_api_key':'JUPITER_SAMPLE_KEY',
      'solana_rpc_url':'https://example.org/solana/endpoint?key=SECRET_IN_QUERY'
    }, headers=good)
    assert response.status_code == 200, response.text
    assert response.json()['jupiter_integration_ready'] is False
    assert 'gsk_SAMPLE' not in response.text
    assert 'SECRET_IN_QUERY' not in response.text
    assert runtime['GROQ_API_KEY']=='gsk_SAMPLE_TEST_12345'
    assert runtime['ZEROX_API_KEY']=='ZEROX_TEST_KEY'
    assert os.environ['SOLANA_READONLY_RPC_URL'].endswith('SECRET_IN_QUERY')
    stored=(tmp/'.env').read_text()
    assert 'JUPITER_API_KEY=JUPITER_SAMPLE_KEY' in stored
    assert 'TRADING_ENABLED=false' in stored
    assert len(list(tmp.glob('.env.backup_*')))==1
    stat = c.get('/local-settings/status')
    assert stat.status_code==200 and stat.json()['groq_configured'] is True
    assert 'SAMPLE_TEST' not in stat.text
    assert 'JUPITER_SAMPLE_KEY' not in stat.text
    # Empty fields leave existing values unchanged.
    r=c.post('/local-settings/providers',json={'groq_api_key':'', 'zerox_api_key':'replacement0x'},headers=good)
    assert r.status_code==200
    assert runtime['GROQ_API_KEY']=='gsk_SAMPLE_TEST_12345'
    assert len(list(tmp.glob('.env.backup_*')))==2


def test_remote_and_cross_origin_access_rejected(client):
    c,tmp,runtime=client
    assert c.get('/local-settings/status',headers={'Origin':'null'}).status_code == 403
    assert c.get('/local-settings/status',headers={'Host':'evil.com:8000'}).status_code == 403
    app=FastAPI();app.include_router(s.router)
    with TestClient(app,base_url='http://127.0.0.1:8000',client=('192.168.1.10',2000)) as remote:
        assert remote.get('/local-settings/status').status_code == 403


def test_wrong_pairing_blocks_setup_and_fails_closed(client):
    c,tmp,runtime=client
    for _ in range(5):
        r=c.post('/local-settings/bootstrap',json={'setup_code':'wrong_BUT_long_enough_code','new_access_key':'A'*40})
        assert r.status_code == 403
    assert bootstrap(c).status_code == 403
    assert not (tmp/'.env').exists()
    assert not runtime['API_ACCESS_KEY']


@pytest.mark.parametrize('wrong',[
  'http://127.0.0.1:8899','https://localhost/api','https://10.1.2.3/rpc',
  'https://user:password@rpc.example.com/','https://rpc.example.com/#fragment',
  'https://rpc.example.com/rpc\nTRADING_ENABLED=true',
])
def test_bad_rpc_url_rejected(client,wrong):
    c,tmp,runtime=client
    assert bootstrap(c).status_code==200
    r=c.post('/local-settings/providers',json={'solana_rpc_url':wrong},headers={'X-API-Key':'LONG_RANDOM_LOCAL_KEY_0123456789abcdef'})
    assert r.status_code in (422,400)
    assert wrong not in (tmp/'.env').read_text()


def test_no_secret_wallet_fields_permitted(client):
    c,tmp,runtime=client
    assert bootstrap(c).status_code==200
    r=c.post('/local-settings/providers',json={'trading_private_key':'secret-wallet'},headers={'X-API-Key':'LONG_RANDOM_LOCAL_KEY_0123456789abcdef'})
    assert r.status_code == 422
    assert 'TRADING_PRIVATE_KEY' not in (tmp/'.env').read_text()


def test_frontend_has_forms_and_no_persistent_provider_credentials():
    html=(ROOT/'index.html').read_text(encoding='utf-8')
    assert 'id="providerKeysForm"' in html
    assert 'id="providerInitialize"' in html
    assert 'id="providerGroq"' in html
    assert 'id="providerZeroX"' in html
    assert 'id="providerJupiter"' in html
    assert 'id="providerRpc"' in html
    assert 'crypto.getRandomValues' in html
    assert '/local-settings/' in html
    assert 'new Function' not in html
    assert '@app.post("/swap/execute")' in (ROOT/'main.py').read_text()
    assert 'TRADING_ENABLED=false' in (ROOT/'.env.example').read_text()


def test_validation_of_overlong_secrets_cannot_echo_raw_value():
    # Verify Stage10's request-validation handler chooses a generic response.
    main=(ROOT/'main.py').read_text()
    assert "request.url.path.startswith('/local-settings/')" in main
    assert "'detail': 'Invalid local settings input.'" in main
    assert 'request_validation_exception_handler(request, exc)' in main
