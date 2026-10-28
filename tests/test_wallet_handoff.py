"""Phantom read-only handshake fixtures: no external wallet, RPC or signing."""
import asyncio
import hashlib
import json
import time
from types import SimpleNamespace

import httpx
import pytest
from fastapi import Depends, FastAPI, Header, HTTPException

from vtcore.security import Security
from vtcore.store import Store
from vtcore.wallet import WalletHandoffs, install_wallet_routes, public_wallet_snapshot, valid_address, TOKEN_PROGRAMS

ADDRESS = "11111111111111111111111111111111"
MINT = "So11111111111111111111111111111111111111112"


def test_address_requires_exactly_32_decoded_bytes():
    assert valid_address(ADDRESS)
    assert valid_address(MINT)
    for value in (None, "x", "1" * 31, "1" * 33, "0" * 32, "1" * 45):
        assert not valid_address(value)


def test_handoff_one_use_private_owner_expiration_and_no_session_storage():
    now = [100.0]
    manager = WalletHandoffs(clock=lambda: now[0])
    original_session = "engineering-session-not-a-wallet-credential"
    owner = manager.owner(original_session)
    first = manager.begin(owner)
    assert original_session not in json.dumps(manager.pending)
    assert first["ticket"] not in json.dumps(manager.pending)
    with pytest.raises(HTTPException) as wrong_owner:
        manager.status(first["handoff_id"], manager.owner("another-session"))
    assert wrong_owner.value.status_code == 404
    with pytest.raises(HTTPException) as invalid_ticket:
        manager.authorize(first["handoff_id"], "f" * 64, ADDRESS)
    assert invalid_ticket.value.status_code == 403
    assert manager.authorize(first["handoff_id"], first["ticket"], ADDRESS)["execution_supported"] is False
    with pytest.raises(HTTPException) as replay:
        manager.authorize(first["handoff_id"], first["ticket"], ADDRESS)
    assert replay.value.status_code == 403
    assert manager.status(first["handoff_id"], owner)["state"] == "authorized"
    now[0] += 301
    with pytest.raises(HTTPException) as expired:
        manager.status(first["handoff_id"], owner)
    assert expired.value.status_code == 404


def test_new_attempt_and_cancellation_invalidate_old_capabilities():
    manager = WalletHandoffs()
    owner = manager.owner("session")
    first, second = manager.begin(owner), manager.begin(owner)
    with pytest.raises(HTTPException):
        manager.authorize(first["handoff_id"], first["ticket"], ADDRESS)
    manager.cancel(second["handoff_id"], owner)
    with pytest.raises(HTTPException):
        manager.authorize(second["handoff_id"], second["ticket"], ADDRESS)
    assert manager.status(second["handoff_id"], owner)["state"] == "cancelled"


def test_handoff_capacity_is_bounded_with_actionable_failure():
    manager = WalletHandoffs()
    for number in range(32):
        manager.begin(manager.owner(str(number)))
    with pytest.raises(HTTPException) as exc:
        manager.begin(manager.owner("over-limit"))
    assert exc.value.status_code == 429
    assert len(manager.pending) == 32


class Reader:
    def __init__(self, fail_program=None, malformed=False):
        self.calls = []
        self.fail_program = fail_program
        self.malformed = malformed

    async def account(self, key):
        self.calls.append(("getBalance", key))
        return {"public_key": key, "balance": 1.25, "lamports": 1250000000,
                "source": "solana-rpc-confirmed", "timestamp": time.time(),
                "timestamp_verified": False}

    async def _rpc(self, method, params):
        self.calls.append((method, params))
        program = params[1]["programId"]
        if program == self.fail_program:
            from vtcore.brokers import BrokerError
            raise BrokerError("RPC failure fixture")
        info = {"owner": ADDRESS, "mint": MINT,
                "tokenAmount": {"amount": "18446744073709551615", "decimals": 9}}
        if self.malformed:
            info["tokenAmount"]["amount"] = "invented"
        return {"value": [{"pubkey": ADDRESS, "account": {"data": {"parsed": {"info": info}}}}]}


@pytest.mark.asyncio
async def test_snapshot_preserves_raw_token_precision_and_uses_official_read_methods():
    reader = Reader()
    snapshot = await public_wallet_snapshot(ADDRESS, reader)
    assert snapshot["balance"] == 1.25
    assert len(snapshot["token_balances"]) == 2
    assert snapshot["token_balances"][0]["amount_raw"] == "18446744073709551615"
    assert snapshot["token_balances_complete"]
    assert not snapshot["execution_supported"] and not snapshot["ownership_verified"]
    assert snapshot["network"] == "mainnet-beta"
    assert [call[0] for call in reader.calls] == ["getBalance", "getTokenAccountsByOwner", "getTokenAccountsByOwner"]
    assert reader.calls[1][1][2] == {"encoding": "jsonParsed", "commitment": "confirmed"}


@pytest.mark.asyncio
async def test_token_outage_or_invalid_amount_is_incomplete_not_zero():
    outage = await public_wallet_snapshot(ADDRESS, Reader(fail_program=TOKEN_PROGRAMS[1]))
    assert outage["balance"] == 1.25
    assert len(outage["token_balances"]) == 1
    assert outage["token_balances_complete"] is False
    assert outage["token_programs_unavailable"] == [TOKEN_PROGRAMS[1]]
    malformed = await public_wallet_snapshot(ADDRESS, Reader(malformed=True))
    assert malformed["token_balances"] == []
    assert malformed["token_balances_complete"] is False


