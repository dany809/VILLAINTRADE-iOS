"""Isolated wallet public-balance tests: no network, no keys, no signing."""
import asyncio
from html.parser import HTMLParser
from pathlib import Path
import sys
import pytest
import httpx
from fastapi import HTTPException

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import solana_wallet_readonly as wallet

ADDRESS = "11111111111111111111111111111111"  # 32 base58 zero bytes


class MockClient:
    def __init__(self, response):
        self.response = response
        self.request = None
    async def __aenter__(self): return self
    async def __aexit__(self, *_): return False
    async def post(self, *args, **kwargs):
        self.request = (args, kwargs)
        return self.response


class MockResponse:
    def __init__(self, body, code=200): self.body, self.status_code = body, code
    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError('bad', request=httpx.Request('POST', 'https://rpc.example'), response=httpx.Response(self.status_code))
    def json(self): return self.body


def mock_endpoint(monkeypatch, body, code=200):
    client = MockClient(MockResponse(body,code))
    monkeypatch.setattr(wallet.httpx, 'AsyncClient', lambda **kwargs: client)
    monkeypatch.setenv('SOLANA_READONLY_RPC_URL','https://api.mainnet-beta.solana.com')
    return client


def test_sol_address_format_decoded_32_bytes():
    assert wallet.validate_solana_pubkey(ADDRESS)
    assert not wallet.validate_solana_pubkey('x')
    assert not wallet.validate_solana_pubkey('0' * 40)
    assert not wallet.validate_solana_pubkey('1' * 31)
    assert not wallet.validate_solana_pubkey('1' * 33)
    assert not wallet.validate_solana_pubkey('So11111111111111111111111111111111111111112'+'A'*6)


def test_readonly_balance_valid_rpc(monkeypatch):
    client = mock_endpoint(monkeypatch, {'jsonrpc':'2.0','result':{'context':{'slot':123},'value':1234567890}})
    result = asyncio.run(wallet.public_sol_balance(ADDRESS))
    assert result['balance_sol'] == '1.23456789'
    assert result['readonly'] is True and result['signed'] is False
    assert client.request[1]['json']['method'] == 'getBalance'
    assert client.request[1]['json']['params'][0] == ADDRESS
    assert client.request[1]['json']['params'][1]['commitment'] == 'confirmed'


def test_invalid_address_fails_before_rpc(monkeypatch):
    client = mock_endpoint(monkeypatch, {})
    with pytest.raises(HTTPException) as exc:
        asyncio.run(wallet.public_sol_balance('bad'))
    assert exc.value.status_code == 422
    assert client.request is None


@pytest.mark.parametrize('bad_payload', [
    {}, {'error':{'code':-32004}}, {'result': {'value':-1}},
    {'result':{'value':True}}, {'result':{'value':'0'}},
    {'result':{'value':2**64}}, {'result': None},
])
def test_malformed_rpc_values_fail_closed(monkeypatch, bad_payload):
    mock_endpoint(monkeypatch, bad_payload)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(wallet.public_sol_balance(ADDRESS))
    assert exc.value.status_code == 502


def test_rpc_outage_fails_cleanly(monkeypatch):
    mock_endpoint(monkeypatch, {},code=429)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(wallet.public_sol_balance(ADDRESS))
    assert exc.value.status_code == 502
    assert 'unavailable' in str(exc.value.detail)


@pytest.mark.parametrize('url', [
    'http://unsafe.example/rpc',
    'https://user:pass@rpc.example',
    'file:///etc/passwd',
    'not-an-url',
])
def test_unsafe_rpc_config_blocked(monkeypatch, url):
    monkeypatch.setenv('SOLANA_READONLY_RPC_URL',url)
    with pytest.raises(HTTPException) as exc:
        wallet.rpc_endpoint()
    assert exc.value.status_code == 503


def test_wallet_ui_id_and_script_registration():
    html = (ROOT/'index.html').read_text(encoding='utf-8')
    assert html.count('id="phantomConnect"') == 1
    assert html.count('id="phantomDiagnostics"') == 1
    # Preserve the existing WORKING inline Phantom connect handler; do not register
    # the unused alternative asset as a second competing wallet listener.
    assert html.count('src="assets/phantom_wallet.js"') == 0
    assert html.count('async function connectPhantom()') == 1
    assert 'getWalletApiBase()' in html


def test_wallet_script_has_no_transaction_signer():
    src = (ROOT/'assets/phantom_wallet.js').read_text()
    import re
    assert not re.search(r'\.signTransaction\(|\.signMessage\(|\.sendTransaction\(|/swap/execute',src)
    assert 'provider.connect()' in src
    assert 'villaintrade_api_url' in src
    assert 'localStorage.setItem' not in src  # public keys are never persisted
    assert not re.search(r'localStorage\.setItem\(',src)
