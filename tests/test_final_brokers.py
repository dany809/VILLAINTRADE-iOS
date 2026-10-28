"""Offline adapter contract and failure tests. These never submit real orders."""
import asyncio,json,time
from types import SimpleNamespace as NS
import httpx,pytest
from vtcore.brokers import (BrokerError,ExecutionUnknown,OandaBroker,MT5Broker,SolanaReadOnly,HTTPReader,validate_candles,validate_quote)
from vtcore.market import MarketService

ACCOUNT='001-001-1234567-001'
NOW=lambda:time.time()-1

def response(request,payload,status=200,headers=None):return httpx.Response(status,json=payload,request=request,headers=headers)

def test_reject_nonfinite_crossed_and_future_quotes():
    for bid,ask,t in [(float('nan'),1,NOW()),(1,float('inf'),NOW()),(2,1,NOW()),(1,2,time.time()+1000)]:
        with pytest.raises(BrokerError):validate_quote(bid,ask,t,'broker','EUR_USD','forex')

def test_closed_ordered_candles_and_geometry():
    rows=[{'timestamp':time.time()-120,'open':1,'high':2,'low':.5,'close':1.5,'volume':5,'source':'x'}, {'timestamp':time.time()-5,'open':1,'high':2,'low':.5,'close':1.5,'volume':5}]
    assert len(validate_candles(rows,60))==1
    with pytest.raises(BrokerError):validate_candles([rows[0],rows[0]],60)
    rows[0]['high']=.8
    with pytest.raises(BrokerError):validate_candles(rows,60)

@pytest.mark.asyncio
async def test_oanda_summary_normalized_without_fake_risk():
    a={'id':ACCOUNT,'currency':'USD','balance':'1000','NAV':'999','marginAvailable':'900','marginUsed':'99','unrealizedPL':'-1'}
    b=OandaBroker('test-secret',ACCOUNT,transport=httpx.MockTransport(lambda r:response(r,{'account':a})))
    out=await b.account()
    assert out['balance']==1000 and out['equity']==999 and out['available_margin']==900
    assert out['positions_verified'] is False and out['open_risk_amount'] is None
    assert 'test-secret' not in str(out)

@pytest.mark.asyncio
async def test_oanda_authentication_rejection_redacted():
    b=OandaBroker('do-not-print',ACCOUNT,transport=httpx.MockTransport(lambda r:response(r,{'errorMessage':'do-not-print'},401)))
    with pytest.raises(BrokerError,match='HTTP 401') as e:await b.account()
    assert 'do-not-print' not in str(e.value)

@pytest.mark.asyncio
async def test_oanda_quote_tradeable_timestamp_and_spread():
    payload={'prices':[{'instrument':'EUR_USD','status':'tradeable','bids':[{'price':'1.1000'}],'asks':[{'price':'1.1002'}],'time':NOW()}]}
    b=OandaBroker('x',ACCOUNT,transport=httpx.MockTransport(lambda r:response(r,payload)))
    q=await b.quote('forex','EUR/USD');assert q['ask']>q['bid'] and q['executable'] and q['source']=='oanda-v20-live'
    payload['prices'][0]['status']='non-tradeable'
    with pytest.raises(BrokerError):await b.quote('forex','EUR/USD')

@pytest.mark.asyncio
async def test_oanda_candles_complete_only():
    payload={'candles':[{'complete':True,'time':time.time()-120,'mid':{'o':'1','h':'2','l':'.5','c':'1.5'},'volume':10},{'complete':False,'time':time.time()-10,'mid':{'o':'1','h':'2','l':'.5','c':'1.5'},'volume':2}]}
    b=OandaBroker('x',ACCOUNT,transport=httpx.MockTransport(lambda r:response(r,payload)))
    rows=await b.candles('forex','EUR_USD');assert len(rows)==1 and rows[0]['complete']

