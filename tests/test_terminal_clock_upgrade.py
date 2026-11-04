"""Offline fixtures only. No native terminal, credentials, or real orders."""
from datetime import datetime, timezone
from types import SimpleNamespace as NS
import time
import pytest
from vtcore.brokers import MT5Broker, BrokerError, TIMEFRAMES, validate_candles
from vtcore.mt5_clock import to_utc, to_provider, offset_at_utc, ClockPolicyError, next_bar_time
from vtcore.market import instruments_for_market
from test_final_brokers import FakeMT5

def ts(s):return datetime.fromisoformat(s).timestamp()

@pytest.mark.parametrize('day,offset',[
 ('2026-01-15T12:00:00+00:00',7200),('2026-07-15T12:00:00+00:00',10800),
 ('2026-10-30T13:08:27+00:00',7200),('2026-03-29T00:59:59+00:00',7200),
 ('2026-03-29T01:00:00+00:00',10800),('2026-10-25T00:59:59+00:00',10800),
 ('2026-10-25T01:00:00+00:00',7200)])
def test_hfm_documented_seasonal_offset(day,offset):
    assert offset_at_utc(ts(day))==offset

@pytest.mark.parametrize('day',['2026-01-15T12:00:00+00:00','2026-07-15T12:00:00+00:00','2026-10-30T13:02:35.802437+00:00'])
def test_utc_and_explicit_broker_policy_are_independent(day):
    value=ts(day)
    assert to_utc(value,'utc')==value
    raw=to_provider(value,'hfm-server-eu')
    assert to_utc(raw,'hfm-server-eu')==pytest.approx(value)
    assert to_utc(raw,'utc')==raw

@pytest.mark.parametrize('raw',['2026-03-29T03:30:00+00:00','2026-10-25T03:30:00+00:00'])
def test_nonexistent_or_ambiguous_wall_clock_fails_closed(raw):
    with pytest.raises(ClockPolicyError):to_utc(ts(raw),'hfm-server-eu')

@pytest.mark.parametrize('bad',[True,None,float('inf'),float('nan'),-1,'7200'])
def test_invalid_clock_values_not_coerced(bad):
    with pytest.raises(ClockPolicyError):to_utc(bad)

def test_monthly_bars_use_calendar_boundary():
    assert next_bar_time(ts('2026-02-01T00:00:00+00:00'),'1M',2678400)==ts('2026-03-01T00:00:00+00:00')
    assert len(TIMEFRAMES)==21

class Shifted(FakeMT5):
    TIMEFRAME_M5=5
    def __init__(self,stamp,mode='hfm-server-eu'):
        self.stamp=stamp;self.mode=mode;self.positions=[]
    def account_info(self):
        account=super().account_info();account.server='HFMarkets-Live';return account
    def symbol_info_tick(self,symbol):
        raw=to_provider(self.stamp,self.mode)
        return NS(bid=65.4,ask=65.42,time=int(raw),time_msc=int(raw*1000))
    def copy_rates_from_pos(self,symbol,tf,start,count):
        raw=to_provider(self.stamp,self.mode)
        current=int(raw//300)*300
        return [dict(time=current-600,open=65.1,high=65.6,low=65.,close=65.4,tick_volume=120),
                dict(time=current-300,open=65.4,high=65.6,low=65.2,close=65.5,tick_volume=150)]+([] if start else [dict(time=current,open=65.5,high=65.6,low=65.3,close=65.4,tick_volume=10)])

@pytest.mark.asyncio
async def test_shifted_feed_is_opt_in_and_records_raw_provenance():
    raw=Shifted(time.time()-.5)
    default=MT5Broker(module=raw)
    with pytest.raises(BrokerError):await default.quote('stocks','#Intel')
    await default.close()
    broker=MT5Broker(module=Shifted(time.time()-.5),time_policy='hfm-server-eu')
    q=await broker.quote('stocks','#Intel')
    assert -1<time.time()-q['timestamp']<5
    assert q['raw_provider_timestamp']>q['timestamp']+7000
    assert q['timestamp_policy']=='hfm_server_eu_legacy_v1'
    assert q['requested_timestamp_policy']=='hfm-server-eu'
    assert q['timestamp_basis']=='hfm_server_eu'
    assert broker.history_time_policy=='utc'
    await broker.close()

@pytest.mark.asyncio
async def test_utc_quotes_are_not_shifted_by_broker_name_or_test_detection():
    broker=MT5Broker(module=Shifted(time.time()-.5,'utc'),server='HFMarkets-Live')
    q=await broker.quote('stocks','#Intel')
    assert time.time()-q['timestamp']<5 and q['timestamp_policy']=='utc_v1'
    assert q['requested_timestamp_policy']=='utc'
    await broker.close()

@pytest.mark.asyncio
async def test_stale_intel_is_viewable_but_never_executable():
    broker=MT5Broker(module=Shifted(time.time()-3600),time_policy='hfm-server-eu')
    with pytest.raises(BrokerError) as error:await broker.quote('stocks','#Intel')
    assert error.value.code=='PRICE_STALE'
    snap=await broker.quote_snapshot('stocks','#Intel')
    assert snap['display_only'] and not snap['executable']
    assert snap['observation_state']=='last_known' and snap['quote_age_seconds']>=3599
    assert snap['session_state']=='unknown'  # Age alone does not prove closure.
    assert len(await broker.candles('stocks','#Intel','5m'))==2
    await broker.close()

@pytest.mark.asyncio
async def test_forming_candle_is_display_only_not_strategy_input():
    broker=MT5Broker(module=Shifted(time.time()-.5),time_policy='hfm-server-eu')
    completed=await broker.candles('forex','EURUSD','5m')
    display=await broker.candles('forex','EURUSD','5m',include_forming=True)
    assert len(completed)==2 and all(r['complete'] for r in completed)
    assert len(display)==3 and display[-1]['complete'] is False
    assert display[-1]['data_kind']=='forming_candle'
    assert display[-1]['volume_kind']=='tick_volume'
    await broker.close()

@pytest.mark.asyncio
async def test_overcorrecting_already_utc_data_cannot_pass_freshness():
    broker=MT5Broker(module=Shifted(time.time()-.5,'utc'),time_policy='hfm-server-eu')
    with pytest.raises(BrokerError) as error:await broker.quote('stocks','#Intel')
    assert error.value.code=='PRICE_STALE'
    await broker.close()

def test_future_candle_open_remains_rejected_in_chart_mode():
    row={'timestamp':time.time()+60,'open':1,'high':2,'low':.5,'close':1.5,'volume':10}
    with pytest.raises(BrokerError):validate_candles([row],60,include_forming=True)

def test_stock_catalog_does_not_misclassify_futures_as_shares():
    rows=[{'symbol':'#Intel','path':'Shares\\US','calculation_mode':2},
          {'symbol':'EURUSD','base_currency':'EUR','quote_currency':'USD','calculation_mode':0},
          {'symbol':'Future','path':'Futures','calculation_mode':33}]
    assert [x['symbol'] for x in instruments_for_market(rows,'stocks')]==['#Intel']

def test_paper_fixture_handles_repeated_windows_clock_reads(monkeypatch):
    import test_paper_product_integrity as test
    now=time.time();test._fixture_clock.last=0.
    monkeypatch.setattr(test.time,'time',lambda:now)
    assert test.observed(101)['observed_at']<test.observed(102)['observed_at']
    assert test.observed(stamp=now)['observed_at']==now
