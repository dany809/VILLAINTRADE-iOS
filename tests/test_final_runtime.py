"""Isolated runtime lifecycle and pipeline tests. All providers are mocks."""
import copy
import asyncio
import json
import sys
import time
from types import SimpleNamespace

import pytest

import vtcore.runtime as module
from vtcore.runtime import Runtime


def account(identity="engineering-account"):
    return {"account_id": identity, "source": "MOCK_BROKER_TEST_ONLY", "currency": "USD", "timestamp": time.time(),
            "equity": 10000, "free_margin": 9000, "balance": 10000, "password": "NEVER_PROMPT_THIS"}


def strategy(valid=True):
    return {"valid": valid, "side": "buy", "entry": 1.1, "stop_loss": 1.09, "take_profit": 1.12,
            "setup_id": "engineering-sweep-one", "timestamp": time.time() - 1, "checks": []}


class BrokerStub:
    instances = []
    def __init__(self, **credentials):
        from vtcore.mt5_time import MT5MarketClock
        self.credentials = credentials
        clock = (MT5MarketClock.from_setting(credentials['time_policy']) if 'time_policy' in credentials
                 else MT5MarketClock(credentials.get('market_timestamp_basis', 'utc')))
        self.market_timestamp_basis = clock.basis
        self.time_policy = clock.setting
        self.history_time_policy = credentials.get('history_time_policy', 'utc')
        self.closed = False
        self.calls = []
        self.failure = False
        self.identity = "engineering-account"
        self.__class__.instances.append(self)

    async def account(self):
        self.calls.append("account")
        if self.failure:
            raise ConnectionError("SECRET SDK BODY SHOULD NOT BE LOGGED")
        return account(self.identity)

    async def positions(self):
        self.calls.append("positions")
        return []

    async def quote(self, market, symbol):
        return {"source": "MOCK_BROKER_TEST_ONLY", "timestamp": time.time(), "timestamp_verified": True, "symbol": symbol, "bid": 1.0999, "ask": 1.1, "executable": True}

    async def history(self):
        return []

    async def instrument(self, symbol):
        return {"unit_size": 1, "unit_step": 1, "min_units": 1, "max_units": 1000000, "quote_currency": "USD", "account_currency": "USD"}

    async def preflight(self, order):
        self.calls.append("preflight")
        if self.failure:
            raise ConnectionError("SECRET SDK BODY SHOULD NOT BE LOGGED")
        return {"costs_verified": True, "expected_cost": 1, "margin_required": 100, "margin_verified": True, "quote_currency": "USD"}

    async def close(self):
        self.closed = True


class MarketStub:
    def __init__(self):
        self.calls = []
    async def quote(self, market, symbol):
        return await BrokerStub().quote(market, symbol)
    async def candles(self, market, symbol, timeframe, count):
        self.calls.append((market, symbol, timeframe, count))
        return [{"test_timeframe": timeframe, "timestamp": time.time() - 3600, "open": 1.1, "high": 1.2, "low": 1, "close": 1.1, "volume": 1}]


class GatewayStub:
    limits = {"max_risk_fraction": .01}
    def __init__(self):
        self.created = []
        self.risk_calls = []
        self.emergency = False
    def status(self):
        return {"emergency_stop": self.emergency, "audit_integrity": True}
    def verify_audit(self):
        return True
    def _drawdown(self, account, equity):
        return {}
    def _risk(self, order, quote, acct):
        self.risk_calls.append(copy.deepcopy((order, quote, acct)))
        return {}
    def create_proposal(self, order, findings, quote, acct):
        record = {"id": "proposal-one", "state": "pending", "order": copy.deepcopy(order), "account": copy.deepcopy(acct)}
        self.created.append(record)
        return record
    def list_proposals(self):
        return self.created


class ModelStub:
    configured = True
    def __init__(self):
        self.contexts = []
        self.decision = "approve"
    async def infer(self, role, context, *, budget=None):
        self.contexts.append(copy.deepcopy(context))
        from council_fixture import reply
        return reply(context,self.decision)