@pytest.mark.asyncio
async def test_submission_no_network_retry_unknown():
    calls=[]
    def handler(r):calls.append(r);raise httpx.ReadTimeout('secret',request=r)
    reader=HTTPReader(transport=httpx.MockTransport(handler))
    with pytest.raises(ExecutionUnknown):await reader.request('POST','https://example.invalid/order',safe=False,json={})
    assert len(calls)==1

@pytest.mark.asyncio
async def test_read_long_rate_limit_abstains_without_retrying_early(monkeypatch):
    delays=[]
    async def sleep(delay):delays.append(delay)
    monkeypatch.setattr(asyncio,'sleep',sleep)
    calls=[]
    def handler(r):
        calls.append(r)
        return response(r,{} if len(calls)<3 else {'ok':True},429 if len(calls)<3 else 200,{'retry-after':'999'})
    transport=httpx.MockTransport(handler)
    with pytest.raises(BrokerError) as failure:
        await HTTPReader(transport=transport).request('GET','https://example.invalid')
    assert failure.value.code=='PROVIDER_RATE_LIMITED' and failure.value.retry_after==999
    with pytest.raises(BrokerError):
        await HTTPReader(transport=transport).request('GET','https://example.invalid/other-read')
    assert len(calls)==1 and delays==[]

@pytest.mark.asyncio
async def test_execute_oanda_mock_only_protective_stops_price_bound():
    calls=[]
    def handler(r):
        calls.append(r)
        if r.url.path.endswith('/instruments'):return response(r,{'instruments':[{'name':'EUR_USD','tradeUnitsPrecision':0,'minimumTradeSize':'1','maximumOrderUnits':'1000000','marginRate':'.03','displayPrecision':5}]})
        if r.url.path.endswith('/summary'):return response(r,{'account':{'id':ACCOUNT,'currency':'USD','balance':'1000','NAV':'999','marginAvailable':'900','marginUsed':'99','unrealizedPL':'-1'}})
        if r.method=='GET':return response(r,{'prices':[{'instrument':'EUR_USD','status':'tradeable','bids':[{'price':'1.1'}],'asks':[{'price':'1.1002'}],'time':NOW()}]})
        payload=json.loads(r.content)['order']
        assert payload['type']=='MARKET' and payload['stopLossOnFill']['price']=='1.09000'
        assert payload['takeProfitOnFill']['price']=='1.12000' and float(payload['priceBound'])<1.103
        assert payload['clientExtensions']['id']=='order-123'
        return response(r,{'orderFillTransaction':{'id':'5','orderID':'4','units':'10','price':'1.1002','time':NOW(),'commission':'0','pl':'0'}})
    b=OandaBroker('x',ACCOUNT,transport=httpx.MockTransport(handler))
    result=await b.execute({'symbol':'EUR_USD','market':'forex','side':'buy','units':10,'entry':1.1002,'stop_loss':1.09,'take_profit':1.12,'idempotency_key':'order-123'})
    assert result['status']=='filled' and result['filled_price']==1.1002 and result['filled_units']==10
    assert len(calls)==4

@pytest.mark.asyncio
async def test_execute_rejects_stale_quote_and_invalid_stops():
    def handler(r):return response(r,{'prices':[{'instrument':'EUR_USD','status':'tradeable','bids':[{'price':'1.1'}],'asks':[{'price':'1.1002'}],'time':time.time()-600}]})
    b=OandaBroker('x',ACCOUNT,transport=httpx.MockTransport(handler))
    with pytest.raises(BrokerError,match='Stale'):await b.execute({'symbol':'EUR_USD','side':'buy','units':10,'entry':1.1002,'stop_loss':1.09,'take_profit':1.12,'idempotency_key':'id'})

@pytest.mark.asyncio
async def test_solana_balance_read_only_and_invalid_key():
    calls=[]
    def handler(r):calls.append(json.loads(r.content));return response(r,{'jsonrpc':'2.0','id':1,'result':{'context':{'slot':555},'value':1200000000}})
    b=SolanaReadOnly(transport=httpx.MockTransport(handler))
    a=await b.account('So11111111111111111111111111111111111111112')
    assert a['balance']==1.2 and a['read_only'] and a['slot']==555
    assert calls[0]['method']=='getBalance' and a['equity'] is None
    with pytest.raises(BrokerError):await b.account('private key invalid')

