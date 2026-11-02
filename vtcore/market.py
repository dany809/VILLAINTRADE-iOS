"""Live public crypto observations and broker-backed FX/gold. No fabricated feed."""
from __future__ import annotations
import asyncio,copy,re,time
from .brokers import BrokerError,HTTPReader,BASE58,TIMEFRAMES,finite,timestamp,validate_candles,validate_quote

KRAKEN_TIMEFRAMES={'1m':1,'5m':5,'15m':15,'30m':30,'1h':60,'4h':240,'1d':1440}

# Fiat currency codes used for broker catalog classification, not an assertion
# that an instrument is available or tradeable. CNH is the established offshore
# renminbi broker convention. Metals, crypto assets and testing codes are absent.
FIAT_CURRENCIES = frozenset('''
AED AFN ALL AMD ANG AOA ARS AUD AWG AZN BAM BBD BDT BGN BHD BIF BMD BND
BOB BRL BSD BTN BWP BYN BZD CAD CDF CHF CLP CNY CNH COP CRC CUP CVE CZK
DJF DKK DOP DZD EGP ERN ETB EUR FJD FKP GBP GEL GHS GIP GMD GNF GTQ GYD
HKD HNL HTG HUF IDR ILS INR IQD IRR ISK JMD JOD JPY KES KGS KHR KMF KPW
KRW KWD KYD KZT LAK LBP LKR LRD LSL LYD MAD MDL MGA MKD MMK MNT MOP MRU
MUR MVR MWK MXN MYR MZN NAD NGN NIO NOK NPR NZD OMR PAB PEN PGK PHP PKR
PLN PYG QAR RON RSD RUB RWF SAR SBD SCR SDG SEK SGD SHP SLE SOS SRD SSP
STN SVC SYP SZL THB TJS TMT TND TOP TRY TTD TWD TZS UAH UGX USD UYU UZS
VES VND VUV WST XAF XCD XCG XOF XPF YER ZAR ZMW ZWG
'''.split())


def _forex_instrument(row):
    declared_type = row.get('instrument_type')
    if declared_type is not None and declared_type != 'CURRENCY':
        return False
    base, quote = row.get('base_currency'), row.get('quote_currency')
    # OANDA declares type=CURRENCY and uses BASE_QUOTE instrument identifiers.
    # Only that explicit contract permits deriving missing currency metadata;
    # an arbitrary MT5 six-letter name must never override absent/contradictory
    # broker metadata (for example a stock or a crypto CFD).
    if declared_type == 'CURRENCY' and 'base_currency' not in row and 'quote_currency' not in row:
        match = re.fullmatch(r'([A-Z]{3})_([A-Z]{3})', row.get('symbol', ''))
        if match:
            base, quote = match.groups()
    if not isinstance(base, str) or not isinstance(quote, str):
        return False
    base, quote = base.strip().upper(), quote.strip().upper()
    if base not in FIAT_CURRENCIES or quote not in FIAT_CURRENCIES or base == quote:
        return False
    mode = row.get('calculation_mode')
    # Official MT5 calculation modes: FOREX=0, CFD=2, CFDLEVERAGE=4,
    # FOREX_NO_LEVERAGE=5. A sourced fiat pair may legitimately be a CFD;
    # explicit stock/index/futures modes are not spot FX catalog entries.
    return mode is None or (isinstance(mode, int) and not isinstance(mode, bool) and mode in (0, 2, 4, 5))


def instruments_for_market(rows, market):
    """Filter suggestions using provider metadata; preserve exact broker names.

    Unknown FX classification is omitted rather than guessed. This only scopes
    discovery: it neither changes the selected symbol nor asserts a valid feed.
    Crypto keeps the existing full connected-broker catalog behavior.
    """
    if market not in ('crypto', 'forex', 'gold', 'stocks'):
        raise BrokerError('Unknown market')
    if not isinstance(rows, (list, tuple)):
        raise BrokerError('Invalid provider instrument catalog')
    if market == 'crypto':
        return list(rows)
    result = []
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get('symbol'), str):
            continue
        if market == 'stocks':
            group=str(row.get('path',''))
            keep = row.get('calculation_mode') in (32,35) or row.get('instrument_type') in ('STOCK','SHARE') or bool(re.search(r'stocks?|shares?|equities|nasdaq|nyse',group,re.I))
        elif market == 'forex':
            keep = _forex_instrument(row)
        else:
            symbol = row['symbol'].upper()
            base = row.get('base_currency')
            keep = ('XAU' in symbol or 'GOLD' in symbol or
                    isinstance(base, str) and base.strip().upper() == 'XAU')
        if keep:
            result.append(row)
    return result


