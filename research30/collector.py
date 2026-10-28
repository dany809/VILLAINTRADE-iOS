"""Rate-limited, READ-ONLY candidate observations from public fixed endpoints."""
from __future__ import annotations
import asyncio
from datetime import datetime, timezone
import httpx

from research.market_data import SOLANA_ADDRESS, SolanaMarketReader, MarketUnavailable
from .core import Study, MAX_SCAN_CANDIDATES

DISCOVERY = 'https://api.dexscreener.com/token-profiles/latest/v1'


async def latest_profiles(maximum=6):
    if not 1 <= maximum <= 12:
        raise ValueError('Candidate discovery limit is 1-12')
    async with httpx.AsyncClient(timeout=httpx.Timeout(10), follow_redirects=False) as client:
        response = await client.get(DISCOVERY, headers={'Accept':'application/json'})
        response.raise_for_status()
        payload = response.json()
    if not isinstance(payload, list):
        raise ValueError('Malformed provider profile response')
    mints = []
    for item in payload:
        if not isinstance(item, dict) or item.get('chainId') != 'solana':
            continue
        mint = item.get('tokenAddress')
        if isinstance(mint, str) and SOLANA_ADDRESS.fullmatch(mint) and mint not in mints:
            mints.append(mint)
        if len(mints) >= maximum:
            break
    return mints


def categorize(reason: Exception, prefix: str) -> str:
    """Classify source failures without exposing raw HTTP bodies or secrets."""
    message = str(reason).lower()
    if isinstance(reason, httpx.HTTPStatusError) and reason.response.status_code == 429:
        return prefix + '_RATE_LIMIT'
    if 'rate limit' in message or '429' in message:
        return prefix + '_RATE_LIMIT'
    if 'no valid' in message or 'no pair' in message or 'no quote' in message:
        return prefix + '_NO_PAIR'
    if isinstance(reason, (ValueError,)) or 'invalid' in message or 'malformed' in message:
        return prefix + '_INVALID'
    if isinstance(reason, (httpx.TimeoutException, httpx.ConnectError, OSError)):
        return prefix + '_NETWORK'
    return prefix + '_UNAVAILABLE'


async def scan_once(study: Study, *, discover=True, limit=6):
    if not study.metadata():
        raise RuntimeError('Initialize the study first')
    new_candidates = 0
    if discover:
        try:
            discovered = await latest_profiles(limit)
            for mint in discovered:
                if study.add_token(mint, source='latest_profile_listing', profile=True):
                    new_candidates += 1
        except (ValueError, httpx.HTTPError, OSError) as error:
            study.log(categorize(error, 'DISCOVERY'), 'Profile feed unavailable; no tokens invented')
    candidates = study.scan_targets(limit=MAX_SCAN_CANDIDATES)
    reader = SolanaMarketReader(ttl_seconds=0, min_interval_seconds=1)
    stats = {'candidates':len(candidates), 'new_candidates':new_candidates,
             'catalog_total':len(study.tokens()), 'inserted':0, 'missing':0, 'duplicate':0}
    for mint in candidates:
        try:
            evidence = await reader.fetch(mint)
            was_inserted = study.insert(evidence)
            stats['inserted' if was_inserted else 'duplicate'] += 1
        except (MarketUnavailable, ValueError, RuntimeError, httpx.HTTPError, OSError) as error:
            stats['missing'] += 1
            study.log(categorize(error, 'FETCH'), f'Public mint {mint}: observation unavailable')
    study.log('SCAN_OK',f"Research scan: {stats['inserted']} quotes, {stats['missing']} unavailable")
    return stats
