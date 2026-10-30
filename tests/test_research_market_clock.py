"""Clock provenance in historical research; all candles/accounts are fixtures."""
import copy
import importlib

import httpx
import pytest

from vtcore.mt5_time import MT5MarketClock, MT5TimeError, market_timestamp_provenance
from vtcore.runtime import _research_summary


def candles(basis='hfm_server', count=400):
    clock = MT5MarketClock(basis)
    start = 1793318400.0  # 2026-10-30 UTC; no unverified transition date.
    offset = 7200 if basis == 'hfm_server' else 0
    return [{'timestamp': start+i*300, 'open': 100., 'high': 100.2,
             'low': 99.8, 'close': 100., 'volume': 10.,
             'source': 'metatrader5-terminal',
             **clock.metadata(start+i*300+offset, start+i*300)}
            for i in range(count)]


def test_provenance_hash_is_repeatable_and_does_not_mutate_candles():
    rows = candles()
    original = copy.deepcopy(rows)
    evidence = market_timestamp_provenance(rows)
    assert rows == original
    assert evidence == market_timestamp_provenance(copy.deepcopy(rows))
    assert evidence['timestamp_basis'] == 'hfm_server'
    assert evidence['timestamp_policy'] == 'hfm_server_calendar_v1'
    assert evidence['offsets_seconds'] == [7200]
    assert evidence['observations'] == 400
    assert len(evidence['raw_timestamp_provenance_sha256']) == 64
    assert 'not independently verified' in evidence['validation']
    # Same normalized times under another interpretation retain distinct proof.
    assert evidence['raw_timestamp_provenance_sha256'] != market_timestamp_provenance(candles('utc'))['raw_timestamp_provenance_sha256']
    assert evidence['raw_timestamp_provenance_sha256'] != market_timestamp_provenance(rows[::-1])['raw_timestamp_provenance_sha256']


def test_legacy_rows_do_not_invent_original_provider_time_evidence():
    rows = [{'timestamp': 1700000100, 'open': 1, 'high': 2, 'low': 1, 'close': 2, 'volume': 1}]
    assert market_timestamp_provenance(rows) is None
    assert market_timestamp_provenance([]) is None
    old_report = {'dataset_sha256': 'legacy-fixture', 'source': 'metatrader5-terminal'}
    assert 'timestamp_provenance' not in _research_summary(old_report)


@pytest.mark.parametrize('change', [
    {'timestamp_policy': 'invented'}, {'timestamp_basis': 'auto'},
    {'timestamp_offset_seconds': 0}, {'timestamp_offset_seconds': True},
    {'provider_timestamp_raw': 1793318400.}, {'timestamp': None},
])
def test_inconsistent_row_is_rejected(change):
    rows = candles(count=2)
    rows[-1].update(change)
    with pytest.raises(MT5TimeError):
        market_timestamp_provenance(rows)


def test_partial_or_mixed_policy_datasets_are_rejected():
    rows = candles(count=2)
    rows[-1] = candles('utc', count=2)[-1]
    with pytest.raises(MT5TimeError, match='timestamp_normalization_mismatch'):
        market_timestamp_provenance(rows)
    rows = candles(count=2)
    rows[-1].pop('provider_timestamp_raw')
    with pytest.raises(MT5TimeError, match='timestamp_normalization_mismatch'):
        market_timestamp_provenance(rows)


def test_one_policy_can_describe_both_seasonal_offsets():
    rows = candles(count=1)
    summer_utc = 1781524800.
    rows.append({'timestamp': summer_utc, **MT5MarketClock('hfm_server').metadata(summer_utc+10800, summer_utc)})
    assert market_timestamp_provenance(rows)['offsets_seconds'] == [7200, 10800]


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv('VT_DATA_DIR', str(tmp_path/'module-data'))
    module = importlib.import_module('final_app')
    return module.create_app(tmp_path/'research-test')


@pytest.mark.asyncio
async def test_route_persists_new_provenance_and_preserves_old_research(app, monkeypatch):
    from vtcore.backtest import backtest
    from vtcore.runtime import Runtime

    runtime = app.state.runtime
    password = 'research-clock-fixture-password-2026'
    runtime.security.setup(password)
    token = runtime.security.login(password)['token']
    rows = candles()

    class Feed:
        async def candles(self, *args, **kwargs):
            return rows

    monkeypatch.setattr(runtime, 'market_service', lambda: Feed())
    old_report = {'dataset_sha256': 'old-report-fixture', 'source': 'legacy',
                  'training': {'statistics': {'completed_trades': 3}}}
    runtime.store.set('backtest:gold:LEGACY', old_report)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1:8000') as client:
        response = await client.post('/api/final/research/backtest',
                                     headers={'Authorization': 'Bearer '+token},
                                     json={'market': 'forex', 'symbol': 'EURUSD', 'timeframe': '5m', 'count': 400})
    assert response.status_code == 200, response.text
    report = response.json()
    direct = backtest(rows, {'strategy': {'market': 'forex'}, 'higher_factor': 12, 'lower_interval_seconds': 300})
    assert report['dataset_sha256'] == direct['dataset_sha256']
    assert report['training'] == direct['training']
    assert report['out_of_sample'] == direct['out_of_sample']
    evidence = report['timestamp_provenance']
    assert evidence == market_timestamp_provenance(rows)
    assert _research_summary(report)['timestamp_provenance'] == evidence
    restored = Runtime(runtime.data_dir)
    assert restored.store.get('backtest:forex:EURUSD')['timestamp_provenance'] == evidence
    assert restored.store.memories('forex', 'EURUSD', 1)[0]['report']['historical_backtest']['timestamp_provenance'] == evidence
    assert restored.store.get('backtest:gold:LEGACY') == old_report
    assert not report['edge_established'] and not report['live_execution']


@pytest.mark.asyncio
async def test_route_rejects_mixed_provenance_without_overwriting_existing_research(app, monkeypatch):
    runtime = app.state.runtime
    password = 'research-clock-fixture-password-2026'
    runtime.security.setup(password)
    token = runtime.security.login(password)['token']
    rows = candles()
    rows[-1] = candles('utc')[-1]

    class Feed:
        async def candles(self, *args, **kwargs):
            return rows

    monkeypatch.setattr(runtime, 'market_service', lambda: Feed())
    old = {'dataset_sha256': 'preserved-fixture', 'source': 'legacy'}
    runtime.store.set('backtest:forex:EURUSD', old)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1:8000') as client:
        response = await client.post('/api/final/research/backtest',
                                     headers={'Authorization': 'Bearer '+token},
                                     json={'market': 'forex', 'symbol': 'EURUSD', 'timeframe': '5m', 'count': 400})
    assert response.status_code == 503
    assert response.json()['validation_reason'] == 'timestamp_normalization_mismatch'
    assert runtime.store.get('backtest:forex:EURUSD') == old
    assert not runtime.store.memories('forex', 'EURUSD', 1)
