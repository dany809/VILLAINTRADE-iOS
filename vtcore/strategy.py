"""Deterministic, causal implementation of the supplied liquidity-sweep rules.

These are measurable OHLCV proxies, not a claim of access to actual order flow.
The legacy customized structure_replay and research modules are preserved. Only
completed candles may be supplied. Timestamps denote candle OPEN time in UTC.
External six-agent consensus and account risk approval are deliberately separate.
"""
from __future__ import annotations

from datetime import datetime, timezone
from math import isfinite
from statistics import median
from typing import Any


class StrategyDataError(ValueError):
    pass


DEFAULTS = {
    "lookback": 8, "bos_lookback": 5, "atr_period": 14,
    "max_sweep_age_bars": 4, "min_sweep_atr": .05,
    "min_fvg_atr": .02, "body_ratio": .45, "close_location": .65,
    "stop_atr_buffer": .1, "max_stop_atr": 6., "rr": 2., "min_rr": 1.5,
    "fib_ratio": .79, "fib_tolerance_atr": .25,
    "equal_level_tolerance_atr": .1, "require_ifvg": False,
    "require_fib79": False, "require_retest": True,
    "confluence_types": ["fvg", "order_block", "breaker_block"],
    "market": "crypto", "spread_bps": 2., "fee_bps": 2.,
    "slippage_bps": 2., "risk_fraction": .005,
    "sessions": [{"name": "London UTC", "start_hour": 7, "end_hour": 16},
                 {"name": "New York UTC", "start_hour": 13, "end_hour": 22}],
}


def _number(value: Any, label: str) -> float:
    if isinstance(value, bool):
        raise StrategyDataError(f"{label}: boolean is not a numeric value")
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise StrategyDataError(f"{label}: invalid number") from exc
    if not isfinite(result):
        raise StrategyDataError(f"{label}: non-finite value")
    return result


def validate_candles(rows: list[dict], min_bars: int = 3) -> list[dict]:
    """Return canonical copies; never sort, interpolate or repair bad evidence."""
    if not isinstance(rows, list) or not min_bars <= len(rows) <= 100000:
        raise StrategyDataError(f"Expected {min_bars}–100000 chronological candles")
    output = []
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            raise StrategyDataError(f"Candle {i}: expected an object")
        bar = {key: _number(row.get(key), f"Candle {i} {key}")
               for key in ("timestamp", "open", "high", "low", "close", "volume")}
        if bar["timestamp"] <= 0 or bar["timestamp"] > 253402300000:
            raise StrategyDataError(f"Candle {i}: expected Unix timestamp in seconds")
        if min(bar[k] for k in ("open", "high", "low", "close")) <= 0 or bar["volume"] < 0:
            raise StrategyDataError(f"Candle {i}: prices must be positive and volume nonnegative")
        if bar["high"] < max(bar["open"], bar["close"], bar["low"]) or bar["low"] > min(bar["open"], bar["close"], bar["high"]):
            raise StrategyDataError(f"Candle {i}: inconsistent OHLC range")
        if output and bar["timestamp"] <= output[-1]["timestamp"]:
            raise StrategyDataError(f"Candle {i}: timestamps must strictly increase without duplicates")
        output.append(bar)
    return output


