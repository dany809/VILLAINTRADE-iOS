"""Real application contracts with isolated accounts, candles and provider doubles."""
import asyncio
import copy
import time

import pytest

from test_ecosystem_api import app, client, auth, command
from test_final_strategy import complete_setup
from test_paper_product_integrity import ledger, observed, signal, votes
from test_research_market_clock import candles
from vtcore.paper import PaperError
from vtcore.runtime import Runtime
from vtcore.strategy import analyze_strategy, configuration


@pytest.mark.parametrize('side', ['buy', 'sell'])
def test_stock_rules_reach_real_strategy_without_bypassing_sessions(side):
    high, low = complete_setup(side)
    result = analyze_strategy(high, low, {'market': 'stocks'})
    assert result['valid'] and result['side'] == side
    assert result['execution_authorized'] is False
    for row in high + low:
        row['timestamp'] += 5 * 86400  # Saturday: do not claim an exchange is open.
    closed = analyze_strategy(high, low, {'market': 'stocks'})
    assert not closed['valid']
    assert any(c['step'] == 2 and not c['passed'] for c in closed['checks'])


@pytest.mark.asyncio
async def test_stock_monitor_contracts_and_mobile_subject_are_shared(client, app, monkeypatch):
    runtime = app.state.runtime
    watched, discussions = [], []
    async def start(watch=None):
        watched.append(watch)
        return {'monitoring': True}
    monkeypatch.setattr(runtime, 'start', start)
    monkeypatch.setattr(runtime, 'request_discussion', lambda message, agent=None, subject=None: discussions.append((message, agent, subject)) or True)
    async with client:
        headers = await auth(client)
        watch = {'market': 'stocks', 'symbol': '#Intel', 'timeframe': '15m'}
        assert (await client.post('/api/final/agents/start', headers=headers, json=watch)).status_code == 200
        assert (await command(client, headers, 'agents.start', watch)).status_code == 200
        assert watched == [watch, watch]
        assert (await command(client, headers, 'warroom.message', {'message': 'Review this exact subject', 'agent': 'Bravo', 'market': 'stocks', 'symbol': '#Intel'})).status_code == 200
        assert discussions == [('Review this exact subject', 'Bravo', {'market': 'stocks', 'symbol': '#Intel'})]
        bad = await command(client, headers, 'warroom.message', {'message': 'Incomplete subject', 'market': 'stocks'})
        assert bad.status_code == 422 and len(discussions) == 1
        runtime.store.set('desk:stocks', {'symbol': '#Intel', 'strategy': {'valid': False}})
        assert runtime.state()['markets']['stocks']['symbol'] == '#Intel'


@pytest.mark.asyncio
async def test_saved_backtests_keep_context_risk_and_legacy_history(client, app, monkeypatch):
    runtime = app.state.runtime
    original = {'dataset_sha256': 'legacy-evidence', 'source': 'old-fixture', 'bars': 400}
    runtime.store.set('backtest:stocks:#Intel', original)
    class Feed:
        async def candles(self, *args, **kwargs):
            return candles('utc')
    monkeypatch.setattr(runtime, 'market_service', lambda: Feed())
    async with client:
        query = '/api/final/research/backtest?market=stocks&symbol=%23Intel&timeframe=5m'
        assert (await client.get(query)).status_code == 401
        h = await auth(client)
        before = (await client.get(query, headers=h)).json()
        assert before['status'] == 'legacy_unverified_timeframe' and before['report'] == original
        r = await client.post('/api/final/research/backtest', headers=h, json={'market': 'stocks', 'symbol': '#Intel', 'timeframe': '5m', 'count': 400, 'config': {'risk_fraction': .01}})
        assert r.status_code == 200, r.text
        report = r.json()
        assert report['configuration']['risk_fraction'] == .01
        assert report['strategy_configuration']['risk_fraction'] == .01
        assert report['timeframe'] == '5m' and report['market'] == 'stocks'
        assert not report['live_execution'] and not report['edge_established']
        assert (await client.get(query, headers=h)).json()['report'] == report
        assert (await client.get(query.replace('timeframe=5m', 'timeframe=15m'), headers=h)).json()['status'] == 'not_found'
        assert runtime.store.get('backtest:stocks:#Intel:legacy') == original
        restored = Runtime(runtime.data_dir)
        assert restored.store.get('backtest:stocks:#Intel:5m') == report


def test_paper_account_scope_cannot_migrate_during_submit_or_mark(tmp_path):
    engine = ledger(tmp_path)
    first = observed(paper_feed_scope='a' * 64)
    order = engine.prepare(signal(), first, 'crypto', 'FIXTURE')
    with pytest.raises(PaperError, match='ownership'):
        engine.submit(order, votes(), observed(paper_feed_scope='b' * 64))
    assert engine.state()['positions'] == []
    engine.submit(order, votes(), observed(paper_feed_scope='a' * 64))
    before = copy.deepcopy(engine.state()['positions'])
    with pytest.raises(PaperError, match='ownership'):
        engine.mark('crypto', 'FIXTURE', observed(116, paper_feed_scope='b' * 64))
    assert engine.state()['positions'] == before
    engine.mark('crypto', 'FIXTURE', observed(116, paper_feed_scope='a' * 64))
    assert not engine.state()['positions'] and len(engine.state()['history']) == 1


def test_legacy_paper_ownership_is_not_invented(tmp_path):
    engine = ledger(tmp_path)
    order = engine.prepare(signal(), observed(), 'crypto', 'FIXTURE')
    engine.submit(order, votes(), observed())
    before = copy.deepcopy(engine.state()['positions'])
    with pytest.raises(PaperError, match='legacy'):
        engine.mark('crypto', 'FIXTURE', observed(116, paper_feed_scope='a' * 64))
    assert engine.state()['positions'] == before


@pytest.mark.asyncio
async def test_strategy_edit_during_council_blocks_obsolete_paper_entry(tmp_path, monkeypatch):
    runtime = Runtime(tmp_path)
    runtime.paper.configure({'enabled': True})
    cfg = configuration({'market': 'crypto', 'higher_interval_seconds': 3600, 'lower_interval_seconds': 300})
    async def analyze(context):
        runtime.store.set('strategy', {'min_sweep_atr': .2})
        return votes()
    monkeypatch.setattr(runtime.network, 'analyze', analyze)
    with pytest.raises(PaperError, match='configuration changed'):
        await runtime.paper_scan({'market': 'crypto', 'symbol': 'FIXTURE', 'timeframe': '5m'},
                                 observed(paper_feed_scope='public-market-data'), signal(), None, cfg)
    assert runtime.paper.state()['positions'] == []


@pytest.mark.asyncio
async def test_replacement_account_quote_is_not_relabelled_as_original(tmp_path, monkeypatch):
    runtime = Runtime(tmp_path)
    runtime.broker = object()
    runtime.store.set('account', {'source': 'FIXTURE', 'account_id': 'private-A', 'currency': 'USD'})
    class Feed:
        async def quote(self, market, symbol):
            runtime.store.set('account', {'source': 'FIXTURE', 'account_id': 'private-B', 'currency': 'USD'})
            return observed()
    monkeypatch.setattr(runtime, 'market_service', lambda: Feed())
    with pytest.raises(PaperError, match='account changed'):
        await runtime.paper_quote('stocks', '#Intel')

