"""Stage22 Research Integrity: chronological paper holdout and robustness checks.

No prices fetched, no brokerage code, no wallets, no recommendations.
The strategy is predeclared (SMA20/50) and is never fitted to the test set.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import json
import math
import random
import statistics

from .stage21 import Candle, parse_candles

# Paper-only round-trip charges; not observable live spread or a broker quote.
COST_SCENARIOS = (
    ('low_friction', 10, 0),
    ('medium_friction', 20, 10),
    ('high_friction', 40, 30),
)
MAX_PATH_TRIALS = 5000


def data_fingerprint(candles: list[Candle]) -> str:
    """Canonical row hash. Never interpret as proof of market-data provenance."""
    values = [[c.timestamp, c.open, c.high, c.low, c.close, c.volume] for c in candles]
    return hashlib.sha256(json.dumps(values, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def replay_window(candles: list[Candle], start: int, stop: int, *, fee_bps: int,
                  slippage_bps: int) -> dict:
    """Paper long/flat from start to stop (exclusive) with earlier bars for signals.

    The first eligible order is at the start bar OPEN and depends on completed bars
    strictly earlier than start. No future candle informs any order at time i.
    """
    n = len(candles)
    if not (50 <= start < stop <= n):
        raise ValueError('Window needs at least 50 preceding candles')
    if not (0 <= fee_bps <= 200 and 0 <= slippage_bps <= 200):
        raise ValueError('Invalid paper cost assumptions')
    fee, slip = fee_bps / 10_000, slippage_bps / 10_000
    cash, units, entry_basis, peak, worst_dd = 100., 0., 0., 100., 0.
    fees_units, trades, wins, entries = 0., 0, 0, 0
    curve = []
    # prefix sums avoid repeated float sums during large replays
    prefix = [0.]
    for c in candles:
        prefix.append(prefix[-1] + c.close)
    for i in range(start, stop):
        fast = (prefix[i] - prefix[i - 20]) / 20
        slow = (prefix[i] - prefix[i - 50]) / 50
        wants_long = fast > slow
        opening = candles[i].open
        if units and not wants_long:
            gross = units * opening * (1 - slip)
            charge = gross * fee
            cash = gross - charge
            fees_units += charge
            wins += int(cash > entry_basis)
            trades += 1
            units = 0.
        elif not units and wants_long:
            entry_basis = cash
            charge = cash * fee
            fees_units += charge
            units = (cash - charge) / (opening * (1 + slip))
            cash = 0.
            entries += 1
        marked = cash + units * candles[i].close * (1 - slip) * (1 - fee)
        peak = max(peak, marked)
        worst_dd = min(worst_dd, (marked / peak - 1) * 100)
        curve.append({'timestamp': int(candles[i].timestamp), 'index': round(marked, 4)})
    if units:
        proceeds = units * candles[stop - 1].close * (1 - slip)
        charge = proceeds * fee
        cash = proceeds - charge
        fees_units += charge
        wins += int(cash > entry_basis)
        trades += 1
        curve[-1]['index'] = round(cash, 4)
        worst_dd = min(worst_dd, (cash / peak - 1) * 100)
    benchmark = 100 * (1 - fee) / (1 + slip) / candles[start].open
    benchmark *= candles[stop - 1].close * (1 - slip) * (1 - fee)
    return {
        'start_timestamp': int(candles[start].timestamp),
        'end_timestamp': int(candles[stop - 1].timestamp),
        'bar_count': stop - start,
        'paper_start': 100,
        'paper_end': round(cash, 4),
        'paper_return_pct': round(cash - 100, 3),
        'benchmark_return_pct': round(benchmark - 100, 3),
        'max_drawdown_pct': round(worst_dd, 3),
        'completed_trades': trades,
        'entries': entries,
        'win_rate_pct': round(100 * wins / trades, 2) if trades else None,
        'costs_paid_paper_index_units': round(fees_units, 4),
        'fee_bps_per_side': fee_bps,
        'slippage_bps_per_side': slippage_bps,
        'curve': curve[::max(1, len(curve) // 100)][:101],
    }


def _block_bootstrap(candles: list[Candle], start: int, *, fingerprint: str) -> dict:
    """Illustrative five-bar BLOCK resampling of out-of-sample returns only.

    This retains some short autocorrelation unlike iid bootstrapping, but still
    does not preserve all regimes, order book dynamics, or news gaps.
    """
    closes = [c.close for c in candles[start:]]
    rets = [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes))]
    if len(rets) < 20 or not all(math.isfinite(x) for x in rets):
        return {'available': False, 'reason': 'Insufficient finite holdout returns'}
    size, horizon = min(5, len(rets)), min(20, len(rets))
    blocks = [rets[i:i + size] for i in range(len(rets) - size + 1)]
    seed = int(fingerprint[:16], 16)
    rng = random.Random(seed)
    outcomes = []
    for _ in range(MAX_PATH_TRIALS):
        path = []
        while len(path) < horizon:
            path.extend(blocks[rng.randrange(len(blocks))])
        log_return = sum(path[:horizon])
        outcomes.append(100 * math.expm1(max(-100, min(100, log_return))))
    outcomes.sort()
    def pct(p: float) -> float:
        pos = (len(outcomes) - 1) * p
        i = int(pos)
        return round(outcomes[i] + (outcomes[min(i + 1, len(outcomes)-1)] - outcomes[i]) * (pos - i), 3)
    return {
        'available': True, 'trials': MAX_PATH_TRIALS,
        'block_length': size, 'horizon_candles': horizon,
        'p05_pct': pct(.05), 'median_pct': pct(.5), 'p95_pct': pct(.95),
        'simulated_down_fraction_pct': round(sum(o < 0 for o in outcomes) * 100 / len(outcomes), 2),
        'not_a_real_world_probability': True,
        'method': 'Chronological test-set close-to-close log-return block bootstrap',
    }


def _observations(candles: list[Candle], split: int, low: dict, mid: dict, high: dict) -> list[dict]:
    """Evidence grades are cautions, never trading instructions or AI opinions."""
    observations = [
        {'code': 'HOLDOUT_SEPARATE', 'level': 'INFO',
         'message': 'Strategy is fixed in advance; later candles were not used to select SMA settings.'},
        {'code': 'NOT_A_FORECAST', 'level': 'WARNING',
         'message': 'Results are historical paper outcomes, not a forecast or evidence of future edge.'},
    ]
    if mid['completed_trades'] < 5:
        observations.append({'code': 'FEW_TEST_TRADES', 'level': 'WARNING',
                             'message': 'Fewer than five completed paper positions in holdout; comparison is weak.'})
    if low['paper_return_pct'] > 0 >= high['paper_return_pct']:
        observations.append({'code': 'COST_SENSITIVE', 'level': 'WARNING',
                             'message': 'The holdout result changes sign under higher assumed fees and slippage.'})
    if any(c.volume == 0 for c in candles[split:]):
        observations.append({'code': 'ZERO_VOLUME', 'level': 'WARNING',
                             'message': 'Some holdout bars show zero volume; historical prices may be unreliable.'})
    intervals = [candles[i].timestamp-candles[i-1].timestamp for i in range(1,len(candles))]
    median=statistics.median(intervals)
    if any(t > 1.5 * median or t < .5 * median for t in intervals):
        observations.append({'code': 'IRREGULAR_TIMESTAMPS', 'level': 'WARNING',
                             'message': 'Missing or irregular candle intervals undermine comparability.'})
    if mid['max_drawdown_pct'] < -20:
        observations.append({'code': 'LARGE_PAPER_DRAWDOWN', 'level': 'WARNING',
                             'message': 'Paper holdout exceeded 20% peak-to-trough decline.'})
    return observations


def integrity_report(csv_text: str, *, source_label: str = 'user_supplied_unverified') -> dict:
    if source_label not in ('user_supplied_unverified', 'synthetic_demo'):
        raise ValueError('Invalid source label')
    candles = parse_candles(csv_text)
    # Source Stage21 expects positive finite OHLCV; reject pathological price ranges
    # here so all paper arithmetic remains finite and illustrative.
    prices = [c.close for c in candles]
    if max(prices) / min(prices) > 1e10 or max(prices) > 1e90 or min(prices) < 1e-90:
        raise ValueError('Dataset has a pathological price range for the paper engine')
    split = int(len(candles) * 0.7)
    training = replay_window(candles, 50, split, fee_bps=20, slippage_bps=10)
    costs = {name: replay_window(candles, split, len(candles), fee_bps=fee, slippage_bps=slip)
             for name, fee, slip in COST_SCENARIOS}
    fingerprint = data_fingerprint(candles)
    return {
        'mode': 'OFFLINE_PAPER_VALIDATION_ONLY',
        'source_label': source_label,
        'execution_connected': False, 'live_market_connected': False, 'llm_calls': 0,
        'fingerprint_sha256': fingerprint,
        'strategy': 'Fixed SMA20 > SMA50 long/flat; previous bar closes, next bar open; no leverage',
        'design': {'method': 'Chronological 70/30 holdout with 50 earlier bars for rolling average warmup',
                   'train_bars': training['bar_count'], 'holdout_bars': len(candles)-split,
                   'holdout_start_timestamp': int(candles[split].timestamp),
                   'used_holdout_to_tune_strategy': False,
                   'orders_simulated_at': 'next_bar_open_after_previous_close',
                   'synthetic_fills_ignore_market_depth': True},
        'training': training,
        'holdout_cost_scenarios': costs,
        'block_bootstrap': _block_bootstrap(candles, split, fingerprint=fingerprint),
        'observations': _observations(candles, split, costs['low_friction'],
                                       costs['medium_friction'], costs['high_friction']),
        'limitations': [
            'These are paper simulations; no order is sent and no live quote is verified.',
            'Only a single chronological split; 30% holdout is not independent if repeatedly inspected or tuned against.',
            'Slippage and fees are hypothetical; spread, gas, market depth, latency, failed fills and tax are not modeled.',
            'A holdout result based on the same historical asset is not external validation.',
            'Block bootstrapping approximates selected past returns, not true risk or future probability.',
            'No AI-generated answer should be treated as an entry signal.',
        ],
    }
