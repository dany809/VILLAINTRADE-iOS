"""No live wallets, HTTP internet, trading, or credentials used in these tests."""
from datetime import datetime, timezone
from decimal import Decimal
import json
import os
import sqlite3

from fastapi import FastAPI
import httpx
import pytest

from research.market_data import Evidence
import solana_ai_engine as ai
from devnet_lab import LaboratoryJournal, DEVNET_GENESIS
from devnet_chain_audit import audit_verified_journal, recorded_checks
from test_stage14_reliability import TEST_SIGNATURE, receipt
TEST_WALLET='4'*44


def evidence():
    return Evidence(mint='1'*32, pair='2'*32, dex='test',
                    observed_at=datetime.now(timezone.utc).isoformat(),
                    source_url='https://api.dexscreener.com/token-pairs/v1/solana/'+('1'*32),
                    price_usd=Decimal('1.0'), liquidity_usd=Decimal('55000'),
                    volume_h24_usd=Decimal('200'), volume_h1_usd=Decimal('10'),
                    change_h1_pct=Decimal('1'), change_h24_pct=Decimal('2'),
                    buys_h1=4, sells_h1=2, pair_created_ms=None)


@pytest.mark.asyncio
async def test_compat_analysis_returns_six_real_evidence_based_holds(monkeypatch):
    class Reader:
        async def fetch(self,mint):
            assert mint=='1'*32
            return evidence()
    monkeypatch.setattr(ai,'reader',Reader())
    report=await ai.analyze(ai.AnalysisRequest(token_address='1'*32,trade_amount_usd=Decimal('5')))
    assert report['consensus']['votes']=={'BUY':0,'SELL':0,'HOLD':6}
    assert report['consensus']['execution_authorized'] is False
    assert len(report['agents'])==6
    assert {a['name'] for a in report['agents']}=={'Alpha','Bravo','Charlie','Delta','Echo','Foxtrot'}
    assert all(a['decision']=='HOLD' and not a['execution_approved'] for a in report['agents'])
    assert report['reference_amount_is_hypothetical'] is True

@pytest.mark.asyncio
async def test_compat_api_authenticated_no_private_key(monkeypatch):
    import solana_routes, solana_agents, solana_trade_coordinator
    monkeypatch.setenv('API_ACCESS_KEY','testing-key-123')
    app=FastAPI()
    for module in (solana_routes,solana_agents,ai,solana_trade_coordinator):
        app.include_router(module.router)
    for route in app.routes:
        assert not any(x in getattr(route, 'path', '') for x in ('/swap/execute','/send','/sign','/withdraw'))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
            base_url='http://test') as client:
        assert (await client.get('/solana/ai/health')).status_code==401
        result=await client.get('/solana/ai/health',headers={'x-api-key':'testing-key-123'})
        assert result.status_code==200 and result.json()['trade_execution_enabled'] is False
        result=await client.get('/solana/coordinator/health',headers={'x-api-key':'testing-key-123'})
        assert result.status_code==200 and result.json()['signing_enabled'] is False


@pytest.mark.asyncio
async def test_no_journal_does_not_create_file_or_make_network_calls(tmp_path):
    target=tmp_path/'not-exists.db'
    result=await audit_verified_journal(target)
    assert result['status']=='NO_RECORDED_CONFIRMED_CHECKS'
    assert not target.exists() and result['verified']==0


def add_confirmation(path, wallet=TEST_WALLET, sig=TEST_SIGNATURE):
    j=LaboratoryJournal(path)
    j.reserve_broadcast(sig,wallet)
    j.confirm_broadcast(sig,{'slot':100,'fee_lamports':5000,'wallet_address':wallet})
    return j


class ReadOnlyRPC:
    def __init__(self, cluster=True, receipt_good=True):
        self.calls=[];self.cluster=cluster;self.receipt_good=receipt_good
    async def call(self,method,params=None):
        self.calls.append(method)
        assert method in {'getGenesisHash','getSignatureStatuses','getTransaction'}
        if method=='getGenesisHash':return DEVNET_GENESIS if self.cluster else 'WRONG'
        if method=='getSignatureStatuses':return {'value':[{'err':None,'confirmationStatus':'confirmed'}]}
        if method=='getTransaction':
            if not self.receipt_good:return None
            obj=receipt()
            obj['transaction']['message']['accountKeys'][0]=TEST_WALLET
            return obj


