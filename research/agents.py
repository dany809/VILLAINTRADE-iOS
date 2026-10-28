"""Six independent read-only evidence interpreters; all execution remains blocked.

This is NOT a trading or buy-signal generator. No agent can cause wallet activity.
"""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
from decimal import Decimal
from .market_data import Evidence

AGENTS = {
    "Alpha": "Momentum and potential breakouts",
    "Bravo": "Independent risk and veto assessment",
    "Charlie": "Market direction and regime analysis",
    "Delta": "Token provenance and security screening",
    "Echo": "Liquidity and execution feasibility",
    "Foxtrot": "Independent contrarian hypotheses",
}


def _value(num: Decimal | int | None) -> str | None:
    return str(num) if num is not None else None


def evaluate(e: Evidence, *, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    try:
        obs = datetime.fromisoformat(e.observed_at)
        age = (now - obs).total_seconds() if obs.tzinfo is not None else float("inf")
    except (ValueError, TypeError):
        age = float("inf")
    # Provider response lacks an authenticated tick timestamp; never call this
    # execution-grade live market data, even when HTTP response is recent.
    stale = age < -5 or age > 90
    findings = []

    def report(name: str, observation: str, evidence: dict,
               blockers: list[str], severity: str = "UNKNOWN") -> None:
        all_blockers = (["Observation timestamp too old or invalid"] if stale else []) + blockers
        findings.append({
            "name": name,
            "role": AGENTS[name],
            "action": "HOLD",
            "severity": "DATA_STALE" if stale else severity,
            "observation": observation,
            "evidence": evidence,
            "blockers": all_blockers,
            "execution_approved": False,
        })

    a = e.change_h1_pct
    b = e.change_h24_pct
    if a is None or e.volume_h1_usd is None:
        alpha_obs = "One-hour momentum cannot be evaluated from available fields."
    elif a > 0:
        alpha_obs = "One-hour price change is positive; breakout is unverified."
    elif a < 0:
        alpha_obs = "One-hour price change is negative; no verified reversal."
    else:
        alpha_obs = "One-hour price change is flat."
    report("Alpha", alpha_obs,
           {"change_h1_pct": _value(a), "volume_h1_usd": _value(e.volume_h1_usd),
            "buys_h1": e.buys_h1, "sells_h1": e.sells_h1},
           ["OHLCV candle highs and independent volume history required for breakout confirmation"],
           "LIMITED_EVIDENCE")

    if e.liquidity_usd < Decimal("50000"):
        br = "Observed pool liquidity below $50,000 review threshold."
        sev = "RISK_FLAG"
    else:
        br = "Pool liquidity alone does not establish portfolio safety."
        sev = "UNKNOWN"
    report("Bravo", br, {"liquidity_usd": _value(e.liquidity_usd)},
           ["Wallet balances, current exposure, drawdown and correlated positions unavailable",
            "Trade approval is impossible without independent security checks"], sev)

    trend = "Unavailable: both h1 and h24 changes are required."
    if a is not None and b is not None:
        trend = "Short and daily changes align upward." if a > 0 and b > 0 else (
            "Short and daily changes align downward." if a < 0 and b < 0 else
            "Short and daily changes are mixed or flat.")
    report("Charlie", trend,
           {"change_h1_pct": _value(a), "change_h24_pct": _value(b)},
           ["Multi-timeframe OHLCV and broader market regime data unavailable"], "LIMITED_EVIDENCE")

    report("Delta", "Token mint/freeze authority, holders, and suspicious behavior are not verified.",
           {"pair_created_ms": e.pair_created_ms, "dex": e.dex},
           ["Missing independently verified mint/freeze authorities, holder concentration and token safety analysis"],
           "SECURITY_UNVERIFIED")

    report("Echo", "Observed pool depth is not a simulated executable Jupiter route.",
           {"liquidity_usd": _value(e.liquidity_usd),
            "volume_h24_usd": _value(e.volume_h24_usd),
            "price_usd": _value(e.price_usd)},
           ["No authenticated Jupiter route quote, fees, simulated slippage or transaction simulation",
            "No independently verified recent market tick timestamp"],
           "EXECUTION_UNVERIFIED")

    foxtrot = "Contrarian reversal not verifiable with these two change windows."
    if a is not None and b is not None and a > 0 and b < 0:
        foxtrot = "An h1 uptick against an h24 decline is observable; mean reversion remains unproven."
    report("Foxtrot", foxtrot,
           {"change_h1_pct": _value(a), "change_h24_pct": _value(b)},
           ["No independent reversal confirmation, order book or statistical baseline"],
           "HYPOTHESIS_ONLY")

    return {
        "chain": "solana",
        "mode": "READ_ONLY_RESEARCH",
        "execution_allowed": False,
        "decision": "HOLD",
        "decision_reason": "Security, independent approval, executable quotes and verified ticks unavailable.",
        "source": e.source_url,
        "observed_at": e.observed_at,
        "provider_tick_timestamp_verified": False,
        "market": {
            "mint": e.mint, "pair": e.pair, "dex": e.dex,
            "price_usd": _value(e.price_usd),
            "liquidity_usd": _value(e.liquidity_usd),
        },
        "agents": findings,
    }
