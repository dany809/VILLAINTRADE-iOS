"""Engineering fixtures below are synthetic test data, never live market data."""
import copy
import importlib
import math

import pytest

bt = importlib.import_module("vtcore.backtest")


@pytest.fixture
def bars():
    return [{"timestamp": 1700000100 + i*60, "open": 100., "high": 100.3,
             "low": 99.7, "close": 100., "volume": 10.} for i in range(200)]


# Accounting tests using this 1:1 synthetic signal explicitly lower min_rr;
# production still enforces its configured threshold at the actual next open.
def signal_once(monkeypatch, bars, *, side="buy", stop=99., target=101.):
    stamp = bars[74]["timestamp"]
    def signal(high, low, config):
        assert high[-1]["timestamp"] + 300 <= low[-1]["timestamp"] + 60
        if low[-1]["timestamp"] == stamp:
            return {"valid": True, "side": side, "entry": 100., "stop_loss": stop,
                    "take_profit": target, "timestamp": stamp + 60}
        return {"valid": False}
    monkeypatch.setattr(bt, "analyze_strategy", signal)


def test_research_is_explicit_and_no_orders_when_no_signal(monkeypatch, bars):
    monkeypatch.setattr(bt, "analyze_strategy", lambda *args: {"valid": False})
    result = bt.backtest(bars)
    assert result["mode"] == "HISTORICAL_RESEARCH"
    assert result["live_execution"] is False
    assert result["edge_established"] is False
    assert result["selection"] == "FIXED_CONFIGURATION_NO_OPTIMIZATION"
    assert result["out_of_sample"]["statistics"]["completed_trades"] == 0
    assert result["out_of_sample"]["statistics"]["win_rate_pct"] is None
    assert result["training"]["statistics"]["final_equity_units"] == 10000
    assert len(result["dataset_sha256"]) == 64


def test_next_open_fill_and_exact_net_cost_accounting(monkeypatch, bars):
    signal_once(monkeypatch, bars)
    bars[75].update(high=101.2, low=99.8, close=100.8)
    result = bt.backtest(bars, {"fee_bps": 5, "spread_bps": 4, "slippage_bps": 3, "strategy": {"min_rr": .1}})
    stats = result["training"]["statistics"]
    trade, = result["training"]["trades"]
    assert trade["entry_timestamp"] == bars[75]["timestamp"]
    assert trade["signal_timestamp"] <= trade["entry_timestamp"]
    assert trade["entry_price"] == pytest.approx(100 * 1.0005)
    assert trade["exit_price"] == pytest.approx(101 * .9995)
    assert trade["exit_reason"] == "take_profit"
    assert trade["net_pnl_units"] == pytest.approx((trade["exit_price"]-trade["entry_price"])*trade["quantity_units"]-trade["fees_units"])
    assert stats["net_pnl_units"] == pytest.approx(trade["net_pnl_units"])
    assert stats["estimated_transaction_costs_units"] > trade["fees_units"] > 0


def test_stop_first_when_target_also_touched(monkeypatch, bars):
    signal_once(monkeypatch, bars)
    bars[75].update(high=101.2, low=98.8)
    result = bt.backtest(bars, {"strategy": {"min_rr": .1}})
    trade, = result["training"]["trades"]
    assert trade["same_bar_stop_and_target"] is True
    assert trade["exit_reason"] == "stop_loss"
    assert trade["net_pnl_units"] < 0
    assert result["training"]["statistics"]["max_drawdown_pct"] > 0


def test_gap_through_stop_fills_worse_open(monkeypatch, bars):
    signal_once(monkeypatch, bars)
    bars[76].update(open=98., high=98.5, low=97., close=98.)
    result = bt.backtest(bars, {"strategy": {"min_rr": .1}})
    trade, = result["training"]["trades"]
    assert trade["exit_timestamp"] == bars[76]["timestamp"]
    assert trade["exit_price"] < 98.
    assert trade["net_pnl_units"] < -50