@pytest.fixture
def broker_module(monkeypatch):
    BrokerStub.instances = []
    import vtcore.brokers as brokers
    monkeypatch.setattr(brokers, "OandaBroker", BrokerStub)
    monkeypatch.setattr(brokers, "MT5Broker", BrokerStub)


@pytest.fixture
def pipeline(tmp_path, monkeypatch):
    runtime = Runtime(tmp_path)
    runtime.broker = BrokerStub()
    runtime._account_snapshot(account(), [])
    runtime.gateway = GatewayStub()
    market = MarketStub()
    runtime.market_service = lambda: market
    model = ModelStub()
    monkeypatch.setattr(module, "ModelProvider", lambda cfg: model)
    runtime.store.set("backtest:forex:EUR_USD", {"edge_established": True, "source": "SYNTHETIC_TEST"})
    result = strategy()
    monkeypatch.setattr(module, "analyze_strategy", lambda high, low, cfg: copy.deepcopy(result))
    return runtime, market, model, result


WATCH = {"market": "forex", "symbol": "EUR_USD", "timeframe": "5m"}


@pytest.mark.asyncio
async def test_verified_connect_persists_encrypted_credentials_and_disconnect_clears(tmp_path, broker_module):
    runtime = Runtime(tmp_path)
    result = await runtime.connect("oanda", {"token": "BROKER_SECRET", "account_id": "123"})
    assert result["account_id"] == "engineering-account" and "password" not in result
    assert runtime.security.credentials.get("broker.oanda")["token"] == "BROKER_SECRET"
    assert runtime.store.get("account")["positions_verified"] is True
    assert "NEVER_PROMPT_THIS" not in json.dumps(runtime.store.get("account"))
    assert "BROKER_SECRET" not in runtime.db_path.read_bytes().decode("latin1")
    connected = runtime.broker
    await runtime.disconnect()
    assert connected.closed and runtime.broker is None
    assert runtime.store.get("account") is None
    assert runtime.security.credentials.get("broker.oanda") is None


@pytest.mark.asyncio
async def test_authentication_failure_closes_candidate_and_never_persists(tmp_path, broker_module, monkeypatch):
    runtime = Runtime(tmp_path)
    async def failed(self):
        raise ConnectionError("sensitive provider auth details")
    monkeypatch.setattr(BrokerStub, "account", failed)
    with pytest.raises(ConnectionError):
        await runtime.connect("oanda", {"token": "SECRET", "account_id": "123"})
    assert BrokerStub.instances[-1].closed
    assert runtime.broker is None and not runtime.security.credentials.names()


@pytest.mark.asyncio
async def test_restart_recovers_account_credentials_without_execution(tmp_path, broker_module):
    runtime = Runtime(tmp_path)
    await runtime.connect("oanda", {"token": "SECRET", "account_id": "123"})
    await runtime.shutdown()
    restored = Runtime(tmp_path)
    await restored.startup()
    assert restored.broker is not None
    assert restored.store.get("account")["account_id"] == "engineering-account"
    assert restored.gateway.list_proposals() == []
    await restored.shutdown()


def test_unverified_position_risk_blocks_portfolio_additions(tmp_path):
    runtime = Runtime(tmp_path)
    runtime._account_snapshot(account(), [{"id": "p1", "risk_verified": False}])
    assert runtime.store.get("account")["positions_verified"] is False
    assert runtime.store.get("account")["open_risk_amount"] is None


@pytest.mark.parametrize("risk", [-1, float("nan"), float("inf"), True])
def test_invalid_verified_position_risk_is_never_treated_as_zero(tmp_path, risk):
    runtime = Runtime(tmp_path)
    with pytest.raises(ValueError):
        runtime._account_snapshot(account(), [{"risk_verified": True, "risk_amount": risk}])