@pytest.mark.asyncio
async def test_solana_rpc_error_not_fabricated_zero():
    b=SolanaReadOnly(transport=httpx.MockTransport(lambda r:response(r,{'error':{'code':-32000,'message':'bad'}})))
    with pytest.raises(BrokerError):await b.account('So11111111111111111111111111111111111111112')

@pytest.mark.asyncio
async def test_crypto_kraken_snapshot_not_executable():
    service=MarketService(transport=httpx.MockTransport(lambda r:response(r,{'error':[],'result':{'SOLUSD':{'a':['140.2'],'b':['140.1'],'c':['140.15']}}})))
    q=await service.quote('crypto','SOLUSD')
    assert q['price']==140.15 and q['timestamp'] is None and not q['timestamp_verified'] and not q['executable']

@pytest.mark.asyncio
async def test_kraken_closed_candles_only():
    now=int(time.time())
    data={'error':[],'result':{'SOLUSD':[[now-120,'1','2','.5','1.5','1.2','5',10],[now-5,'1','2','.5','1.5','1.2','5',10]],'last':now}}
    service=MarketService(transport=httpx.MockTransport(lambda r:response(r,data)))
    assert len(await service.candles('crypto','SOLUSD'))==1

@pytest.mark.asyncio
async def test_forex_gold_requires_real_broker():
    service=MarketService()
    with pytest.raises(BrokerError,match='supported broker'):await service.quote('forex','EUR_USD')
    with pytest.raises(BrokerError,match='supported broker'):await service.candles('gold','XAU_USD')

@pytest.fixture
def terminal_calls_inline(monkeypatch):
    # Terminal itself is mocked; avoid executor thread teardown in Linux sandbox.
    async def inline(fn,*args,**kwargs):return fn(*args,**kwargs)
    monkeypatch.setattr(asyncio,'to_thread',inline)

class FakeMT5:
    TIMEFRAME_M1=1
    def initialize(self,**kwargs):return True
    def account_info(self):return NS(login=12,currency='USD',balance=1000,equity=1001,margin_free=900,margin=101,profit=1)
    def symbol_info(self,symbol):return NS(trade_contract_size=100000,volume_step=.01,volume_min=.01,volume_max=100,currency_profit='USD',digits=5,point=.00001,trade_exemode=0,filling_mode=1)
    def symbol_select(self,*args):return True
    def symbol_info_tick(self,symbol):return NS(bid=1.1,ask=1.1002,time=int(time.time()),time_msc=int(time.time()*1000))
    def positions_get(self):return ()
    def order_calc_margin(self,*args):return 33.0
    def order_send(self,request):self.request=request;return NS(retcode=10009,order=123,volume=request['volume'],price=1.1002)

@pytest.mark.asyncio
async def test_mt5_contract_lots_and_unknown_fee_blocker(terminal_calls_inline):
    mt5=FakeMT5();b=MT5Broker(module=mt5)
    spec=await b.instrument('EURUSD');assert spec['unit_size']==100000 and spec['unit_step']==.01
    a=await b.account();assert a['equity']==1001 and not a['positions_verified']
    pre=await b.preflight({'symbol':'EURUSD','side':'buy','units':.01})
    assert pre['margin_verified'] and pre['margin_required']==33 and not pre['costs_verified'] and pre['expected_cost'] is None