class MarketService:
    def __init__(self,broker=None,*,transport=None):
        self.broker=broker;self.http=HTTPReader(transport=transport);self._cache={};self._pending={}
    @staticmethod
    def _observation(value, *, cached, age=0):
        value=copy.deepcopy(value)
        for item in ([value] if isinstance(value,dict) else value if isinstance(value,list) else []):
            if not isinstance(item,dict):continue
            item['observation_state']='cached' if cached else 'provider_observation'
            item['cache_age_seconds']=max(0.,age)
            item['data_kind']='historical_candle' if item.get('complete') is True else 'market_observation'
        return value
    async def _cached(self,key,ttl,operation):
        hit=self._cache.get(key)
        if hit and time.monotonic()-hit[0]<ttl:return self._observation(hit[1],cached=True,age=time.monotonic()-hit[0])
        if key not in self._pending:
            if len(self._pending)>=32:
                raise BrokerError('Public provider request queue is full',code='PROVIDER_RATE_LIMITED',retryable=True,retry_after=2)
            async def run():
                try:
                    value=await operation()
                    if len(self._cache)>=256:self._cache.pop(next(iter(self._cache)))
                    self._cache[key]=(time.monotonic(),value)
                    return value
                except (KeyError,IndexError,TypeError,AttributeError,ValueError,OverflowError):
                    raise BrokerError('Public provider response is incomplete',code='PROVIDER_DATA_INVALID') from None
                finally:self._pending.pop(key,None)
            self._pending[key]=asyncio.create_task(run())
        return self._observation(await asyncio.shield(self._pending[key]),cached=False)
    @staticmethod
    def normalize(symbol):
        if not isinstance(symbol,str) or not 1<=len(symbol.strip())<=80:raise BrokerError('Invalid symbol',code='INVALID_SYMBOL')
        symbol=symbol.strip()
        if symbol.startswith('pool:') or symbol.startswith('#') or BASE58.fullmatch(symbol):return symbol
        compact=re.sub(r'[/_\-]','',symbol).upper()
        if re.fullmatch(r'[A-Z0-9]{4,16}',compact):return compact
        raise BrokerError('Invalid symbol',code='INVALID_SYMBOL')
    async def discover(self,query=''):
        return await self._cached(('discover',query),30,lambda:self._discover(query))
    async def _discover(self,query=''):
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
            try:
                item={'pool':address,'instrument':'pool:'+address,'symbol':a.get('name'),'price':finite(a.get('base_token_price_usd'),'price',positive=True),'liquidity_usd':finite(a.get('reserve_in_usd'),'liquidity',nonnegative=True),'volume_h24':finite(a.get('volume_usd',{}).get('h24'),'volume',nonnegative=True) if (a.get('volume_usd') or {}).get('h24') is not None else None,'source':'geckoterminal-solana','observed_at':time.time(),'timestamp':None,'timestamp_verified':False,'executable':False}
            except (BrokerError,TypeError):continue
            relationships=r.get('relationships',{});baseid=relationships.get('base_token',{}).get('data',{}).get('id','');base_mint=baseid.removeprefix('solana_')
            item['base_mint']=base_mint if BASE58.fullmatch(base_mint) else None
            rows.append(item)
        rows.sort(key=lambda x:x['liquidity_usd'],reverse=True)
        return rows
    async def _pool(self,symbol):
        return await self._cached(('pool',symbol),300,lambda:self._resolve_pool(symbol))
    async def _resolve_pool(self,symbol):
        if symbol.startswith('pool:'):
            pool=symbol[5:]
            if not BASE58.fullmatch(pool):raise BrokerError('Invalid Solana pool')
            return pool
        if not BASE58.fullmatch(symbol):raise BrokerError('Crypto symbol must be a Solana mint, pool:address, or Kraken pair such as SOLUSD')
        try:rows=await self.discover(symbol)
        except BrokerError as exc:
            if exc.code!='INSTRUMENT_UNAVAILABLE':raise
            rows=[]
        # Token endpoint can include queried token as quote. Price is for BASE.
        rows=[r for r in rows if r.get('base_mint')==symbol]
        if not rows:
            data=await self.http.request('GET','https://api.geckoterminal.com/api/v2/networks/solana/pools/'+symbol)
            if data.get('data',{}).get('attributes',{}).get('address')!=symbol:raise BrokerError('No Solana base-token pool found',code='INSTRUMENT_UNAVAILABLE')
            return symbol
        return rows[0]['pool']
    @staticmethod
    def _kraken_symbol(symbol):
        return isinstance(symbol,str) and bool(re.fullmatch(r'[A-Z0-9]{4,16}',symbol)) and not BASE58.fullmatch(symbol)
    async def quote(self,market,symbol):
        if market not in ('crypto','forex','gold','stocks'):raise BrokerError('Unknown market')
        if market!='crypto' or (isinstance(symbol,str) and symbol.startswith('#')):
            if self.broker is None:raise BrokerError('Connect a supported broker for live forex/gold market data')
            return await self.broker.quote(market,symbol)
        symbol=self.normalize(symbol)
        return await self._cached(('quote',symbol),5,lambda:self._public_quote(market,symbol))
    async def _public_quote(self,market,symbol):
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
        if market not in ('crypto','forex','gold','stocks'):raise BrokerError('Unknown market')
        if market!='crypto' or (isinstance(symbol,str) and symbol.startswith('#')):
            if self.broker is None:raise BrokerError('Connect a supported broker for live forex/gold candles')
            rows=await self.broker.candles(market,symbol,timeframe,count)
            if not rows:raise BrokerError('No completed historical candles',code='CANDLES_UNAVAILABLE')
            return rows
        symbol=self.normalize(symbol)
        return await self._cached(('candles',symbol,timeframe,count),10,lambda:self._public_candles(symbol,timeframe,count))
    async def _public_candles(self,symbol,timeframe,count):
        duration=TIMEFRAMES[timeframe][1]
        if self._kraken_symbol(symbol):
            if timeframe not in KRAKEN_TIMEFRAMES:raise BrokerError('Unsupported Kraken timeframe',code='UNSUPPORTED_TIMEFRAME')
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
        rows=validate_candles(rows,duration)[-max(2,min(1000,int(count))):]
        if not rows:raise BrokerError('No completed historical candles',code='CANDLES_UNAVAILABLE')
        return rows
