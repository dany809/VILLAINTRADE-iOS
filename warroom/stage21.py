"""Stage21 Historical Research Lab: imported OHLCV, no live prices or execution.

Only deterministic descriptive statistics, paper index replay, and historical
bootstrap sampling. Never calls a broker, provider, LLM, or wallet.
"""
from __future__ import annotations
import csv
from dataclasses import dataclass
from datetime import datetime, timezone
from io import StringIO
import math
import random
import statistics

MIN_CANDLES = 100
MAX_CANDLES = 1500
MAX_CSV_CHARS = 180_000
SIMULATIONS = 10_000
SIM_HORIZON = 20
FEE_RATE = 0.001  # paper convention 10 bps per side; not an actual quote


@dataclass(frozen=True)
class Candle:
    timestamp: float
    open: float
    high: float
    low: float
    close: float
    volume: float


def _stamp(value: str) -> float:
    v = value.strip()
    try:
        if v.isdigit():
            sec = float(v)
            if len(v) >= 13:
                sec /= 1000
            datetime.fromtimestamp(sec, timezone.utc)
            return sec
        dt = datetime.fromisoformat(v.replace('Z', '+00:00'))
        if dt.tzinfo is None:
            raise ValueError('Timestamp must include timezone')
        return dt.timestamp()
    except (ValueError, OverflowError, OSError):
        raise ValueError('Timestamps must be ISO 8601 with timezone or Unix epoch seconds/ms') from None


def parse_candles(csv_text: str) -> list[Candle]:
    if not isinstance(csv_text, str) or len(csv_text) > MAX_CSV_CHARS:
        raise ValueError('CSV too large (max 180,000 characters)')
    try:
        reader = csv.DictReader(StringIO(csv_text, newline=''), strict=True)
        if not reader.fieldnames:
            raise ValueError('Missing CSV header')
        names = [name.strip().lower() for name in reader.fieldnames if name is not None]
        if len(names) != len(reader.fieldnames) or len(names) != len(set(names)):
            raise ValueError('Duplicate or invalid CSV headers')
        time_col = 'timestamp' if 'timestamp' in names else 'time' if 'time' in names else ''
        if not time_col or not {'open','high','low','close','volume'}.issubset(names):
            raise ValueError('Required columns: timestamp,open,high,low,close,volume')
        # Normalize field names so headers can be mixed case or contain spaces.
        rows = []
        for number, row in enumerate(reader, 2):
            if number > MAX_CANDLES + 1:
                raise ValueError('Maximum 1,500 candles')
            if None in row:
                raise ValueError(f'Row {number}: too many values')
            r = {str(k).strip().lower(): v for k,v in row.items()}
            try:
                t = _stamp(str(r[time_col]))
                vals = [float(r[key]) for key in ('open','high','low','close','volume')]
            except (TypeError, ValueError, KeyError) as exc:
                raise ValueError(f'Row {number}: invalid timestamp or numeric field') from None
            if not all(math.isfinite(x) for x in (t,*vals)):
                raise ValueError(f'Row {number}: non-finite value')
            o,h,l,c,v = vals
            if min(o,h,l,c) <= 0 or v < 0 or h < max(o,c,l) or l > min(o,c,h):
                raise ValueError(f'Row {number}: invalid OHLCV relationship')
            if rows and t <= rows[-1].timestamp:
                raise ValueError(f'Row {number}: times must strictly increase')
            rows.append(Candle(t,o,h,l,c,v))
        if len(rows) < MIN_CANDLES:
            raise ValueError(f'At least {MIN_CANDLES} candles required')
        return rows
    except csv.Error:
        raise ValueError('Malformed CSV') from None


def _rounded(x: float | None, decimals=4):
    return round(x, decimals) if x is not None else None


def _rsi(values: list[float], period=14) -> float:
    diffs = [values[i] - values[i-1] for i in range(len(values)-period, len(values))]
    avg_gain = sum(max(d,0) for d in diffs)/period
    avg_loss = sum(max(-d,0) for d in diffs)/period
    if avg_gain == avg_loss == 0: return 50.0
    if avg_loss == 0: return 100.0
    return 100 - 100/(1 + avg_gain/avg_loss)