def configuration(config: dict | None = None) -> dict:
    if config is not None and not isinstance(config, dict):
        raise StrategyDataError("Strategy configuration must be an object")
    cfg = {**DEFAULTS, **(config or {})}
    for key in ("lookback", "bos_lookback", "atr_period", "max_sweep_age_bars"):
        val = _number(cfg[key], key)
        if val != int(val) or not 2 <= val <= 500:
            raise StrategyDataError(f"{key}: expected integer between 2 and 500")
        cfg[key] = int(val)
    ranges = {
        "min_sweep_atr": (0, 5), "min_fvg_atr": (0, 5),
        "body_ratio": (0, 1), "close_location": (.5, 1),
        "stop_atr_buffer": (0, 5), "max_stop_atr": (.1, 100),
        "rr": (.1, 20), "min_rr": (.1, 20), "fib_ratio": (0, 1),
        "fib_tolerance_atr": (0, 5), "equal_level_tolerance_atr": (0, 5),
        "spread_bps": (0, 1000), "fee_bps": (0, 1000),
        "slippage_bps": (0, 1000), "risk_fraction": (.000001, .02),
    }
    for key, (lo, hi) in ranges.items():
        cfg[key] = _number(cfg[key], key)
        if not lo <= cfg[key] <= hi:
            raise StrategyDataError(f"{key}: expected value in [{lo}, {hi}]")
    for key in ("require_ifvg", "require_fib79", "require_retest"):
        if not isinstance(cfg[key], bool):
            raise StrategyDataError(f"{key}: expected boolean")
    for key in ("higher_interval_seconds", "lower_interval_seconds"):
        if key in cfg:
            cfg[key] = _number(cfg[key], key)
            if not 1 <= cfg[key] <= 604800:
                raise StrategyDataError(f"{key}: outside 1–604800 seconds")
    if cfg["market"] not in ("crypto", "forex", "gold", "stocks"):
        raise StrategyDataError("market must be crypto, forex, gold, or stocks")
    if not isinstance(cfg["confluence_types"], list) or not cfg["confluence_types"] or any(
            x not in ("fvg", "order_block", "breaker_block") for x in cfg["confluence_types"]):
        raise StrategyDataError("Unknown or empty confluence_types")
    if not isinstance(cfg["sessions"], list) or not cfg["sessions"]:
        raise StrategyDataError("At least one UTC trading session is required")
    for session in cfg["sessions"]:
        if not isinstance(session, dict) or not isinstance(session.get("name"), str):
            raise StrategyDataError("Each session needs name, start_hour and end_hour")
        start = _number(session.get("start_hour"), "session start_hour")
        end = _number(session.get("end_hour"), "session end_hour")
        if not 0 <= start < 24 or not 0 <= end <= 24 or start == end:
            raise StrategyDataError("Session hours must be distinct valid UTC hours")
    return cfg


def _period(rows: list[dict], explicit: float | None = None) -> float:
    period = explicit or median(b["timestamp"] - a["timestamp"] for a, b in zip(rows, rows[1:]))
    # Missing candles are rejected rather than silently crossing outages or sessions.
    if any(abs(b["timestamp"] - a["timestamp"] - period) > max(.001, period * .001)
           for a, b in zip(rows, rows[1:])):
        raise StrategyDataError("Nonuniform candle intervals: segment at gaps before analysis")
    return period


def _atr(rows: list[dict], period: int) -> float:
    start = max(0, len(rows) - period)
    subset = rows[start:]
    trs = []
    for i, b in enumerate(subset):
        previous = rows[start + i - 1]["close"] if start + i else b["open"]
        trs.append(max(b["high"] - b["low"], abs(b["high"] - previous), abs(b["low"] - previous)))
    return sum(trs) / len(trs)


def _session(stamp: float, cfg: dict) -> dict:
    dt = datetime.fromtimestamp(stamp, timezone.utc)
    if cfg["market"] == "crypto":
        return {"open": True, "session": "24/7 crypto", "timestamp": stamp}
    hour = dt.hour + dt.minute / 60 + dt.second / 3600
    active = []
    for s in cfg["sessions"]:
        start, end = float(s["start_hour"]), float(s["end_hour"])
        in_range = start <= hour < end if start < end else hour >= start or hour < end
        if in_range:
            active.append(s["name"])
    return {"open": dt.weekday() < 5 and bool(active), "session": ", ".join(active) or "Outside configured UTC sessions",
            "timestamp": stamp, "weekday": dt.weekday(), "timezone": "UTC", "broker_schedule_verified": False}


