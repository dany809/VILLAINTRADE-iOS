"""Authenticated read-only research route; does NOT send swaps or sign orders."""
from __future__ import annotations
import hmac
import os
from fastapi import APIRouter, Depends, Header, HTTPException
from research.agents import evaluate
from research.market_data import SolanaMarketReader, MarketUnavailable

router = APIRouter(prefix="/solana/research", tags=["Solana research (read only)"])
reader = SolanaMarketReader()


def authenticated(x_api_key: str | None = Header(default=None)) -> None:
    secret = os.environ.get("API_ACCESS_KEY", "")
    if not secret:
        raise HTTPException(503, "Local API authentication is not configured")
    if not x_api_key or not hmac.compare_digest(x_api_key, secret):
        raise HTTPException(401, "Invalid or missing API key")


@router.get("/{mint}", dependencies=[Depends(authenticated)])
async def inspect_solana_token(mint: str):
    try:
        observation = await reader.fetch(mint)
    except MarketUnavailable as exc:
        # Details contain no upstream response body, credentials, or source payload.
        raise HTTPException(status_code=503, detail=str(exc)) from None
    return evaluate(observation)
