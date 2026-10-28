"""Read-only Solana spot-pair observations from documented DEX Screener API.

Source: https://docs.dexscreener.com/api/reference
Only the fixed public host is queried. Quotes/fees/token authorities are NOT provided
by this source, and source event timestamp is NOT known.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import re
import time
from typing import Any

import httpx

SOLANA_ADDRESS = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")
API_BASE = "https://api.dexscreener.com/token-pairs/v1/solana/"


class MarketUnavailable(RuntimeError):
    """A source failed or did not provide reliable required data."""


@dataclass(frozen=True)
class Evidence:
    mint: str
    pair: str
    dex: str
    observed_at: str
    source_url: str
    price_usd: Decimal
    liquidity_usd: Decimal
    volume_h24_usd: Decimal | None
    volume_h1_usd: Decimal | None
    change_h1_pct: Decimal | None
    change_h24_pct: Decimal | None
    buys_h1: int | None
    sells_h1: int | None
    pair_created_ms: int | None
    # Dex Screener endpoint does not expose an authoritative last-trade timestamp.
    market_tick_timestamp_verified: bool = False


def _decimal(x: Any) -> Decimal | None:
    if x is None or isinstance(x, bool):
        return None
    try:
        v = Decimal(str(x))
        return v if v.is_finite() else None
    except (ValueError, TypeError, InvalidOperation):
        return None


def _nonnegative(x: Any) -> Decimal | None:
    v = _decimal(x)
    return v if v is not None and v >= 0 else None


def _count(x: Any) -> int | None:
    if isinstance(x, bool) or not isinstance(x, int) or x < 0:
        return None
    return x


def _mapping(x: Any) -> dict:
    return x if isinstance(x, dict) else {}


def normalize_pairs(mint: str, pairs: Any, observed_at: str) -> Evidence:
    """Reject mismatched chain/token and unusable prices rather than inventing them."""
    if not SOLANA_ADDRESS.fullmatch(mint):
        raise MarketUnavailable("Invalid Solana public mint address")
    if not isinstance(pairs, list):
        raise MarketUnavailable("Market provider returned an invalid payload")

    acceptable: list[tuple[Decimal, dict]] = []
    for obj in pairs:
        if not isinstance(obj, dict) or obj.get("chainId") != "solana":
            continue
        tokens = [_mapping(obj.get("baseToken")), _mapping(obj.get("quoteToken"))]
        if mint not in {x.get("address") for x in tokens}:
            continue
        # 'priceUsd' is price of base token, so reject when queried token is quote.
        if tokens[0].get("address") != mint:
            continue
        liq = _nonnegative(_mapping(obj.get("liquidity")).get("usd"))
        price = _decimal(obj.get("priceUsd"))
        pair_addr = obj.get("pairAddress")
        if not (price is not None and price > 0 and liq is not None
                and isinstance(pair_addr, str) and SOLANA_ADDRESS.fullmatch(pair_addr)):
            continue
        acceptable.append((liq, obj))
    if not acceptable:
        raise MarketUnavailable("No valid Solana base-token pair with a verified quote")
    # Highest observed liquidity, not necessarily best executable route.
    liq, pair = max(acceptable, key=lambda item: item[0])
    volume = _mapping(pair.get("volume"))
    change = _mapping(pair.get("priceChange"))
    transactions = _mapping(_mapping(pair.get("txns")).get("h1"))
    created = pair.get("pairCreatedAt")
    if isinstance(created, bool) or not isinstance(created, int) or created <= 0:
        created = None
    return Evidence(
        mint=mint, pair=pair["pairAddress"], dex=str(pair.get("dexId") or "UNKNOWN")[:50],
        observed_at=observed_at, source_url=API_BASE + mint,
        price_usd=_decimal(pair["priceUsd"]), liquidity_usd=liq,
        volume_h24_usd=_nonnegative(volume.get("h24")),
        volume_h1_usd=_nonnegative(volume.get("h1")),
        change_h1_pct=_decimal(change.get("h1")),
        change_h24_pct=_decimal(change.get("h24")),
        buys_h1=_count(transactions.get("buys")),
        sells_h1=_count(transactions.get("sells")),
        pair_created_ms=created,
    )


class SolanaMarketReader:
    """Serialized, cached, rate-limited reads; never talks to any wallet/RPC."""
    def __init__(self, *, ttl_seconds: float = 20, min_interval_seconds: float = 1):
        self.ttl = ttl_seconds
        self.min_interval = min_interval_seconds
        self.cache: dict[str, tuple[float, Evidence]] = {}
        self.next_allowed = 0.0
        self.lock = asyncio.Lock()

    async def fetch(self, mint: str) -> Evidence:
        if not SOLANA_ADDRESS.fullmatch(mint):
            raise MarketUnavailable("Invalid Solana public mint address")
        async with self.lock:
            now = time.monotonic()
            cached = self.cache.get(mint)
            if cached is not None and now - cached[0] < self.ttl:
                return cached[1]
            delay = max(0.0, self.next_allowed - now)
            if delay:
                await asyncio.sleep(delay)
            self.next_allowed = time.monotonic() + self.min_interval
            try:
                async with httpx.AsyncClient(timeout=httpx.Timeout(8.0), follow_redirects=False) as client:
                    response = await client.get(API_BASE + mint, headers={"Accept": "application/json"})
                    if response.status_code == 429:
                        raise MarketUnavailable("Market source rate limited; no observation available")
                    response.raise_for_status()
                    payload = response.json()
            except MarketUnavailable:
                raise
            except (httpx.HTTPError, ValueError):
                raise MarketUnavailable("Market data source unreachable or invalid") from None
            observed_at = datetime.now(timezone.utc).isoformat()
            result = normalize_pairs(mint, payload, observed_at)
            self.cache[mint] = (time.monotonic(), result)
            return result
