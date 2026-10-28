"""Regression test for Stage 7 FastAPI route registration crash.

No RPC, wallets, transactions, or credentials are used.
"""
import ast
from pathlib import Path
from types import SimpleNamespace

SRC = (Path(__file__).resolve().parents[1] / "main.py").read_text(encoding="utf-8")


def _guard_expression():
    tree = ast.parse(SRC)
    for node in ast.walk(tree):
        if isinstance(node, ast.If) and ast.get_source_segment(SRC, node.test) == (
            'not any(getattr(route, "path", None) == "/solana/balance/{address}" for route in app.routes)'
        ):
            return compile(ast.Expression(node.test), "<balance_guard>", "eval")
    raise AssertionError("Safe guard expression not found in main.py")


def test_guard_skips_router_placeholder_without_path():
    class _IncludedRouter:
        pass
    app = SimpleNamespace(routes=[_IncludedRouter(), SimpleNamespace(path="/health")])
    assert eval(_guard_expression(), {"app": app}) is True


def test_guard_prevents_duplicate_sol_balance_route():
    class _IncludedRouter:
        pass
    app = SimpleNamespace(routes=[_IncludedRouter(), SimpleNamespace(path="/solana/balance/{address}")])
    assert eval(_guard_expression(), {"app": app}) is False


def test_auth_check_is_preserved():
    assert '@app.get("/auth/check")' in SRC
    assert 'def auth_check(_auth=Depends(verify_api_key)):' in SRC