def _levels(rows: list[dict], cfg: dict, atr: float) -> dict:
    recent = rows[-cfg["lookback"]:]
    swing_highs, swing_lows = [], []
    for i in range(2, len(rows) - 2):
        surrounding = rows[i - 2:i] + rows[i + 1:i + 3]
        if rows[i]["high"] > max(b["high"] for b in surrounding):
            swing_highs.append({"price": rows[i]["high"], "timestamp": rows[i]["timestamp"]})
        if rows[i]["low"] < min(b["low"] for b in surrounding):
            swing_lows.append({"price": rows[i]["low"], "timestamp": rows[i]["timestamp"]})
    tolerance = atr * cfg["equal_level_tolerance_atr"]
    pools = []
    for kind, name in (("high", "equal_highs"), ("low", "equal_lows")):
        # Pairwise equality is a price proxy for a possible pool, never order-book proof.
        for i, row in enumerate(recent):
            matches = [r for r in recent[i + 1:] if abs(r[kind] - row[kind]) <= tolerance]
            if matches:
                pools.append({"kind": name, "price": row[kind], "touches": 1 + len(matches), "tolerance": tolerance})
    last_date = datetime.fromtimestamp(rows[-1]["timestamp"], timezone.utc).date()
    previous = [r for r in rows if datetime.fromtimestamp(r["timestamp"], timezone.utc).date() < last_date]
    prior_day = None
    if previous:
        date = datetime.fromtimestamp(previous[-1]["timestamp"], timezone.utc).date()
        day = [r for r in previous if datetime.fromtimestamp(r["timestamp"], timezone.utc).date() == date]
        prior_day = {"date": date.isoformat(), "high": max(b["high"] for b in day), "low": min(b["low"] for b in day),
                     "coverage": "observed bars only; full-day completeness not assumed"}
    sessions = []
    for session in cfg["sessions"]:
        selected = []
        start, end = float(session["start_hour"]), float(session["end_hour"])
        for b in rows:
            dt = datetime.fromtimestamp(b["timestamp"], timezone.utc)
            hour = dt.hour + dt.minute / 60 + dt.second / 3600
            inside = start <= hour < end if start < end else hour >= start or hour < end
            if dt.date() == last_date and inside:
                selected.append(b)
        if selected:
            sessions.append({"session": session["name"], "utc_date": last_date.isoformat(),
                             "high": max(b["high"] for b in selected), "low": min(b["low"] for b in selected),
                             "observed_open": selected[0]["open"], "bars_observed": len(selected),
                             "coverage": "completed observed bars before sweep; session completeness not assumed"})
    return {"support": min(b["low"] for b in recent), "resistance": max(b["high"] for b in recent),
            "lookback": len(recent), "confirmed_swing_highs": swing_highs[-12:], "confirmed_swing_lows": swing_lows[-12:],
            "liquidity_pool_proxies": pools[-12:], "previous_observed_utc_day": prior_day, "observed_session_levels": sessions}


def _gaps(rows: list[dict], start: int, stop: int, side: str, minimum: float):
    for j in range(max(2, start), min(stop, len(rows))):
        first, last = rows[j - 2], rows[j]
        if side == "buy" and last["low"] > first["high"] + minimum:
            yield {"kind": "fvg", "index": j, "low": first["high"], "high": last["low"]}
        if side == "sell" and last["high"] < first["low"] - minimum:
            yield {"kind": "fvg", "index": j, "low": last["high"], "high": first["low"]}


