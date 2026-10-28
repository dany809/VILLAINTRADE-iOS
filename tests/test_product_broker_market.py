"""Provider-boundary regression fixtures; these never send a real trade."""
import asyncio
import json
import threading
import time
from types import SimpleNamespace as NS

import httpx
import pytest

from vtcore.brokers import BrokerError, HTTPReader, MT5Broker, OandaBroker, validate_candles
from vtcore.market import MarketService
from vtcore.performance import compute_performance


class Terminal:
    def __init__(self):
        self.login = 71
        self.calls = []
        self.rows = []

    def initialize(self, **kwargs): return True
    def last_error(self): return (1, 'Success')
    def account_info(self):
        self.calls.append('account')
        return NS(login=self.login, server='fixture', currency='USD', balance=1000,
                  equity=1000, margin_free=1000, margin=0, profit=0)
    def positions_get(self):
        self.calls.append('positions')
        return ()
    def history_deals_get(self, *args): return self.rows
    def shutdown(self): pass


@pytest.mark.asyncio
async def test_manually_changed_account_blocks_positions_without_waiting_for_poll():
    terminal = Terminal(); broker = MT5Broker(module=terminal)
    await broker.account()
    terminal.login = 72
    with pytest.raises(BrokerError) as failure:
        await broker.positions()
    assert failure.value.code == 'MT5_ACCOUNT_CHANGED'
    assert 'positions' not in terminal.calls
    assert all(value not in json.dumps(failure.value.public()) for value in ('71', '72'))
    await broker.close()


@pytest.mark.asyncio
async def test_account_changed_during_read_discards_result():
    terminal = Terminal(); broker = MT5Broker(module=terminal)
    await broker.account()
    def changed():
        terminal.login = 72
        return ()
    terminal.positions_get = changed
    with pytest.raises(BrokerError) as failure:
        await broker.positions()
    assert failure.value.code == 'MT5_ACCOUNT_CHANGED'
    await broker.close()


@pytest.mark.asyncio
async def test_first_native_read_pins_identity_even_without_account_endpoint():
    terminal = Terminal(); broker = MT5Broker(module=terminal)
    assert await broker.positions() == []
    terminal.login = 72
    with pytest.raises(BrokerError) as failure:
        await broker.positions()
    assert failure.value.code == 'MT5_ACCOUNT_CHANGED'
    await broker.close()


@pytest.mark.asyncio
async def test_cancelled_native_read_cannot_accumulate_unbounded_followups():
    terminal = Terminal(); broker = MT5Broker(module=terminal)
    release = threading.Event(); entered = threading.Event()
    original = terminal.positions_get
    def slow():
        entered.set()
        assert release.wait(3)
        return original()
    terminal.positions_get = slow
    task = asyncio.create_task(broker.positions())
    try:
        for _ in range(100):
            if entered.is_set(): break
            await asyncio.sleep(.002)
        assert entered.is_set()
        task.cancel()
        with pytest.raises(asyncio.CancelledError): await task
        for _ in range(20):
            with pytest.raises(BrokerError) as failure: await broker.positions()
            assert failure.value.code == 'MT5_SDK_COMMUNICATION_FAILED'
        assert 'positions' not in terminal.calls
    finally:
        release.set()
        if broker._inflight is not None: await broker._inflight
        await broker.close()
    assert terminal.calls.count('positions') == 1


def deal(ticket=1, kind=1, **changes):
    return NS(**dict({'ticket':ticket,'order':22,'comment':'fixture','type':kind,
                     'time':int(time.time())-10,'time_msc':0,'symbol':'EURUSD',
                     'volume':.1,'price':1.1,'profit':20,'commission':-2,'swap':-1,'fee':-.5,
                     'position_id':33,'entry':1}, **changes))


@pytest.mark.asyncio
async def test_mt5_reported_deal_costs_charge_and_deposit_are_distinct():
    terminal = Terminal()
    terminal.rows = [deal(), deal(2,7,profit=-3,commission=0,swap=0,fee=0),
                     deal(3,2,profit=500,commission=0,swap=0,fee=0)]
    broker = MT5Broker(module=terminal)
    history = await broker.history()
    assert history[0]['realized_net_pnl'] == 16.5
    assert history[0]['currency'] == 'USD' and history[0]['account_id'] == '71'
    assert history[0]['net_pnl_verified'] and history[0]['deal_entry'] == 1
    assert history[1]['realized_net_pnl'] == -3
    assert history[2]['pnl_excluded'] and history[2]['amount'] == 500
    report = compute_performance(history, await broker.account())
    assert report['realized_net_pnl'] == 13.5
    assert report['non_pnl_records_ignored'] == 1
    await broker.close()