@pytest.mark.asyncio
async def test_sync_network_failure_retains_snapshot_marks_stale_and_sanitizes_errors(tmp_path):
    runtime = Runtime(tmp_path)
    runtime.broker = BrokerStub()
    runtime._account_snapshot(account(), [])
    runtime.broker.failure = True
    await runtime.sync_account()
    assert runtime.state()["account"]["stale"]
    assert runtime.account_error.endswith("ConnectionError")
    assert "SECRET SDK BODY" not in json.dumps(runtime.store.events())


@pytest.mark.asyncio
async def test_readonly_phantom_monitor_refreshes_without_any_broker(tmp_path, monkeypatch):
    class Reader:
        async def account(self, public_key):
            return {"source": "MOCK_SOLANA_RPC", "timestamp": time.time(), "public_key": public_key, "balance_sol": 1}
    monkeypatch.setitem(sys.modules, "vtcore.brokers", SimpleNamespace(SolanaReadOnly=Reader))
    runtime = Runtime(tmp_path)
    runtime.store.set("phantom", {"public_key": "engineering-public-key", "balance": None})
    await runtime.sync_phantom()
    snapshot = runtime.store.get("phantom")
    assert runtime.broker is None and snapshot["balance"]["balance_sol"] == 1
    assert snapshot["stale"] is False and snapshot["ownership_verified"] is False
    assert snapshot["signing"] == "user_wallet_only"


@pytest.mark.asyncio
async def test_readonly_wallet_outage_marks_retained_evidence_stale(tmp_path, monkeypatch):
    class Reader:
        async def account(self, public_key):
            raise ConnectionError("PRIVATE SDK ERROR NEVER LOG")
    monkeypatch.setitem(sys.modules, "vtcore.brokers", SimpleNamespace(SolanaReadOnly=Reader))
    runtime = Runtime(tmp_path)
    prior = {"public_key": "engineering-public-key", "balance": {"balance_sol": 1, "timestamp": 1}}
    runtime.store.set("phantom", prior)
    await runtime.sync_phantom()
    snapshot = runtime.store.get("phantom")
    assert snapshot["stale"] is True and snapshot["balance"] == prior["balance"]
    assert "PRIVATE SDK ERROR" not in json.dumps(runtime.store.events())


@pytest.mark.asyncio
async def test_end_to_end_mock_pipeline_refreshes_candles_and_requires_six_approvals(pipeline):
    runtime, market, model, _ = pipeline
    result = await runtime.scan(WATCH)
    assert len(result["agents"]) == 6 and all(x["approved"] for x in result["agents"])
    assert result["blockers"] == []
    assert [x[2] for x in market.calls] == ["1h", "5m", "1h", "5m"]
    assert len(runtime.gateway.created) == 1
    order = runtime.gateway.created[0]["order"]
    assert order["analysis_timestamp"] <= time.time()
    assert order["strategy_timeframe_seconds"] == 300
    assert order["units"] > 0
    assert "NEVER_PROMPT_THIS" not in json.dumps(model.contexts)
    assert runtime.store.verify_journal()


@pytest.mark.asyncio
async def test_same_setup_deduplicates_across_repeated_scans(pipeline):
    runtime, _, _, _ = pipeline
    await runtime.scan(WATCH)
    result = await runtime.scan(WATCH)
    assert len(runtime.gateway.created) == 1
    assert any("already has a proposal" in reason for reason in result["blockers"])


@pytest.mark.asyncio
async def test_contract_size_quantity_step_and_verified_costs_control_native_lot_size(pipeline):
    runtime, _, _, _ = pipeline
    async def instrument(symbol):
        return {"unit_size": 100000, "unit_step": .01, "min_units": .01, "max_units": 100, "quote_currency": "USD", "account_currency": "USD"}
    async def preflight(order):
        return {"unit_size": 100000, "costs_verified": True, "expected_cost": 1, "margin_required": 100, "margin_verified": True}
    runtime.broker.instrument = instrument
    runtime.broker.preflight = preflight
    result = await runtime.scan(WATCH)
    assert result["blockers"] == []
    order = runtime.gateway.created[0]["order"]
    assert order["units"] == .04
    assert order["units"] * 100000 * .01 + order["expected_cost"] <= 50


