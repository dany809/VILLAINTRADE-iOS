from dataclasses import replace
from datetime import datetime, timezone, timedelta
from decimal import Decimal
import asyncio
from pathlib import Path
import sys
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from research.market_data import (
    MarketUnavailable, SolanaMarketReader, normalize_pairs, Evidence, API_BASE
)
from research.agents import evaluate
from solana_research_routes import router, reader

MINT='So11111111111111111111111111111111111111112'
PAIR='JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN'

def pair(**changes):
    result={
        'chainId':'solana', 'baseToken': {'address':MINT},
        'quoteToken':{'address':'EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v'},
        'pairAddress': PAIR, 'dexId':'raydium','priceUsd':'12.50',
        'liquidity': {'usd':150000}, 'volume': {'h24': '1000000', 'h1':'42000'},
        'priceChange': {'h1':'2.5','h24':'-1.2'},
        'txns': {'h1': {'buys':42,'sells':23}},
        'pairCreatedAt': 1710000000000
    }
    result.update(changes)
    return result

def observation(**kw):
    return normalize_pairs(MINT,[pair(**kw)], datetime.now(timezone.utc).isoformat())

def test_pair_parsing_preserves_evidence():
    e=observation()
    assert e.price_usd==Decimal('12.50')
    assert e.change_h1_pct==Decimal('2.5')
    assert e.buys_h1==42
    assert e.market_tick_timestamp_verified is False

def test_wrong_chain_is_rejected():
    with pytest.raises(MarketUnavailable): normalize_pairs(MINT,[pair(chainId='base')],datetime.now(timezone.utc).isoformat())

def test_quote_token_price_is_not_misreported():
    other=pair(baseToken={'address':'11111111111111111111111111111111'},quoteToken={'address':MINT})
    with pytest.raises(MarketUnavailable): normalize_pairs(MINT,[other],datetime.now(timezone.utc).isoformat())

@pytest.mark.parametrize('invalid', ['NaN','Infinity','-1','0',None,True])
def test_invalid_price_is_rejected(invalid):
    with pytest.raises(MarketUnavailable): normalize_pairs(MINT,[pair(priceUsd=invalid)],datetime.now(timezone.utc).isoformat())

def test_selects_liquid_valid_pool_without_price_fabrication():
    a=pair(liquidity={'usd':10},priceUsd='15')
    b=pair(liquidity={'usd':100000},priceUsd='16')
    e=normalize_pairs(MINT,[a,b],datetime.now(timezone.utc).isoformat())
    assert e.price_usd==Decimal('16')

@pytest.mark.parametrize('bad', ['', '../localhost', '0OIl' * 10, 'abc', MINT + 'bad'])
def test_bad_address_never_calls_network(bad):
    async def run():
        with pytest.raises(MarketUnavailable):
            await SolanaMarketReader().fetch(bad)
    asyncio.run(run())

def test_six_distinct_roles_but_never_trade():
    result=evaluate(observation())
    assert result['execution_allowed'] is False
    assert result['decision']=='HOLD'
    assert len(result['agents'])==6
    assert len({x['role'] for x in result['agents']})==6
    assert all(x['action']=='HOLD' and not x['execution_approved'] for x in result['agents'])
    assert all(x['blockers'] and x['evidence'] for x in result['agents'])

def test_explainable_separate_features():
    result=evaluate(observation())
    by_name={x['name']:x for x in result['agents']}
    assert 'buys_h1' in by_name['Alpha']['evidence']
    assert 'liquidity_usd' in by_name['Bravo']['evidence']
    assert 'change_h24_pct' in by_name['Charlie']['evidence']
    assert 'pair_created_ms' in by_name['Delta']['evidence']
    assert 'volume_h24_usd' in by_name['Echo']['evidence']
    assert 'change_h1_pct' in by_name['Foxtrot']['evidence']

def test_stale_observation_forces_explicit_hold():
    e=replace(observation(),observed_at=(datetime.now(timezone.utc)-timedelta(minutes=10)).isoformat())
    result=evaluate(e)
    assert all(a['severity']=='DATA_STALE' for a in result['agents'])
    assert all(any('too old' in s for s in a['blockers']) for a in result['agents'])

