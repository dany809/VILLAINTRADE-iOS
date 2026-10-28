"""Stage 8 safe diagnostics tests. No signing, transactions, or provider secrets."""
import ast
from pathlib import Path
from unittest.mock import AsyncMock, patch
import asyncio
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]


def test_separate_solana_and_base_health():
    html=(ROOT/'index.html').read_text(encoding='utf-8')
    assert 'id="healthSolanaDot"' in html
    assert 'api("/solana/readiness")' in html
    assert 'Base backend wallet (not Phantom)' in html
    assert '0x API (Base swaps only)' in html
    assert 'Configured (not verified)' in html
    assert 'Phantom separate' in html


def test_stage8_does_not_touch_execution_logic():
    src=(ROOT/'main.py').read_text(encoding='utf-8')
    assert 'automatic_live_execution_ready": False' in src
    assert 'agent_mode": "monitoring_only"' in src
    assert '@app.post("/swap/execute")' in src
    assert 'TRADING_ENABLED=false' in (ROOT/'.env.example').read_text()
    assert 'TRADING_PRIVATE_KEY=' not in (ROOT/'.env.example').read_text()


def test_solana_readiness_rejects_rpc_error(monkeypatch):
    import solana_readiness as m
    m._CACHE["expires"] = 0
    m._CACHE["payload"] = None
    with patch.object(m, '_check', AsyncMock(return_value={"ready": False, "rpc_connected": False, "mode":"read_only"})):
        result = asyncio.run(m.solana_readiness())
        assert result["rpc_connected"] is False
        assert result["mode"] == "read_only"


def test_solana_readiness_cache_prevents_repeated_requests():
    import solana_readiness as m
    m._CACHE["expires"] = 0
    m._CACHE["payload"] = None
    fake=AsyncMock(return_value={"ready": True, "rpc_connected": True, "mode": "read_only"})
    async def twice():
        with patch.object(m, '_check', fake):
            a=await m.solana_readiness()
            b=await m.solana_readiness()
            return a,b
    a,b=asyncio.run(twice())
    assert fake.await_count == 1
    assert a==b


def test_solana_readiness_has_no_execution_operations():
    src=(ROOT/'solana_readiness.py').read_text(encoding='utf-8')
    tree=ast.parse(src)
    assert 'getHealth' in src
    assert 'sendTransaction' not in src
    assert 'signTransaction' not in src
    assert 'private_key' not in src
    assert tree
