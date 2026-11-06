"""Read-only native-shaped availability fixtures, not owner terminal evidence."""
import asyncio
import json
import threading
from types import SimpleNamespace

import pytest

from vtcore import brokers
from vtcore.brokers import BrokerError, MT5Broker
from test_mt5_feed_validation import FeedTerminal, Tick, SECRET


NOW = 1793956559.902285


def tick(age=0):
    raw = NOW-age+7200
    return Tick(int(raw), 10., 10.01, 0., 0, int(raw*1000), 6, 0.)


ZERO = Tick(0, 0., 0., 0., 0, 0, 0, 0.)


class Terminal(FeedTerminal):
    def __init__(self, values, sdk_code=-4):
        super().__init__()
        self.values, self.reads, self.selected = values, [], []
        self.sdk_code = sdk_code

    def symbol_select(self, symbol, enabled):
        self.record()
        assert enabled is True
        self.selected.append(symbol)
        return True

    def symbol_info_tick(self, symbol):
        self.record()
        self.reads.append(symbol)
        return self.values[min(len(self.reads)-1, len(self.values)-1)]

    def last_error(self):
        self.record()
        return self.sdk_code, SECRET


@pytest.fixture(autouse=True)
def fixed_observation_clock(monkeypatch):
    monkeypatch.setattr(brokers.time, 'time', lambda: NOW)


@pytest.mark.asyncio
@pytest.mark.parametrize('market,symbol', [('crypto', '#ALGOUSDr'), ('stocks', '#AIB')])
async def test_first_empty_ticks_then_real_tick_retains_one_explicit_interpretation(market, symbol):
    terminal = Terminal([ZERO, ZERO, tick()])
    broker = MT5Broker(module=terminal, market_timestamp_basis='hfm_server_eu')
    try:
        result = await broker.quote(market, symbol)
        assert terminal.reads == [symbol]*3 and terminal.selected == [symbol]
        assert terminal.initializations == 1 and len(set(terminal.threads)) == 1
        assert terminal.threads[0] != threading.get_ident()
        assert result['timestamp'] == pytest.approx(NOW, abs=.001)
        assert result['provider_timestamp_raw'] == tick().time_msc/1000
        assert result['timestamp_offset_seconds'] == 7200
        assert result['timestamp_policy'] == 'hfm_server_eu_legacy_v1'
        assert result['bid'] == 10 and result['ask'] == 10.01
        assert result['timestamp_verified'] is True
        assert terminal.history_requests == []
    finally:
        await broker.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('empty', [ZERO, None])
@pytest.mark.parametrize('method', ['quote', 'quote_snapshot'])
async def test_persistent_missing_events_are_unavailable_not_clock_corrections(empty, method):
    terminal = Terminal([empty])
    broker = MT5Broker(module=terminal, market_timestamp_basis='hfm_server_eu')
    try:
        with pytest.raises(BrokerError) as failed:
            await getattr(broker, method)('stocks', '#AIB')
        status, error = failed.value.public()
        assert status == 503 and error['code'] == 'MT5_MARKET_DATA_UNAVAILABLE'
        assert error['tick_read_attempts'] == 3 and len(terminal.reads) == 3
        assert error['tick_state'] == ('empty' if empty else 'missing')
        assert error['tick_observed_at'] == NOW
        assert 'provider_timestamp' not in error and 'provider_timestamp_raw' not in error
        assert 'timestamp_offset_seconds' not in error
        assert error['timestamp_policy'] == 'hfm_server_eu_legacy_v1'
        if empty:
            assert error['sdk_tick_time'] == error['sdk_tick_time_msc'] == 0
        else:
            assert 'sdk_tick_time' not in error and 'sdk_tick_time_msc' not in error
        assert 'do not change the clock profile' in error['hint']
        assert SECRET not in json.dumps(error) and terminal.initializations == 1
    finally:
        await broker.close()


@pytest.mark.asyncio
async def test_absent_tick_can_recover_without_reinitializing_terminal():
    terminal = Terminal([None, tick()])
    broker = MT5Broker(module=terminal, market_timestamp_basis='hfm_server_eu')
    try:
        assert (await broker.quote('crypto', '#ALGOUSDr'))['timestamp_verified'] is True
        assert len(terminal.reads) == 2 and terminal.initializations == 1
    finally:
        await broker.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('millis', [None, False, '', [], {}, SECRET, float('nan'), -1])