def _candidate(high: list[dict], low: list[dict], cfg: dict, ht: float, lt: float,
               index: int, side: str, levels: dict, atr: float) -> dict:
    sweep = high[index]
    direction = 1 if side == "buy" else -1
    level = levels["support"] if side == "buy" else levels["resistance"]
    extreme = sweep["low"] if side == "buy" else sweep["high"]
    sweep_close = sweep["timestamp"] + ht
    now_close = low[-1]["timestamp"] + lt
    check = []
    def add(step, name, passed, evidence):
        check.append({"step": step, "name": name, "passed": passed, "evidence": evidence})
    add(1, "Key levels", True, levels)
    market = _session(now_close, cfg)
    sweep_session = _session(sweep_close, cfg)
    add(2, "Market session", market["open"] and sweep_session["open"], {"current": market, "sweep": sweep_session})
    add(3, "Liquidity sweep", True, {"timestamp": sweep_close, "side": side, "level": level, "extreme": extreme,
                                      "minimum_excursion": atr * cfg["min_sweep_atr"], "close_back_inside": sweep["close"]})
    eligible = [j for j, b in enumerate(low) if b["timestamp"] >= sweep_close]
    add(4, "Lower timeframe", bool(eligible), {"higher_seconds": ht, "lower_seconds": lt,
                                               "first_eligible_open": low[eligible[0]]["timestamp"] if eligible else None})
    bos = None
    for j in eligible:
        if j < cfg["bos_lookback"]:
            continue
        past = low[j - cfg["bos_lookback"]:j]
        boundary = max(b["high"] for b in past) if side == "buy" else min(b["low"] for b in past)
        if direction * (low[j]["close"] - boundary) > 0:
            bos = j
            break
    lower_atr = _atr(low, cfg["atr_period"])
    minimum_gap = lower_atr * cfg["min_fvg_atr"]
    inverse = None
    if bos is not None:
        opposing = "sell" if side == "buy" else "buy"
        for gap in _gaps(low, max(2, bos - cfg["lookback"]), bos, opposing, minimum_gap):
            far = gap["high"] if side == "buy" else gap["low"]
            # At least one earlier close on the original side, then a closed crossing.
            if direction * (low[bos]["close"] - far) > 0 and direction * (low[gap["index"]]["close"] - far) <= 0:
                inverse = {**gap, "kind": "inverse_fvg", "inverted_at": low[bos]["timestamp"] + lt}
    fib = low[bos]["close"] + cfg["fib_ratio"] * (extreme - low[bos]["close"]) if bos is not None else None
    fib_confluence = fib is not None and abs(low[-1]["close"] - fib) <= lower_atr * cfg["fib_tolerance_atr"]
    flow_ok = bos is not None and (not cfg["require_ifvg"] or inverse is not None) and (not cfg["require_fib79"] or fib_confluence)
    add(5, "Change in order flow (candle proxy)", flow_ok,
        {"bos_at": low[bos]["timestamp"] + lt if bos is not None else None, "inverse_fvg": inverse,
         "fib_79_level": fib, "fib_ratio": cfg["fib_ratio"], "fib_confluence": fib_confluence,
         "fib_required": cfg["require_fib79"], "ifvg_required": cfg["require_ifvg"], "bos_lookback": cfg["bos_lookback"]})
    zones = []
    if bos is not None:
        if "fvg" in cfg["confluence_types"]:
            zones.extend(_gaps(low, bos, len(low) - 1, side, minimum_gap))
        # Last opposite-color candle before the displacement close; its body is
        # an explicitly defined order-block proxy, qualified by a BOS beyond it.
        for j in range(bos - 1, max(-1, bos - cfg["bos_lookback"] - 1), -1):
            b = low[j]
            if direction * (b["close"] - b["open"]) < 0:
                lo, hi = min(b["open"], b["close"]), max(b["open"], b["close"])
                edge = hi if side == "buy" else lo
                if "order_block" in cfg["confluence_types"] and direction * (low[bos]["close"] - edge) > 0:
                    zones.append({"kind": "order_block", "index": bos, "source_index": j, "low": lo, "high": hi})
                break
        # A pre-sweep same-direction candle body which was closed through in the
        # opposite direction then reclaimed by BOS is a failed-block/breaker proxy.
        for j in range(max(0, (eligible[0] if eligible else 0) - cfg["lookback"]), bos):
            b = low[j]
            if direction * (b["close"] - b["open"]) <= 0:
                continue
            lo, hi = min(b["open"], b["close"]), max(b["open"], b["close"])
            breached = any(x["close"] < lo if side == "buy" else x["close"] > hi for x in low[j + 1:bos])
            reclaimed = low[bos]["close"] > hi if side == "buy" else low[bos]["close"] < lo
            if "breaker_block" in cfg["confluence_types"] and breached and reclaimed:
                zones.append({"kind": "breaker_block", "index": bos, "source_index": j, "low": lo, "high": hi})
    selected = None
    retest_index = len(low) - 2
    for zone in reversed(zones):
        # Distinct retest followed by the newest closed confirmation candle.
        if retest_index <= zone["index"]:
            continue
        retest = low[retest_index]
        overlap = retest["high"] >= zone["low"] and retest["low"] <= zone["high"]
        invalidated = any(b["close"] < zone["low"] if side == "buy" else b["close"] > zone["high"]
                          for b in low[zone["index"] + 1:retest_index + 1])
        if (overlap or not cfg["require_retest"]) and not invalidated:
            selected = {**zone, "equilibrium": (zone["low"] + zone["high"]) / 2,
                        "retest_at": retest["timestamp"] + lt if overlap else None,
                        "equilibrium_touched": retest["low"] <= (zone["low"] + zone["high"]) / 2 <= retest["high"]}
            break
    add(6, "Continuation confluence and retest", selected is not None,
        {"selected_zone": selected, "zones_observed": len(zones), "accepted_types": cfg["confluence_types"], "retest_required": cfg["require_retest"]})
    last = low[-1]
    candle_range = last["high"] - last["low"]
    body = abs(last["close"] - last["open"]) / candle_range if candle_range else 0
    close_position = ((last["close"] - last["low"]) if side == "buy" else (last["high"] - last["close"])) / candle_range if candle_range else 0
    departure = selected is not None and (last["close"] > selected["high"] if side == "buy" else last["close"] < selected["low"])
    candle_ok = departure and direction * (last["close"] - last["open"]) > 0 and body >= cfg["body_ratio"] and close_position >= cfg["close_location"]
    add(7, "Candle confirmation", bool(candle_ok), {"timestamp": now_close, "body_ratio": body, "minimum_body_ratio": cfg["body_ratio"],
                                                    "close_location": close_position, "minimum_close_location": cfg["close_location"], "departure": departure})
    entry = last["close"]
    stop = extreme - direction * lower_atr * cfg["stop_atr_buffer"]
    distance = direction * (entry - stop)
    target = entry + direction * distance * cfg["rr"]
    # Spread cost: a full bid/ask spread across entry + exit. Fees/slippage per side.
    cost_per_unit = entry * (cfg["spread_bps"] + 2 * cfg["fee_bps"] + 2 * cfg["slippage_bps"]) / 10000
    net_rr = (distance * cfg["rr"] - cost_per_unit) / (distance + cost_per_unit) if distance > 0 else None
    invalidation_breached = any(low[j]["low"] < extreme if side == "buy" else low[j]["high"] > extreme for j in eligible)
    structure_ok = (not invalidation_breached and 0 < stop and 0 < target and 0 < distance <= lower_atr * cfg["max_stop_atr"]
                    and net_rr is not None and net_rr >= cfg["min_rr"])
    add(8, "Trade structure and estimated costs", bool(structure_ok),
        {"entry": entry, "stop_loss": stop, "invalidation_level": extreme, "take_profit": target, "risk_per_unit": distance,
         "gross_rr": cfg["rr"], "net_rr_after_estimated_costs": net_rr, "expected_round_trip_cost_per_unit": cost_per_unit,
         "costs_verified": False, "risk_fraction": cfg["risk_fraction"], "invalidation_breached": invalidation_breached,
         "size_formula": "verified account equity * risk_fraction / (stop distance + estimated costs); broker limits applied externally"})
    add(9, "Six-agent consensus and account risk approval", None,
        {"status": "AWAITING_EXTERNAL_SIX_AGENT_AND_RISK_APPROVAL", "execution_authorized": False})
    valid = all(x["passed"] is True for x in check[:8])
    reasons = [x["name"] + " criteria not met" for x in check[:8] if x["passed"] is not True]
    return {"valid": valid, "strategy_valid": valid, "side": side, "entry": entry, "stop_loss": stop, "take_profit": target,
            "invalidation_level": extreme, "checks": check, "reasons": reasons, "levels": levels,
            "metrics": {"higher_atr": atr, "lower_atr": lower_atr, "net_rr": net_rr, "expected_cost_per_unit": cost_per_unit},
            "timestamp": now_close, "sweep_timestamp": sweep_close,
            "setup_id": f"{cfg['market']}:{side}:{sweep_close:.6f}:{level:.12g}", "consensus_required": True,
            "execution_authorized": False, "interpretation": "Measurable closed-candle proxies; actual order flow not observed"}


