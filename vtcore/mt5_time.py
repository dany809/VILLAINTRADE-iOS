"""Explicit interpretation of MT5 *market* timestamps, independent of the clock.

MetaQuotes documents Python tick/bar epochs as UTC. That remains the default.
The opt-in HFM profile is for a feed confirmed to encode its server wall clock
as epoch seconds: winter GMT+2, summer GMT+3, changing on the last Sundays of
March and October. HFM states those dates, but does not state the transition
hour on its trading-hours page. Consequently this profile rejects the entire
two transition dates instead of guessing a fold, gap or transition hour.

The separately named hfm_server_eu profile retains the later terminal overlay's
explicit legacy choice. It assumes a conventional 01:00 UTC European switch,
which has not been verified with HFM observations, and rejects ambiguous or
nonexistent wall times. It is never an alias for the conservative calendar
profile, and is never selected automatically.

Sources:
https://www.mql5.com/en/docs/python_metatrader5/mt5copyratesrange_py
https://www.hfm.com/int/en/trading-instruments/trading-hours

This is a selected interpretation, not offset detection or clock correction.
It does not alter SDK queries, deal history, account receipt times, freshness
limits or the computer clock. Callers must still perform normal validation on
the resulting UTC epoch and preserve the returned provenance with the data.
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, datetime, timezone
import hashlib
import json
import math
from numbers import Real


class MT5TimeError(ValueError):
    """A fixed, non-sensitive reason suitable for the broker error mapper."""

    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


def _epoch(value: object) -> float:
    # Native SDK fields are numbers; accepting strings or booleans would hide
    # malformed data. In particular, float(True) must never become an epoch.
    if isinstance(value, bool) or not isinstance(value, Real):
        raise MT5TimeError('timestamp_invalid')
    try:
        result = float(value)
        if not math.isfinite(result) or result <= 0:
            raise MT5TimeError('timestamp_invalid')
        datetime.fromtimestamp(result, timezone.utc)
    except (OverflowError, OSError, ValueError) as exc:
        raise MT5TimeError('timestamp_invalid') from exc
    return result


def _last_sunday(year: int, month: int) -> date:
    final_day = date(year, month, calendar.monthrange(year, month)[1])
    return date(year, month, final_day.day - (final_day.weekday() + 1) % 7)


@dataclass(frozen=True)
class MT5MarketClock:
    """An immutable, explicit policy for one broker connection's market data."""

    basis: str = 'utc'

    def __post_init__(self) -> None:
        if not isinstance(self.basis, str) or self.basis not in ('utc', 'hfm_server', 'hfm_server_eu'):
            raise MT5TimeError('market_timestamp_basis_invalid')

    @property
    def policy(self) -> str:
        return {'utc':'utc_v1','hfm_server':'hfm_server_calendar_v1','hfm_server_eu':'hfm_server_eu_legacy_v1'}[self.basis]

    @property
    def setting(self) -> str:
        return {'utc':'utc','hfm_server':'hfm-server-calendar','hfm_server_eu':'hfm-server-eu'}[self.basis]

    @classmethod
    def from_setting(cls, setting):
        names={'utc':'utc','hfm-server-calendar':'hfm_server','hfm-server-eu':'hfm_server_eu'}
        if not isinstance(setting,str) or setting not in names:
            raise MT5TimeError('market_timestamp_basis_invalid')
        return cls(names[setting])

    def _offset(self, raw_epoch: float) -> int:
        if self.basis == 'utc':
            return 0
        if self.basis == 'hfm_server_eu':
            from .mt5_clock import to_utc, ClockPolicyError
            try:
                return int(round(raw_epoch-to_utc(raw_epoch,'hfm-server-eu')))
            except ClockPolicyError:
                raise MT5TimeError('hfm_transition_time_unverified') from None
        wall_date = datetime.fromtimestamp(raw_epoch, timezone.utc).date()
        spring = _last_sunday(wall_date.year, 3)
        autumn = _last_sunday(wall_date.year, 10)
        if wall_date in (spring, autumn):
            raise MT5TimeError('hfm_transition_day_unverified')
        return 10800 if spring < wall_date < autumn else 7200

    def normalize(self, raw_epoch: object) -> float:
        """Interpret a numeric provider epoch; never consult the current time."""
        raw = _epoch(raw_epoch)
        return _epoch(raw - self._offset(raw))

    def metadata(self, raw_epoch: object, normalized_epoch: object = None) -> dict:
        """Return provenance, rejecting an inconsistent supplied UTC result."""
        raw = _epoch(raw_epoch)
        normalized = self.normalize(raw)
        if normalized_epoch is not None and _epoch(normalized_epoch) != normalized:
            raise MT5TimeError('timestamp_normalization_mismatch')
        return {
            'provider_timestamp_raw': raw,
            'timestamp_basis': self.basis,
            'timestamp_policy': self.policy,
            'timestamp_offset_seconds': self._offset(raw),
        }


def market_timestamp_provenance(rows: list[dict]) -> dict | None:
    """Describe a new research dataset without reinterpreting any observation.

    Legacy/non-MT5 providers omit these fields: no original provider timestamp
    is invented for them. Once any row declares a clock policy, every row must
    carry the same policy and its complete, consistent conversion evidence.
    The timestamp-only digest complements the existing normalized OHLCV digest;
    it does not replace that digest or claim to retain the original dataset.
    """
    fields = ('provider_timestamp_raw', 'timestamp_basis', 'timestamp_policy',
              'timestamp_offset_seconds')
    if not any(any(field in row for field in fields) for row in rows):
        return None
    basis_policy = None
    offsets = set()
    observations = []
    for row in rows:
        if any(field not in row for field in fields):
            raise MT5TimeError('timestamp_normalization_mismatch')
        clock = MT5MarketClock(row['timestamp_basis'])
        metadata = clock.metadata(row['provider_timestamp_raw'], row.get('timestamp'))
        if (row['timestamp_policy'] != clock.policy or
                isinstance(row['timestamp_offset_seconds'], bool) or
                row['timestamp_offset_seconds'] != metadata['timestamp_offset_seconds']):
            raise MT5TimeError('timestamp_normalization_mismatch')
        current = (clock.basis, clock.policy)
        if basis_policy is not None and basis_policy != current:
            raise MT5TimeError('timestamp_normalization_mismatch')
        basis_policy = current
        offsets.add(metadata['timestamp_offset_seconds'])
        observations.append({'timestamp': _epoch(row.get('timestamp')), **metadata})
    canonical = json.dumps(observations, sort_keys=True, separators=(',', ':'), allow_nan=False)
    return {
        'timestamp_basis': basis_policy[0],
        'timestamp_policy': basis_policy[1],
        'offsets_seconds': sorted(offsets),
        'observations': len(observations),
        'raw_timestamp_provenance_sha256': hashlib.sha256(canonical.encode()).hexdigest(),
        'validation': 'Interpretation consistency checked; the provider clock basis was not independently verified',
    }