@pytest.mark.asyncio
async def test_unknown_account_currency_conversion_is_not_guessed(pipeline):
    runtime, _, _, _ = pipeline
    async def instrument(symbol):
        return {"unit_size": 1, "unit_step": 1, "min_units": 1, "max_units": 1000, "quote_currency": "JPY", "account_currency": "USD"}
    runtime.broker.instrument = instrument
    result = await runtime.scan(WATCH)
    assert runtime.gateway.created == []
    assert any("currency sizing is unavailable" in reason for reason in result["blockers"])


@pytest.mark.asyncio
async def test_verified_costs_must_still_satisfy_net_risk_reward(pipeline):
    runtime, _, _, _ = pipeline
    async def costly(order):
        return {"costs_verified": True, "expected_cost": 20, "margin_required": 100, "margin_verified": True}
    runtime.broker.preflight = costly
    result = await runtime.scan(WATCH)
    assert runtime.gateway.created == []
    assert any("minimum net risk/reward" in reason for reason in result["blockers"])


@pytest.mark.asyncio
async def test_preflight_network_failure_still_produces_six_explained_abstention_vetoes(pipeline):
    runtime, _, _, _ = pipeline
    runtime.broker.failure = True
    result = await runtime.scan(WATCH)
    assert len(result["agents"]) == 6
    assert not any(x["approved"] for x in result["agents"])
    assert result["blockers"] == ["Verified trade economics unavailable"]
    assert runtime.gateway.created == []


@pytest.mark.asyncio
async def test_changed_strategy_during_model_calls_requires_new_consensus(pipeline, monkeypatch):
    runtime, _, _, original = pipeline
    count = 0
    def changing(high, low, cfg):
        nonlocal count
        count += 1
        return dict(original, valid=count == 1)
    monkeypatch.setattr(module, "analyze_strategy", changing)
    result = await runtime.scan(WATCH)
    assert runtime.gateway.created == []
    assert any("changed during agent analysis" in reason for reason in result["blockers"])


@pytest.mark.asyncio
async def test_account_switch_during_analysis_never_moves_approvals_to_new_account(pipeline):
    runtime, _, _, _ = pipeline
    runtime.broker.identity = "different-account"
    result = await runtime.scan(WATCH)
    assert runtime.gateway.created == []
    assert any("account identity changed" in reason for reason in result["blockers"])


@pytest.mark.asyncio
async def test_historical_memory_is_compacted_before_model_context(pipeline):
    runtime, _, model, _ = pipeline
    report = {"mode": "HISTORICAL_RESEARCH", "out_of_sample": {"statistics": {"completed_trades": 3}, "trades": [{"huge": "x"}] * 500}}
    runtime.store.set("backtest:forex:EUR_USD", report)
    runtime.store.remember("forex", "EUR_USD", {"historical_backtest": report})
    await runtime.scan(WATCH)
    assert not any(e["path"].endswith(".trades") or ".trades." in e["path"] for e in model.contexts[0]["evidence"])
    assert not any("trades" in json.dumps(m) for m in model.contexts[0]["prior_memory_not_current_evidence"])


@pytest.mark.asyncio
@pytest.mark.parametrize("blocker", ["stale", "emergency", "no_account", "invalid_strategy"])
async def test_monitoring_does_not_bypass_any_deterministic_blocker(pipeline, blocker):
    runtime, _, _, result = pipeline
    if blocker == "stale":
        result["timestamp"] = time.time() - 1000
    elif blocker == "emergency":
        runtime.gateway.emergency = True
    elif blocker == "no_account":
        runtime.store.set("account", None)
    else:
        result["valid"] = False
    output = await runtime.scan(WATCH)
    assert output["blockers"] and not any(x["approved"] for x in output["agents"])
    assert runtime.gateway.created == []