@pytest.mark.asyncio
async def test_invalid_public_key_never_reaches_rpc():
    reader = Reader()
    with pytest.raises(HTTPException):
        await public_wallet_snapshot("1" * 33, reader)
    assert reader.calls == []


@pytest.fixture
def wallet_app(tmp_path):
    store = Store(tmp_path / "wallet.sqlite")
    security = Security(tmp_path / "wallet.sqlite", tmp_path / "security")
    password = "engineering-wallet-session-password"
    security.setup(password)
    token = security.login(password)["token"]
    another = security.login(password)["token"]
    runtime = SimpleNamespace(store=store, security=security)
    app = FastAPI()

    async def session(authorization: str = Header(default="")):
        if not authorization.startswith("Bearer "):
            raise HTTPException(401, "Authentication required")
        key = authorization[7:]
        try:
            security.verify(key)
        except ValueError:
            raise HTTPException(401, "Session revoked") from None
        return key

    install_wallet_routes(app, runtime, session)
    return app, runtime, token, another


@pytest.mark.asyncio
async def test_browser_approval_cannot_authenticate_or_mutate_until_owner_claims(wallet_app, monkeypatch):
    app, runtime, token, another = wallet_app
    async def snapshot(key):
        return {"public_key": key, "balance": 1.5, "source": "fixture-confirmed-RPC", "timestamp": time.time()}
    monkeypatch.setattr("vtcore.wallet.public_wallet_snapshot", snapshot)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000") as client:
        owner = {"Authorization": "Bearer " + token}
        assert (await client.post("/api/final/accounts/phantom/handoff")).status_code == 401
        request = (await client.post("/api/final/accounts/phantom/handoff", headers=owner)).json()
        base = "/api/final/accounts/phantom/handoff/" + request["handoff_id"]
        handoff = {"Authorization": "WalletHandoff " + request["ticket"]}
        assert (await client.get(base, headers=handoff)).status_code == 401
        response = await client.post("/api/final/accounts/phantom/handoff/authorize", headers=handoff,
                                     json={"handoff_id": request["handoff_id"], "public_key": ADDRESS})
        assert response.status_code == 200
        assert runtime.store.get("phantom") is None
        assert (await client.post(base + "/claim", headers={"Authorization": "Bearer " + another})).status_code == 404
        response = await client.post(base + "/claim", headers=owner)
        assert response.status_code == 200 and response.json()["state"] == "completed"
        wallet = runtime.store.get("phantom")
        assert wallet["public_key"] == ADDRESS and wallet["balance"]["balance"] == 1.5
        assert wallet["ownership_verified"] is False
        assert "ticket" not in json.dumps(runtime.store.events())
        assert request["ticket"] not in runtime.store.path.read_bytes().decode("latin1")
        # An uncertain repeated claim does not create a second mutation/event.
        assert (await client.post(base + "/claim", headers=owner)).status_code == 200
        assert len(runtime.store.events()) == 1


@pytest.mark.asyncio
async def test_revoked_session_cannot_claim_and_no_unauthenticated_refresh(wallet_app, monkeypatch):
    app, runtime, token, _ = wallet_app
    called = []
    async def snapshot(key):
        called.append(key)
        return {"balance": 2}
    monkeypatch.setattr("vtcore.wallet.public_wallet_snapshot", snapshot)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000") as client:
        headers = {"Authorization": "Bearer " + token}
        attempt = (await client.post("/api/final/accounts/phantom/handoff", headers=headers)).json()
        manager = app.state.wallet_handoffs
        manager.authorize(attempt["handoff_id"], attempt["ticket"], ADDRESS)
        runtime.security.logout(token)
        assert (await client.post("/api/final/accounts/phantom/handoff/" + attempt["handoff_id"] + "/claim", headers=headers)).status_code == 401
        assert (await client.post("/api/final/accounts/phantom/refresh")).status_code == 401
        assert runtime.store.get("phantom") is None and called == []


@pytest.mark.asyncio
async def test_cancel_during_rpc_never_reconnects(wallet_app, monkeypatch):
    app, runtime, token, _ = wallet_app
    started, proceed = asyncio.Event(), asyncio.Event()
    async def snapshot(key):
        started.set()
        await proceed.wait()
        return {"balance": 2}
    monkeypatch.setattr("vtcore.wallet.public_wallet_snapshot", snapshot)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000") as client:
        headers = {"Authorization": "Bearer " + token}
        attempt = (await client.post("/api/final/accounts/phantom/handoff", headers=headers)).json()
        base = "/api/final/accounts/phantom/handoff/" + attempt["handoff_id"]
        app.state.wallet_handoffs.authorize(attempt["handoff_id"], attempt["ticket"], ADDRESS)
        claim = asyncio.create_task(client.post(base + "/claim", headers=headers))
        await started.wait()
        assert (await client.post(base + "/cancel", headers=headers)).status_code == 200
        proceed.set()
        assert (await claim).status_code == 409
        assert runtime.store.get("phantom") is None


def test_real_wallet_dom_behaviors_without_signing(tmp_path):
    import subprocess
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    outcome = subprocess.run(["node", "--test", "tests/wallet_handoff_dom.cjs"], cwd=root,
                             capture_output=True, text=True, timeout=20)
    assert outcome.returncode == 0, outcome.stdout + outcome.stderr
