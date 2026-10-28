"""Read-only Phantom extension handoff, scoped separately from app sessions.

Electron cannot use a system browser's wallet extension. The user approves the
normal injected Phantom connect in that browser; a short-lived, one-use handoff
returns only its public address. No signing interface or wallet secrets exist
here. A browser handoff never grants application authentication or trading rights.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import re
import secrets
import time
from pathlib import Path

from fastapi import Depends, Header, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

HEX64 = re.compile(r"^[a-f0-9]{64}$")
TOKEN_PROGRAMS = (
    "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
    "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb",
)


def valid_address(address):
    alphabet = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    if not isinstance(address, str) or not 32 <= len(address) <= 44:
        return False
    number = 0
    for char in address:
        if char not in alphabet:
            return False
        number = number * 58 + alphabet.index(char)
    return len(address) - len(address.lstrip("1")) + (number.bit_length() + 7) // 8 == 32


async def public_wallet_snapshot(public_key, reader=None):
    """Confirmed public balances; unavailable token results stay unavailable.

    JSON-parsed SPL Token and Token-2022 amounts come directly from Solana RPC.
    Retrieval time is never represented as an on-chain market event timestamp.
    Token labels/prices and completeness beyond the RPC response are not invented.
    """
    from .brokers import SolanaReadOnly, BrokerError
    if not valid_address(public_key):
        raise HTTPException(422, "Invalid public Solana address")
    reader = reader or SolanaReadOnly()
    result = await reader.account(public_key)
    tokens = []
    unavailable = []
    for program in TOKEN_PROGRAMS:
        try:
            response = await reader._rpc("getTokenAccountsByOwner", [
                public_key, {"programId": program},
                {"encoding": "jsonParsed", "commitment": "confirmed"},
            ])
            values = response.get("value") if isinstance(response, dict) else None
            if not isinstance(values, list) or len(values) > 10000:
                raise ValueError("Invalid token account response")
            for account in values:
                info = account["account"]["data"]["parsed"]["info"]
                amount = info["tokenAmount"]
                raw, decimals, mint = amount["amount"], amount["decimals"], info["mint"]
                if (not valid_address(account["pubkey"]) or not valid_address(mint)
                        or info.get("owner") != public_key or type(decimals) is not int
                        or not 0 <= decimals <= 255 or not isinstance(raw, str)
                        or not re.fullmatch(r"\d{1,78}", raw)):
                    raise ValueError("Invalid token balance fields")
                tokens.append({"mint": mint, "token_account": account["pubkey"],
                               "amount_raw": raw, "decimals": decimals,
                               "program": program, "source": "solana-rpc-confirmed"})
        except (BrokerError, ValueError, KeyError, TypeError):
            # A provider outage is not a zero balance. Clear this program's
            # partial result too; valid SOL evidence may still be displayed.
            tokens = [item for item in tokens if item["program"] != program]
            unavailable.append(program)
    return {**result, "network": "mainnet-beta", "token_balances": tokens,
            "token_balances_complete": not unavailable,
            "token_programs_unavailable": unavailable,
            "token_balance_note": "Confirmed public holdings; market values are unavailable.",
            "execution_supported": False, "ownership_verified": False}


class WalletHandoffs:
    """Ephemeral limited capability. Browser authorization alone changes no data."""
    lifetime = 300

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.pending = {}
        self.claim_lock = asyncio.Lock()

    @staticmethod
    def owner(token):
        return hashlib.sha256(token.encode()).hexdigest()

    def _expire(self):
        now = self.clock()
        for key in list(self.pending):
            if self.pending[key]["expires"] <= now:
                del self.pending[key]

    def begin(self, owner):
        self._expire()
        # A new explicit attempt cancels this session's older unfinished attempt.
        for key in list(self.pending):
            if self.pending[key]["owner"] == owner:
                del self.pending[key]
        if len(self.pending) >= 32:
            raise HTTPException(429, "Too many wallet handoffs. Retry after five minutes.")
        identifier, ticket = secrets.token_hex(32), secrets.token_hex(32)
        self.pending[identifier] = {"owner": owner, "ticket_hash": self.owner(ticket),
                                    "expires": self.clock() + self.lifetime,
                                    "state": "pending", "public_key": None}
        return {"handoff_id": identifier, "ticket": ticket,
                "expires_in_seconds": self.lifetime, "external_authorization_required": True,
                "scope": "public-address-only", "execution_supported": False}

    def get(self, identifier, owner=None):
        self._expire()
        record = self.pending.get(identifier) if HEX64.fullmatch(identifier or "") else None
        if record is None or (owner is not None and not hmac.compare_digest(record["owner"], owner)):
            raise HTTPException(404, "Wallet handoff expired or unavailable. Start again in VILLAINTRADE.")
        return record

    def authorize(self, identifier, ticket, public_key):
        record = self.get(identifier)
        if (not HEX64.fullmatch(ticket or "") or not hmac.compare_digest(record["ticket_hash"], self.owner(ticket))):
            raise HTTPException(403, "Invalid wallet handoff authorization")
        if record["state"] != "pending":
            raise HTTPException(409, "Wallet handoff was already used or cancelled")
        if not valid_address(public_key):
            raise HTTPException(422, "Invalid public Solana address")
        record.update(state="authorized", public_key=public_key, ticket_hash="")
        return {"authorized": True, "scope": "public-address-only", "execution_supported": False}

    def status(self, identifier, owner):
        record = self.get(identifier, owner)
        return {"state": record["state"], "public_key": record["public_key"],
                "expires_in_seconds": max(0, int(record["expires"] - self.clock())),
                "execution_supported": False, "ownership_verified": False}

    def cancel(self, identifier, owner):
        record = self.get(identifier, owner)
        record.update(state="cancelled", ticket_hash="", public_key=None)
        return {"cancelled": True}


class HandoffAuthorization(BaseModel):
    model_config = ConfigDict(extra="forbid")
    handoff_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    public_key: str = Field(min_length=32, max_length=44)


def install_wallet_routes(app, runtime, session):
    """Install on the existing local-only origin-checked FastAPI app."""
    manager = WalletHandoffs()
    app.state.wallet_handoffs = manager
    prefix = "/api/final/accounts/phantom/handoff"

    @app.get("/wallet/connect")
    async def wallet_authorization_page():
        return FileResponse(Path(__file__).resolve().parents[1] / "public" / "wallet-connect.html")

    @app.post("/api/final/accounts/phantom/refresh")
    async def refresh_wallet(token=Depends(session)):
        prior = runtime.store.get("phantom")
        if not isinstance(prior, dict) or not valid_address(prior.get("public_key")):
            raise HTTPException(409, "No public wallet address is connected")
        snapshot = await public_wallet_snapshot(prior["public_key"])
        current = runtime.store.get("phantom")
        if not isinstance(current, dict) or current.get("public_key") != prior["public_key"]:
            raise HTTPException(409, "Wallet connection changed while retrieving balances")
        runtime.store.set("phantom", {**prior, "balance": snapshot, "stale": False})
        return {"snapshot": snapshot, "execution_supported": False}

    @app.post(prefix)
    async def begin(token=Depends(session)):
        return manager.begin(manager.owner(token))

    @app.post(prefix + "/authorize")
    async def authorize(body: HandoffAuthorization, authorization: str = Header(default="")):
        # This capability is intentionally NOT a VILLAINTRADE session. It can
        # return one public address, but cannot read account/AI/broker state.
        if not authorization.startswith("WalletHandoff "):
            raise HTTPException(403, "Wallet handoff authorization required")
        return manager.authorize(body.handoff_id, authorization[14:], body.public_key)

    @app.get(prefix + "/{identifier}")
    async def status(identifier: str, token=Depends(session)):
        return manager.status(identifier, manager.owner(token))

    @app.post(prefix + "/{identifier}/claim")
    async def claim(identifier: str, token=Depends(session)):
        async with manager.claim_lock:
            owner = manager.owner(token)
            record = manager.get(identifier, owner)
            if record["state"] == "completed":
                return manager.status(identifier, owner)
            if record["state"] != "authorized":
                raise HTTPException(409, "Authorize the connection in Phantom before returning to VILLAINTRADE")
            snapshot = await public_wallet_snapshot(record["public_key"])
            # The session must still be valid after external RPC and cancellation
            # or a new connect must never restore a revoked/older public address.
            runtime.security.verify(token)
            if manager.get(identifier, owner) is not record or record["state"] != "authorized":
                raise HTTPException(409, "Wallet handoff changed while retrieving public balances")
            runtime.store.set("phantom", {"public_key": record["public_key"], "balance": snapshot,
                                           "signing": "user_wallet_only", "ownership_verified": False,
                                           "stale": False, "connection_method": "phantom-extension-handoff"})
            runtime.store.event("public_wallet_connected", {"method": "phantom-extension-handoff", "execution_supported": False})
            record["state"] = "completed"
            return manager.status(identifier, owner)

    @app.post(prefix + "/{identifier}/cancel")
    async def cancel(identifier: str, token=Depends(session)):
        return manager.cancel(identifier, manager.owner(token))
