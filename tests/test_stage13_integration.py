"""Contract / permission tests; no external network or wallet is used."""
from datetime import datetime,timezone,timedelta
from pathlib import Path
import sys,types
import pytest,httpx
from fastapi import FastAPI
import devnet_lab
from strategy_validation_routes import router as strategy_router


@pytest.mark.asyncio
async def test_strategy_endpoint_requires_local_access_and_api_key(monkeypatch):
    mock=types.ModuleType('main');mock.API_ACCESS_KEY='test-api-secret'
    monkeypatch.setitem(sys.modules,'main',mock)
    app=FastAPI();app.include_router(strategy_router)
    transport=httpx.ASGITransport(app=app,client=('127.0.0.1',10000))
    async with httpx.AsyncClient(transport=transport,base_url='http://127.0.0.1:8000') as c:
        assert (await c.post('/strategy-lab/evaluate',json={'candles':[]})).status_code==401
        assert (await c.post('/strategy-lab/evaluate',headers={'x-api-key':'test-api-secret'},json={'candles':[]})).status_code==422
    remote=httpx.ASGITransport(app=app,client=('10.5.2.10',10000))
    async with httpx.AsyncClient(transport=remote,base_url='http://127.0.0.1:8000') as c:
        assert (await c.post('/strategy-lab/evaluate',headers={'x-api-key':'test-api-secret'},json={'candles':[]})).status_code==403

@pytest.mark.asyncio
async def test_devnet_probe_readonly(monkeypatch):
    class Rpc:
        def __init__(self):self.calls=[]
        async def call(self,method,params=None):
            self.calls.append(method)
            if method=='getGenesisHash':return devnet_lab.DEVNET_GENESIS
            if method=='getLatestBlockhash':return {'value':{'blockhash':'TESTBLOCKHASH'}}
            raise AssertionError('No other RPC method allowed')
    rpc=Rpc()
    class Lab:
        def __init__(self):self.rpc=rpc
        async def validate_cluster(self):
            genesis=await self.rpc.call('getGenesisHash')
            assert genesis==devnet_lab.DEVNET_GENESIS
    monkeypatch.setattr(devnet_lab,'get_lab',lambda:Lab())
    result=await devnet_lab.probe()
    assert result['network']=='solana-devnet' and result['execution_enabled'] is False
    assert rpc.calls==['getGenesisHash','getLatestBlockhash']


def test_frontend_assets_referenced_by_auth_protected_public_ui():
    root=Path(__file__).resolve().parents[1]
    for path in ('public/index.html','index.html'):
        content=(root/path).read_text(encoding='utf-8')
        assert 'id="vt-strategy-lab"' in content
        assert 'assets/strategy_lab.js' in content
        assert 'assets/strategy_lab.css' in content
        assert 'id="devnet-probe"' in content
        assert 'id="vt3d-command"' in content
        assert 'id="portfolioPnlSummary"' in content or 'PnL' in content
    assert (root/'public/assets/strategy_lab.js').read_bytes()==(root/'assets/strategy_lab.js').read_bytes()
    assert (root/'public/assets/strategy_lab.css').read_bytes()==(root/'assets/strategy_lab.css').read_bytes()
    assert 'TRADING_ENABLED=false' in (root/'.env.example').read_text()
    assert 'mainnet_enabled\': False' in (root/'devnet_lab.py').read_text()
