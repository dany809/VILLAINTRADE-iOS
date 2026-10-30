"""Read-only adapter/API regressions for the explicit HFM market-clock policy.

Native-shaped fixtures are not evidence of a verified terminal integration.
Every broker is closed, no order can be submitted, and all API state is isolated.
"""
from datetime import datetime, timezone
import importlib
import json
from types import SimpleNamespace

import httpx
import pytest

from vtcore import brokers
from vtcore.brokers import BrokerError, MT5Broker
from test_mt5_feed_validation import FeedTerminal, RATE_FIELDS, SECRET, Tick, np, sdk_rates


OBSERVED = 1793361097.178032
RAW_TICK = 1793368297.343


def epoch(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp()


def records(now, offset=0, *, include_open=False):
    boundary = int(now // 300) * 300
    ages = (900, 600, 300, 0) if include_open else (900, 600, 300)
    return [dict(zip(RATE_FIELDS, (boundary - age + offset, 1.1, 1.102, 1.099,
                                  1.101, 51, 20, 0))) for age in ages]


def terminal_at(monkeypatch, now=OBSERVED, offset=7200):
    monkeypatch.setattr(brokers.time, 'time', lambda: now)
    terminal = FeedTerminal()
    raw = now + offset
    terminal.tick = Tick(int(raw), 1.1, 1.1002, 0., 0, int(raw * 1000), 6, 0.)
    terminal.rates = sdk_rates(records(now, offset))
    return terminal


def assert_provenance(value, raw, offset, basis='hfm_server'):
    assert value['provider_timestamp_raw'] == raw
    assert value['timestamp'] == raw - offset
    assert value['timestamp_basis'] == basis
    assert value['timestamp_policy'] == ('hfm_server_calendar_v1' if basis == 'hfm_server' else 'utc_v1')
    assert value['timestamp_offset_seconds'] == offset
    assert value['source'] == 'metatrader5-terminal'


@pytest.mark.asyncio
async def test_actual_reported_tick_is_rejected_by_default_utc_policy(monkeypatch):
    terminal = terminal_at(monkeypatch)
    terminal.tick = terminal.tick._replace(time=int(RAW_TICK), time_msc=1793368297343)
    broker = MT5Broker(module=terminal)
    try:
        with pytest.raises(BrokerError) as failure:
            await broker.quote('forex', 'EURUSD')
        status, error = failure.value.public()
        assert status == 503 and error['validation_reason'] == 'timestamp_in_future'
        assert error['provider_timestamp'] == RAW_TICK
        assert error['observed_at'] == OBSERVED
        assert error['clock_skew_seconds'] == pytest.approx(7200.164968013763)
        assert error['provider_timestamp_raw'] == RAW_TICK
        assert error['timestamp_basis'] == 'utc' and error['timestamp_offset_seconds'] == 0
        assert SECRET not in json.dumps(error)
    finally:
        await broker.close()


@pytest.mark.asyncio
async def test_actual_reported_tick_under_explicit_hfm_policy_keeps_raw_evidence(monkeypatch):
    terminal = terminal_at(monkeypatch)
    terminal.tick = terminal.tick._replace(time=int(RAW_TICK), time_msc=1793368297343)
    broker = MT5Broker(module=terminal, market_timestamp_basis='hfm_server')
    try:
        quote = await broker.quote('forex', 'EURUSD')
        assert_provenance(quote, RAW_TICK, 7200)
        assert quote['timestamp'] == 1793361097.343
        assert quote['timestamp'] - quote['observed_at'] == pytest.approx(.16496801376342773)
        assert quote['bid'] == 1.1 and quote['ask'] == 1.1002
        assert quote['provider_symbol'] == 'EURUSD'
        assert quote['timestamp_verified'] is True
        assert quote['observation_state'] == 'provider_observation'
    finally:
        await broker.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('now,offset,basis', [
    (OBSERVED, 7200, 'hfm_server'),
    (epoch('2026-07-15T12:14:57.125Z'), 10800, 'hfm_server'),
    (OBSERVED, 0, 'utc'),
])
async def test_quote_and_closed_numpy_candles_keep_per_row_provenance(monkeypatch, now, offset, basis):
    terminal = terminal_at(monkeypatch, now, offset)
    raw_rows = records(now, offset, include_open=True)
    terminal.rates = sdk_rates(raw_rows)
    broker = MT5Broker(module=terminal, market_timestamp_basis=basis)
    try:
        quote = await broker.quote('forex', 'EURUSD')
        assert_provenance(quote, terminal.tick.time_msc / 1000, offset, basis)
        candles = await broker.candles('forex', 'EURUSD', '5m', 100)
        assert len(candles) == 3  # The supplied current, unclosed candle is excluded.
        for row, raw in zip(candles, raw_rows):
            assert_provenance(row, raw['time'], offset, basis)
            assert row['observed_at'] == now and row['complete'] is True
            assert row['timestamp'] + 300 <= now
            for field in ('open', 'high', 'low', 'close'):
                assert row[field] == raw[field]
            assert row['volume'] == raw['tick_volume']
        assert terminal.history_requests == [('EURUSD', 5, 1, 100)]
        assert terminal.initializations == 1
        if np is not None:
            assert isinstance(terminal.rates, np.ndarray)
            assert isinstance(terminal.rates[0]['time'], np.integer)
    finally:
        await broker.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('age,code,reason', [
    (16, 'PRICE_STALE', None),
    (-6, 'PROVIDER_DATA_INVALID', 'timestamp_in_future'),
])
async def test_normalization_does_not_relax_quote_freshness(monkeypatch, age, code, reason):
    terminal = terminal_at(monkeypatch)
    raw = OBSERVED - age + 7200
    terminal.tick = terminal.tick._replace(time=int(raw), time_msc=int(raw * 1000))
    broker = MT5Broker(module=terminal, market_timestamp_basis='hfm_server')
    try:
        with pytest.raises(BrokerError) as failure:
            await broker.quote('forex', 'EURUSD')
        error = failure.value.public()[1]
        assert error['code'] == code and error.get('validation_reason') == reason
        assert error['timestamp_basis'] == 'hfm_server'
        assert error['provider_timestamp_raw'] == terminal.tick.time_msc / 1000
        if reason:
            assert error['provider_timestamp'] == terminal.tick.time_msc / 1000 - 7200
            assert error['clock_skew_seconds'] > 5
    finally:
        await broker.close()


@pytest.mark.asyncio
async def test_future_candle_error_identifies_first_failing_raw_row(monkeypatch):
    terminal = terminal_at(monkeypatch)
    raw_rows = records(OBSERVED, 7200)
    boundary = int(OBSERVED // 300) * 300
    for index, row in enumerate(raw_rows):
        row['time'] = boundary + (index + 1) * 300 + 7200
    terminal.rates = sdk_rates(raw_rows)
    broker = MT5Broker(module=terminal, market_timestamp_basis='hfm_server')
    try:
        with pytest.raises(BrokerError) as failure:
            await broker.candles('forex', 'EURUSD', '5m')
        error = failure.value.public()[1]
        assert error['validation_reason'] == 'timestamp_in_future'
        assert error['diagnostic_stage'] == 'candle_validation'
        assert error['provider_timestamp'] == raw_rows[0]['time'] - 7200
        assert error['provider_timestamp_raw'] == raw_rows[0]['time']
        assert error['provider_timestamp_raw'] != raw_rows[-1]['time']
        assert error['observed_at'] == OBSERVED
    finally:
        await broker.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('fields,reason,field', [
    ({'bid': 0.}, 'number_invalid', 'bid'),
    ({'bid': float('nan')}, 'number_invalid', 'bid'),
    ({'ask': float('inf')}, 'number_invalid', 'ask'),
    ({'bid': 1.2}, 'quote_crossed', None),
    ({'time_msc': SECRET}, 'number_invalid', 'timestamp'),
    ({'time_msc': float('inf')}, 'number_invalid', 'timestamp'),
    ({'time_msc': 0, 'time': SECRET}, 'timestamp_invalid', 'timestamp'),
])
async def test_explicit_hfm_clock_does_not_accept_invalid_native_quote(monkeypatch, fields, reason, field):
    terminal = terminal_at(monkeypatch)
    terminal.tick = terminal.tick._replace(**fields)
    broker = MT5Broker(module=terminal, market_timestamp_basis='hfm_server')
    try:
        with pytest.raises(BrokerError) as failure:
            await broker.quote('forex', 'EURUSD')
        error = failure.value.public()[1]
        assert error['validation_reason'] == reason
        assert error.get('validation_field') == field
        assert error['diagnostic_stage'] == 'quote_validation'
        assert SECRET not in json.dumps(error)
        assert len(await broker.candles('forex', 'EURUSD', '5m')) == 3
    finally:
        await broker.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('field,value,reason', [
    ('high', 1.0, 'candle_geometry_invalid'),
    ('low', 1.2, 'candle_geometry_invalid'),
    ('open', float('nan'), 'number_invalid'),
    ('close', 0., 'number_invalid'),
])
async def test_explicit_hfm_clock_preserves_ohlc_validation(monkeypatch, field, value, reason):
    terminal = terminal_at(monkeypatch)
    raw_rows = records(OBSERVED, 7200)
    raw_rows[1][field] = value
    terminal.rates = sdk_rates(raw_rows)
    broker = MT5Broker(module=terminal, market_timestamp_basis='hfm_server')
    try:
        with pytest.raises(BrokerError) as failure:
            await broker.candles('forex', 'EURUSD', '5m')
        error = failure.value.public()[1]
        assert error['validation_reason'] == reason
        assert error['diagnostic_stage'] == 'candle_validation'
        assert (await broker.quote('forex', 'EURUSD'))['bid'] == 1.1
    finally:
        await broker.close()


@pytest.mark.parametrize('basis', [None, True, '', 'auto', 'UTC', SECRET, {'offset': 7200}])
def test_unknown_policy_fails_before_any_native_initialization(basis):
    terminal = FeedTerminal()
    with pytest.raises(BrokerError) as failure:
        MT5Broker(module=terminal, market_timestamp_basis=basis)
    status, error = failure.value.public()
    assert status == 422 and error['code'] == 'MT5_CLOCK_POLICY_INVALID'
    assert error['retryable'] is False
    assert terminal.initializations == 0 and terminal.threads == []
    assert SECRET not in json.dumps(error)


@pytest.mark.asyncio
@pytest.mark.parametrize('date', ['2026-03-29T12:00:01Z', '2026-10-25T12:00:01Z'])
@pytest.mark.parametrize('operation', ['quote', 'candles'])
async def test_hfm_dst_transition_date_is_rejected_without_guessing(monkeypatch, date, operation):
    terminal = terminal_at(monkeypatch, epoch(date), 7200)
    broker = MT5Broker(module=terminal, market_timestamp_basis='hfm_server')
    try:
        with pytest.raises(BrokerError) as failure:
            if operation == 'quote':
                await broker.quote('forex', 'EURUSD')
            else:
                await broker.candles('forex', 'EURUSD', '5m')
        error = failure.value.public()[1]
        assert error['validation_reason'] == 'hfm_transition_day_unverified'
        assert error['timestamp_basis'] == 'hfm_server'
        assert error['timestamp_policy'] == 'hfm_server_calendar_v1'
        assert 'timestamp_offset_seconds' not in error
        assert 'provider_timestamp' not in error
    finally:
        await broker.close()


@pytest.mark.asyncio
async def test_account_receipt_and_deal_history_queries_remain_unshifted_utc(monkeypatch):
    terminal = terminal_at(monkeypatch)
    queried = []
    deal_time = OBSERVED - 60

    def history_deals_get(start, end):
        terminal.record()
        queried.append((start, end))
        return [SimpleNamespace(type=2, time=deal_time, time_msc=0, ticket=17,
                                order=0, comment='fixture deposit', profit=100.)]

    class FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls.fromtimestamp(OBSERVED, tz)

    terminal.history_deals_get = history_deals_get
    monkeypatch.setattr(brokers, 'datetime', FrozenDatetime)
    broker = MT5Broker(module=terminal, market_timestamp_basis='hfm_server')
    try:
        account = await broker.account()
        assert account['timestamp'] == OBSERVED
        assert account['balance'] == 1000. and account['equity'] == 1000.
        assert account['available_margin'] == 1000.
        assert not any(key.startswith('timestamp_') for key in account)
        history = await broker.history()
        assert len(history) == 1 and history[0]['timestamp'] == deal_time
        assert history[0]['event_type'] == 'account_adjustment'
        assert history[0]['pnl_excluded'] is True
        assert history[0]['history_window_start'] == OBSERVED - 30 * 86400
        assert history[0]['history_window_end'] == OBSERVED
        assert queried == [(FrozenDatetime.fromtimestamp(OBSERVED - 30 * 86400, timezone.utc),
                            FrozenDatetime.fromtimestamp(OBSERVED, timezone.utc))]
        assert all(value.tzinfo is timezone.utc for value in queried[0])
        assert 'provider_timestamp_raw' not in history[0]
    finally:
        await broker.close()


@pytest.mark.parametrize('raw,offset,policy', [
    (SECRET, SECRET, SECRET),
    (float('nan'), True, 'utc_v1'),
    (float('inf'), 3600, {}),
    (True, 7200.0, None),
])
def test_public_clock_context_rejects_unsafe_values_and_arbitrary_keys(raw, offset, policy):
    error = BrokerError(SECRET, validation_reason='timestamp_in_future',
                        validation_field='timestamp', provider_timestamp=OBSERVED + 6,
                        observed_at=OBSERVED)
    error.clock_context = {'timestamp_basis': 'hfm_server', 'timestamp_policy': policy,
                           'provider_timestamp_raw': raw, 'timestamp_offset_seconds': offset,
                           'account_id': '730019', 'password': SECRET, 'sdk_row': {'secret': SECRET}}
    public = error.public()[1]
    assert public['timestamp_basis'] == 'hfm_server'
    assert 'timestamp_policy' not in public
    assert 'timestamp_offset_seconds' not in public
    assert 'provider_timestamp_raw' not in public
    assert not ({'account_id', 'password', 'sdk_row'} & set(public))
    assert SECRET not in json.dumps(public) and '730019' not in json.dumps(public)


@pytest.mark.asyncio
async def test_authenticated_api_returns_attributed_normalized_read_only_observations(monkeypatch, tmp_path):
    terminal = terminal_at(monkeypatch)
    monkeypatch.setenv('VT_DATA_DIR', str(tmp_path / 'import-data'))
    monkeypatch.setenv('VT_ENABLE_LIVE_EXECUTION', 'false')
    application = importlib.import_module('final_app').create_app(tmp_path / 'api-data')
    broker = MT5Broker(module=terminal, market_timestamp_basis='hfm_server')
    application.state.runtime.broker = broker
    application.state.runtime.store.set('connected_provider', 'mt5')
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=application),
                                     base_url='http://127.0.0.1:8000') as client:
            endpoint = '/api/final/markets/forex/'
            params = {'symbol': 'EURUSD', 'timeframe': '5m'}
            assert (await client.get(endpoint + 'quote', params=params)).status_code == 401
            password = 'isolated-market-clock-test-password'
            assert (await client.post('/api/final/auth/setup', json={'password': password})).status_code == 200
            login = await client.post('/api/final/auth/login', json={'password': password})
            headers = {'Authorization': 'Bearer ' + login.json()['token']}
            quote = await client.get(endpoint + 'quote', params=params, headers=headers)
            assert quote.status_code == 200
            assert_provenance(quote.json(), terminal.tick.time_msc / 1000, 7200)
            candles = await client.get(endpoint + 'candles', params=params, headers=headers)
            assert candles.status_code == 200
            assert candles.json()['source'] == 'metatrader5-terminal'
            for row, raw in zip(candles.json()['candles'], records(OBSERVED, 7200)):
                assert_provenance(row, raw['time'], 7200)
            checked = await client.get(endpoint + 'diagnostics', params=params, headers=headers)
            assert checked.status_code == 200
            result = checked.json()
            assert result['provider'] == 'mt5' and result['checked_at'] == OBSERVED
            assert result['checks']['quote']['ok'] is True
            assert result['checks']['candles']['ok'] is True
            assert result['checks']['candles']['count'] == 3
            assert all(secret not in checked.text for secret in (SECRET, password, '730019', login.json()['token']))
            assert application.state.runtime.store.get('connected_provider') == 'mt5'
    finally:
        await broker.close()