def analyze_strategy(high: list[dict], low: list[dict], config: dict | None = None) -> dict:
    """Evaluate newest closed lower candle against a prior closed higher sweep.

    ``valid`` validates technical steps 1–8 only. Step 9 is an external gate and
    this module cannot approve or execute an order. Source/freshness validation
    is the ingestion/execution service's responsibility; offline dates are valid.
    """
    cfg = configuration(config)
    higher = validate_candles(high, cfg["lookback"] + 2)
    lower = validate_candles(low, max(cfg["bos_lookback"] + 3, 8))
    ht = _period(higher, cfg.get("higher_interval_seconds"))
    lt = _period(lower, cfg.get("lower_interval_seconds"))
    if ht < 2 * lt or abs(ht / lt - round(ht / lt)) > .00001:
        raise StrategyDataError("Higher timeframe must be an integer multiple at least twice the lower timeframe")
    now_close = lower[-1]["timestamp"] + lt
    # Passing an unclosed HTF candle would create look-ahead. Reject it outright.
    if higher[-1]["timestamp"] + ht > now_close + .001:
        raise StrategyDataError("Higher timeframe contains a candle beyond the latest closed lower candle")
    if lower[0]["timestamp"] >= higher[-1]["timestamp"] + ht or lower[-1]["timestamp"] < higher[0]["timestamp"]:
        raise StrategyDataError("Timeframes do not contain an overlapping observation window")
    candidates = []
    for i in range(len(higher) - 1, cfg["lookback"] - 1, -1):
        sweep = higher[i]
        close = sweep["timestamp"] + ht
        if now_close - close > cfg["max_sweep_age_bars"] * ht:
            break
        prior = higher[:i]
        atr = _atr(prior, cfg["atr_period"])
        if atr <= 0:
            continue
        levels = _levels(prior, cfg, atr)
        margin = atr * cfg["min_sweep_atr"]
        bullish = sweep["low"] < levels["support"] - margin and sweep["close"] > levels["support"]
        bearish = sweep["high"] > levels["resistance"] + margin and sweep["close"] < levels["resistance"]
        if bullish and bearish:
            continue  # two-sided sweep: do not resolve direction arbitrarily
        if bullish or bearish:
            result = _candidate(higher, lower, cfg, ht, lt, i, "buy" if bullish else "sell", levels, atr)
            if result["valid"]:
                return result
            candidates.append(result)
    if candidates:
        # Most complete causal event, with recency as stable tie-breaker.
        return max(candidates, key=lambda r: sum(x["passed"] is True for x in r["checks"][:8]))
    levels = _levels(higher[:-1], cfg, _atr(higher[:-1], cfg["atr_period"]))
    session = _session(now_close, cfg)
    names = ["Key levels", "Market session", "Liquidity sweep", "Lower timeframe", "Change in order flow (candle proxy)",
             "Continuation confluence and retest", "Candle confirmation", "Trade structure and estimated costs", "Six-agent consensus and account risk approval"]
    checks = [{"step": i + 1, "name": name, "passed": True if i == 0 else session["open"] if i == 1 else None if i == 8 else False,
               "evidence": levels if i == 0 else session if i == 1 else {"status": "AWAITING_SWEEP" if i < 8 else "AWAITING_EXTERNAL_SIX_AGENT_AND_RISK_APPROVAL"}}
              for i, name in enumerate(names)]
    return {"valid": False, "strategy_valid": False, "side": None, "entry": None, "stop_loss": None, "take_profit": None,
            "invalidation_level": None, "checks": checks, "reasons": ["No unambiguous significant liquidity sweep within configured age"],
            "levels": levels, "metrics": {}, "timestamp": now_close, "consensus_required": True, "execution_authorized": False,
            "interpretation": "Measurable closed-candle proxies; actual order flow not observed"}
