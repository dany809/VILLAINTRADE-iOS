"""Live public crypto observations and broker-backed FX/gold. No fabricated feed."""
from __future__ import annotations
import re,time
from .brokers import BrokerError,HTTPReader,BASE58,TIMEFRAMES,finite,timestamp,validate_candles,validate_quote

KRAKEN_TIMEFRAMES={'1m':1,'5m':5,'15m':15,'30m':30,'1h':60,'4h':240,'1d':1440}

class MarketService:
    def __init__(self,broker=None,*,transport=None):
        self.broker=broker;self.http=HTTPReader(transport=transport);self._pools={}
    async def discover(self,query=''):
        if not isinstance(query,str) or len(query)>120:raise BrokerError('Invalid discovery query')
        if BASE58.fullmatch(query):
            url='https://api.geckoterminal.com/api/v2/networks/solana/tokens/'+query+'/pools';params={'page':1}
        elif query:
            url='https://api.geckoterminal.com/api/v2/search/pools';params={'query':query,'network':'solana','page':1}
        else:url='https://api.geckoterminal.com/api/v2/networks/solana/trending_pools';params={'page':1}
        payload=await self.http.request('GET',url,params=params)
        rows=[]
        for r in payload.get('data',[]):
            a=r.get('attributes',{});address=a.get('address')
            if not BASE58.fullmatch(str(address)):continue
            item={'pool':address,'symbol':a.get('name'),'price':finite(a.get('base_token_price_usd'),'price',positive=True),'liquidity_usd':finite(a.get('reserve_in_usd'),'liquidity',nonnegative=True),'volume_h24':finite(a.get('volume_usd',{}).get('h24'),'volume',nonnegative=True),'source':'geckoterminal-solana','observed_at':time.time(),'timestamp':None,'timestamp_verified':False,'executable':False}
            relationships=r.get('relationships',{});baseid=relationships.get('base_token',{}).get('data',{}).get('id','');base_mint=baseid.removeprefix('solana_')
            item['base_mint']=base_mint if BASE58.fullmatch(base_mint) else None
            rows.append(item)
        rows.sort(key=lambda x:x['liquidity_usd'],reverse=True)
        return rows
    async def _pool(self,symbol):
        if symbol.startswith('pool:'):
            pool=symbol[5:]
            if not BASE58.fullmatch(pool):raise BrokerError('Invalid Solana pool')
            return pool
        if not BASE58.fullmatch(symbol):raise BrokerError('Crypto symbol must be a Solana mint, pool:address, or Kraken pair such as SOLUSD')
        if symbol in self._pools and time.time()-self._pools[symbol][1]<300:return self._pools[symbol][0]
        rows=await self.discover(symbol)
        # Token endpoint can include queried token as quote. Price is for BASE.
        rows=[r for r in rows if r.get('base_mint')==symbol]
        if not rows:raise BrokerError('No Solana base-token pool found')
        self._pools[symbol]=(rows[0]['pool'],time.time());return rows[0]['pool']
    @staticmethod
    def _kraken_symbol(symbol):
        return isinstance(symbol,str) and bool(re.fullmatch(r'[A-Z0-9]{4,16}',symbol)) and not BASE58.fullmatch(symbol)
    async def quote(self,market,symbol):
        if market not in ('crypto','forex','gold'):raise BrokerError('Unknown market')
        if market!='crypto':
            if self.broker is None:raise BrokerError('Connect a supported broker for live forex/gold market data')
            return await self.broker.quote(market,symbol)
        if self._kraken_symbol(symbol):
            p=await self.http.request('GET','https://api.kraken.com/0/public/Ticker',params={'pair':symbol})
            if p.get('error'):raise BrokerError('Kraken instrument unavailable')
            result=p.get('result',{})
            if len(result)!=1:raise BrokerError('Kraken ticker unavailable')
            row=next(iter(result.values()));bid=finite(row['b'][0],'bid',positive=True);ask=finite(row['a'][0],'ask',positive=True)
            if ask<bid:raise BrokerError('Crossed Kraken ticker')
            return {'market':'crypto','symbol':symbol,'price':finite(row['c'][0],'last_price',positive=True),'bid':bid,'ask':ask,'source':'kraken-public','timestamp':None,'observed_at':time.time(),'timestamp_verified':False,'executable':False}
        pool=await self._pool(symbol)
        p=await self.http.request('GET','https://api.geckoterminal.com/api/v2/networks/solana/pools/'+pool)
        a=p.get('data',{}).get('attributes',{});price=finite(a.get('base_token_price_usd'),'price',positive=True)
        return {'market':'crypto','symbol':symbol,'pool':pool,'price':price,'bid':None,'ask':None,'liquidity_usd':finite(a.get('reserve_in_usd'),'liquidity',nonnegative=True),'volume_h24':finite(a.get('volume_usd',{}).get('h24'),'volume',nonnegative=True),'source':'geckoterminal-solana','timestamp':None,'observed_at':time.time(),'timestamp_verified':False,'executable':False}
    async def candles(self,market,symbol,timeframe='1m',count=300):
        if timeframe not in TIMEFRAMES:raise BrokerError('Unsupported timeframe')
        if market not in ('crypto','forex','gold'):raise BrokerError('Unknown market')
        if market!='crypto':
            if self.broker is None:raise BrokerError('Connect a supported broker for live forex/gold candles')
            return await self.broker.candles(market,symbol,timeframe,count)
        duration=TIMEFRAMES[timeframe][1]
        if self._kraken_symbol(symbol):
            p=await self.http.request('GET','https://api.kraken.com/0/public/OHLC',params={'pair':symbol,'interval':KRAKEN_TIMEFRAMES[timeframe]})
            if p.get('error'):raise BrokerError('Kraken candles unavailable')
            result=p.get('result',{});series=[v for k,v in result.items() if k!='last']
            if len(series)!=1:raise BrokerError('Kraken candles unavailable')
            rows=[{'timestamp':r[0],'open':r[1],'high':r[2],'low':r[3],'close':r[4],'volume':r[6],'source':'kraken-public'} for r in series[0]]
        else:
            pool=await self._pool(symbol)
            # GeckoTerminal supported aggregates: minute 1,5,15; hour 1,4,12; day 1.
            mapping={'1m':('minute',1),'5m':('minute',5),'15m':('minute',15),'1h':('hour',1),'4h':('hour',4),'1d':('day',1)}
            if timeframe not in mapping:raise BrokerError('GeckoTerminal does not support requested aggregate')
            unit,aggregate=mapping[timeframe]
            p=await self.http.request('GET','https://api.geckoterminal.com/api/v2/networks/solana/pools/'+pool+'/ohlcv/'+unit,params={'aggregate':aggregate,'limit':max(2,min(1000,int(count))),'currency':'usd','token':'base'})
            series=p.get('data',{}).get('attributes',{}).get('ohlcv_list',[])
            rows=[{'timestamp':r[0],'open':r[1],'high':r[2],'low':r[3],'close':r[4],'volume':r[5],'source':'geckoterminal-solana'} for r in reversed(series)]
        return validate_candles(rows,duration)[-max(2,min(1000,int(count))):]