@pytest.mark.parametrize('method', ['quote', 'quote_snapshot'])
async def test_malformed_milliseconds_never_fall_back_to_seconds_or_retry(millis, method):
    terminal = Terminal([tick()._replace(time_msc=millis), tick()])
    broker = MT5Broker(module=terminal, market_timestamp_basis='hfm_server_eu')
    try:
        with pytest.raises(BrokerError) as failed:
            await getattr(broker, method)('stocks', '#AIB')
        error = failed.value.public()[1]
        assert error['validation_reason'] == 'number_invalid'
        assert len(terminal.reads) == 1
        assert SECRET not in json.dumps(error)
    finally:
        await broker.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('missing_millis', [False, True])
@pytest.mark.parametrize('method', ['quote', 'quote_snapshot'])
async def test_real_seconds_field_remains_valid_when_sdk_milliseconds_are_zero_or_absent(missing_millis, method):
    fields = dict(tick()._asdict())
    fields['time_msc'] = 0
    if missing_millis:
        fields.pop('time_msc')
    terminal = Terminal([SimpleNamespace(**fields)])
    broker = MT5Broker(module=terminal, market_timestamp_basis='hfm_server_eu')
    try:
        result = await getattr(broker, method)('stocks', '#AIB')
        assert result['timestamp'] == int(NOW) and len(terminal.reads) == 1
        assert result['provider_timestamp_raw'] == fields['time']
        assert result['timestamp_verified'] is True
    finally:
        await broker.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('age,code', [(60, 'PRICE_STALE'), (-60, 'PROVIDER_DATA_INVALID')])
async def test_stale_and_future_ticks_are_not_retried_or_retimed(age, code):
    terminal = Terminal([tick(age), tick()])
    broker = MT5Broker(module=terminal, market_timestamp_basis='hfm_server_eu')
    try:
        with pytest.raises(BrokerError) as failed:
            await broker.quote('stocks', '#AIB')
        error = failed.value.public()[1]
        assert error['code'] == code and len(terminal.reads) == 1
        assert error['sdk_tick_time_msc'] == tick(age).time_msc
        assert error['provider_timestamp_raw'] == tick(age).time_msc/1000
        assert broker.market_timestamp_basis == 'hfm_server_eu'
    finally:
        await broker.close()


@pytest.mark.asyncio
async def test_sdk_communication_fault_does_not_enter_no_tick_retry_loop():
    terminal = Terminal([None], sdk_code=-10003)
    broker = MT5Broker(module=terminal, market_timestamp_basis='hfm_server_eu')
    try:
        with pytest.raises(BrokerError) as failed:
            await broker.quote('stocks', '#AIB')
        assert failed.value.code == 'MT5_SDK_COMMUNICATION_FAILED'
        assert len(terminal.reads) == terminal.initializations == 1
    finally:
        await broker.close()


@pytest.mark.asyncio
async def test_pause_cancellation_stops_tick_wait_without_background_read(monkeypatch):
    terminal = Terminal([ZERO, tick()])
    broker = MT5Broker(module=terminal, market_timestamp_basis='hfm_server_eu')
    sleeping = asyncio.Event()
    async def held(delay):
        assert delay == .1
        sleeping.set()
        await asyncio.Event().wait()
    monkeypatch.setattr(brokers.asyncio, 'sleep', held)
    task = asyncio.create_task(broker.quote('stocks', '#AIB'))
    try:
        await asyncio.wait_for(sleeping.wait(), 2)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert len(terminal.reads) == terminal.initializations == 1
    finally:
        await broker.close()


@pytest.mark.asyncio
async def test_sdk_catalog_preserves_only_explicit_valid_trade_modes():
    terminal = Terminal([tick()])
    terminal.symbols_get = lambda: [SimpleNamespace(name='#AIB'+str(i), trade_mode=value)
                                   for i,value in enumerate([0, 1, 2, 3, 4, None, True, '0', 9])]
    broker = MT5Broker(module=terminal)
    try:
        rows = await broker.instruments()
        assert [row['trade_mode'] for row in rows] == [0, 1, 2, 3, 4, None, None, None, None]
    finally:
        await broker.close()


@pytest.mark.parametrize('unsafe', [SECRET, True, float('nan'), float('inf'), -1, 10**1000])
def test_native_tick_diagnostics_cannot_export_malformed_values_or_arbitrary_fields(unsafe):
    error = BrokerError(SECRET, diagnostic_stage='quote_validation')
    error.tick_context = {'sdk_tick_time': unsafe, 'sdk_tick_time_msc': unsafe,
                          'tick_observed_at': unsafe, 'password': SECRET, 'account_id': 123,
                          'tick_state': SECRET, 'tick_read_attempts': True}
    public = error.public()[1]
    assert not ({'sdk_tick_time', 'sdk_tick_time_msc', 'tick_observed_at', 'password',
                 'account_id', 'tick_state', 'tick_read_attempts'} & public.keys())
    assert SECRET not in json.dumps(public)
