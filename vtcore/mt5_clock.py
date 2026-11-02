"""Explicit MT5 clock policies. UTC is the default; never estimate from quote age.

HFM documents GMT+2 winter / GMT+3 summer with European DST dates:
https://www.hfm.com/int/en/trading-instruments/trading-hours
The server-clock compatibility policy is opt-in for a measured shifted feed,
not a claim that the official MT5 Python UTC contract is different for everyone.
Ambiguous/nonexistent DST wall times are rejected, not guessed.
"""
from __future__ import annotations
from datetime import datetime, timedelta, timezone
import calendar
import math

POLICIES = ('utc', 'hfm-server-eu')

class ClockPolicyError(ValueError):
    pass

def _number(value):
    if isinstance(value, (bool, str)):
        raise ClockPolicyError('Invalid MT5 timestamp')
    try:
        value = float(value)
    except (ValueError, TypeError, OverflowError):
        raise ClockPolicyError('Invalid MT5 timestamp') from None
    if not math.isfinite(value) or not 0 < value < 253402250000:
        raise ClockPolicyError('Invalid MT5 timestamp')
    return value

def validate_policy(policy):
    if policy not in POLICIES:
        raise ClockPolicyError('Unknown MT5 timestamp policy')
    return policy

def _last_sunday(year, month):
    last = datetime(year, month, calendar.monthrange(year, month)[1], 1, tzinfo=timezone.utc)
    return last - timedelta(days=(last.weekday() + 1) % 7)

def offset_at_utc(value):
    stamp = datetime.fromtimestamp(_number(value), timezone.utc)
    return 10800 if _last_sunday(stamp.year, 3) <= stamp < _last_sunday(stamp.year, 10) else 7200

def to_provider(value, policy='utc'):
    value = _number(value)
    validate_policy(policy)
    return value if policy == 'utc' else value + offset_at_utc(value)

def to_utc(value, policy='utc'):
    raw = _number(value)
    validate_policy(policy)
    if policy == 'utc':
        return raw
    candidates = [raw - offset for offset in (7200, 10800)
                  if offset_at_utc(raw - offset) == offset]
    if len(candidates) != 1:
        raise ClockPolicyError('Ambiguous or nonexistent HFM server wall time at a DST transition; UTC cannot be verified')
    return candidates[0]

def next_bar_time(raw, timeframe, duration):
    """Next calendar boundary in the provider clock, before UTC conversion."""
    raw = _number(raw)
    if timeframe == '1M':
        dt = datetime.fromtimestamp(raw, timezone.utc)
        return datetime(dt.year + (dt.month == 12), 1 if dt.month == 12 else dt.month + 1,
                        1, tzinfo=timezone.utc).timestamp()
    return raw + duration
