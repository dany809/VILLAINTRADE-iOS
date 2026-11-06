"""Official public endpoint fixtures; no invented event times or executable quotes."""
import time
from datetime import datetime, timezone

import httpx
import pytest

from vtcore.market import MarketService
from vtcore.brokers import BrokerError


def kraken_service(*, age=1, price='89.25', currency='ZUSD', pair='SOLUSD'):
    calls=[]
    def reply(request):
        calls.append(request.url.path)
        if request.url.path.endswith('AssetPairs'):
            return httpx.Response(200,json={'error':[],'result':{'SOLUSD':{'altname':'SOLUSD','wsname':'SOL/USD','quote':currency}}})
        if request.url.path.endswith('Trades'):
            return httpx.Response(200,json={'error':[],'result':{pair:[[price,'1',time.time()-age,'b','l','',1]],'last':'opaque-provider-cursor'}})
        if request.url.path.endswith('Ticker'):
            return httpx.Response(200,json={'error':[],'result':{'SOLUSD':{'b':['89'],'a':['90'],'c':['89.25']}}})
        raise AssertionError('Unexpected endpoint '+str(request.url))
    return MarketService(transport=httpx.MockTransport(reply)),calls


@pytest.mark.asyncio
async def test_trade_event_timestamp_is_separate_from_ticker_and_retrieval_time():
    service,calls=kraken_service()
    ticker=await service.quote('crypto','SOLUSD')
    assert ticker['timestamp'] is None and ticker['timestamp_verified'] is False
    trade=await service.signal_quote('crypto','SOL/USD')
    assert trade['timestamp_verified'] is True and trade['executable'] is False
    assert trade['timestamp']==trade['provider_timestamp_raw']<trade['observed_at']
    assert trade['timestamp_field']=='trade.time' and trade['observation_kind']=='recent_trade'
    assert trade['symbol']=='SOL/USD' and trade['provider_symbol']=='SOLUSD'
    assert trade['bid'] is trade['ask'] is None and trade['price']==89.25
    again=await service.signal_quote('crypto','SOL/USD')
    assert again['timestamp']==trade['timestamp'] and calls.count('/0/public/Trades')==1


@pytest.mark.asyncio
@pytest.mark.parametrize('change',[{'age':60},{'age':-60},{'age':-3},{'price':'NaN'},{'price':'0'},
                                 {'currency':'ZEUR'},{'pair':'XETHZUSD'}])
async def test_invalid_stale_future_currency_or_asset_data_never_becomes_a_signal_observation(change):
    service,_=kraken_service(**change)
    with pytest.raises(BrokerError):await service.signal_quote('crypto','SOLUSD')


@pytest.mark.asyncio
async def test_cached_trade_is_rechecked_against_clock(monkeypatch):
    service,_=kraken_service();trade=await service.signal_quote('crypto','SOLUSD')
    monkeypatch.setattr('vtcore.market.time.time',lambda:trade['timestamp']+16)
    with pytest.raises(BrokerError) as error:await service.signal_quote('crypto','SOLUSD')
    assert error.value.code=='PRICE_STALE'


POOL='A'*32
BASE='B'*32
OTHER='C'*32


def gecko_service(*, side='to', age=1, identity=BASE, anomalous=False, timezone_present=True):
    def reply(request):
        if request.url.path.endswith('/trades'):
            dt=datetime.fromtimestamp(time.time()-age,timezone.utc)
            stamp=dt.isoformat() if timezone_present else dt.replace(tzinfo=None).isoformat()
            return httpx.Response(200,json={'data':[{'type':'trade','attributes':{
                'block_timestamp':stamp,'is_anomalous':anomalous,
                'from_token_address':BASE if side=='from' else OTHER,
                'to_token_address':BASE if side=='to' else OTHER,
                'price_from_in_usd':'0.002' if side=='from' else '99',
                'price_to_in_usd':'0.002' if side=='to' else '99'}}]})
        assert request.url.path.endswith('/pools/'+POOL)
        return httpx.Response(200,json={'data':{'attributes':{'address':POOL,'reserve_in_usd':'50000'},
            'relationships':{'base_token':{'data':{'id':'solana_'+identity}}}}})
    return MarketService(transport=httpx.MockTransport(reply))


