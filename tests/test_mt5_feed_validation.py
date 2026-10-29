"""Read-only SDK-shape fixtures; no terminal, account or transaction is used.

Windows installs NumPy with the pinned official MT5 SDK and must exercise its
structured-rate shape. Portable non-MT5 installations also cover the contract
with dictionary records when NumPy is absent. Both representations run the same
price, chronology and diagnostic assertions; there is no skipped failure case.
"""
import asyncio
from collections import namedtuple
import importlib
import json
import sys
import threading
from types import SimpleNamespace

import httpx
import pytest

from vtcore import brokers
from vtcore.brokers import BrokerError, MT5Broker, finite, timestamp

try:
    import numpy as np
except ImportError:
    if sys.platform == 'win32':
        raise  # The supported native SDK build requires its NumPy dependency.
    np = None


NOW = 1793301600.25
SECRET = 'private-terminal-message-do-not-disclose'
Tick = namedtuple('Tick', 'time bid ask last volume time_msc flags volume_real')
RATE_FIELDS = ('time', 'open', 'high', 'low', 'close', 'tick_volume', 'spread', 'real_volume')


def rate_records():
    boundary = int(NOW // 300) * 300
    return [dict(zip(RATE_FIELDS, (boundary - offset, 1.1, 1.102, 1.099, 1.101, 51, 20, 0)))
            for offset in (900, 600, 300)]


def sdk_rates(records):
    if np is None:
        return [dict(row) for row in records]
    return np.array([tuple(row[name] for name in RATE_FIELDS) for row in records],
                    dtype=[('time', 'i8'), ('open', 'f8'), ('high', 'f8'),
                           ('low', 'f8'), ('close', 'f8'), ('tick_volume', 'u8'),
                           ('spread', 'i4'), ('real_volume', 'u8')])


class FeedTerminal:
    TIMEFRAME_M5 = 5

    def __init__(self):
        self.tick = Tick(int(NOW), 1.1, 1.1002, 0., 0, int(NOW * 1000), 6, 0.)
        self.rates = sdk_rates(rate_records())
        self.threads = []
        self.history_requests = []
        self.initializations = 0

    def record(self):
        self.threads.append(threading.get_ident())

    def initialize(self, **kwargs):
        self.record()
        assert kwargs['timeout'] == 10000
        self.initializations += 1
        return True

    def terminal_info(self):
        self.record()
        return SimpleNamespace(connected=True)

    def account_info(self):
        self.record()
        return SimpleNamespace(login=730019, server='HFM-fixture-only', currency='USD',
                               balance=1000., equity=1000., margin_free=1000.,
                               margin=0., profit=0.)

    def symbol_info(self, symbol):
        self.record()
        return SimpleNamespace(name=symbol)

    def symbol_select(self, symbol, enabled):
        self.record()
        assert symbol == 'EURUSD' and enabled is True
        return True

    def symbol_info_tick(self, symbol):
        self.record()
        return self.tick

    def copy_rates_from_pos(self, symbol, timeframe, start, count):
        self.record()
        self.history_requests.append((symbol, timeframe, start, count))
        return self.rates

    def last_error(self):
        self.record()
        return (1, SECRET)

    def shutdown(self):
        self.record()

    def order_send(self, *args, **kwargs):
        raise AssertionError('A read-only market test attempted financial execution')


@pytest.fixture
def terminal(monkeypatch):
    monkeypatch.setattr(brokers.time, 'time', lambda: NOW)
    return FeedTerminal()


@pytest.mark.asyncio
@pytest.mark.parametrize('tick,reason', [
    (SimpleNamespace(time=NOW, ask=1.1002), 'quote_shape_invalid'),
    (SimpleNamespace(bid=1.1, ask=1.1002), 'quote_shape_invalid'),
    (Tick(int(NOW), 1.1, 1.1002, 0., 0, SECRET, 6, 0.), 'number_invalid'),
])
async def test_malformed_tick_fields_produce_safe_specific_diagnostics(terminal, tick, reason):
    terminal.tick = tick
    broker = MT5Broker(module=terminal)
    try:
        with pytest.raises(BrokerError) as failure:
            await broker.quote('forex', 'EURUSD')
        status, public = failure.value.public()
        assert status == 503
        assert public['code'] == 'PROVIDER_DATA_INVALID'
        assert public['validation_reason'] == reason
        assert public['diagnostic_stage'] == 'quote_validation'
        assert SECRET not in json.dumps(public)
    finally:
        await broker.close()


@pytest.mark.asyncio
async def test_real_sdk_shaped_quote_and_closed_rates_retain_prices_and_timestamps(terminal):
    broker = MT5Broker(module=terminal)
    try:
        quote, candles = await asyncio.gather(broker.quote('forex', 'EURUSD'),
                                            broker.candles('forex', 'EURUSD', '5m', 100))
        assert quote['timestamp'] == NOW
        assert quote['bid'] == terminal.tick.bid and quote['ask'] == terminal.tick.ask
        assert quote['timestamp_verified'] is True
        assert quote['provider_symbol'] == 'EURUSD'
        assert [r['timestamp'] for r in candles] == [r['time'] for r in rate_records()]
        assert [r['close'] for r in candles] == [r['close'] for r in rate_records()]
        assert all(r['complete'] and r['source'] == 'metatrader5-terminal' for r in candles)
        assert terminal.history_requests == [('EURUSD', 5, 1, 100)]
        assert terminal.initializations == 1
        assert len(set(terminal.threads)) == 1
        assert terminal.threads[0] != threading.get_ident()
        if np is not None:
            assert isinstance(terminal.rates, np.ndarray)
            assert isinstance(terminal.rates[0]['time'], np.integer)
    finally:
        await broker.close()


@pytest.mark.asyncio
async def test_future_tick_and_rates_remain_rejected_with_comparable_clock_evidence(terminal):
    terminal.tick = terminal.tick._replace(time=int(NOW + 7200), time_msc=int((NOW + 7200) * 1000))
    records = rate_records()
    for row in records:
        row['time'] += 7200
    terminal.rates = sdk_rates(records)
    broker = MT5Broker(module=terminal)
    try:
        for operation, stage, expected in (
            (lambda: broker.quote('forex', 'EURUSD'), 'quote_validation', NOW + 7200),
            (lambda: broker.candles('forex', 'EURUSD', '5m'), 'candle_validation', records[0]['time']),
        ):
            with pytest.raises(BrokerError) as failed:
                await operation()
            status, public = failed.value.public()
            assert status == 503 and public['code'] == 'PROVIDER_DATA_INVALID'
            assert public['validation_reason'] == 'timestamp_in_future'
            assert public['validation_field'] == 'timestamp'
            assert public['diagnostic_stage'] == stage
            assert public['provider_timestamp'] == expected
            assert public['observed_at'] == NOW
            assert public['clock_skew_seconds'] == expected - NOW
            assert SECRET not in json.dumps(public) and '730019' not in json.dumps(public)
        assert terminal.initializations == 1
    finally:
        await broker.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('bid,ask,reason,field', [
    (0., 1.1002, 'number_invalid', 'bid'),
    (1.1, 0., 'number_invalid', 'ask'),
    (float('nan'), 1.1002, 'number_invalid', 'bid'),
    (1.1, float('inf'), 'number_invalid', 'ask'),
    (1.2, 1.1, 'quote_crossed', None),
])
async def test_invalid_quote_is_diagnosed_without_blocking_valid_history(terminal, bid, ask, reason, field):
    terminal.tick = terminal.tick._replace(bid=bid, ask=ask)
    broker = MT5Broker(module=terminal)
    try:
        with pytest.raises(BrokerError) as failed:
            await broker.quote('forex', 'EURUSD')
        public = failed.value.public()[1]
        assert public['validation_reason'] == reason
        assert public.get('validation_field') == field
        assert public['diagnostic_stage'] == 'quote_validation'
        assert len(await broker.candles('forex', 'EURUSD', '5m')) == 3
    finally:
        await broker.close()


@pytest.mark.asyncio
async def test_stale_quote_remains_price_stale_and_history_remains_available(terminal):
    terminal.tick = terminal.tick._replace(time=int(NOW - 60), time_msc=int((NOW - 60) * 1000))
    broker = MT5Broker(module=terminal)
    try:
        with pytest.raises(BrokerError) as failed:
            await broker.quote('forex', 'EURUSD')
        assert failed.value.code == 'PRICE_STALE'
        assert failed.value.public()[1]['diagnostic_stage'] == 'quote_validation'
        assert len(await broker.candles('forex', 'EURUSD', '5m')) == 3
    finally:
        await broker.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('failure,reason,field', [
    ('geometry', 'candle_geometry_invalid', 'candles'),
    ('duplicate', 'candle_order_invalid', 'timestamp'),
    ('reverse', 'candle_order_invalid', 'timestamp'),
    ('zero_close', 'number_invalid', 'close'),
    ('missing', 'candle_shape_invalid', 'candles'),
])
async def test_candle_validation_preserves_each_distinct_failure(terminal, failure, reason, field):
    records = rate_records()
    if failure == 'geometry':
        records[1]['low'] = 2.
    elif failure == 'duplicate':
        records[1]['time'] = records[0]['time']
    elif failure == 'reverse':
        records.reverse()
    elif failure == 'zero_close':
        records[1]['close'] = 0.
    elif failure == 'missing':
        records[1].pop('close')
    terminal.rates = records if failure == 'missing' else sdk_rates(records)
    broker = MT5Broker(module=terminal)
    try:
        with pytest.raises(BrokerError) as failed:
            await broker.candles('forex', 'EURUSD', '5m')
        public = failed.value.public()[1]
        assert public['code'] == 'PROVIDER_DATA_INVALID'
        assert public['validation_reason'] == reason and public['validation_field'] == field
        assert public['diagnostic_stage'] == 'candle_validation'
        assert (await broker.quote('forex', 'EURUSD'))['timestamp'] == NOW
    finally:
        await broker.close()


@pytest.mark.asyncio
async def test_unclosed_candle_is_excluded_without_adjusting_its_timestamp(terminal):
    records = rate_records()
    current = {**records[-1], 'time': int(NOW // 300) * 300, 'close': 1.1005}
    terminal.rates = sdk_rates(records + [current])
    broker = MT5Broker(module=terminal)
    try:
        candles = await broker.candles('forex', 'EURUSD', '5m')
        assert [r['timestamp'] for r in candles] == [r['time'] for r in records]
        assert all(r['timestamp'] + 300 <= NOW for r in candles)
        assert int(terminal.rates[-1]['time']) == current['time']
    finally:
        await broker.close()


def test_internal_text_and_unknown_diagnostic_fields_never_cross_public_boundary():
    error = BrokerError(SECRET, validation_reason=SECRET, validation_field=SECRET,
                        diagnostic_stage=SECRET, provider_timestamp=NOW, observed_at=NOW)
    public = error.public()[1]
    assert SECRET not in json.dumps(public)
    assert not {'validation_reason', 'validation_field', 'diagnostic_stage',
                'provider_timestamp', 'observed_at', 'clock_skew_seconds'} & public.keys()
    with pytest.raises(BrokerError) as failed:
        finite(SECRET, SECRET)
    assert SECRET not in json.dumps(failed.value.public()[1])


@pytest.mark.parametrize('unsafe', [True, -1, 0, float('nan'), float('inf'), 253402300800, SECRET])
def test_future_timestamp_diagnostics_do_not_publish_unsafe_epoch_values(unsafe):
    public = BrokerError(SECRET, validation_reason='timestamp_in_future',
                         provider_timestamp=unsafe, observed_at=NOW).public()[1]
    assert 'provider_timestamp' not in public and 'clock_skew_seconds' not in public
    assert SECRET not in json.dumps(public)
    json.dumps(public, allow_nan=False)


@pytest.mark.parametrize('value,reason', [
    ('2026-10-29T12:00:00', 'timestamp_timezone_missing'),
    (SECRET, 'timestamp_invalid'),
])
def test_invalid_timestamp_forms_remain_rejected_without_echo(value, reason):
    with pytest.raises(BrokerError) as failed:
        timestamp(value)
    public = failed.value.public()[1]
    assert public['validation_reason'] == reason
    assert public['validation_field'] == 'timestamp'
    assert SECRET not in json.dumps(public)


@pytest.mark.asyncio
async def test_authenticated_check_feed_reports_safe_cause_for_both_native_observations(terminal, tmp_path, monkeypatch):
    monkeypatch.setenv('VT_DATA_DIR', str(tmp_path / 'import-data'))
    monkeypatch.setenv('VT_ENABLE_LIVE_EXECUTION', 'false')
    application = importlib.import_module('final_app').create_app(tmp_path / 'api-data')
    terminal.tick = terminal.tick._replace(time_msc=int((NOW + 7200) * 1000))
    records = rate_records()
    for row in records:
        row['time'] += 7200
    terminal.rates = sdk_rates(records)
    broker = MT5Broker(module=terminal)
    application.state.runtime.broker = broker
    application.state.runtime.store.set('connected_provider', 'mt5')
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=application),
                                     base_url='http://127.0.0.1:8000') as client:
            endpoint = '/api/final/markets/forex/diagnostics?symbol=EURUSD&timeframe=5m'
            assert (await client.get(endpoint)).status_code == 401
            password = 'isolated-diagnostic-test-password'
            assert (await client.post('/api/final/auth/setup', json={'password': password})).status_code == 200
            login = await client.post('/api/final/auth/login', json={'password': password})
            headers = {'Authorization': 'Bearer ' + login.json()['token']}
            response = await client.get(endpoint, headers=headers)
            assert response.status_code == 200
            result = response.json()
            assert result['provider'] == 'mt5' and result['checked_at'] == NOW
            for kind, stage in (('quote', 'quote_validation'), ('candles', 'candle_validation')):
                assert result['checks'][kind]['ok'] is False
                error = result['checks'][kind]['error']
                assert error['validation_reason'] == 'timestamp_in_future'
                assert error['diagnostic_stage'] == stage
                assert error['clock_skew_seconds'] > 5
            assert all(secret not in response.text for secret in (SECRET, password, '730019', login.json()['token']))
            for kind in ('quote', 'candles'):
                failed = await client.get('/api/final/markets/forex/' + kind,
                                          params={'symbol': 'EURUSD', 'timeframe': '5m'}, headers=headers)
                assert failed.status_code == 503
                assert failed.json()['validation_reason'] == 'timestamp_in_future'
    finally:
        await broker.close()
