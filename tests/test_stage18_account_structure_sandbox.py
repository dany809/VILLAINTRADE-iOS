"""Stage 18 safety regression and offline historical replay tests."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import importlib

import pytest
from pydantic import ValidationError

from sandbox_control import ToggleRequest, status, toggle
from strategy_validation import StrategyDataError
from structure_replay import replay_structure

BASE = Path(__file__).resolve().parents[1]


def rows(start: datetime, count: int, minutes: int):
    out = []
    for i in range(count):
        t = start + timedelta(minutes=i * minutes)
        price = 100.0 + 0.1 * i + (i % 5) * 0.02
        out.append({'timestamp': t.isoformat(), 'open': price,
                    'high': price + 0.2, 'low': price - 0.2,
                    'close': price + 0.02, 'volume': 100+i})
    return out


def test_sandbox_starts_off_without_execution():
    toggle(ToggleRequest(enabled=False))
    obj = status()
    assert obj['historical_sandbox_enabled'] is False
    assert obj['mainnet_execution_enabled'] is False
    assert obj['wallet_signing_enabled'] is False
    assert obj['auto_orders_enabled'] is False
    assert obj['paper_orders_implemented'] is False


def test_sandbox_one_tap_changes_research_preference_only():
    try:
        s = toggle(ToggleRequest(enabled=True))
        assert s['historical_sandbox_enabled'] is True
        assert s['mainnet_execution_enabled'] is False
        assert s['wallet_signing_enabled'] is False
        assert s['auto_orders_enabled'] is False
    finally:
        toggle(ToggleRequest(enabled=False))


def test_sandbox_rejects_non_boolean_input():
    for bad in ('yes', 1, None):
        with pytest.raises(ValidationError):
            ToggleRequest(enabled=bad)


def test_replay_historical_only_and_independent_from_toggle():
    h = rows(datetime(2026, 1, 1, tzinfo=timezone.utc), 220, 60)
    l = rows(datetime(2026, 1, 1, tzinfo=timezone.utc), 880, 15)
    obj = replay_structure(h, l)
    assert obj['execution_enabled'] is False
    assert obj['live_signals'] is False
    assert obj['higher_bars'] == 220
    assert obj['lower_bars'] == 880
    assert obj['source_provenance'] == 'USER_SUPPLIED_UNVERIFIED'
    assert '24/7' in obj['market_open']
    assert all(event['stage'] in {'SWEEP_ONLY','SHIFT_OBSERVED','GAP_OBSERVED','DEPARTURE_OBSERVED'} for event in obj['events'])
    assert all(event['historical_departure_at'] is None or event['historical_retest_at'] is not None for event in obj['events'])


def test_structure_replay_endpoint_is_gated_by_sandbox_toggle():
    from strategy_validation_routes import StructureReplayRequest, historical_structure_replay
    from fastapi import HTTPException
    h = rows(datetime(2026, 1, 1, tzinfo=timezone.utc), 220, 60)
    l = rows(datetime(2026, 1, 1, tzinfo=timezone.utc), 880, 15)
    toggle(ToggleRequest(enabled=False))
    with pytest.raises(HTTPException) as exc:
        historical_structure_replay(StructureReplayRequest(higher_candles=h, lower_candles=l))
    assert exc.value.status_code == 409
    try:
        toggle(ToggleRequest(enabled=True))
        obj = historical_structure_replay(StructureReplayRequest(higher_candles=h, lower_candles=l))
        assert obj['mode']=='OFFLINE_EDUCATIONAL_HISTORICAL_ANNOTATION'
        assert obj['execution_enabled'] is False
    finally:
        toggle(ToggleRequest(enabled=False))


def test_replay_rejects_inverted_timeframes():
    h = rows(datetime(2026, 1, 1, tzinfo=timezone.utc), 220, 15)
    l = rows(datetime(2026, 1, 1, tzinfo=timezone.utc), 220, 60)
    with pytest.raises(StrategyDataError, match='lower-timeframe'):
        replay_structure(h, l)


def test_structure_route_local_auth_dependency_and_limits():
    from strategy_validation_routes import StructureReplayRequest, historical_structure_replay
    from sandbox_control import router
    assert any(r.path == '/sandbox/toggle' and 'POST' in r.methods for r in router.routes)
    assert any(r.path == '/sandbox/status' and 'GET' in r.methods for r in router.routes)
    assert all(r.dependencies for r in router.routes)
    with pytest.raises(ValidationError):
        StructureReplayRequest(higher_candles=[{}], lower_candles=[{}])


def test_account_ids_preserved_and_sandbox_clear():
    html = (BASE/'index.html').read_text(encoding='utf-8')
    css = (BASE/'assets/stage18_ui.css').read_text(encoding='utf-8')
    js = (BASE/'assets/stage18_ui.js').read_text(encoding='utf-8')
    for id_ in ('phantomAddress','phantomBalance','phantomStatus','phantomConnect','phantomDisconnect',
                'phantomRefresh','phantomReviewPanel','phantomReviewToggle','accountAddress','accountEth',
                'balanceForm','balanceToken','balanceResult','vt18-paper-toggle','vt18-replay-run',
                'vt18-htf','vt18-ltf','vt18-wallet-badge'):
        assert f'id="{id_}"' in html
    assert 'assets/stage18_ui.js' in html
    assert 'assets/stage18_ui.css' in html
    assert 'mainnet_execution_enabled===false' in js
    assert 'No money or orders' in html
    assert '.vt18-account-grid' in css


def test_stage18_main_router_includes_sandbox():
    code = (BASE/'main.py').read_text()
    assert 'from sandbox_control import router as sandbox_router' in code
    assert 'app.include_router(sandbox_router)' in code
    assert 'TRADING_ENABLED = False' in code
