"""Offline educational multi-timeframe market-structure annotation.

Only operates on user-supplied, already-closed OHLCV bars. It does not
forecast, generate orders, produce live signals, size positions, or access
wallets, RPC, Jupiter or other providers. Terms such as liquidity sweep,
BOS and FVG are candle-based heuristics, NOT verified order flow.
"""
from __future__ import annotations

from datetime import datetime, timezone
from statistics import median
from typing import Any
from strategy_validation import Bar, StrategyDataError, parse_bars


def _utc(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat()


def _period(bars: list[Bar]) -> float:
    return median(bars[i].epoch - bars[i - 1].epoch for i in range(1, len(bars)))


def _sweep_candidates(bars: list[Bar], width: int = 8):
    """Previous eight COMPLETED higher-timeframe candles define the levels."""
    for i in range(width, len(bars)):
        current = bars[i]
        preceding = bars[i-width:i]
        resistance = max(b.high for b in preceding)
        support = min(b.low for b in preceding)
        if current.high > resistance and current.close < resistance:
            yield i, -1, resistance, current.high
        if current.low < support and current.close > support:
            yield i, 1, support, current.low


def _structure_shift(lower: list[Bar], start: int, stop: int, direction: int):
    """Closed-candle break beyond prior five LOW/HIGH levels: price proxy only."""
    for j in range(max(5, start), min(stop, len(lower))):
        past = lower[j-5:j]
        if direction == 1 and lower[j].close > max(b.high for b in past):
            return j
        if direction == -1 and lower[j].close < min(b.low for b in past):
            return j
    return None


def _fvg(lower: list[Bar], start: int, stop: int, direction: int):
    """Three-candle imbalance proxy, observable only once final candle closed."""
    for j in range(max(2, start), min(stop, len(lower))):
        if direction == 1 and lower[j].low > lower[j-2].high:
            return j, lower[j-2].high, lower[j].low
        if direction == -1 and lower[j].high < lower[j-2].low:
            return j, lower[j].high, lower[j-2].low
    return None


def _retest_departure(lower: list[Bar], start: int, stop: int, direction: int, lo: float, hi: float):
    """Requires completed retest bar then a distinct, subsequently closed departure bar."""
    for j in range(start, min(stop, len(lower)-1)):
        if lower[j].high >= lo and lower[j].low <= hi:
            following = lower[j+1]
            if (direction == 1 and following.close > hi) or (direction == -1 and following.close < lo):
                return j, j+1
    return None


def replay_structure(higher_rows: list[dict], lower_rows: list[dict]) -> dict[str, Any]:
    high = parse_bars(higher_rows)
    low = parse_bars(lower_rows)
    ht, lt = _period(high), _period(low)
    if lt >= ht or ht / lt < 2:
        raise StrategyDataError('The lower-timeframe CSV must use at least 2× shorter candle intervals than the higher timeframe.')
    if low[-1].epoch <= high[0].epoch + ht or low[0].epoch >= high[-1].epoch + ht:
        raise StrategyDataError('Higher- and lower-timeframe CSVs have no useful overlapping window.')

    events = []
    excluded_recent = 0
    # Never report the newest five HTF candles as a completed historical pattern.
    cutoff = min(low[-1].epoch, high[-1].epoch + ht) - 5 * ht
    for i, direction, level, extreme in _sweep_candidates(high):
        closed = high[i].epoch + ht
        if closed >= cutoff:
            excluded_recent += 1
            continue
        window_end = min(closed + 4 * ht, low[-1].epoch)
        candidates = [j for j, bar in enumerate(low) if closed <= bar.epoch < window_end]
        if not candidates:
            continue
        start, stop = candidates[0], candidates[-1] + 1
        shift = _structure_shift(low, start, stop, direction)
        gap = _fvg(low, shift+1, stop, direction) if shift is not None else None
        retest = (_retest_departure(low, gap[0]+1, stop, direction, gap[1], gap[2])
                  if gap else None)
        moved_to = low[shift].close if shift is not None else None
        # 0.79 retracement is a reference between historical candles, NOT an
        # independently verified 'Fibonacci extension' or an entry instruction.
        fib = (round(moved_to + .79 * (extreme - moved_to), 10) if moved_to is not None else None)
        event = {
            'sweep_at': _utc(closed),
            'direction_study': 'HIGH_SWEPT' if direction == -1 else 'LOW_SWEPT',
            'prior_key_level': round(level, 10),
            'historical_sweep_extreme': round(extreme, 10),
            'ltf_structure_shift_at': _utc(low[shift].epoch + lt) if shift is not None else None,
            'ltf_shift_type': ('BEARISH_BOS_PROXY' if direction == -1 else 'BULLISH_BOS_PROXY') if shift is not None else None,
            'fib_79_retracement_reference': fib,
            'fvg_proxy': ({'formed_at': _utc(low[gap[0]].epoch + lt),
                            'lower': round(gap[1], 10), 'upper': round(gap[2], 10),
                            'equilibrium': round((gap[1]+gap[2])/2, 10)} if gap else None),
            'historical_retest_at': _utc(low[retest[0]].epoch + lt) if retest else None,
            'historical_departure_at': _utc(low[retest[1]].epoch + lt) if retest else None,
            'stage': 'DEPARTURE_OBSERVED' if retest else ('GAP_OBSERVED' if gap else ('SHIFT_OBSERVED' if shift is not None else 'SWEEP_ONLY')),
            'notes': 'Candle heuristics; no verified order flow, iFVG, breaker block, order block, stop or target validation.',
        }
        events.append(event)

    return {
        'mode': 'OFFLINE_EDUCATIONAL_HISTORICAL_ANNOTATION',
        'execution_enabled': False,
        'live_signals': False,
        'source_provenance': 'USER_SUPPLIED_UNVERIFIED',
        'higher_bars': len(high), 'lower_bars': len(low),
        'higher_interval_seconds': ht, 'lower_interval_seconds': lt,
        'market_open': 'Solana spot markets operate 24/7; no centralized opening bell. UTC date transitions are only calendar markers.',
        'strategy_steps': [
            'Prior eight completed higher-timeframe candles define historical levels.',
            'A closed higher-timeframe candle wicks beyond and closes back inside a level (sweep proxy).',
            'Only then inspect subsequently closed lower-timeframe candles.',
            'Structure-change proxy: close breaks the prior five lower-timeframe candle extremes.',
            '79% RETRACEMENT reference calculated from the historical sweep extreme to a subsequent shift close; not an extension or a signal.',
            'A three-candle FVG proxy is recorded, followed by a separately closed retest and departure if present.',
            'Prior key levels and swept extremes are displayed as historical context, never actionable take-profit or stop instructions.',
        ],
        'not_proven': ['Authentic order flow', 'inverse FVG', 'breaker blocks', 'order blocks',
                       'broker execution', 'fees', 'slippage', 'profitability'],
        'recent_events_withheld': excluded_recent,
        'sweeps_found': len(events),
        'structure_shifts': sum(bool(e['ltf_structure_shift_at']) for e in events),
        'gap_proxies': sum(bool(e['fvg_proxy']) for e in events),
        'completed_historical_patterns': sum(bool(e['historical_departure_at']) for e in events),
        'events': events[-24:],
        'historical_close_preview': [
            {'time': _utc(b.epoch + ht), 'close': round(b.close, 10)} for b in high[-140:]
        ],
    }