def _levels(cs: list[Candle]) -> dict:
    # Confirmed pivots require two candles on EACH side, excluding the current bar.
    peaks, troughs = [], []
    for i in range(2, len(cs)-2):
        if all(cs[i].high > cs[j].high for j in (i-2,i-1,i+1,i+2)):
            peaks.append(cs[i].high)
        if all(cs[i].low < cs[j].low for j in (i-2,i-1,i+1,i+2)):
            troughs.append(cs[i].low)
    # Nearest distinct levels, not optimized clustering or predictive support.
    current=cs[-1].close
    def get(pool, reverse):
        values=sorted(set(round(x, 10) for x in pool),reverse=reverse)
        return values[:4]
    return {'historical_pivot_highs':get([p for p in peaks if p>=current],False),
            'historical_pivot_lows':get([p for p in troughs if p<=current],True),
            'last_20_high':_rounded(max(c.high for c in cs[-21:-1]),8),
            'last_20_low':_rounded(min(c.low for c in cs[-21:-1]),8)}


def _gaps(cs: list[Candle]) -> list[dict]:
    gaps=[]
    for i in range(max(2, len(cs)-100),len(cs)):
        a,b = cs[i-2],cs[i]
        if b.low > a.high:
            gaps.append({'kind':'up_gap','after_timestamp':int(b.timestamp),
                         'from':_rounded(a.high,8),'to':_rounded(b.low,8)})
        elif b.high < a.low:
            gaps.append({'kind':'down_gap','after_timestamp':int(b.timestamp),
                         'from':_rounded(b.high,8),'to':_rounded(a.low,8)})
    return gaps[-5:]