@pytest.mark.asyncio
async def test_missing_actual_fee_does_not_become_zero_or_verified_net():
    terminal = Terminal(); row = deal(); del row.fee; terminal.rows = [row]
    broker = MT5Broker(module=terminal)
    history = await broker.history()
    assert history[0]['net_pnl_verified'] is False and 'realized_net_pnl' not in history[0]
    assert compute_performance(history, await broker.account())['realized_net_pnl'] is None
    await broker.close()


@pytest.mark.asyncio
async def test_unknown_native_deal_type_prevents_complete_pnl_claim():
    terminal = Terminal(); terminal.rows = [deal(), deal(2,99)]
    broker = MT5Broker(module=terminal)
    result = compute_performance(await broker.history(), await broker.account())
    assert result['realized_net_pnl'] is None
    assert result['verified_net_pnl_by_currency'] == {'USD':16.5}
    await broker.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('payload', [[], None, 'private-provider-response'])
async def test_http_read_requires_object_payload_without_echoing_response(payload):
    reader = HTTPReader(transport=httpx.MockTransport(lambda request: httpx.Response(200,json=payload)))
    with pytest.raises(BrokerError) as failure: await reader.request('GET','https://example.invalid')
    assert failure.value.code == 'PROVIDER_DATA_INVALID'
    assert 'private-provider-response' not in str(failure.value.public())


@pytest.mark.asyncio
@pytest.mark.parametrize('payload', [{'result':None}, {'result':{'SOLUSD':{'b':[],'a':['1'],'c':['1']}}}, {'result':{'SOLUSD':None}}])
async def test_malformed_quote_is_actionable_provider_error(payload):
    service = MarketService(transport=httpx.MockTransport(lambda request: httpx.Response(200,json=payload)))
    with pytest.raises(BrokerError) as failure: await service.quote('crypto','SOLUSD')
    assert failure.value.code == 'PROVIDER_DATA_INVALID'
    assert not service._pending and not service._cache


@pytest.mark.asyncio
async def test_cached_quote_preserves_observation_age_and_missing_exchange_timestamp():
    calls = []
    def response(request):
        calls.append(request)
        return httpx.Response(200,json={'result':{'SOLUSD':{'b':['1'],'a':['1.1'],'c':['1.05']}}})
    service = MarketService(transport=httpx.MockTransport(response))
    first = await service.quote('crypto','SOLUSD')
    second = await service.quote('crypto','SOLUSD')
    assert first['observation_state'] == 'provider_observation'
    assert second['observation_state'] == 'cached'
    assert second['observed_at'] == first['observed_at']
    assert second['timestamp'] is None and second['timestamp_verified'] is False
    assert second['cache_age_seconds'] >= 0 and len(calls) == 1
    second['price'] = 999
    assert (await service.quote('crypto','SOLUSD'))['price'] == 1.05


@pytest.mark.asyncio
async def test_oanda_missing_positions_is_not_a_verified_empty_account():
    broker = OandaBroker('fixture','001-001',transport=httpx.MockTransport(lambda request:httpx.Response(200,json={})))
    with pytest.raises(BrokerError): await broker.positions()


@pytest.mark.asyncio
async def test_oanda_wrong_account_identity_cannot_replace_selected_account():
    payload = {'account':{'id':'001-002','currency':'USD','balance':1,'NAV':1,'marginAvailable':1,'marginUsed':0,'unrealizedPL':0}}
    broker = OandaBroker('fixture','001-001',transport=httpx.MockTransport(lambda request:httpx.Response(200,json=payload)))
    with pytest.raises(BrokerError): await broker.account()


@pytest.mark.parametrize('rows', [None, [None], [{'timestamp':time.time()-60}], 'bad'])
def test_malformed_candles_fail_at_provider_boundary(rows):
    with pytest.raises(BrokerError): validate_candles(rows,60)


