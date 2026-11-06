"""Stock-clock diagnostics with isolated native-shaped fixtures, never an account.

This tests policy interpretation, not a claim about the owner's current feed.
The native fixture refuses order submission and no real provider is queried.
"""
from datetime import datetime
import json

import pytest

from vtcore import brokers
from vtcore.brokers import BrokerError, MT5Broker
from vtcore.mt5_time import MT5MarketClock
from test_mt5_feed_validation import FeedTerminal, RATE_FIELDS, SECRET, Tick, sdk_rates


NOW = datetime.fromisoformat('2026-11-05T15:00:01.125+00:00').timestamp()


class StockTerminal(FeedTerminal):
    def __init__(self, offset):
        super().__init__()
        raw = NOW + offset
        self.tick = Tick(int(raw), 65.4, 65.42, 0., 0, int(raw * 1000), 6, 0.)
        boundary = int(NOW // 300) * 300
        self.rates = sdk_rates([
            dict(zip(RATE_FIELDS, (boundary - age + offset, 65.3, 65.5, 65.2,
                                   65.4, 51, 20, 0)))
            for age in (900, 600, 300)
        ])

    def symbol_select(self, symbol, enabled):
        self.record()
        assert symbol == '#Intel' and enabled is True
        return True


@pytest.mark.asyncio
@pytest.mark.parametrize('basis,raw_offset,quote_error,candle_error', [
    ('utc', 0, None, None),
    ('utc', 7200, 'PROVIDER_DATA_INVALID', 'PROVIDER_DATA_INVALID'),
    ('hfm_server', 7200, None, None),
    ('hfm_server', 0, 'PRICE_STALE', None),
    ('hfm_server', 10800, 'PROVIDER_DATA_INVALID', 'PROVIDER_DATA_INVALID'),
])
async def test_stock_clock_policy_is_explicit_and_diagnostics_offer_review(
        monkeypatch, basis, raw_offset, quote_error, candle_error):
    monkeypatch.setattr(brokers.time, 'time', lambda: NOW)
    terminal = StockTerminal(raw_offset)
    broker = MT5Broker(module=terminal, market_timestamp_basis=basis)
    try:
        for kind, operation, expected in (
                ('quote', lambda: broker.quote('stocks', '#Intel'), quote_error),
                ('candles', lambda: broker.candles('stocks', '#Intel', '5m'), candle_error)):
            if expected is None:
                result = await operation()
                rows = result if isinstance(result, list) else [result]
                assert rows
                for row in rows:
                    assert row['timestamp_basis'] == basis
                    assert row['timestamp_policy'] == MT5MarketClock(basis).policy
                    assert row['timestamp'] == row['provider_timestamp_raw'] - row['timestamp_offset_seconds']
                    assert row['timestamp'] <= NOW
                if kind == 'quote':
                    assert result['bid'] == 65.4 and result['ask'] == 65.42
                    assert result['symbol'] == '#Intel'
                else:
                    assert len(rows) == 3 and all(row['complete'] for row in rows)
            else:
                with pytest.raises(BrokerError) as caught:
                    await operation()
                status, error = caught.value.public()
                assert status == 503 and error['code'] == expected
                assert error['timestamp_basis'] == basis
                if expected == 'PROVIDER_DATA_INVALID':
                    assert error['validation_reason'] == 'timestamp_in_future'
                    assert error['clock_skew_seconds'] > 5
                    assert error['diagnostic_stage'] == ('quote_validation' if kind == 'quote' else 'candle_validation')
                    assert 'selected ' in error['detail']
                    assert 'Tools > Broker timestamp settings' in error['hint']
                    assert 'provider_timestamp_raw' in error['hint']
                    assert 'Sync now' not in error['hint']
                    assert 'Future-time and stale-price validation remain enforced.' in error['hint']
                    if basis == 'utc':
                        assert 'only after confirming' in error['hint']
                    else:
                        assert 'do not apply another offset' in error['hint']
                assert SECRET not in json.dumps(error)
        # A diagnostic must never mutate the selected interpretation.
        assert broker.market_timestamp_basis == basis
    finally:
        await broker.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('basis', ['utc', 'hfm_server'])
async def test_reported_intel_timestamps_use_one_explicit_interpretation(monkeypatch, basis):
    # Only these timestamps came from the owner's Check feed report. Prices,
    # volume and account fields below are isolated fixtures, not observed data.
    observed = 1793893792.4948902
    raw_tick = 1793900992.047
    raw_first_rejected_bar = 1793896200
    monkeypatch.setattr(brokers.time, 'time', lambda: observed)
    terminal = StockTerminal(0)
    terminal.tick = terminal.tick._replace(time=int(raw_tick), time_msc=1793900992047)
    terminal.rates = sdk_rates([dict(zip(RATE_FIELDS, (
        raw_first_rejected_bar, 65.3, 65.5, 65.2, 65.4, 51, 20, 0)))])
    broker = MT5Broker(module=terminal, market_timestamp_basis=basis)
    try:
        if basis == 'utc':
            for operation, raw, skew in (
                    (lambda: broker.quote('stocks', '#Intel'), raw_tick, 7199.552109718323),
                    (lambda: broker.candles('stocks', '#Intel', '5m'), raw_first_rejected_bar, 2407.5051097869873)):
                with pytest.raises(BrokerError) as caught:
                    await operation()
                error = caught.value.public()[1]
                assert error['validation_reason'] == 'timestamp_in_future'
                assert error['provider_timestamp_raw'] == raw
                assert error['provider_timestamp'] == raw
                assert error['observed_at'] == observed
                assert error['clock_skew_seconds'] == pytest.approx(skew)
                assert error['timestamp_offset_seconds'] == 0
        else:
            quote = await broker.quote('stocks', '#Intel')
            candles = await broker.candles('stocks', '#Intel', '5m')
            assert quote['timestamp'] == 1793893792.047
            assert observed - quote['timestamp'] == pytest.approx(.4478902816772461)
            assert quote['provider_timestamp_raw'] == raw_tick
            assert quote['timestamp_offset_seconds'] == 7200
            assert candles[0]['timestamp'] == 1793889000
            assert candles[0]['provider_timestamp_raw'] == raw_first_rejected_bar
            assert candles[0]['timestamp_offset_seconds'] == 7200
            assert candles[0]['complete'] is True
            # Distinct quote/bar discrepancies are not separately inferred
            # offsets. The same confirmed calendar policy interprets both.
            assert quote['timestamp_policy'] == candles[0]['timestamp_policy'] == 'hfm_server_calendar_v1'
    finally:
        await broker.close()


@pytest.mark.parametrize('corruption', [
    'missing_context', 'wrong_policy', 'wrong_offset', 'wrong_raw',
    'inconsistent_conversion', 'missing_stage',
])
def test_generic_future_error_is_preserved_without_verified_mt5_provenance(corruption):
    error = BrokerError(SECRET, validation_reason='timestamp_in_future',
                        diagnostic_stage='quote_validation',
                        provider_timestamp=NOW + 30, observed_at=NOW)
    context = MT5MarketClock('hfm_server').metadata(NOW + 30 + 7200)
    context.update(account_id=SECRET, password=SECRET)
    if corruption == 'wrong_policy':
        context['timestamp_policy'] = SECRET
    elif corruption == 'wrong_offset':
        context['timestamp_offset_seconds'] = 3600
    elif corruption == 'wrong_raw':
        context['provider_timestamp_raw'] = SECRET
    elif corruption == 'inconsistent_conversion':
        context['provider_timestamp_raw'] += 60
    elif corruption == 'missing_stage':
        error.diagnostic_stage = None
    if corruption != 'missing_context':
        error.clock_context = context
    status, public = error.public()
    detail, hint = brokers.VALIDATION_ERRORS['timestamp_in_future']
    assert status == 503 and public['detail'] == detail and public['hint'] == hint
    assert not ({'account_id', 'password'} & public.keys())
    assert SECRET not in json.dumps(public)
