"""Public Solana address balance lookup for Phantom's READ-ONLY wallet view.

No signer, swap, transaction submission, credentials, or account access.
This module is independent from the user's unverified legacy Solana modules.
"""
from __future__ import annotations

import logging
import os
from decimal import Decimal
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/solana", tags=["Solana public wallet view"])
logger = logging.getLogger("villaintrade.public_solana_balance")

_BASE58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_BASE58_INDEX = {c: i for i, c in enumerate(_BASE58)}
_DEFAULT_RPC = "https://api.mainnet-beta.solana.com"


def validate_solana_pubkey(address: str) -> bool:
    """Ensure a base58 address decodes to exactly 32 bytes, without extra deps."""
    if not isinstance(address, str) or not 32 <= len(address) <= 44:
        return False
    value = 0
    for char in address:
        digit = _BASE58_INDEX.get(char)
        if digit is None:
            return False
        value = value * 58 + digit
    # Retain leading zero bytes encoded as '1'.
    zero_prefix = len(address) - len(address.lstrip("1"))
    decoded_bytes = (value.bit_length() + 7) // 8
    return zero_prefix + decoded_bytes == 32


def rpc_endpoint() -> str:
    url = os.getenv("SOLANA_READONLY_RPC_URL", _DEFAULT_RPC).strip()
    parts = urlparse(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password or parts.fragment:
        raise HTTPException(503, "Solana read-only RPC configuration is invalid; HTTPS URL required.")
    return url


@router.get("/balance/{address}")
async def public_sol_balance(address: str):
    """Fetch a public balance. Does not authenticate, connect, or control wallet."""
    if not validate_solana_pubkey(address):
        raise HTTPException(422, "Invalid public Solana address (expected 32 decoded bytes).")

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(8, connect=4)) as client:
            response = await client.post(
                rpc_endpoint(),
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "getBalance",
                    "params": [address, {"commitment": "confirmed"}],
                },
                headers={"Content-Type": "application/json"},
            )
            response.raise_for_status()
            result = response.json()
    except HTTPException:
        raise
    except (httpx.RequestError, httpx.HTTPStatusError, ValueError) as exc:
        logger.warning("Read-only Solana balance provider unavailable: %s", type(exc).__name__)
        raise HTTPException(502, "Solana balance service unavailable. Check RPC configuration and connectivity.") from None

    if not isinstance(result, dict) or result.get("error") or "result" not in result:
        raise HTTPException(502, "Solana RPC returned an invalid balance response.")

    response_body = result.get("result")
    lamports = response_body.get("value") if isinstance(response_body, dict) else None
    # Boolean is also an int in Python; exclude it, and reject out-of-range values.
    if type(lamports) is not int or not 0 <= lamports <= (2**64 - 1):
        raise HTTPException(502, "Solana RPC returned an invalid balance value.")

    return {
        "address": address,
        "lamports": lamports,
        "balance_sol": str(Decimal(lamports) / Decimal(1_000_000_000)),
        "network": "mainnet-beta",
        "readonly": True,
        "signed": False,
    }
