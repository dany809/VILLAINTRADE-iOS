"""Synthetic engineering fixtures only; not market data or profitability evidence."""
from copy import deepcopy
import math

import pytest

from vtcore.strategy import StrategyDataError, analyze_strategy, validate_candles, _atr


def complete_setup(side="buy"):
    start = 1704700800  # Monday 2024-01-08 08:00 UTC; fixed historical test clock
    high = [dict(timestamp=start + i * 300, open=100, high=101, low=99, close=100, volume=100) for i in range(10)]
    high[-1].update(low=98.5, high=100.5)
    low = [dict(timestamp=start + i * 60, open=100, high=101, low=99.5, close=100, volume=100) for i in range(55)]
    for j, o, h, l, c in [(50, 100, 100.4, 99.8, 100.2), (51, 100.2, 102, 100.1, 101.8),
                           (52, 101.8, 102.2, 101.6, 102), (53, 102, 102.1, 101, 101.5),
                           (54, 101.5, 103, 101.4, 102.8)]:
        low[j].update(open=o, high=h, low=l, close=c)
    if side == "sell":
        for row in high + low:
            row.update(open=200 - row["open"], close=200 - row["close"], high=200 - row["low"], low=200 - row["high"])
    return high, low


@pytest.mark.parametrize("side", ["buy", "sell"])
def test_complete_sequence_and_external_consensus(side):
    high, low = complete_setup(side)
    result = analyze_strategy(high, low)
    assert result["valid"] is True and result["side"] == side
    assert all(c["passed"] is True for c in result["checks"][:8])
    assert result["checks"][8]["passed"] is None
    assert result["execution_authorized"] is False
    assert result["consensus_required"] is True
    assert result["checks"][4]["evidence"]["bos_at"] > result["sweep_timestamp"]
    zone = result["checks"][5]["evidence"]["selected_zone"]
    assert zone["kind"] == "fvg" and zone["equilibrium_touched"]
    assert zone["retest_at"] < result["timestamp"]
    if side == "buy":
        assert result["stop_loss"] < result["entry"] < result["take_profit"]
    else:
        assert result["take_profit"] < result["entry"] < result["stop_loss"]


def test_without_sweep_never_proposes():
    high, low = complete_setup()
    high[-1].update(low=99, high=101)
    result = analyze_strategy(high, low)
    assert not result["valid"] and result["entry"] is None


def test_double_sided_sweep_has_no_arbitrary_direction():
    high, low = complete_setup()
    high[-1].update(high=102)
    assert analyze_strategy(high, low)["side"] is None


def test_requires_newest_candle_confirmation_not_old_historical_departure():
    high, low = complete_setup()
    low.append(dict(timestamp=low[-1]["timestamp"] + 60, open=102.8, high=103, low=102.5, close=102.6, volume=100))
    result = analyze_strategy(high, low)
    assert not result["valid"]
    assert not result["checks"][6]["passed"]


def test_stop_invalidation_rejects_recovered_signal():
    high, low = complete_setup()
    low[50]["low"] = 98
    result = analyze_strategy(high, low)
    assert not result["valid"]
    assert result["checks"][7]["evidence"]["invalidation_breached"]


@pytest.mark.parametrize("flag", ["require_ifvg", "require_fib79"])
def test_optional_confluences_become_mandatory_when_configured(flag):
    high, low = complete_setup()
    result = analyze_strategy(high, low, {flag: True})
    assert not result["valid"]
    assert not result["checks"][4]["passed"]


def test_inverse_fvg_requires_observed_opposing_gap_and_closed_bos_inversion():
    high, low = complete_setup()
    for j, o, h, l, c in [(47, 102, 102.2, 101.6, 101.8), (48, 101.8, 102, 100.9, 101),
                           (49, 100.5, 100.8, 99.8, 100), (51, 100.2, 103, 100.1, 102.5),
                           (52, 102.5, 103, 101.6, 102.8)]:
        low[j].update(open=o, high=h, low=l, close=c)
    result = analyze_strategy(high, low, {"require_ifvg": True})
    assert result["valid"]
    evidence = result["checks"][4]["evidence"]
    gap = evidence["inverse_fvg"]
    assert gap["index"] < 51 and gap["inverted_at"] == evidence["bos_at"]
    assert low[51]["close"] > gap["high"]


def test_order_block_can_supply_continuation_without_fvg():
    high, low = complete_setup()
    low[50].update(open=101.4, high=101.6, low=99.8, close=100)
    result = analyze_strategy(high, low, {"confluence_types": ["order_block"]})
    assert result["valid"]
    assert result["checks"][5]["evidence"]["selected_zone"]["kind"] == "order_block"