@pytest.mark.asyncio
@pytest.mark.parametrize('side',['from','to'])
async def test_pool_uses_exact_base_token_side_and_original_block_timestamp(side):
    result=await gecko_service(side=side).signal_quote('crypto','pool:'+POOL)
    assert result['price']==.002 and result['base_mint']==BASE
    assert result['timestamp_field']=='block_timestamp'
    assert result['timestamp']==result['provider_timestamp_raw']==datetime.fromisoformat(result['provider_event_timestamp_raw']).timestamp()
    assert result['liquidity_evidence']['observed_at']>result['timestamp']
    assert result['liquidity_evidence']['timestamp'] is None
    from vtcore.council import make_snapshot
    snapshot=make_snapshot({'market':'crypto','symbol':'pool:'+POOL,'quote':result})
    liquidity=next(row for row in snapshot['evidence'] if row['path']=='quote.liquidity_evidence.value_usd')
    assert liquidity['event_time'] is None and liquidity['source']=='geckoterminal-solana-pool'
    assert result['executable'] is False and result['bid'] is result['ask'] is None


@pytest.mark.asyncio
@pytest.mark.parametrize('change',[{'side':'neither'},{'identity':'D'*32},{'anomalous':True},
                                 {'anomalous':None},{'age':90},{'age':-60},{'timezone_present':False}])
async def test_pool_unknown_identity_anomaly_and_missing_event_time_fail_closed(change):
    with pytest.raises(BrokerError):await gecko_service(**change).signal_quote('crypto','pool:'+POOL)


@pytest.mark.asyncio
async def test_cached_pool_metadata_cannot_relabel_a_base_trade_as_another_mint(monkeypatch):
    service=gecko_service()
    async def resolved_pool(symbol):
        return POOL
    monkeypatch.setattr(service,'_pool',resolved_pool)
    valid=await service.signal_quote('crypto',BASE)
    assert valid['base_mint']==BASE and valid['symbol']==BASE
    with pytest.raises(BrokerError,match='base token'):
        await service.signal_quote('crypto',OTHER)


@pytest.mark.asyncio
async def test_connected_broker_quotes_are_not_reinterpreted():
    observed={'symbol':'#Intel','market':'stocks','timestamp':time.time(),'timestamp_verified':True,'source':'test-broker'}
    class Broker:
        async def quote(self,market,symbol):
            assert (market,symbol)==('stocks','#Intel')
            return observed
    assert await MarketService(broker=Broker()).signal_quote('stocks','#Intel') is observed


@pytest.mark.asyncio
@pytest.mark.parametrize('provider',['kraken','gecko'])
async def test_event_observations_pass_real_readonly_risk_clock_contract(tmp_path,provider):
    from types import SimpleNamespace
    from vtcore.paper import PaperEngine
    from vtcore.store import Store
    from vtcore.signal_risk import prepare_signal,validate_signal
    path=tmp_path/'risk.sqlite';store=Store(path);paper=PaperEngine(path)
    runtime=SimpleNamespace(store=store,paper=paper,broker=None,account_error=None,
        gateway=SimpleNamespace(status=lambda:{'audit_integrity':True,'emergency_engaged':False,'system_fault':False}))
    service=kraken_service()[0] if provider=='kraken' else gecko_service()
    symbol='SOLUSD' if provider=='kraken' else 'pool:'+POOL
    quote=await service.signal_quote('crypto',symbol);price=quote['price']
    setup={'valid':True,'side':'buy','entry':price,'stop_loss':price*.95,'take_profit':price*1.15,
           'setup_id':'provider-contract-fixture','timestamp':time.time()-1}
    prepared=prepare_signal(runtime,setup,quote,'crypto',symbol)
    checked=validate_signal(runtime,prepared,quote)
    assert checked['risk']['passed'] is True
    assert prepared['order']['prepared_observation']['timestamp_policy']=='utc_v1'
    assert paper.config()['enabled'] is False and paper.state()['positions']==[]