@pytest.mark.asyncio
async def test_preflight_reports_only_native_contract_economics_without_invented_commission():
    from test_final_brokers import FakeMT5
    class NativeProfit(FakeMT5):
        def __init__(self): self.profit_calls=[]
        def order_calc_profit(self, direction, symbol, volume, opening, closing):
            self.profit_calls.append((direction,symbol,volume,opening,closing))
            return (closing-opening)*volume*100000*(1 if direction == 0 else -1)
        def order_send(self, request): pytest.fail('Read-only preflight must not submit an order')
    terminal=NativeProfit(); broker=MT5Broker(module=terminal)
    result=await broker.preflight({'symbol':'EURUSD','side':'buy','units':.1,'stop_loss':1.09,'take_profit':1.12})
    assert result['margin_verified'] and result['margin_required']==33
    assert result['gross_stop_loss_account']==pytest.approx(102)
    assert result['gross_target_profit_account']==pytest.approx(198)
    assert result['spread_cost_account']==pytest.approx(2)
    assert result['profit_calculation_source']=='MetaTrader5.order_calc_profit'
    assert not result['commission_verified'] and not result['costs_verified'] and result['expected_cost'] is None
    assert len(terminal.profit_calls)==3
    await broker.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('status',[429,503])
async def test_http_date_retry_deadline_is_shared_and_not_shortened(monkeypatch,status):
    from datetime import datetime, timezone
    from email.utils import format_datetime
    import vtcore.brokers as module
    wall=[1800000000.]; mono=[100.]
    monkeypatch.setattr(module.time,'time',lambda:wall[0])
    monkeypatch.setattr(module.time,'monotonic',lambda:mono[0])
    calls=[]; sleeps=[]
    async def sleep(delay): sleeps.append(delay)
    monkeypatch.setattr(module.asyncio,'sleep',sleep)
    retry=format_datetime(datetime.fromtimestamp(wall[0]+180,timezone.utc),usegmt=True)
    def handler(request):
        calls.append(request)
        return httpx.Response(status if len(calls)==1 else 200,json={'ok':True},headers={'Retry-After':retry})
    transport=httpx.MockTransport(handler)
    first=HTTPReader(transport=transport,headers={'Authorization':'Bearer private-fixture'})
    with pytest.raises(BrokerError) as failure:await first.request('GET','https://cooldown.invalid/prices')
    diagnostic=failure.value.public()[1]
    assert diagnostic['provider_status']==status and diagnostic['retry_after']==180
    assert diagnostic['retry_at']==wall[0]+180 and diagnostic['retryable']
    assert 'private-fixture' not in json.dumps(diagnostic)
    mono[0]+=120;wall[0]+=120
    second=HTTPReader(transport=transport,headers={'Authorization':'Bearer private-fixture'})
    with pytest.raises(BrokerError) as blocked:await second.request('GET','https://cooldown.invalid/candles')
    assert blocked.value.retry_after==60 and len(calls)==1 and not sleeps
    mono[0]+=60;wall[0]+=60
    assert await second.request('GET','https://cooldown.invalid/candles')=={'ok':True}
    assert len(calls)==2


@pytest.mark.asyncio
async def test_short_transient_read_retry_remains_bounded(monkeypatch):
    sleeps=[];calls=[]
    async def sleep(delay):sleeps.append(delay)
    monkeypatch.setattr(asyncio,'sleep',sleep)
    def handler(request):
        calls.append(request)
        return httpx.Response(503 if len(calls)<3 else 200,json={'ok':True})
    assert await HTTPReader(transport=httpx.MockTransport(handler)).request('GET','https://transient.invalid')=={'ok':True}
    assert len(calls)==3 and sleeps==[.25,.5]


@pytest.mark.asyncio
async def test_rate_cooldown_does_not_expose_or_mix_distinct_provider_credentials():
    calls=[]
    def handler(request):
        calls.append(request)
        return httpx.Response(429 if len(calls)==1 else 200,json={'ok':True},headers={'Retry-After':'180'})
    transport=httpx.MockTransport(handler)
    with pytest.raises(BrokerError):
        await HTTPReader(transport=transport,headers={'Authorization':'Bearer credential-A'}).request('GET','https://quota.invalid')
    result=await HTTPReader(transport=transport,headers={'Authorization':'Bearer credential-B'}).request('GET','https://quota.invalid')
    assert result=={'ok':True} and len(calls)==2
    assert 'credential-A' not in repr(HTTPReader._cooldowns)
    assert 'credential-B' not in repr(HTTPReader._cooldowns)