@pytest.mark.asyncio
async def test_mt5_mock_submission_preserves_protective_stops(terminal_calls_inline):
    mt5=FakeMT5();b=MT5Broker(module=mt5)
    o={'symbol':'EURUSD','side':'buy','units':.01,'entry':1.1002,'stop_loss':1.09,'take_profit':1.12,'idempotency_key':'x'*30}
    r=await b.execute(o);assert r['status']=='filled' and mt5.request['sl']==1.09 and mt5.request['tp']==1.12
    with pytest.raises(BrokerError,match='identity'):await b.execute({**o,'idempotency_key':'x'*32})
    with pytest.raises(BrokerError,match='volume'):await b.execute({**o,'units':.015})

def test_timestamp_rejects_naive_and_nonpositive_iso():
    from vtcore.brokers import timestamp
    for value in ('2020-01-01T12:00:00','1960-01-01T00:00:00Z'):
        with pytest.raises(BrokerError):timestamp(value)
    assert timestamp('2020-01-01T12:00:00Z')>0

@pytest.mark.asyncio
async def test_mt5_disconnect_shutdown_and_forget_password(terminal_calls_inline):
    mt5=FakeMT5();mt5.shutdown=lambda:setattr(mt5,'closed',True)
    b=MT5Broker(password='secret',module=mt5);await b.account();await b.close()
    assert mt5.closed and not b._ready and b._password is None

@pytest.mark.asyncio
async def test_crypto_discovery_uses_base_token_and_highest_liquidity():
    mint='So11111111111111111111111111111111111111112';pool='11111111111111111111111111111111'
    def handler(r):
        if r.url.path.endswith('/pools'):
            return response(r,{'data':[{'attributes':{'address':pool,'name':'SOL / USDC','base_token_price_usd':'140','reserve_in_usd':'10000','volume_usd':{'h24':'20000'}},'relationships':{'base_token':{'data':{'id':'solana_'+mint}}}}]})
        return response(r,{'data':{'attributes':{'base_token_price_usd':'140','reserve_in_usd':'10000','volume_usd':{'h24':'20000'}}}})
    s=MarketService(transport=httpx.MockTransport(handler));q=await s.quote('crypto',mint)
    assert q['price']==140 and q['pool']==pool and q['bid'] is None and not q['executable']

@pytest.mark.asyncio
async def test_oanda_history_refuses_external_page_url():
    b=OandaBroker('x',ACCOUNT,transport=httpx.MockTransport(lambda r:response(r,{'pages':['https://malicious.invalid/steal']})))
    with pytest.raises(BrokerError,match='Unexpected transaction'):await b.history()

@pytest.mark.asyncio
async def test_mt5_rejects_unsupported_execution_mode_and_moved_entry(terminal_calls_inline):
    mt5=FakeMT5();b=MT5Broker(module=mt5)
    order={'symbol':'EURUSD','side':'buy','units':.01,'entry':1.05,'stop_loss':1.04,'take_profit':1.12,'idempotency_key':'x'*30}
    with pytest.raises(BrokerError,match='approved price bound'):await b.execute(order)
    original=mt5.symbol_info
    def unsupported(symbol):
        s=original(symbol);s.trade_exemode=2;return s
    mt5.symbol_info=unsupported
    with pytest.raises(BrokerError,match='execution mode'):await b.execute({**order,'entry':1.1002})


@pytest.mark.asyncio
async def test_mt5_native_sdk_calls_remain_on_one_worker_thread():
    """Regression: bundled native terminal SDK must use a stable IPC thread."""
    import threading

    class ProbeMT5(FakeMT5):
        def __init__(self): self.threads = []
        def initialize(self, **kwargs):
            self.threads.append(threading.get_ident())
            return True
        def account_info(self):
            self.threads.append(threading.get_ident())
            return super().account_info()
        def positions_get(self):
            self.threads.append(threading.get_ident())
            return ()
        def shutdown(self):
            self.threads.append(threading.get_ident())

    fake = ProbeMT5()
    broker = MT5Broker(module=fake)
    assert (await broker.account())['source'] == 'metatrader5-terminal'
    assert await broker.positions() == []
    await broker.close()
    # Both identity reads around positions_get must use the very same worker.
    assert len(fake.threads) == 6 and len(set(fake.threads)) == 1
