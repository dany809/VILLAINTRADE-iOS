"""Stage 11 workbench safety regression + actual API lifecycle tests (offline)."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
import importlib
import os
import re

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import solana_workbench as wb
from research.agents import evaluate
from research.market_data import Evidence
from research.monitor import WatchMonitor, WatchStore

MINT='So11111111111111111111111111111111111111112'

@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv('API_ACCESS_KEY','L'*48)
    store=wb.WorkbenchStore(tmp_path/'preferences.db')
    monitor=WatchMonitor(WatchStore(tmp_path/'observations.db'), fake_fetch, interval_seconds=60)
    monkeypatch.setattr(wb,'get_monitor',lambda:monitor)
    app=FastAPI()
    app.dependency_overrides[wb.get_store]=lambda:store
    app.include_router(wb.router)
    with TestClient(app) as client:
        yield client, store, monitor

async def fake_fetch(mint):
    now=datetime.now(timezone.utc)
    return Evidence(mint=mint, pair=MINT, dex='test-source',
        observed_at=now.isoformat(), source_url='https://public.example.invalid/source',
        price_usd=Decimal('0.01'), liquidity_usd=Decimal('40000'),
        volume_h24_usd=Decimal('9000'), volume_h1_usd=Decimal('100'),
        change_h1_pct=Decimal('40'), change_h24_pct=Decimal('60'),
        buys_h1=15, sells_h1=10,
        pair_created_ms=int((now-timedelta(hours=3)).timestamp()*1000))


def auth(): return {'X-API-Key':'L'*48}


def test_authenticated_state_and_separate_watch_monitor(setup):
    c, store, monitor=setup
    assert c.get('/solana/workbench/state').status_code==401
    assert c.get('/solana/workbench/state', headers={'X-API-Key':'wrong'}).status_code==401
    response=c.get('/solana/workbench/state',headers=auth())
    assert response.status_code==200
    data=response.json()
    assert len(data['agents'])==6
    assert data['live_trading_enabled'] is False
    assert data['live_toggle_available'] is False
    assert data['order_submission_supported'] is False
    assert data['wallet_signing_supported'] is False
    assert data['auto_monitor_enabled'] is False
    assert set(a['name'] for a in data['agents'])=={'Alpha','Bravo','Charlie','Delta','Echo','Foxtrot'}
    assert 'private_key' not in response.text.lower()


def test_preferences_persist_and_are_never_orders(setup):
    c, store, monitor=setup
    res=c.post('/solana/workbench/agents/Alpha/reference',headers=auth(),json={'reference_usd':'4.25'})
    assert res.status_code==200
    assert res.json()['execution_allowed'] is False
    assert res.json()['trade_submitted'] is False
    assert wb.WorkbenchStore(store.db_path).get_all()[0]['reference_usd']=='4.25'
    for x in ('0','-1','1000.01','1.234','Infinity','NaN'):
        assert c.post('/solana/workbench/agents/Alpha/reference',headers=auth(),json={'reference_usd':x}).status_code==422
    assert c.post('/solana/workbench/agents/BAD/reference',headers=auth(),json={'reference_usd':'2'}).status_code==404
    assert c.post('/solana/workbench/agents/Alpha/reference',headers=auth(),json={'reference_usd':'2','wallet_secret':'x'}).status_code==422


def test_auto_scan_switch_only_changes_monitor_not_trade(setup):
    c, store, monitor=setup
    assert c.post('/solana/workbench/automation',headers=auth(),json={'enabled':True}).status_code==422
    monitor.store.add(MINT)
    start=c.post('/solana/workbench/automation',headers=auth(),json={'enabled':True})
    assert start.status_code==200
    assert start.json()['auto_monitor_enabled'] is True
    assert start.json()['execution_allowed'] is False
    state=c.get('/solana/workbench/state',headers=auth()).json()
    assert state['auto_monitor_enabled'] is True
    assert state['live_trading_enabled'] is False
    stop=c.post('/solana/workbench/automation',headers=auth(),json={'enabled':False})
    assert stop.status_code==200
    assert stop.json()['auto_monitor_enabled'] is False
    assert c.post('/solana/workbench/automation',headers=auth(),json={'enabled':True,'private_key':'dummy'}).status_code==422


def test_radar_flags_real_journal_and_does_not_suggest_buy(setup):
    c, store, monitor=setup
    evidence=__import__('asyncio').run(fake_fetch(MINT))
    report=evaluate(evidence)
    monitor.store.record(MINT,payload=report)
    res=c.get('/solana/workbench/state',headers=auth()).json()
    assert len(res['observations'])==1
    obs=res['observations'][0]
    assert obs['action']=='HOLD'
    assert obs['execution_allowed'] is False
    assert 'YOUNG_PAIR_PROVIDER_REPORTED_UNVERIFIED' in obs['flags']
    assert 'LOW_OBSERVED_LIQUIDITY' in obs['flags']
    assert 'LARGE_OBSERVED_HOURLY_MOVE' in obs['flags']
    assert 'TOKEN_AUTHORITIES_UNVERIFIED' in obs['flags']
    assert 'LAST_MARKET_TICK_UNVERIFIED' in obs['flags']


def test_unavailable_source_never_forges_alert(setup):
    c,store,monitor=setup
    monitor.store.record(MINT,reason='Market unavailable')
    obs=c.get('/solana/workbench/state',headers=auth()).json()['observations'][0]
    assert obs['flags']==['SOURCE_UNAVAILABLE']


def test_missing_auth_configuration_fails_closed(setup,monkeypatch):
    c,_,monitor=setup
    monkeypatch.delenv('API_ACCESS_KEY')
    assert c.get('/solana/workbench/state').status_code==503
    assert c.post('/solana/workbench/automation',json={'enabled':True}).status_code==503


def test_no_unrestricted_phantom_or_trade_code_in_stage11():
    root=Path(__file__).resolve().parents[1]
    backend=(root/'solana_workbench.py').read_text()
    js=(root/'assets'/'solana_workbench.js').read_text()
    main=(root/'main.py').read_text()
    for value in ('sendRawTransaction', 'signAndSendTransaction', 'TRADING_PRIVATE_KEY', '/swap/execute',
                  'JupiterClient', 'WalletAdapter', 'Account.from_key'):
        assert value not in backend and value not in js
    assert 'TRADING_ENABLED=false' in (root/'.env.example').read_text()
    assert 'app.include_router(solana_workbench_router)' in main
    assert (root/'public'/'assets'/'solana_workbench.js').read_bytes()==(root/'assets'/'solana_workbench.js').read_bytes()
    assert (root/'public'/'index.html').read_bytes()==(root/'index.html').read_bytes()
    assert 'id="wb-start"' in (root/'index.html').read_text()
    assert 'AUTO RESEARCH · OFF' in (root/'index.html').read_text()
