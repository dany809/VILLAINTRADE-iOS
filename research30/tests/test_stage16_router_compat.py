"""Test the Stage16 route path compatibility guard without any real wallet or RPC."""
from pathlib import Path
import ast

SRC = Path(__file__).resolve().parents[2] / 'tests' / 'test_stage16_solana_restoration.py'

def _find_guard():
    tree = ast.parse(SRC.read_text(encoding='utf-8'))
    for node in ast.walk(tree):
        if isinstance(node, ast.Assert) and isinstance(node.test, ast.UnaryOp):
            expr = ast.get_source_segment(SRC.read_text(encoding='utf-8'), node.test)
            if expr and '/swap/execute' in expr and 'getattr(route' in expr:
                return compile(ast.Expression(node.test), '<route_guard>', 'eval')
    raise AssertionError('Stage 16 forbidden-route assertion is missing')

def test_route_guard_tolerates_pathless_fastapi_placeholders():
    class _IncludedRouter:
        pass
    routes = [_IncludedRouter(), type('Safe', (), {'path':'/solana/ai/health'})()]
    guard = _find_guard()
    assert eval(guard, {'route': routes[0]}) is True
    assert eval(guard, {'route': routes[1]}) is True

def test_route_guard_still_rejects_forbidden_execution_endpoints():
    route = type('Unsafe', (), {'path':'/swap/execute'})()
    assert eval(_find_guard(), {'route': route}) is False