def test_failed_block_breach_then_reclaim_supplies_breaker_confluence():
    high, low = complete_setup()
    low[47].update(open=100, high=101.2, low=99.8, close=101)
    low[48].update(open=100, high=100.2, low=99.5, close=99.8)
    result = analyze_strategy(high, low, {"confluence_types": ["breaker_block"]})
    assert result["valid"]
    assert result["checks"][5]["evidence"]["selected_zone"]["kind"] == "breaker_block"


def test_measured_body_confirmation_threshold():
    high, low = complete_setup()
    result = analyze_strategy(high, low, {"body_ratio": .9})
    assert not result["valid"] and not result["checks"][6]["passed"]


def test_fee_estimates_can_disqualify_net_rr():
    high, low = complete_setup()
    result = analyze_strategy(high, low, {"fee_bps": 500, "spread_bps": 500, "slippage_bps": 500})
    assert not result["valid"] and not result["checks"][7]["passed"]
    assert result["checks"][7]["evidence"]["costs_verified"] is False


def test_strategy_does_not_mutate_evidence_or_config():
    high, low = complete_setup()
    cfg = {"market": "crypto"}
    before = deepcopy((high, low, cfg))
    analyze_strategy(high, low, cfg)
    assert (high, low, cfg) == before


def test_session_weekday_and_utc_window():
    high, low = complete_setup()
    assert analyze_strategy(high, low, {"market": "forex"})["valid"]
    for row in high + low:
        row["timestamp"] += 5 * 86400  # Saturday
    result = analyze_strategy(high, low, {"market": "gold"})
    assert not result["valid"] and not result["checks"][1]["passed"]
    assert analyze_strategy(high, low, {"market": "crypto"})["valid"]


def test_configurable_session_rejects_outside_window():
    high, low = complete_setup()
    result = analyze_strategy(high, low, {"market": "forex", "sessions": [{"name": "Narrow", "start_hour": 1, "end_hour": 2}]})
    assert not result["valid"] and not result["checks"][1]["passed"]


def test_setup_identifier_is_stable_across_repeated_calls():
    high, low = complete_setup()
    assert analyze_strategy(high, low)["setup_id"] == analyze_strategy(high, low)["setup_id"]


@pytest.mark.parametrize("field,value", [("close", math.nan), ("open", math.inf), ("low", -1), ("volume", -1),
                                         ("timestamp", True), ("timestamp", 1704700800000), ("high", 1), ("close", False)])
def test_rejects_malformed_nonfinite_and_bad_ranges(field, value):
    high, low = complete_setup()
    low[-1][field] = value
    with pytest.raises(StrategyDataError):
        analyze_strategy(high, low)


@pytest.mark.parametrize("variant", ["duplicate", "reverse", "gap", "same_timeframe", "unclosed_higher", "insufficient"])
def test_timeframe_integrity(variant):
    high, low = complete_setup()
    if variant == "duplicate":
        low[-1]["timestamp"] = low[-2]["timestamp"]
    elif variant == "reverse":
        low.reverse()
    elif variant == "gap":
        del low[20]
    elif variant == "same_timeframe":
        high = deepcopy(low[:10])
    elif variant == "unclosed_higher":
        high.append(dict(high[-1], timestamp=high[-1]["timestamp"] + 300))
        high.append(dict(high[-1], timestamp=high[-1]["timestamp"] + 300))
    elif variant == "insufficient":
        high = high[:8]
    with pytest.raises(StrategyDataError):
        analyze_strategy(high, low)


@pytest.mark.parametrize("config", [{"risk_fraction": 1}, {"body_ratio": -1}, {"require_ifvg": "true"}, {"market": "unsupported-market"},
                                     {"confluence_types": []}, {"lookback": 8.5}, {"sessions": []}, {"sessions": [{"name": "bad", "start_hour": 24, "end_hour": 1}]}])
def test_bad_config_never_silently_falls_back(config):
    high, low = complete_setup()
    with pytest.raises(StrategyDataError):
        analyze_strategy(high, low, config)


def test_missing_volume_is_rejected():
    _, low = complete_setup()
    del low[0]["volume"]
    with pytest.raises(StrategyDataError):
        validate_candles(low)


def test_atr_accounts_for_gap_from_candle_preceding_window():
    rows = [dict(timestamp=1704700800, open=100, high=110, low=100, close=110, volume=1)]
    rows.extend(dict(timestamp=1704700800 + i * 60, open=100, high=101, low=99, close=100, volume=1) for i in range(1, 4))
    assert _atr(rows, 3) == pytest.approx(5)  # First true range 11, then 2 and 2.