def test_entry_gap_beyond_setup_skipped(monkeypatch, bars):
    signal_once(monkeypatch, bars)
    bars[75].update(open=98., high=98.5, low=97., close=98.)
    result = bt.backtest(bars)
    assert result["training"]["statistics"]["completed_trades"] == 0
    assert result["training"]["setups_skipped_at_next_open"] == 1


def test_short_costs_and_target(monkeypatch, bars):
    signal_once(monkeypatch, bars, side="sell", stop=101, target=99)
    bars[75].update(high=100.1, low=98.9, close=99.2)
    trade, = bt.backtest(bars, {"strategy": {"min_rr": .1}})["training"]["trades"]
    assert trade["side"] == "sell"
    assert trade["entry_price"] < 100
    assert trade["exit_price"] > 99
    assert trade["net_pnl_units"] > 0


def test_future_values_cannot_change_prior_trade(monkeypatch, bars):
    signal_once(monkeypatch, bars)
    bars[75].update(high=101.2, low=99.8, close=100.8)
    baseline = bt.backtest(bars, {"strategy": {"min_rr": .1}})
    changed = copy.deepcopy(bars)
    changed[180].update(open=1000., high=1001., low=999., close=1000.)
    result = bt.backtest(changed, {"strategy": {"min_rr": .1}})
    assert result["training"] == baseline["training"]
    assert result["dataset_sha256"] != baseline["dataset_sha256"]


def test_aggregation_excludes_partial_buckets(bars):
    aggregated = bt.aggregate_candles(bars[1:19], 5)
    assert len(aggregated) == 2
    assert aggregated[0]["timestamp"] == bars[5]["timestamp"]
    assert aggregated[0]["volume"] == 50.


@pytest.mark.parametrize("change", ["duplicate", "missing", "nonfinite", "negative", "bad_range"])
def test_invalid_candles_rejected(bars, change):
    if change == "duplicate":
        bars[10]["timestamp"] = bars[9]["timestamp"]
    elif change == "missing":
        bars.pop(10)
    elif change == "nonfinite":
        bars[10]["close"] = math.nan
    elif change == "negative":
        bars[10]["volume"] = -1
    else:
        bars[10]["high"] = 95
    with pytest.raises(ValueError):
        bt.backtest(bars)


@pytest.mark.parametrize("config", [{"fee_bps": -1}, {"risk_fraction": .5}, {"train_fraction": 1}, {"higher_factor": 2.5}, {"max_holding_bars": True}, {"strategy": []}, {"initial_equity_units": math.inf}])
def test_invalid_config_rejected(bars, config):
    with pytest.raises(ValueError):
        bt.backtest(bars, config)


def test_fold_boundary_liquidates_and_does_not_share_position(monkeypatch, bars):
    signal_once(monkeypatch, bars, stop=90, target=110)
    result = bt.backtest(bars, {"strategy": {"min_rr": .1}})
    trade, = result["training"]["trades"]
    assert trade["exit_reason"] == "fold_end_liquidation"
    assert trade["exit_timestamp"] == bars[139]["timestamp"]
    assert result["out_of_sample"]["statistics"]["completed_trades"] == 0
    assert result["out_of_sample"]["statistics"]["initial_equity_units"] == 10000


def test_real_custom_strategy_evaluates_without_inventing_flat_market_signal(bars):
    result = bt.backtest(bars)
    assert result["training"]["signal_evaluations"] > 0
    assert result["training"]["valid_setups"] == 0
    assert result["out_of_sample"]["valid_setups"] == 0


def test_same_setup_cannot_reopen_after_stop(monkeypatch, bars):
    def same_setup(high, low, config):
        return {"valid": True, "side": "buy", "entry": 100., "stop_loss": 99.8,
                "take_profit": 101., "setup_id": "engineering-fixture-same-event"}
    monkeypatch.setattr(bt, "analyze_strategy", same_setup)
    result = bt.backtest(bars)
    assert result["training"]["statistics"]["completed_trades"] == 1
    assert result["training"]["valid_setups"] == 1
