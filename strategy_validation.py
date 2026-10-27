"""Stage 13: offline, non-trading historical research evaluator.

No wallet, RPC, key, transaction submission, or Mainnet integration.
An OHLCV upload is UNVERIFIED and neither backtesting nor Devnet checks prove
future profitability. Signals use only fully closed bars; fill at NEXT bar open.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from datetime import datetime, timezone
from math import isfinite, ceil
from statistics import median
from typing import Any

MIN_BARS = 160
MAX_BARS = 5000
INITIAL_CASH = 1000.0  # hypothetical units, never USD / a wallet balance
FEE_BPS = 10           # modeled assumption, not a provider-verified fee
SLIPPAGE_BPS = 20      # modeled assumption, not a provider-verified quote
PARAMETERS = ((5, 20), (8, 24), (10, 30), (12, 36))


class StrategyDataError(ValueError):
    pass


@dataclass(frozen=True)
class Bar:
    epoch: float
    open: float
    high: float
    low: float
    close: float
    volume: float


def _number(value: Any, label: str) -> float:
    if isinstance(value, bool):
        raise StrategyDataError(f'{label}: boolean is not numeric')
    try:
        n = float(value)
    except (ValueError, TypeError, OverflowError) as exc:
        raise StrategyDataError(f'{label}: invalid numeric value') from exc
    if not isfinite(n):
        raise StrategyDataError(f'{label}: non-finite numeric value')
    return n


def parse_bars(items: list[dict]) -> list[Bar]:
    if not isinstance(items, list) or not MIN_BARS <= len(items) <= MAX_BARS:
        raise StrategyDataError(f'Expected {MIN_BARS}–{MAX_BARS} chronological OHLCV bars')
    out: list[Bar] = []
    for i, row in enumerate(items):
        if not isinstance(row, dict):
            raise StrategyDataError(f'Row {i}: must be object')
        stamp = row.get('timestamp', row.get('time'))
        if not isinstance(stamp, str):
            raise StrategyDataError(f'Row {i}: timestamp must be ISO 8601 text')
        try:
            dt = datetime.fromisoformat(stamp.replace('Z', '+00:00'))
        except ValueError as exc:
            raise StrategyDataError(f'Row {i}: invalid timestamp') from exc
        if dt.tzinfo is None or dt.utcoffset() is None:
            raise StrategyDataError(f'Row {i}: timestamp must include a timezone')
        epoch = dt.astimezone(timezone.utc).timestamp()
        o, h, l, c, v = (_number(row.get(k), f'Row {i} {k}') for k in ('open','high','low','close','volume'))
        if min(o,h,l,c) <= 0 or v < 0 or h < max(o,c,l) or l > min(o,c,h):
            raise StrategyDataError(f'Row {i}: invalid OHLCV ranges')
        if out and epoch <= out[-1].epoch:
            raise StrategyDataError(f'Row {i}: duplicate or non-increasing timestamp')
        out.append(Bar(epoch, o, h, l, c, v))
    gaps = [out[i].epoch-out[i-1].epoch for i in range(1, len(out))]
    bar_seconds = median(gaps)
    if any(abs(g-bar_seconds) > max(1.0, bar_seconds * .02) for g in gaps):
        raise StrategyDataError('Irregular timestamps or missing candles: no silent gap filling')
    return out


def simulate_fold(bars: list[Bar], begin: int, end: int, fast: int, slow: int, *,
                  fee_bps: int = FEE_BPS, slippage_bps: int = SLIPPAGE_BPS) -> dict:
    if not (0 < fast < slow <= begin < end <= len(bars)):
        raise ValueError('Invalid chronological fold or lookback')
    if not (0 <= fee_bps <= 100 and 0 <= slippage_bps <= 300):
        raise ValueError('Cost parameters exceed approved research bounds')
    fee, slip = fee_bps / 10_000.0, slippage_bps / 10_000.0
    cash, qty, entry_cost = INITIAL_CASH, 0.0, 0.0
    realized, fees_paid, closed, wins = 0.0, 0.0, [], 0
    orders = []
    peak, maxdd = INITIAL_CASH, 0.0
    for i in range(begin, end):
        # ONLY bars [i-slow, i) are visible; the next execution is at open[i].
        closes = [b.close for b in bars[i-slow:i]]
        signal = sum(closes[-fast:]) / fast > sum(closes) / slow
        op = bars[i].open
        if signal and qty == 0.0:
            budget = cash * .25  # capped hypothetical allocation, never leverage
            buy_px = op * (1.0 + slip)
            bought = budget * (1.0 - fee) / buy_px
            if bought > 0:
                qty, cash, entry_cost = bought, cash - budget, budget
                fees_paid += budget * fee
                orders.append({'bar_index': i, 'side': 'BUY', 'price': round(buy_px, 10)})
        elif not signal and qty > 0:
            sell_px = op * (1.0 - slip)
            gross = qty * sell_px
            after_fee = gross * (1.0 - fee)
            p = after_fee - entry_cost
            realized += p
            closed.append(p)
            wins += (p > 0)
            fees_paid += gross * fee
            cash += after_fee
            qty, entry_cost = 0.0, 0.0
            orders.append({'bar_index': i, 'side': 'SELL', 'price': round(sell_px, 10)})
        liquidate = qty * bars[i].close * (1.0 - slip) * (1.0 - fee)
        equity = cash + liquidate
        peak = max(equity, peak)
        maxdd = max(maxdd, 100.0 * (peak - equity) / peak)
    marked_open_pnl = qty * bars[end-1].close * (1.0 - slip) * (1.0 - fee) - entry_cost if qty else 0.0
    n = len(closed)
    gross_wins = sum(x for x in closed if x > 0)
    gross_losses = -sum(x for x in closed if x < 0)
    return {
        'net_return_pct': round(100 * ((cash + (qty * bars[end-1].close * (1-slip) * (1-fee))) / INITIAL_CASH - 1), 5),
        'max_drawdown_pct': round(maxdd, 5),
        'orders': orders,
        'completed_trades': n,
        'win_rate_pct': round(100 * wins / n, 3) if n else None,
        'profit_factor': round(gross_wins / gross_losses, 4) if gross_losses > 0 else None,
        'expectancy_per_closed_trade': round(sum(closed)/n, 5) if n else None,
        'realized_pnl_units': round(realized, 5),
        'unrealized_pnl_units_estimated': round(marked_open_pnl, 5),
        'estimated_fees_units': round(fees_paid, 5),
        'open_position': bool(qty),
    }


def _baseline(bars: list[Bar], begin: int, end: int) -> float:
    slip, fee = SLIPPAGE_BPS/10000, FEE_BPS/10000
    bought = INITIAL_CASH*(1-fee)/(bars[begin].open*(1+slip))
    return round(100*((bought*bars[end-1].close*(1-slip)*(1-fee))/INITIAL_CASH-1), 5)


def walk_forward(items: list[dict], source_label='User supplied historical bars') -> dict:
    bars = parse_bars(items)
    if not isinstance(source_label, str) or not 1 <= len(source_label) <= 70:
        raise StrategyDataError('Invalid dataset label')
    # Reproducible fingerprint of validated canonical candle values; does NOT
    # claim prices are genuine, and does not save original uploaded content.
    canonical = [[b.epoch, b.open,b.high,b.low,b.close,b.volume] for b in bars]
    dataset_sha256 = hashlib.sha256(json.dumps(canonical, separators=(',', ':'),
                                              allow_nan=False).encode('utf-8')).hexdigest()
    n = len(bars)
    first_test = max(100, int(n*.6))
    remaining = n-first_test
    midpoint = first_test + remaining//2
    folds = []
    for train_end, end in ((first_test,midpoint), (midpoint,n)):
        if end <= train_end:
            raise StrategyDataError('Insufficient out-of-sample bars')
        selection = None
        best = 0.0  # HOLD with zero return remains a valid training outcome
        for fast, slow in PARAMETERS:
            result = simulate_fold(bars, slow, train_end, fast, slow)
            score = result['net_return_pct'] - .5*result['max_drawdown_pct']
            if result['orders'] and score > best:
                best, selection = score, (fast,slow)
        if selection:
            oos = simulate_fold(bars,train_end,end,*selection)
        else:
            oos = {
                'net_return_pct':0.0, 'max_drawdown_pct':0.0, 'orders':[],
                'completed_trades':0, 'win_rate_pct':None, 'profit_factor':None,
                'expectancy_per_closed_trade':None, 'realized_pnl_units':0.0,
                'unrealized_pnl_units_estimated':0.0, 'estimated_fees_units':0.0,
                'open_position':False,
            }
        # Same parameters, same OOS period, worse costs. Never re-optimize on
        # the test data. This is a sensitivity test, not proof of future returns.
        stress_scenarios = []
        for label, stress_fee, stress_slip in (
            ('BASE_ASSUMPTIONS', FEE_BPS, SLIPPAGE_BPS),
            ('HIGHER_COSTS', 30, 60),
            ('SEVERE_COSTS', 50, 120),
        ):
            stressed = (simulate_fold(bars, train_end,end,*selection,
                                     fee_bps=stress_fee,slippage_bps=stress_slip)
                        if selection else oos)
            stress_scenarios.append({
                'scenario':label, 'fee_bps_per_side':stress_fee,
                'slippage_bps_per_side':stress_slip,
                'net_return_pct':stressed['net_return_pct'],
                'max_drawdown_pct':stressed['max_drawdown_pct'],
                'completed_trades':stressed['completed_trades'],
            })
        fragile = bool(selection and stress_scenarios[0]['net_return_pct'] > 0
                       and any(case['net_return_pct'] <= 0 for case in stress_scenarios[1:]))
        order_count = len(oos['orders'])
        summary = {k:v for k,v in oos.items() if k != 'orders'}
        folds.append({
            'train_rows':train_end, 'out_of_sample_rows':end-train_end,
            'out_of_sample_start': datetime.fromtimestamp(bars[train_end].epoch,timezone.utc).isoformat(),
            'out_of_sample_end': datetime.fromtimestamp(bars[end-1].epoch,timezone.utc).isoformat(),
            'selected_parameters': {'fast':selection[0],'slow':selection[1]} if selection else None,
            'selection': 'TRAIN_ONLY_RISK_ADJUSTED_SCORE' if selection else 'TRAIN_ONLY_HOLD',
            'out_of_sample': {'order_count':order_count, **summary},
            'buy_hold_baseline_return_pct': _baseline(bars,train_end,end),
            'cost_sensitivity': stress_scenarios,
            'fragile_when_costs_increase': fragile,
        })
    return {
        'mode':'OFFLINE_HISTORICAL_RESEARCH_ONLY', 'execution_enabled':False,
        'dataset_provenance':'USER_SUPPLIED_UNVERIFIED', 'dataset_label':source_label,
        'bars':n, 'folds':folds, 'dataset_sha256':dataset_sha256,
        'assumptions':{'starting_cash':'1000 hypothetical units per fold',
                       'position_allocation':'25% available hypothetical cash',
                       'fee_bps_per_side':FEE_BPS,'slippage_bps_per_side':SLIPPAGE_BPS,
                       'fills':'next bar open after preceding closed bars; last bar mark-to-market after costs',
                       'latency':'one full candle delay (no sub-bar intraday fill assumption)'},
        'limitations':['Uploaded OHLCV is not exchange-verified or necessarily executable.',
                       'Missing candles rejected; liquidity, spreads, MEV, failed fills, and token rug risks not modeled.',
                       'Parameter choices optimized ONLY on preceding training bars; no test-fold reoptimization.',
                       'Folds can contain open positions; win-rate counts only completed trades.',
                       'Cost stress scenarios apply fixed training-selected parameters only.',
                       'CSV SHA-256 identifies identical uploaded values but cannot verify data authenticity.',
                       'No profitability guarantee or authorization to trade.'],
    }
