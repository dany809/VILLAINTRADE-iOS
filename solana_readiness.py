"""Public read-only Solana RPC readiness check with brief cached results.

Never signs, simulates, submits, or broadcasts a transaction.
"""
from __future__ import annotations
import asyncio
import logging
import time
from typing import Any

import httpx
from fastapi import APIRouter
from solana_wallet_readonly import rpc_endpoint

router = APIRouter(prefix="/solana", tags=["Solana read-only diagnostics"])
log = logging.getLogger("villaintrade.solana_readiness")
_LOCK = asyncio.Lock()
_CACHE: dict[str, Any] = {"expires": 0, "payload": None}


async def _check() -> dict[str, Any]:
    # Fixed configuration on the backend, not caller-controlled URL.
    try:
        url = rpc_endpoint()
    except Exception:
        return {"ready": False, "network": "solana-mainnet-beta", "rpc_connected": False,
                "mode": "read_only", "reason": "invalid Solana RPC configuration"}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(7.0, connect=3.0)) as client:
            response = await client.post(url, json={
                "jsonrpc": "2.0", "id": 1, "method": "getHealth"
            }, headers={"Content-Type": "application/json"})
            response.raise_for_status()
            data = response.json()
        if not isinstance(data, dict) or data.get("result") != "ok" or data.get("error"):
            return {"ready": False, "network": "solana-mainnet-beta", "rpc_connected": False,
                    "mode": "read_only", "reason": "RPC did not report a healthy node"}
        return {"ready": True, "network": "solana-mainnet-beta", "rpc_connected": True,
                "mode": "read_only", "reason": None}
    except (httpx.HTTPError, ValueError, TypeError) as exc:
        log.info("Solana RPC health check unavailable: %s", type(exc).__name__)
        return {"ready": False, "network": "solana-mainnet-beta", "rpc_connected": False,
                "mode": "read_only", "reason": "RPC endpoint unavailable or rate limited"}


@router.get("/readiness")
async def solana_readiness() -> dict[str, Any]:
    if time.monotonic() < _CACHE["expires"] and _CACHE["payload"] is not None:
        return dict(_CACHE["payload"])
    async with _LOCK:
        if time.monotonic() >= _CACHE["expires"] or _CACHE["payload"] is None:
            _CACHE["payload"] = await _check()
            _CACHE["expires"] = time.monotonic() + 30.0
        return dict(_CACHE["payload"])