@pytest.mark.asyncio
async def test_independent_chain_audit_checks_real_receipt_not_only_journal(tmp_path):
    p=tmp_path/'j.db';add_confirmation(p)
    rpc=ReadOnlyRPC()
    result=await audit_verified_journal(p,rpc)
    assert result['status']=='ALL_VERIFIED' and result['verified']==1
    assert result['results'][0]['fee_lamports']==5000
    assert result['broadcast'] is False and result['signing'] is False
    assert rpc.calls==['getGenesisHash','getSignatureStatuses','getTransaction']

@pytest.mark.asyncio
async def test_wrong_cluster_does_not_claim_verification(tmp_path):
    p=tmp_path/'j.db';add_confirmation(p)
    rpc=ReadOnlyRPC(cluster=False)
    result=await audit_verified_journal(p,rpc)
    assert result['status']=='WRONG_CLUSTER' and result['verified']==0
    assert rpc.calls==['getGenesisHash']

@pytest.mark.asyncio
async def test_missing_receipt_fails_closed(tmp_path):
    p=tmp_path/'j.db';add_confirmation(p)
    result=await audit_verified_journal(p,ReadOnlyRPC(receipt_good=False))
    assert result['verified']==0
    assert result['results'][0]['reason']=='RECEIPT_UNAVAILABLE_OR_MISMATCH'

@pytest.mark.asyncio
async def test_legacy_record_missing_wallet_cannot_be_verified(tmp_path):
    p=tmp_path/'j.db'
    j=LaboratoryJournal(p);j.reserve_broadcast(TEST_SIGNATURE,TEST_WALLET)
    j.confirm_broadcast(TEST_SIGNATURE,{'slot':100,'fee_lamports':5000})
    rpc=ReadOnlyRPC()
    result=await audit_verified_journal(p,rpc)
    assert result['verified']==0 and result['results'][0]['reason']=='WALLET_NOT_RECORDED_IN_LEGACY_JOURNAL'
    assert rpc.calls==['getGenesisHash']

@pytest.mark.asyncio
async def test_duplicate_records_not_verified_twice(tmp_path):
    p=tmp_path/'j.db';j=add_confirmation(p)
    with sqlite3.connect(p) as db:
        row=db.execute("SELECT at_utc,event,code,signature,detail_json FROM devnet_runs WHERE event='CONFIRMED'").fetchone()
        db.execute('INSERT INTO devnet_runs(at_utc,event,code,signature,detail_json) VALUES (?,?,?,?,?)',row)
    result=await audit_verified_journal(p,ReadOnlyRPC())
    assert result['verified']==1 and result['checked']==2
    assert any(x['reason']=='INVALID_OR_DUPLICATE_SIGNATURE' for x in result['results'])


def test_frontend_has_chain_audit_button_and_assets_match():
    from pathlib import Path
    root=Path(__file__).resolve().parents[1]
    for file in ('index.html','public/index.html'):
        assert 'id="devnet-audit"' in (root/file).read_text('utf8')
    assert (root/'assets/devnet_lab.js').read_bytes()==(root/'public/assets/devnet_lab.js').read_bytes()
    assert (root/'index.html').read_bytes()==(root/'public/index.html').read_bytes()

@pytest.mark.asyncio
async def test_chain_audit_endpoint_rejects_nonlocal_and_unauthenticated(monkeypatch):
    import sys,types,devnet_lab
    stub=types.ModuleType('main')
    stub.API_ACCESS_KEY='stage16-only-test-key'
    monkeypatch.setitem(sys.modules,'main',stub)
    app=FastAPI(); app.include_router(devnet_lab.router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app,client=('127.0.0.1',10001)),
                                  base_url='http://127.0.0.1:8000') as client:
        r=await client.get('/devnet-lab/chain-audit')
        assert r.status_code==401
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app,client=('10.0.0.5',10001)),
                                  base_url='http://127.0.0.1:8000') as client:
        r=await client.get('/devnet-lab/chain-audit',headers={'x-api-key':'stage16-only-test-key'})
        assert r.status_code==403


def test_mainnet_live_flag_does_not_follow_old_env_override():
    from pathlib import Path
    s=(Path(__file__).resolve().parents[1]/'main.py').read_text('utf8')
    assert 'TRADING_ENABLED = False' in s
    assert 'ALLOW_WALLET_IMPORT = False' in s
    assert '@app.get("/system/stage16/solana-modules")' in s