@pytest.mark.asyncio
async def test_start_stop_manage_single_tasks_and_preserve_restart_intent(tmp_path, monkeypatch):
    runtime = Runtime(tmp_path)
    async def paused():
        import asyncio
        await asyncio.Event().wait()
    monkeypatch.setattr(runtime, "_loop", paused)
    monkeypatch.setattr(runtime, "_account_loop", paused)
    await runtime.start(WATCH)
    tasks = runtime.task, runtime.account_task
    await runtime.start(WATCH)
    assert tasks == (runtime.task, runtime.account_task)
    assert runtime.store.get("monitor_enabled")
    await runtime.stop()
    assert not runtime.store.get("monitor_enabled")
    assert all(task.done() for task in tasks)
    assert all(agent["status"] == "inactive" for agent in runtime.network.statuses)


def test_session_or_network_gap_segmentation_does_not_fill_or_reorder():
    stamps = [1704700800, 1704700860, 1704701100, 1704701160, 1704701220]
    rows = [dict(timestamp=t, open=1, high=1, low=1, close=1, volume=0) for t in stamps]
    assert module._latest_contiguous(rows, 60) == rows[2:]
    assert len(rows) == 5


def test_gap_segmentation_still_rejects_invalid_provider_candles():
    rows = [dict(timestamp=1704700800 + i * 60, open=1, high=1, low=1, close=1, volume=0) for i in range(3)]
    rows[0]["close"] = float("nan")
    with pytest.raises(ValueError):
        module._latest_contiguous(rows, 60)


@pytest.mark.asyncio
@pytest.mark.parametrize("provider_fails", [False, True])
async def test_inflight_broker_sync_cannot_restore_account_after_disconnect(tmp_path, provider_fails):
    started, release = asyncio.Event(), asyncio.Event()
    class PausedBroker(BrokerStub):
        async def account(self):
            started.set()
            await release.wait()
            if provider_fails:
                raise ConnectionError("OLD_BROKER_ERROR")
            return account()
    runtime = Runtime(tmp_path)
    runtime.broker = PausedBroker()
    runtime._account_snapshot(account(), [])
    task = asyncio.create_task(runtime.sync_account())
    await started.wait()
    await runtime.disconnect()
    assert runtime.store.get("account") is None
    release.set()
    await task
    assert runtime.broker is None
    assert runtime.store.get("account") is None
    assert runtime.store.get("positions") == []
    assert runtime.account_error is None
    assert not any(e["kind"] == "account_sync_failed" for e in runtime.store.events())


@pytest.mark.asyncio
@pytest.mark.parametrize("provider_fails", [False, True])
async def test_inflight_public_wallet_read_cannot_restore_disconnected_address(tmp_path, monkeypatch, provider_fails):
    started, release = asyncio.Event(), asyncio.Event()
    class PausedReader:
        async def account(self, public_key):
            started.set()
            await release.wait()
            if provider_fails:
                raise ConnectionError("OLD_WALLET_ERROR")
            return {"source": "MOCK_RPC", "timestamp": time.time(), "balance_sol": 1}
    monkeypatch.setitem(sys.modules, "vtcore.brokers", SimpleNamespace(SolanaReadOnly=PausedReader))
    runtime = Runtime(tmp_path)
    runtime.store.set("phantom", {"public_key": "engineering-public-key", "balance": None})
    task = asyncio.create_task(runtime.sync_phantom())
    await started.wait()
    runtime.store.set("phantom", None)  # Same persisted disconnect boundary as API.
    release.set()
    await task
    assert runtime.store.get("phantom") is None
    assert not any(e["kind"] == "readonly_wallet_sync_failed" for e in runtime.store.events())

@pytest.mark.asyncio
async def test_saved_passwordless_terminal_attachment_reconnects_after_restart(tmp_path,monkeypatch):
    import vtcore.brokers as broker_module
    runtime=Runtime(tmp_path);runtime.store.set('connected_provider','mt5');runtime.security.credentials.set('broker.mt5',{})
    monkeypatch.setattr(broker_module,'MT5Broker',BrokerStub)
    await runtime.startup()
    assert runtime.broker is not None and runtime.store.get('account')['account_id']=='engineering-account'
    await runtime.shutdown()
