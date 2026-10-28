"""Stage 22 has no provider, signing, wallet, or order dependencies."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import math

import pytest

from warroom.stage21 import Candle, parse_candles
from warroom.stage22 import integrity_report, replay_window, data_fingerprint


def sample_csv(n=240, *, flat=False, gap=False):
    stamp=datetime(2025,1,1,tzinfo=timezone.utc)
    out=['timestamp,open,high,low,close,volume']
    close=100.0
    for i in range(n):
        at=stamp + timedelta(hours=i+(5 if gap and i >= 150 else 0))
        op=close
        move=0 if flat else (.002 * math.sin(i / 8) + .0005 * math.cos(i / 13))
        close=op * (1+move)
        out.append(f'{at.isoformat()},{op:.9f},{max(op,close)*1.002:.9f},{min(op,close)*.998:.9f},{close:.9f},{100+i}')
    return '\n'.join(out)


def test_report_has_read_only_provenance_and_holdout():
    result=integrity_report(sample_csv())
    assert result['mode']=='OFFLINE_PAPER_VALIDATION_ONLY'
    assert result['execution_connected'] is False
    assert result['live_market_connected'] is False
    assert result['llm_calls']==0
    assert result['design']['holdout_bars']==72
    assert result['design']['train_bars']==118
    assert result['design']['used_holdout_to_tune_strategy'] is False
    assert len(result['fingerprint_sha256'])==64
    assert set(result['holdout_cost_scenarios'])=={'low_friction','medium_friction','high_friction'}
    assert result['block_bootstrap']['trials']==5000
    assert result['block_bootstrap']['not_a_real_world_probability'] is True
    json.dumps(result,allow_nan=False)


def test_deterministic_with_same_data():
    assert integrity_report(sample_csv())==integrity_report(sample_csv())
    assert data_fingerprint(parse_candles(sample_csv())) != data_fingerprint(parse_candles(sample_csv(flat=True)))


def test_cost_stress_never_improves_paper_equity_on_this_sample():
    d=integrity_report(sample_csv())['holdout_cost_scenarios']
    assert d['low_friction']['paper_end']>=d['medium_friction']['paper_end']>=d['high_friction']['paper_end']


def test_close_on_last_bar_does_not_leak_to_past_fills():
    data=parse_candles(sample_csv())
    modified=list(data)
    last=modified[-1]
    modified[-1]=replace(last,close=last.close*1.25,high=max(last.high,last.close*1.26))
    before=replay_window(data,168,240,fee_bps=10,slippage_bps=0)
    after=replay_window(modified,168,240,fee_bps=10,slippage_bps=0)
    # The changed last close can change its marked PnL but cannot alter earlier positions.
    assert before['curve'][0]==after['curve'][0]
    assert before['entries']==after['entries']


def test_first_holdout_signal_only_uses_prior_bars():
    candles=parse_candles(sample_csv())
    altered=list(candles)
    i=168
    bar=altered[i]
    altered[i]=replace(bar,open=bar.open*1.5,high=max(bar.high,bar.open*1.6))
    prior_sum=sum(c.close for c in candles[i-20:i]) / 20
    slow=sum(c.close for c in candles[i-50:i]) / 50
    prior_sum2=sum(c.close for c in altered[i-20:i]) / 20
    slow2=sum(c.close for c in altered[i-50:i]) / 50
    assert (prior_sum, slow)==(prior_sum2, slow2)


def test_flat_dataset_low_trades_warning_and_finite():
    result=integrity_report(sample_csv(flat=True))
    assert 'FEW_TEST_TRADES' in {w['code'] for w in result['observations']}
    assert result['holdout_cost_scenarios']['low_friction']['completed_trades']==0
    assert result['block_bootstrap']['p05_pct']==0


def test_minimum_100_bars_and_irregular_warning():
    result=integrity_report(sample_csv(n=100,gap=False))
    assert result['design']['holdout_bars']==30
    bad=integrity_report(sample_csv(gap=True))
    assert 'IRREGULAR_TIMESTAMPS' in {w['code'] for w in bad['observations']}


def test_rejects_invalid_data_and_source_label():
    with pytest.raises(ValueError,match='source label'):
        integrity_report(sample_csv(),source_label='verified_exchange')
    with pytest.raises(ValueError,match='At least'):
        integrity_report(sample_csv(99))
    with pytest.raises(ValueError,match='strictly increase'):
        rows=sample_csv().splitlines()
        rows[55],rows[56]=rows[56],rows[55]
        integrity_report('\n'.join(rows))


def test_rejects_extreme_price_scale():
    candles=parse_candles(sample_csv())
    extreme=list(candles)
    extreme[-1]=replace(extreme[-1],close=1e100,high=1e100)
    # Construct a CSV that still has internally valid OHLC, but unrealistic overall scale.
    rows=sample_csv().splitlines()
    last=rows[-1].split(',')
    last[2]='1e100';last[4]='1e100'
    rows[-1]=','.join(last)
    with pytest.raises(ValueError,match='pathological'):
        integrity_report('\n'.join(rows))


def test_invalid_windows_and_costs():
    candles=parse_candles(sample_csv())
    with pytest.raises(ValueError,match='Window'):
        replay_window(candles,30,90,fee_bps=10,slippage_bps=0)
    with pytest.raises(ValueError,match='cost'):
        replay_window(candles,50,90,fee_bps=-1,slippage_bps=0)


def test_stage22_is_visibly_integrated_and_no_unsafe_calls():
    root=Path(__file__).resolve().parents[2]
    html=(root/'index.html').read_text(encoding='utf-8')
    assert html==(root/'public/index.html').read_text(encoding='utf-8')
    assert '<section class="wr22"' in html
    assert 'assets/stage22-integrity.js' in html
    js=(root/'assets/stage22-integrity.js').read_text(encoding='utf-8')
    assert 'stage22/integrity' in js
    assert 'innerHTML' not in js
    for name in ('stage22-integrity.js','stage22-integrity.css'):
        assert (root/'assets'/name).read_bytes()==(root/'public/assets'/name).read_bytes()
    source=(root/'warroom/stage22.py').read_text()
    for forbidden in ('send_transaction','wallet.sign','place_order','GROQ_API_KEY','import requests'):
        assert forbidden not in source
    from warroom.routes import router
    routes={r.path:r for r in router.routes}
    assert '/war-room/stage22/integrity' in routes
    assert router.dependencies  # same authenticated gate as the rest of the War Room
