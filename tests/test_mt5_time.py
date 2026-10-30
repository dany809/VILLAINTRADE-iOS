"""Pure timestamp interpretation fixtures, not evidence of a live HFM feed."""
from datetime import datetime, timezone

import pytest

from vtcore.mt5_time import MT5MarketClock, MT5TimeError


def epoch(text):
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp()


def test_default_utc_preserves_epoch_and_provenance():
    raw = 1793368297.343
    clock = MT5MarketClock()
    assert clock.normalize(raw) == raw
    assert clock.metadata(raw, raw) == {
        'provider_timestamp_raw': raw,
        'timestamp_basis': 'utc',
        'timestamp_policy': 'utc_v1',
        'timestamp_offset_seconds': 0,
    }


def test_explicit_hfm_october_30_sample_preserves_subsecond_and_raw_evidence():
    raw = 1793368297.343
    clock = MT5MarketClock('hfm_server')
    normalized = clock.normalize(raw)
    assert normalized == raw - 7200
    assert normalized == pytest.approx(1793361097.343)
    assert clock.metadata(raw, normalized) == {
        'provider_timestamp_raw': raw,
        'timestamp_basis': 'hfm_server',
        'timestamp_policy': 'hfm_server_calendar_v1',
        'timestamp_offset_seconds': 7200,
    }


@pytest.mark.parametrize(('wall', 'utc', 'offset'), [
    ('2026-01-14T12:15:30.123', '2026-01-14T10:15:30.123', 7200),
    ('2026-06-14T12:15:30.123', '2026-06-14T09:15:30.123', 10800),
    ('2026-03-28T23:59:59', '2026-03-28T21:59:59', 7200),
    ('2026-03-30T00:00:00', '2026-03-29T21:00:00', 10800),
    ('2026-10-24T23:59:59', '2026-10-24T20:59:59', 10800),
    ('2026-10-26T00:00:00', '2026-10-25T22:00:00', 7200),
    ('2027-01-01T00:15:00', '2026-12-31T22:15:00', 7200),
    ('2028-02-29T12:00:00', '2028-02-29T10:00:00', 7200),
    ('2027-03-29T00:00:00', '2027-03-28T21:00:00', 10800),
    ('2027-10-30T12:00:00', '2027-10-30T09:00:00', 10800),
    ('2027-11-01T00:00:00', '2027-10-31T22:00:00', 7200),
])
def test_hfm_calendar_rule_across_seasons_years_and_midnight(wall, utc, offset):
    clock = MT5MarketClock('hfm_server')
    assert clock.normalize(epoch(wall)) == epoch(utc)
    assert clock.metadata(epoch(wall))['timestamp_offset_seconds'] == offset


@pytest.mark.parametrize('day', ['2026-03-29', '2026-10-25', '2027-03-28', '2027-10-31'])
@pytest.mark.parametrize('clock_time', ['00:00:00', '02:30:00', '03:30:00', '04:30:00', '23:59:59'])
def test_hfm_rejects_entire_unverified_transition_date_including_folds_and_gaps(day, clock_time):
    raw = epoch(f'{day}T{clock_time}')
    clock = MT5MarketClock('hfm_server')
    with pytest.raises(MT5TimeError) as error:
        clock.normalize(raw)
    assert error.value.reason == 'hfm_transition_day_unverified'
    with pytest.raises(MT5TimeError) as error:
        clock.metadata(raw)
    assert error.value.reason == 'hfm_transition_day_unverified'
    assert MT5MarketClock('utc').normalize(raw) == raw


@pytest.mark.parametrize('value', [True, False, None, '', '1793368297', b'1793368297',
                                 [], {}, 0, -1, float('nan'), float('inf'), -float('inf'),
                                 10 ** 400, 1e30])
@pytest.mark.parametrize('basis', ['utc', 'hfm_server'])
def test_invalid_provider_epochs_are_rejected_without_coercion(value, basis):
    with pytest.raises(MT5TimeError) as error:
        MT5MarketClock(basis).normalize(value)
    assert error.value.reason == 'timestamp_invalid'


@pytest.mark.parametrize('value', [None, True, '', 'UTC', 'HFM', 'auto', '+02:00',
                                 'Europe/Athens', 7200, [], {}])
def test_no_offset_guessing_freeform_policy_or_implicit_fallback(value):
    with pytest.raises(MT5TimeError) as error:
        MT5MarketClock(value)
    assert error.value.reason == 'market_timestamp_basis_invalid'


def test_metadata_cannot_misrepresent_normalization():
    clock = MT5MarketClock('hfm_server')
    raw = 1793368297.343
    with pytest.raises(MT5TimeError) as error:
        clock.metadata(raw, raw)
    assert error.value.reason == 'timestamp_normalization_mismatch'
    for invalid in (True, float('nan'), '1793361097.343'):
        with pytest.raises(MT5TimeError) as error:
            clock.metadata(raw, invalid)
        assert error.value.reason == 'timestamp_invalid'


def test_immutable_policy_requires_explicit_connection_replacement():
    from dataclasses import FrozenInstanceError
    clock = MT5MarketClock()
    with pytest.raises(FrozenInstanceError):
        clock.basis = 'hfm_server'


def test_normalization_does_not_bypass_future_or_stale_validation(monkeypatch):
    from vtcore import brokers

    now = epoch('2026-10-30T10:00:00')
    monkeypatch.setattr(brokers.time, 'time', lambda: now)
    clock = MT5MarketClock('hfm_server')

    def quote(raw):
        return brokers.validate_quote(1.1, 1.1002, clock.normalize(raw),
                                      'metatrader5-terminal', 'EURUSD', 'forex')

    assert quote(now + 7200)['timestamp'] == now
    with pytest.raises(brokers.BrokerError) as error:
        quote(now + 7200 + 6)
    assert error.value.validation_reason == 'timestamp_in_future'
    with pytest.raises(brokers.BrokerError) as error:
        quote(now + 7200 - 16)
    assert error.value.code == 'PRICE_STALE'
    # Selecting wall-clock mode for an actual UTC feed does not make it live.
    with pytest.raises(brokers.BrokerError) as error:
        quote(now)
    assert error.value.code == 'PRICE_STALE'
