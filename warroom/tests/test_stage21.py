"""Offline Stage21 regression tests. No market or model network calls."""
from datetime import datetime, timezone, timedelta
from pathlib import Path
import math
import pytest
from warroom.stage21 import analyze_csv, parse_candles, _replay, _bootstrap


def dataset(n=160, *, jump=None):
    base=datetime(2025,1,1,tzinfo=timezone.utc)
    rows=['timestamp,open,high,low,close,volume']
    close=100.
    for i in range(n):
        o=close
        c=o*(1 + ((i % 10)-4)/1000)
        if i==jump: c=o*1.5
        high=max(o,c)*1.005
        low=min(o,c)*.995
        rows.append(f'{(base+timedelta(hours=i)).isoformat()},{o:.9f},{high:.9f},{low:.9f},{c:.9f},{1000+i}')
        close=c
    return '\n'.join(rows)


def test_import_valid_and_offline():
    d=analyze_csv(dataset())
    assert d['mode']=='OFFLINE_HISTORICAL_RESEARCH_ONLY'
    assert d['execution_connected'] is False
    assert d['live_price_available'] is False
    assert d['data']['candles']==160
    assert d['data']['quality_warnings']==[]
    assert d['bootstrap']['trials']==10000
    assert d['bootstrap']['horizon_candles']==20
    assert d['bootstrap']['not_a_prediction'] is True
    assert d['paper_replay']['starting_index']==100
    assert len(d['paper_replay']['curve'])>0


def test_synthetic_source_is_explicit():
    d=analyze_csv(dataset(),source_label='synthetic_demo')
    assert d['source_label']=='synthetic_demo'
    with pytest.raises(ValueError,match='source label'):
        analyze_csv(dataset(),source_label='REAL_BROKER')

@pytest.mark.parametrize('invalid, expected',[
  ('timestamp,open,high,low,close,volume\n2025-01-01T00:00:00Z,1,3,0.5,2,3','At least'),
  (dataset(99),'At least 100'),
  (dataset(1501),'Maximum 1,500'),
  (dataset().replace(',1000\n',',-100\n',1),'invalid OHLCV'),
  (dataset().replace(',1000\n',',nan\n',1),'non-finite'),
  (dataset().replace('timestamp,open,high,low,close,volume', 'timestamp,open,open,high,low,close,volume'),'Duplicate'),
  (dataset().replace('2025-01-01T00:00:00+00:00','2025-01-01T00:00:00'),'invalid timestamp'),
], ids=[
  'one-candle',
  'below-minimum',
  'above-maximum',
  'negative-volume',
  'non-finite-volume',
  'duplicate-columns',
  'naive-timestamp',
])
def test_bad_csv_is_rejected(invalid,expected):
    with pytest.raises(ValueError,match=expected):parse_candles(invalid)


def test_order_enforced_and_prohibited_extra_fields():
    text=dataset()
    lines=text.split('\n'); lines[5],lines[6]=lines[6],lines[5]
    with pytest.raises(ValueError,match='strictly increase'):parse_candles('\n'.join(lines))
    lines=dataset().split('\n');lines[5]+=',added'
    with pytest.raises(ValueError,match='too many values'):parse_candles('\n'.join(lines))


def test_bootstrap_deterministic_and_finite():
    candles=parse_candles(dataset(jump=89))
    a=_bootstrap(candles);b=_bootstrap(candles)
    assert a==b
    assert all(math.isfinite(v) for v in a['simulated_change_pct'].values())
    assert a['simulated_change_pct']['p05'] <= a['simulated_change_pct']['p50'] <= a['simulated_change_pct']['p95']


def test_replay_data_is_paper_only_and_fees_applied():
    candles=parse_candles(dataset())
    zero=_replay(candles,fee=0)
    paid=_replay(candles,fee=.001)
    assert paid['ending_index']<=zero['ending_index'] + 1e-5
    assert paid['completed_paper_trades']>=0
    assert paid['max_drawdown_pct']<=0
    assert paid['ignores_spread_slippage_funding_taxes'] is True


def test_asset_mirrors_and_html_insertion():
    root=Path(__file__).resolve().parents[2]
    html=(root/'index.html').read_text(encoding='utf-8')
    assert html==(root/'public/index.html').read_text(encoding='utf-8')
    assert 'wr21-lab' in html and 'assets/stage21-lab.js' in html
    for rel in ('stage21-lab.css','stage21-lab.js'):
        assert (root/'assets'/rel).read_bytes()==(root/'public/assets'/rel).read_bytes()
    js=(root/'assets/stage21-lab.js').read_text(encoding='utf-8')
    assert 'innerHTML' not in js
    assert 'stage21/analyze' in js
    src=(root/'warroom/stage21.py').read_text()
    for forbidden in ('wallet.sign','place_order','send_transaction','GROQ_API_KEY'):
        assert forbidden not in src