def _replay(cs: list[Candle], fee=FEE_RATE) -> dict:
    """LONG-FLAT, historical SMA20>50, decisions on prior close, fill next open.

    No leverage, borrowing, or slippage model. Fees charged both directions.
    Equity units represent paper index units, not real dollars.
    """
    closes=[c.close for c in cs]
    fast=[None]*len(cs);slow=[None]*len(cs)
    for i in range(19,len(cs)):
        fast[i]=sum(closes[i-19:i+1])/20
    for i in range(49,len(cs)):
        slow[i]=sum(closes[i-49:i+1])/50
    cash=100.0; units=0.; state=0; entry_cost=None; trade_returns=[]; fees_paid=0.
    equity_curve=[{'timestamp':int(cs[49].timestamp),'index':100.0}]
    peak=100.;worst_draw=0.
    for i in range(50,len(cs)):
        desired=1 if fast[i-1]>slow[i-1] else 0
        at=cs[i].open
        if state==1 and desired==0:
            gross=units*at;fee_paid=gross*fee;cash=gross-fee_paid;fees_paid+=fee_paid
            trade_returns.append(100*(cash/entry_cost-1));entry_cost=None;units=0.;state=0
        elif state==0 and desired==1:
            entry_cost=cash; fee_paid=cash*fee;fees_paid+=fee_paid
            units=(cash-fee_paid)/at;cash=0.;state=1
        equity=cash + units*cs[i].close
        peak=max(peak,equity);worst_draw=min(worst_draw,100*(equity/peak-1))
        equity_curve.append({'timestamp':int(cs[i].timestamp),'index':_rounded(equity,4)})
    if state:
        gross=units*cs[-1].close;fee_paid=gross*fee;fees_paid+=fee_paid
        cash=gross-fee_paid;trade_returns.append(100*(cash/entry_cost-1))
        equity_curve[-1]['index']=_rounded(cash,4)
        worst_draw=min(worst_draw,100*(cash/peak-1))
    # Same start/end with fee per side; simplified buy-and-hold paper benchmark.
    benchmark=100*(1-fee)*cs[-1].close/cs[50].open*(1-fee)
    return {'strategy':'Illustrative SMA20/50 long-flat; previous-close signal, next-open fill',
            'starting_index':100,'ending_index':_rounded(cash,4),
            'net_change_pct':_rounded(cash-100,3), 'benchmark_buy_hold_change_pct':_rounded(benchmark-100,3),
            'max_drawdown_pct':_rounded(worst_draw,3),'completed_paper_trades':len(trade_returns),
            'win_rate_pct':_rounded(sum(r>0 for r in trade_returns)/len(trade_returns)*100,2) if trade_returns else None,
            'fee_rate_per_side_pct':fee*100, 'fees_paper_index_units':_rounded(fees_paid,4),
            'ignores_spread_slippage_funding_taxes':True,
            'curve':equity_curve[::max(1,len(equity_curve)//110)][:130]}


def _bootstrap(cs: list[Candle]) -> dict:
    """Return resampling, NOT a trained predictor or independent forecasts."""
    sample = cs[-251:]
    changes = [math.log(sample[i].close / sample[i-1].close)
               for i in range(1,len(sample))]
    rng=random.Random(21021)
    outcomes=[]
    for _ in range(SIMULATIONS):
        total=0.
        for _ in range(SIM_HORIZON):
            total+=changes[rng.randrange(len(changes))]
        # Cap exponent to avoid overflow for pathologically volatile inputs.
        outcomes.append(100*(math.exp(min(100,max(-100,total)))-1))
    outcomes.sort()
    def percentile(p):
        x=(len(outcomes)-1)*p;i=int(x);f=x-i
        return _rounded(outcomes[i]*(1-f)+outcomes[min(i+1,len(outcomes)-1)]*f,2)
    return {'method':'Bootstrap resampling of historical one-bar log returns',
            'trials':SIMULATIONS,'horizon_candles':SIM_HORIZON,
            'sample_returns':len(changes),'simulated_change_pct':{'p05':percentile(.05),'p50':percentile(.5),'p95':percentile(.95)},
            'simulated_paths_down_pct':_rounded(100*sum(x<0 for x in outcomes)/len(outcomes),2),
            'not_a_prediction':True,
            'assumptions':'Historical returns sampled independently with replacement; ignores changing regimes, order of returns, fees, gaps and liquidity.'}


def analyze_csv(csv_text: str, *, source_label='user_supplied_unverified') -> dict:
    if source_label not in ('user_supplied_unverified','synthetic_demo'):
        raise ValueError('Unrecognized source label')
    cs=parse_candles(csv_text)
    dates=[c.timestamp for c in cs]
    times=[dates[i]-dates[i-1] for i in range(1,len(cs))]
    interval=statistics.median(times)
    warnings=[]
    if any(t > interval*1.5 or t < interval*.5 for t in times):
        warnings.append('Irregular or missing time intervals')
    if sum(c.volume==0 for c in cs):warnings.append('Zero-volume candles detected')
    if max(c.close for c in cs)/min(c.close for c in cs)>100:
        warnings.append('Prices span more than 100x; resampling may be unstable')
    closes=[c.close for c in cs]
    levels=_levels(cs)
    prev_high=max(c.high for c in cs[-21:-1])
    prev_low=min(c.low for c in cs[-21:-1])
    last=cs[-1]
    sweep = ('lower_level_sweep_candidate' if last.low < prev_low and last.close>prev_low else
             'upper_level_sweep_candidate' if last.high>prev_high and last.close<prev_high else
             'none_observed_in_last_candle')
    return {'mode':'OFFLINE_HISTORICAL_RESEARCH_ONLY', 'source_label':source_label,
            'live_price_available':False,'execution_connected':False,
            'data':{'candles':len(cs),'first_timestamp':int(cs[0].timestamp),
                    'last_timestamp':int(cs[-1].timestamp),'median_bar_seconds':int(interval),
                    'latest_close':_rounded(last.close,8),'quality_warnings':warnings},
            'indicators':{'sma20':_rounded(sum(closes[-20:])/20,8),
                          'sma50':_rounded(sum(closes[-50:])/50,8),
                          'rsi14':_rounded(_rsi(closes),2),
                          'last_candle_sweep':sweep,
                          'confirmed_historical_levels':levels,
                          'historical_three_candle_gaps':_gaps(cs)},
            'paper_replay':_replay(cs), 'bootstrap':_bootstrap(cs),
            'notes':['Uploaded candles are not independently verified',
                     'Swing levels and fair-value-gap candidates are descriptive, not trade instructions',
                     'Simulation is synthetic and cannot establish future profit probability',
                     'No market scanner, authenticated live ticks, wallet access, or order execution']}
