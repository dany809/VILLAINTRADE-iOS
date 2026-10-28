"""Chronological, cost-aware research for the VILLAINTRADE custom strategy.

This module never accesses accounts or submits orders. Its currency units and
fills are hypothetical historical assumptions, never live balances or fills.
"""
from __future__ import annotations

import hashlib
import json
from math import isfinite, sqrt
from statistics import mean, median, stdev
from typing import Any

from .strategy import StrategyDataError, analyze_strategy, configuration, validate_candles


def _number(value: Any, label: str, minimum: float, maximum: float) -> float:
    if isinstance(value, bool):
        raise StrategyDataError(f"{label}: boolean is not numeric")
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise StrategyDataError(f"{label}: invalid number") from exc
    if not isfinite(value) or not minimum <= value <= maximum:
        raise StrategyDataError(f"{label}: must be finite in [{minimum}, {maximum}]")
    return value


def _integer(value: Any, label: str, minimum: int, maximum: int) -> int:
    number = _number(value, label, minimum, maximum)
    if not number.is_integer():
        raise StrategyDataError(f"{label}: integer required")
    return int(number)


def aggregate_candles(candles: list[dict], factor: int = 5, *, interval: float | None = None) -> list[dict]:
    """Aggregate complete UTC-epoch-aligned buckets; never fill missing bars.

    An incomplete first/last bucket is excluded. Any interior missing bars are
    rejected by backtest's cadence validation before this helper is called.
    """
    factor = _integer(factor, "higher_factor", 2, 60)
    bars = validate_candles(candles, min_bars=3)
    seconds = interval or median(bars[i]["timestamp"] - bars[i - 1]["timestamp"] for i in range(1, len(bars)))
    seconds = _number(seconds, "lower_interval_seconds", 1, 604800)
    groups: dict[int, list[dict]] = {}
    width = seconds * factor
    for bar in bars:
        bucket = int(bar["timestamp"] // width)
        groups.setdefault(bucket, []).append(bar)
    out = []
    tolerance = min(.01, seconds * .00001)
    for bucket, rows in groups.items():
        beginning = bucket * width
        if len(rows) != factor or any(abs(row["timestamp"] - (beginning + j * seconds)) > tolerance for j, row in enumerate(rows)):
            continue
        out.append({"timestamp": beginning, "open": rows[0]["open"],
                    "high": max(row["high"] for row in rows), "low": min(row["low"] for row in rows),
                    "close": rows[-1]["close"], "volume": sum(row["volume"] for row in rows)})
    return out


def _statistics(trades: list[dict], equity: float, initial: float, maxdd: float, costs: float) -> dict:
    outcomes = [trade["net_pnl_units"] for trade in trades]
    gross_wins = sum(x for x in outcomes if x > 0)
    gross_losses = -sum(x for x in outcomes if x < 0)
    rs = [trade["net_r_multiple"] for trade in trades]
    confidence = None
    if len(rs) >= 2:
        error = 1.96 * stdev(rs) / sqrt(len(rs))
        confidence = [mean(rs) - error, mean(rs) + error]
    return {"initial_equity_units": initial, "final_equity_units": equity,
            "net_pnl_units": equity - initial, "net_return_pct": (equity / initial - 1) * 100,
            "max_drawdown_pct": maxdd * 100, "estimated_transaction_costs_units": costs,
            "completed_trades": len(trades),
            "win_rate_pct": 100 * sum(x > 0 for x in outcomes) / len(outcomes) if outcomes else None,
            "profit_factor": gross_wins / gross_losses if gross_losses else None,
            "expectancy_net_units": mean(outcomes) if outcomes else None,
            "expectancy_net_r": mean(rs) if rs else None,
            "approximate_95pct_mean_r_interval": confidence,
            "confidence_interval_warning": "Normal approximation, dependent trades, selection bias and nonstationarity can invalidate this interval."}


def _fold(bars: list[dict], high: list[dict], start: int, end: int, settings: dict, strategy: dict, interval: float) -> dict:
    """A signal at index i sees bars strictly before i and fills open[i]."""
    initial = settings["initial_equity_units"]
    equity = peak = initial
    maxdd = costs = 0.0
    position = None
    trades = []
    signals = skipped = evaluations = 0
    seen_setups = set()
    fee = settings["fee_bps"] / 10000
    adverse = (settings["spread_bps"] / 2 + settings["slippage_bps"]) / 10000
    high_seconds = interval * settings["higher_factor"]
    # Retain enough closed history for oldest sweep, displacement and retest.
    high_window = max(30, int(strategy.get("lookback", 8)) + int(strategy.get("max_sweep_age_bars", 4)) + 8)
    low_window = high_window * settings["higher_factor"] + 20
    high_visible = 0

    def close_trade(raw_price: float, reason: str, bar: dict, ambiguous: bool = False) -> None:
        nonlocal position, equity, costs
        side = position["side"]
        exit_px = raw_price * (1 - adverse * side)
        quantity = position["quantity"]
        exit_fee = quantity * exit_px * fee
        gross = side * (exit_px - position["entry_price"]) * quantity
        pnl = gross - position["entry_fee"] - exit_fee
        equity += gross - exit_fee  # entry fee already debited at entry
        total_cost = position["entry_fee"] + exit_fee + quantity * (position["entry_raw"] * adverse + raw_price * adverse)
        costs += total_cost
        trades.append({"side": "buy" if side == 1 else "sell", "entry_timestamp": position["timestamp"],
                       "exit_timestamp": bar["timestamp"], "entry_price": position["entry_price"],
                       "exit_price": exit_px, "quantity_units": quantity, "stop_loss": position["stop"],
                       "take_profit": position["target"], "exit_reason": reason,
                       "same_bar_stop_and_target": ambiguous, "fees_units": position["entry_fee"] + exit_fee,
                       "estimated_transaction_costs_units": total_cost,
                       "net_pnl_units": pnl, "net_r_multiple": pnl / position["risk_budget"],
                       "signal_timestamp": position["signal_timestamp"]})
        position = None

    for i in range(start, end):
        bar = bars[i]
        if equity <= 0:
            break
        if position is None:
            # Bars are indexed by OPEN timestamp; close is timestamp+duration.
            while high_visible < len(high) and high[high_visible]["timestamp"] + high_seconds <= bar["timestamp"] + .000001:
                high_visible += 1
            if high_visible >= max(10, int(strategy.get("lookback", 8)) + 2) and i >= 8:
                evaluations += 1
                proposal = analyze_strategy(high[max(0, high_visible-high_window):high_visible], bars[max(0, i-low_window):i], strategy)
                if proposal.get("valid"):
                    event = proposal.get("setup_id")
                    if event is None and proposal.get("sweep_timestamp") is not None:
                        event = f"{proposal.get('side')}:{proposal['sweep_timestamp']}"
                    if event is not None:
                        if event in seen_setups:
                            continue
                        seen_setups.add(event)
                    signals += 1
                    side = 1 if proposal.get("side") == "buy" else -1 if proposal.get("side") == "sell" else 0
                    try:
                        stop = float(proposal["stop_loss"])
                        target = float(proposal["take_profit"])
                    except (KeyError, ValueError, TypeError, OverflowError):
                        skipped += 1
                        continue
                    entry = bar["open"] * (1 + adverse * side)
                    # A gap beyond either bound invalidates the prepared setup.
                    if not side or not all(isfinite(x) and x > 0 for x in (entry, stop, target)) or side * (entry-stop) <= 0 or side * (target-entry) <= 0:
                        skipped += 1
                        continue
                    risk_budget = equity * settings["risk_fraction"]
                    stopped_px = stop * (1-adverse*side)
                    unit_loss = abs(entry-stopped_px) + (entry + stopped_px) * fee
                    target_px = target * (1-adverse*side)
                    unit_reward = side*(target_px-entry) - (entry+target_px)*fee
                    # Reassess at the executable next-open price, not at the
                    # previous confirmation close. A gap can preserve stop/target
                    # ordering while destroying the strategy's net reward/risk.
                    if unit_reward/unit_loss < strategy["min_rr"]:
                        skipped += 1
                        continue
                    quantity = min(risk_budget / unit_loss, equity * settings["max_leverage"] / entry)
                    entry_fee = quantity * entry * fee
                    equity -= entry_fee
                    position = {"side": side, "quantity": quantity, "entry_price": entry, "entry_raw": bar["open"],
                                "stop": stop, "target": target, "entry_fee": entry_fee, "timestamp": bar["timestamp"],
                                "bar_index": i, "risk_budget": risk_budget,
                                "signal_timestamp": bars[i-1]["timestamp"] + interval}
        if position is not None:
            side, stop, target = position["side"], position["stop"], position["target"]
            hit_stop = bar["low"] <= stop if side == 1 else bar["high"] >= stop
            hit_target = bar["high"] >= target if side == 1 else bar["low"] <= target
            if hit_stop:
                # A gap through the stop fills at the worse opening price.
                raw = min(stop, bar["open"]) if side == 1 else max(stop, bar["open"])
                close_trade(raw, "stop_loss", bar, hit_target)
            elif hit_target:
                close_trade(target, "take_profit", bar)
            elif i-position["bar_index"] + 1 >= settings["max_holding_bars"]:
                close_trade(bar["close"], "holding_limit", bar)
            elif i == end-1:
                close_trade(bar["close"], "fold_end_liquidation", bar)
        marked = equity
        if position is not None:
            exit_estimate = bar["close"] * (1-adverse*position["side"])
            marked += position["side"] * (exit_estimate-position["entry_price"]) * position["quantity"] - exit_estimate * position["quantity"] * fee
        peak = max(peak, marked)
        maxdd = max(maxdd, (peak-marked)/peak)
    return {"start_timestamp": bars[start]["timestamp"], "end_timestamp": bars[end-1]["timestamp"]+interval,
            "bars": end-start, "signal_evaluations": evaluations, "valid_setups": signals,
            "setups_skipped_at_next_open": skipped, "statistics": _statistics(trades, equity, initial, maxdd, costs),
            "trades": trades}


def backtest(candles: list[dict], config: dict | None = None) -> dict:
    """Evaluate a fixed custom-strategy configuration on historical candles.

    `config['strategy']` holds analyze_strategy settings. Other options:
    higher_factor, train_fraction, initial_equity_units, risk_fraction,
    max_leverage, spread_bps (full spread), fee_bps and slippage_bps (per side),
    max_holding_bars. No parameter is optimized against the held-out period.
    """
    if config is None:
        config = {}
    if not isinstance(config, dict):
        raise StrategyDataError("Backtest config must be an object")
    if not isinstance(candles, list) or not 100 <= len(candles) <= 50000:
        raise StrategyDataError("Historical research requires 100 to 50000 candles")
    bars = validate_candles(candles, min_bars=100)
    differences = [bars[i]["timestamp"]-bars[i-1]["timestamp"] for i in range(1, len(bars))]
    interval = median(differences)
    if any(abs(x-interval) > min(.01, interval * .00001) for x in differences):
        raise StrategyDataError("Historical candles must have a uniform cadence; missing candles are not filled")
    settings = {
        "higher_factor": _integer(config.get("higher_factor", 5), "higher_factor", 2, 60),
        "train_fraction": _number(config.get("train_fraction", .7), "train_fraction", .5, .9),
        "initial_equity_units": _number(config.get("initial_equity_units", 10000), "initial_equity_units", 1, 1e12),
        "risk_fraction": _number(config.get("risk_fraction", .005), "risk_fraction", .00001, .02),
        "max_leverage": _number(config.get("max_leverage", 1), "max_leverage", .01, 10),
        "spread_bps": _number(config.get("spread_bps", 2), "spread_bps", 0, 1000),
        "fee_bps": _number(config.get("fee_bps", 2), "fee_bps", 0, 1000),
        "slippage_bps": _number(config.get("slippage_bps", 2), "slippage_bps", 0, 1000),
        "max_holding_bars": _integer(config.get("max_holding_bars", 120), "max_holding_bars", 1, 5000),
    }
    strategy = config.get("strategy", {})
    if not isinstance(strategy, dict):
        raise StrategyDataError("strategy config must be an object")
    strategy = dict(strategy)
    strategy["lower_interval_seconds"] = interval
    strategy["higher_interval_seconds"] = interval * settings["higher_factor"]
    for key in ("spread_bps", "fee_bps", "slippage_bps", "risk_fraction"):
        strategy[key] = settings[key]
    strategy = configuration(strategy)
    high = aggregate_candles(bars, settings["higher_factor"], interval=interval)
    warmup = max(12, _integer(strategy.get("lookback", 8), "lookback", 2, 500)+2) * settings["higher_factor"] + settings["higher_factor"]
    split = int(len(bars) * settings["train_fraction"])
    if split <= warmup + 5 or len(bars)-split < 10:
        raise StrategyDataError(f"Insufficient data after warmup ({warmup} candles) for chronological training and held-out evaluation")
    canonical = json.dumps(bars, sort_keys=True, separators=(",", ":"), allow_nan=False)
    training = _fold(bars, high, warmup, split, settings, strategy, interval)
    oos = _fold(bars, high, split, len(bars), settings, strategy, interval)
    return {"mode": "HISTORICAL_RESEARCH", "live_execution": False,
            "dataset_provenance": "SUPPLIED_CANDLES_NOT_INDEPENDENTLY_VERIFIED", "bars": len(bars),
            "dataset_sha256": hashlib.sha256(canonical.encode()).hexdigest(), "lower_interval_seconds": interval,
            "higher_interval_seconds": interval*settings["higher_factor"], "higher_bars": len(high),
            "configuration": settings, "strategy_configuration": strategy,
            "selection": "FIXED_CONFIGURATION_NO_OPTIMIZATION", "training": training, "out_of_sample": oos,
            "edge_established": False,
            "edge_assessment": "No trading edge is established by this diagnostic. Independent source verification, multiple unseen periods, adequate trades, robust costs, and broker-specific execution research remain necessary.",
            "assumptions": {"units": "Hypothetical research units; no account or wallet balance is represented",
                            "signals": "Only preceding closed lower and completed higher candles; fill next lower candle open",
                            "spread": "Fixed full spread split equally on entry and exit", "fees": "Fixed per-side notional fee",
                            "slippage": "Fixed adverse per-side slippage", "ambiguous_bars": "Stop-first when stop and target both touched",
                            "gaps": "Entry beyond stop/target or below configured net reward/risk skipped; gap through stop fills worse opening price",
                            "folds": "Independent hypothetical capital per fold; positions liquidated at fold boundary",
                            "sizing": "Risk fraction of equity; capped notional leverage; fees and stop slippage included in unit loss"},
            "limitations": ["Costs are configurable assumptions, not verified provider charges or executable spreads.",
                            "OHLCV cannot establish intrabar execution, order-book liquidity, financing, swaps, MEV, market impact, or partial fills.",
                            "No parameter selection occurs here; a user-selected configuration can still have prior selection bias.",
                            "A single chronological holdout is not a substitute for independent forward validation.",
                            "Statistical intervals are approximate and may be invalid for correlated trades."]}