def test_low_liquidity_flag():
    result=evaluate(observation(liquidity={'usd':49999}))
    bravo=next(x for x in result['agents'] if x['name']=='Bravo')
    assert bravo['severity']=='RISK_FLAG'

def test_missing_market_fields_no_hallucination():
    e=observation(volume={},priceChange={},txns={})
    a=evaluate(e)
    assert a['agents'][0]['evidence']['volume_h1_usd'] is None
    assert a['agents'][0]['evidence']['change_h1_pct'] is None
    assert a['execution_allowed'] is False

def test_fixed_provider_host_and_no_signer_imports():
    assert API_BASE=='https://api.dexscreener.com/token-pairs/v1/solana/'
    files=[ROOT/'solana_research_routes.py', ROOT/'research/agents.py',ROOT/'research/market_data.py']
    contents=' '.join(p.read_text() for p in files)
    assert 'send_raw_transaction' not in contents
    assert 'sign_transaction' not in contents
    assert 'jupiter_swap' not in contents

@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv('API_ACCESS_KEY','test_secret_only_no_real_keys')
    app=FastAPI()
    app.include_router(router)
    return TestClient(app)

def test_no_auth_rejected_before_network(client):
    r=client.get('/solana/research/'+MINT)
    assert r.status_code==401

def test_invalid_auth_rejected_before_network(client):
    r=client.get('/solana/research/'+MINT,headers={'X-API-Key':'bad'})
    assert r.status_code==401

def test_no_auth_config_produces_503(monkeypatch):
    monkeypatch.delenv('API_ACCESS_KEY',raising=False)
    app=FastAPI();app.include_router(router)
    r=TestClient(app).get('/solana/research/'+MINT)
    assert r.status_code==503

def test_api_returns_only_hold_with_mocked_realtime_provider(client,monkeypatch):
    async def fake_fetch(mint):
        assert mint==MINT
        return observation()
    monkeypatch.setattr(reader,'fetch',fake_fetch)
    r=client.get('/solana/research/'+MINT,headers={'X-API-Key':'test_secret_only_no_real_keys'})
    assert r.status_code==200
    assert r.json()['mode']=='READ_ONLY_RESEARCH'
    assert len(r.json()['agents'])==6
    assert r.json()['decision']=='HOLD'

def test_provider_unavailable_fail_closed(client,monkeypatch):
    async def fake_fetch(mint): raise MarketUnavailable('No valid pool')
    monkeypatch.setattr(reader,'fetch',fake_fetch)
    r=client.get('/solana/research/'+MINT,headers={'X-API-Key':'test_secret_only_no_real_keys'})
    assert r.status_code==503
    assert 'No valid pool' in r.json()['detail']


def test_malformed_timestamp_fails_closed():
    e=replace(observation(), observed_at="not-a-date")
    result=evaluate(e)
    assert result['decision']=='HOLD'
    assert all(x['severity']=='DATA_STALE' for x in result['agents'])

def test_market_provider_http_failure_returns_explicit_error(monkeypatch):
    import httpx
    from research import market_data
    async def failure(*args,**kwargs):
        raise httpx.ConnectError('Failed',request=httpx.Request('GET',API_BASE+MINT))
    class Stub:
        async def __aenter__(self):return self
        async def __aexit__(self,*args):pass
        get=failure
    monkeypatch.setattr(market_data.httpx,'AsyncClient',lambda **kwargs:Stub())
    async def run():
        with pytest.raises(MarketUnavailable,match='unreachable'):
            await SolanaMarketReader(min_interval_seconds=0).fetch(MINT)
    asyncio.run(run())

def test_market_provider_cache_prevents_duplicate_upstream_requests(monkeypatch):
    from research import market_data
    requests=[]
    class StubResponse:
        status_code=200
        def raise_for_status(self): pass
        def json(self):return [pair()]
    class Stub:
        async def __aenter__(self):return self
        async def __aexit__(self,*args):pass
        async def get(self,*args,**kwargs):
            requests.append(args[0])
            return StubResponse()
    monkeypatch.setattr(market_data.httpx,'AsyncClient',lambda **kwargs:Stub())
    async def run():
        reader=SolanaMarketReader(ttl_seconds=30,min_interval_seconds=0)
        first=await reader.fetch(MINT)
        second=await reader.fetch(MINT)
        assert first is second
    asyncio.run(run())
    assert requests==[API_BASE+MINT]
