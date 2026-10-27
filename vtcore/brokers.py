"""Official broker adapters. No adapter retries a transaction submission.

OANDA v20 live REST and Windows MetaTrader5 Python terminal integration only.
Provider failures never create invented balances, fills or commission schedules.
"""
from __future__ import annotations
import asyncio
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import math
import re
import time
from typing import Any
import httpx

FEED_ERRORS = {
    'BROKER_REQUIRED': (409, 'Connect a supported broker to load Forex or Gold prices and candles.', 'Open Wallet & Brokers and check that a live OANDA or MT5 account is connected.'),
    'INVALID_MARKET': (422, 'Choose Crypto, Forex or Gold.', 'Select a supported market tab.'),
    'INVALID_SYMBOL': (422, 'The instrument format is not supported.', 'Crypto accepts SOLUSD, SOL/USD, a Solana mint, or pool:address. Forex and Gold use the exact broker instrument name.'),
    'UNSUPPORTED_TIMEFRAME': (422, 'The provider does not support this timeframe.', 'Choose 1m, 5m, 15m, 1h, 4h or 1d.'),
    'INSTRUMENT_UNAVAILABLE': (422, 'The provider could not find this instrument or pool.', 'Load the connected broker instrument list or choose a discovered Solana pool. Check broker suffixes and account permissions.'),
    'AMBIGUOUS_SYMBOL': (422, 'Several broker instruments match this name.', 'Load broker instruments and select the exact symbol, including its suffix.'),
    'MARKET_CLOSED': (503, 'The broker reports that this instrument is not currently tradeable.', 'Check the broker session, maintenance and account permissions. Historical candles may still be available.'),
    'PRICE_STALE': (503, 'The broker last tick is older than the live-price limit.', 'Check whether this instrument session is closed or the terminal feed is disconnected. Historical candles remain separate from live quotes.'),
    'PROVIDER_AUTH_FAILED': (503, 'The provider rejected the account credentials.', 'Reconnect the account with valid provider credentials. Your local application login is separate.'),
    'PROVIDER_ACCESS_DENIED': (503, 'The provider denied this market-data request.', 'Check provider permissions, regional availability, network filtering and market-data entitlements.'),
    'PROVIDER_RATE_LIMITED': (429, 'The market-data provider rate limit was reached.', 'Wait briefly and retry. Repeated requests are cached and coordinated; do not repeatedly click Load.'),
    'PROVIDER_UNREACHABLE': (503, 'The application could not reach the market-data provider.', 'Check this computer\'s internet access, proxy and firewall settings. Keep TLS certificate verification enabled.'),
    'PROVIDER_TLS_FAILED': (503, 'The provider TLS certificate could not be verified.', 'Check the computer clock and trusted certificates. A corporate TLS proxy may require its trusted CA; do not disable certificate verification.'),
    'PROVIDER_UNAVAILABLE': (503, 'The market-data provider is temporarily unavailable.', 'Retry after a short interval or use another explicitly selected provider instrument.'),
    'PROVIDER_DATA_INVALID': (503, 'The provider returned incomplete or invalid market data.', 'Check another instrument and run Check feed. No price or candles were invented.'),
    'CANDLES_UNAVAILABLE': (503, 'No completed historical candles were returned for this instrument.', 'Check the exact broker symbol, enable it in Market Watch and load its history. Newly created pools may not have candle history yet.'),
    'TERMINAL_UNAVAILABLE': (503, 'The MT5 terminal could not supply market data.', 'Check that the official Windows MT5 terminal is running, connected and has this symbol in Market Watch.'),
}


class BrokerError(RuntimeError):
    """Internal cause plus a fixed, credential-safe public diagnostic."""
    def __init__(self, message, *, code=None, provider_status=None):
        super().__init__(message)
        if code is None:
            text = str(message)
            if text.startswith('Connect a supported broker'):
                code = 'BROKER_REQUIRED'
            elif text in ('Invalid symbol', 'Invalid Solana pool', 'Invalid Solana mint', 'Invalid Solana public key') or text.startswith('Crypto symbol must'):
                code = 'INVALID_SYMBOL'
            elif text == 'Unknown market':
                code = 'INVALID_MARKET'
            elif 'timeframe' in text.lower() or text == 'GeckoTerminal does not support requested aggregate':
                code = 'UNSUPPORTED_TIMEFRAME'
            elif text.startswith('MetaTrader5 ') or text in ('MT5 account unavailable', 'MT5 positions unavailable'):
                code = 'TERMINAL_UNAVAILABLE'
            elif text in ('Kraken instrument unavailable', 'No Solana base-token pool found', 'MT5 symbol unavailable', 'MT5 instrument unavailable', 'Instrument specifications unavailable'):
                code = 'INSTRUMENT_UNAVAILABLE'
            elif text in ('MT5 candles unavailable', 'Kraken candles unavailable'):
                code = 'CANDLES_UNAVAILABLE'
            else:
                code = 'PROVIDER_DATA_INVALID'
        self.code = code if code in FEED_ERRORS else 'PROVIDER_DATA_INVALID'
        self.provider_status = provider_status if isinstance(provider_status, int) and 100 <= provider_status <= 599 else None

    def public(self):
        status, detail, hint = FEED_ERRORS[self.code]
        value = {'detail': detail, 'code': self.code, 'hint': hint}
        if self.provider_status is not None:
            value['provider_status'] = self.provider_status
        return status, value
class ExecutionUnknown(BrokerError):
    """Submission may have reached provider. Reconcile, never automatically retry."""

BASE58 = re.compile(r'^[1-9A-HJ-NP-Za-km-z]{32,44}$')
SYMBOL = re.compile(r'^#?[A-Za-z0-9_.\-/]{2,40}$')
TIMEFRAMES = {'1m':('M1',60),'5m':('M5',300),'15m':('M15',900),'30m':('M30',1800),'1h':('H1',3600),'4h':('H4',14400),'1d':('D',86400)}

def finite(value: Any, name='number', *, positive=False, nonnegative=False) -> float:
    if isinstance(value,bool):raise BrokerError('Invalid '+name)
    try:result=float(value)
    except (ValueError,TypeError,OverflowError):raise BrokerError('Invalid '+name) from None
    if not math.isfinite(result) or (positive and result<=0) or (nonnegative and result<0):raise BrokerError('Invalid '+name)
    return result

def timestamp(value: Any) -> float:
    try:
        if isinstance(value,str) and not value.replace('.','',1).isdigit():
            dt=datetime.fromisoformat(value.replace('Z','+00:00'))
            if dt.tzinfo is None or dt.utcoffset() is None:raise BrokerError('Timezone-aware provider timestamp required')
            result=finite(dt.timestamp(),'timestamp',positive=True)
        else: result=finite(value,'timestamp',positive=True)
    except (ValueError,TypeError,OverflowError):raise BrokerError('Invalid provider timestamp') from None
    if result>time.time()+5:raise BrokerError('Provider timestamp is in the future')
    return result

def symbol_name(value: str) -> str:
    if not isinstance(value,str) or not SYMBOL.fullmatch(value):raise BrokerError('Invalid symbol')
    return value

def validate_quote(bid,ask,when,source,symbol,market,**extra):
    bid=finite(bid,'bid',positive=True);ask=finite(ask,'ask',positive=True)
    if ask<bid:raise BrokerError('Crossed provider quote')
    stamp=timestamp(when)
    if time.time()-stamp>15:raise BrokerError('Stale broker quote',code='PRICE_STALE')
    return {'market':market,'symbol':symbol,'bid':bid,'ask':ask,'price':(bid+ask)/2,'timestamp':stamp,'observed_at':time.time(),'source':source,'timestamp_verified':True,'executable':True,**extra}

def validate_candles(rows:list[dict],duration:int,*,now=None) -> list[dict]:
    now=time.time() if now is None else now
    out=[];previous=0
    for raw in rows:
        t=timestamp(raw['timestamp'])
        if t<=previous:raise BrokerError('Provider candles are duplicated or unordered')
        previous=t
        if t+duration>now:continue
        row={'timestamp':t,**{k:finite(raw[k],k,positive=k!='volume',nonnegative=k=='volume') for k in ('open','high','low','close','volume')}}
        if row['low']>min(row['open'],row['close']) or row['high']<max(row['open'],row['close']) or row['low']>row['high']:raise BrokerError('Invalid provider OHLC geometry')
        row['source']=raw.get('source','unknown');row['complete']=True
        out.append(row)
    return out

class HTTPReader:
    """Bounded retries for idempotent reads; no hidden response/credential logging."""
    def __init__(self,*,transport=None,headers=None):
        self.transport=transport;self.headers=headers or {}
    async def request(self,method,url,*,safe=True,**kwargs):
        attempts=3 if safe else 1
        for attempt in range(attempts):
            try:
                async with httpx.AsyncClient(timeout=httpx.Timeout(12.0),transport=self.transport,follow_redirects=False) as client:
                    response=await client.request(method,url,headers=self.headers,**kwargs)
                if response.status_code in (429,500,502,503,504) and safe and attempt+1<attempts:
                    try:delay=min(2.0,max(.1,float(response.headers.get('retry-after',2**attempt*.25))))
                    except ValueError:delay=.25
                    await asyncio.sleep(delay);continue
                if response.status_code>=400:
                    if not safe and response.status_code>=500:raise ExecutionUnknown('Provider server error after submission; reconciliation required')
                    code = ('PROVIDER_AUTH_FAILED' if response.status_code == 401 else
                            'PROVIDER_ACCESS_DENIED' if response.status_code == 403 else
                            'INSTRUMENT_UNAVAILABLE' if response.status_code == 404 else
                            'PROVIDER_RATE_LIMITED' if response.status_code == 429 else
                            'PROVIDER_UNAVAILABLE' if response.status_code >= 500 else 'PROVIDER_DATA_INVALID')
                    raise BrokerError('Provider HTTP '+str(response.status_code), code=code, provider_status=response.status_code)
                try:payload=response.json()
                except ValueError:
                    if not safe:raise ExecutionUnknown('Invalid provider submission response; reconciliation required') from None
                    raise BrokerError('Provider returned invalid JSON') from None
                return payload
            except httpx.RequestError as exc:
                if not safe:raise ExecutionUnknown('Submission transport failed; reconciliation required') from None
                if attempt+1<attempts:await asyncio.sleep(.25*2**attempt);continue
                code = 'PROVIDER_TLS_FAILED' if 'CERTIFICATE_VERIFY_FAILED' in str(exc) else 'PROVIDER_UNREACHABLE'
                raise BrokerError('Provider network unavailable', code=code) from None
        raise BrokerError('Provider unavailable')

def _order(order):
    symbol=symbol_name(order.get('symbol',''))
    side=order.get('side')
    if side not in ('buy','sell'):raise BrokerError('Side must be buy or sell')
    size=finite(order.get('units',order.get('size')),'units',positive=True)
    stop=finite(order.get('stop_loss'),'stop_loss',positive=True)
    take=finite(order.get('take_profit'),'take_profit',positive=True)
    client=str(order.get('idempotency_key',order.get('client_id','')))
    if not re.fullmatch(r'[A-Za-z0-9_.:-]{1,64}',client):raise BrokerError('Valid execution identity required')
    return symbol,side,size,stop,take,client

class OandaBroker:
    """OANDA live v20 account. Token stays inside this adapter only."""
    base='https://api-fxtrade.oanda.com/v3'
    source='oanda-v20-live'
    def __init__(self,token,account_id,*,transport=None):
        if not token or not re.fullmatch(r'[0-9-]{5,40}',str(account_id)):raise BrokerError('OANDA token and account identifier required')
        self.account_id=str(account_id);self.http=HTTPReader(transport=transport,headers={'Authorization':'Bearer '+token,'Accept-Datetime-Format':'RFC3339'})
    async def _get(self,path,params=None):return await self.http.request('GET',self.base+path,params=params)
    async def account(self):
        payload=await self._get('/accounts/'+self.account_id+'/summary');a=payload.get('account',{})
        return {'account_id':str(a.get('id',self.account_id)),'currency':a.get('currency'),'balance':finite(a.get('balance'),'balance'),'equity':finite(a.get('NAV'),'equity'),'available_margin':finite(a.get('marginAvailable'),'available_margin'),'free_margin':finite(a.get('marginAvailable'),'available_margin'),'margin_used':finite(a.get('marginUsed'),'margin_used',nonnegative=True),'unrealized_pnl':finite(a.get('unrealizedPL'),'unrealized_pnl'),'unrealized_pnl_verified':True,'source':self.source,'timestamp':time.time(),'positions_verified':False,'open_risk_amount':None}
    async def positions(self):
        p=await self._get('/accounts/'+self.account_id+'/openPositions')
        out=[]
        for row in p.get('positions',[]):
            for side in ('long','short'):
                leg=row.get(side,{})
                units=finite(leg.get('units',0),'units')
                if units:
                    out.append({'symbol':row.get('instrument'),'side':'buy' if side=='long' else 'sell','units':abs(units),'entry':finite(leg.get('averagePrice'),'entry',positive=True),'unrealized_pnl':finite(leg.get('unrealizedPL',0),'unrealized_pnl'),'source':self.source,'timestamp':time.time(),'stop_loss':None,'risk_verified':False})
        return out
    async def quote(self,market,symbol):
        symbol=symbol_name(symbol).replace('/','_')
        p=await self._get('/accounts/'+self.account_id+'/pricing',{'instruments':symbol})
        rows=p.get('prices',[])
        if len(rows)!=1 or rows[0].get('instrument')!=symbol:raise BrokerError('Instrument unavailable',code='INSTRUMENT_UNAVAILABLE')
        if rows[0].get('status')!='tradeable':raise BrokerError('Instrument not tradeable',code='MARKET_CLOSED')
        row=rows[0]
        try:return validate_quote(row['bids'][0]['price'],row['asks'][0]['price'],row['time'],self.source,symbol,market)
        except (KeyError,IndexError):raise BrokerError('Provider quote incomplete') from None
    async def candles(self,market,symbol,timeframe='1m',count=300):
        if timeframe not in TIMEFRAMES:raise BrokerError('Unsupported timeframe')
        symbol=symbol_name(symbol).replace('/','_');granularity,duration=TIMEFRAMES[timeframe]
        p=await self._get('/instruments/'+symbol+'/candles',{'count':max(2,min(5000,int(count))),'granularity':granularity,'price':'M'})
        rows=[]
        for r in p.get('candles',[]):
            if r.get('complete'):
                m=r.get('mid',{});rows.append({'timestamp':timestamp(r['time']),'open':m.get('o'),'high':m.get('h'),'low':m.get('l'),'close':m.get('c'),'volume':r.get('volume'),'source':self.source})
        return validate_candles(rows,duration)
    async def instrument(self,symbol):
        symbol=symbol_name(symbol).replace('/','_')
        p=await self._get('/accounts/'+self.account_id+'/instruments',{'instruments':symbol})
        rows=p.get('instruments',[])
        if len(rows)!=1 or rows[0].get('name')!=symbol:raise BrokerError('Instrument specifications unavailable')
        row=rows[0];account=await self.account()
        return {'unit_size':1.0,'unit_step':10.0**-int(row.get('tradeUnitsPrecision',0)),'min_units':finite(row.get('minimumTradeSize'),'minimumTradeSize',positive=True),'max_units':finite(row.get('maximumOrderUnits'),'maximumOrderUnits',positive=True),'quote_currency':symbol.split('_')[-1],'account_currency':account['currency'],'margin_rate':finite(row.get('marginRate'),'marginRate',positive=True),'digits':int(row.get('displayPrecision',5)),'commission':row.get('commission'),'source':self.source,'timestamp':time.time()}
    async def preflight(self,order):
        spec=await self.instrument(order['symbol']);quote=await self.quote(order.get('market','forex'),order['symbol']);account=await self.account()
        size=finite(order.get('units',order.get('size')),'units',positive=True)
        same=spec['quote_currency']==account['currency']
        # Provider commission schedules can include minimum/unitsTraded. OANDA
        # financing, minimum commission and account-specific costs are not inferred.
        return {**spec,'costs_verified':False,'expected_cost':None,'margin_verified':same,'margin_required':size*quote['ask']*spec['margin_rate'] if same else None,'quote_to_account_rate':1.0 if same else None,'reason':'Account-specific commission/financing and transaction costs require verified schedule; execution blocked','timestamp':time.time()}
    async def execute(self,order):
        symbol,side,size,stop,take,client=_order(order);symbol=symbol.replace('/','_')
        quote=await self.quote(order.get('market','forex'),symbol)
        if time.time()-quote['timestamp']>15:raise BrokerError('Stale broker quote')
        spec=await self.instrument(symbol)
        if size<spec['min_units'] or size>spec['max_units'] or abs(size/spec['unit_step']-round(size/spec['unit_step']))>1e-7:raise BrokerError('OANDA quantity outside instrument limits')
        precision=spec['digits']
        if precision<0 or precision>12:raise BrokerError('Invalid provider price precision')
        if abs(stop-round(stop,precision))>1e-12 or abs(take-round(take,precision))>1e-12:raise BrokerError('Protective prices exceed instrument precision')
        if not ((side=='buy' and stop<quote['bid']<quote['ask']<take) or (side=='sell' and take<quote['bid']<quote['ask']<stop)):raise BrokerError('Stop/take prices invalid for current quote')
        slippage=finite(order.get('max_slippage_bps',20),'max_slippage_bps',nonnegative=True)
        if slippage>100:raise BrokerError('Adapter slippage exceeds hard limit')
        approved=finite(order.get('entry'),'approved entry',positive=True)
        raw_bound=approved*(1+slippage/10000 if side=='buy' else 1-slippage/10000)
        # Quantize towards the approved price, never expand the allowed range.
        scale=10**precision
        bound=(math.floor(raw_bound*scale) if side=='buy' else math.ceil(raw_bound*scale))/scale
        if (side=='buy' and quote['ask']>bound) or (side=='sell' and quote['bid']<bound):raise BrokerError('Current quote exceeds approved price bound')
        payload={'order':{'type':'MARKET','instrument':symbol,'units':str(size if side=='buy' else -size),'timeInForce':'FOK','positionFill':'DEFAULT','priceBound':format(bound,'.'+str(precision)+'f'),'clientExtensions':{'id':client},'stopLossOnFill':{'price':format(stop,'.'+str(precision)+'f'),'timeInForce':'GTC'},'takeProfitOnFill':{'price':format(take,'.'+str(precision)+'f'),'timeInForce':'GTC'}}}
        p=await self.http.request('POST',self.base+'/accounts/'+self.account_id+'/orders',safe=False,json=payload)
        if 'orderFillTransaction' in p:
            f=p['orderFillTransaction'];return {'status':'filled','broker_order_id':str(f.get('orderID',f.get('id'))),'client_id':client,'filled_units':abs(finite(f.get('units'),'units')),'filled_price':finite(f.get('price'),'price',positive=True),'timestamp':timestamp(f.get('time')),'source':self.source,'fees':None,'commission':finite(f['commission'],'commission') if f.get('commission') is not None else None,'realized_pnl':finite(f['pl'],'pl') if f.get('pl') is not None else None,'pnl_verified':False,'costs_verified':False}
        if 'orderRejectTransaction' in p or 'orderCancelTransaction' in p:return {'status':'rejected','client_id':client,'source':self.source,'timestamp':time.time()}
        raise ExecutionUnknown('No fill/reject confirmation returned; reconcile provider account')
    async def history(self):
        p=await self._get('/accounts/'+self.account_id+'/transactions',{'pageSize':1000})
        # OANDA returns pages as absolute official URLs. Do not follow arbitrary
        # external URLs from a provider response or expand beyond one bounded page.
        pages=p.get('pages',[])
        rows=[]
        if pages:
            url=pages[-1]
            prefix=self.base+'/accounts/'+self.account_id+'/transactions/'
            if not isinstance(url,str) or not url.startswith(prefix):raise BrokerError('Unexpected transaction page URL')
            p=await self.http.request('GET',url);rows=p.get('transactions',[])
        else:rows=p.get('transactions',[])
        out=[]
        for r in rows:
            if r.get('type')!='ORDER_FILL':continue
            units=finite(r.get('units'),'units');cid=r.get('clientOrderID') or r.get('clientExtensions',{}).get('id')
            if not cid:continue
            out.append({'client_id':cid,'broker_order_id':str(r.get('orderID',r.get('id'))),'status':'filled','symbol':r.get('instrument'),'side':'buy' if units>0 else 'sell','units':abs(units),'filled_units':abs(units),'timestamp':timestamp(r['time']),'filled_price':finite(r.get('price'),'price',positive=True),'event_id':str(r.get('id')),'account_id':self.account_id,'pnl_currency':None,'realized_pnl':finite(r['pl'],'pl') if 'pl' in r else None,'fees':None,'commission':finite(r['commission'],'commission') if 'commission' in r else None,'pnl_verified':False,'costs_verified':False,'source':self.source})
        return out

# The MetaTrader5 native SDK maintains process-global IPC/terminal state.
# Keep initialization, reads and shutdown on the same dedicated worker thread.
# asyncio.to_thread may choose a different worker for consecutive calls.
_MT5_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="vt-mt5-sdk")


async def _mt5_sdk_call(fn, *args, **kwargs):
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(_MT5_EXECUTOR, partial(fn, *args, **kwargs))


class MT5Broker:
    """Official local MetaTrader5 terminal integration. HFM uses its real MT5 server.

    Calls are serialized per instance. Broker credentials are never sent to AI.
    MT4 has no equivalent public official Python API and is not emulated here.
    """
    source='metatrader5-terminal'
    def __init__(self,login=None,password=None,server=None,path=None,*,module=None):
        self.login=login;self._password=password;self.server=server;self.path=path;self._module=module;self._lock=asyncio.Lock();self._ready=False
    async def _call(self,name,*args,**kwargs):
        async with self._lock:
            if self._module is None:
                try:import MetaTrader5 as mt5
                except ImportError:raise BrokerError('MetaTrader5 package and Windows terminal required') from None
                self._module=mt5
            mt5=self._module
            if not self._ready:
                options={}
                if self.login is not None:options['login']=int(self.login)
                if self._password:options['password']=self._password
                if self.server:options['server']=self.server
                try:ok=await asyncio.wait_for(_mt5_sdk_call(mt5.initialize,*([self.path] if self.path else []),**options),timeout=15)
                except asyncio.TimeoutError:raise BrokerError('MetaTrader5 initialization timed out') from None
                if not ok:
                    failure=mt5.last_error()[0] if callable(getattr(mt5,'last_error',None)) else None
                    raise BrokerError('MetaTrader5 initialization/authentication failed',code='PROVIDER_AUTH_FAILED' if failure==-6 else 'TERMINAL_UNAVAILABLE')
                self._ready=True
            fn=getattr(mt5,name,None)
            if fn is None:raise BrokerError('MetaTrader5 function unavailable')
            try:return await asyncio.wait_for(_mt5_sdk_call(fn,*args,**kwargs),timeout=15)
            except Exception:raise BrokerError('MetaTrader5 terminal operation failed') from None
    async def close(self):
        async with self._lock:
            if self._module is not None and self._ready:
                try:await asyncio.wait_for(_mt5_sdk_call(self._module.shutdown),timeout=5)
                except Exception:pass
            self._ready=False
            self._password=None

    async def account(self):
        a=await self._call('account_info')
        if a is None:
            self._ready=False
            raise BrokerError('MT5 account unavailable',code='TERMINAL_UNAVAILABLE')
        return {'account_id':str(a.login),'currency':a.currency,'balance':finite(a.balance,'balance'),'equity':finite(a.equity,'equity'),'available_margin':finite(a.margin_free,'available_margin'),'free_margin':finite(a.margin_free,'free_margin'),'margin_used':finite(a.margin,'margin_used',nonnegative=True),'unrealized_pnl':finite(a.profit,'profit'),'unrealized_pnl_verified':True,'source':self.source,'timestamp':time.time(),'positions_verified':False,'open_risk_amount':None}
    async def positions(self):
        rows=await self._call('positions_get')
        if rows is None:raise BrokerError('MT5 positions unavailable')
        return [{'broker_position_id':str(r.ticket),'symbol':r.symbol,'side':'buy' if r.type==0 else 'sell','units':finite(r.volume,'volume',positive=True),'entry':finite(r.price_open,'entry',positive=True),'stop_loss':finite(r.sl,'stop_loss',nonnegative=True) or None,'take_profit':finite(r.tp,'take_profit',nonnegative=True) or None,'unrealized_pnl':finite(r.profit,'profit'),'swap':finite(r.swap,'swap'),'source':self.source,'timestamp':time.time()} for r in rows]
    async def instruments(self):
        rows=await self._call('symbols_get')
        if rows is None:raise BrokerError('MT5 symbols unavailable',code='TERMINAL_UNAVAILABLE')
        return [{'symbol':r.name,'name':r.name,'description':getattr(r,'description',''),
                 'base_currency':getattr(r,'currency_base',''),'quote_currency':getattr(r,'currency_profit',''),
                 'source':self.source} for r in rows if isinstance(getattr(r,'name',None),str)][:5000]
    async def resolve_symbol(self,symbol):
        requested=symbol_name(symbol)
        info=await self._call('symbol_info',requested)
        if info is not None:return requested
        compact=re.sub(r'[/_\-]','',requested).upper()
        rows=await self.instruments()
        exact=[r['symbol'] for r in rows if r['symbol'].upper()==compact]
        if len(exact)==1:return exact[0]
        candidates=[r['symbol'] for r in rows if r['symbol'].upper().startswith(compact)]
        if len(candidates)==1:return candidates[0]
        raise BrokerError('MT5 symbol resolution failed',code='AMBIGUOUS_SYMBOL' if candidates else 'INSTRUMENT_UNAVAILABLE')
    async def quote(self,market,symbol):
        requested=symbol
        symbol=await self.resolve_symbol(symbol)
        if not await self._call('symbol_select',symbol,True):raise BrokerError('MT5 symbol unavailable')
        r=await self._call('symbol_info_tick',symbol)
        if r is None:raise BrokerError('MT5 tick unavailable')
        when=r.time_msc/1000 if getattr(r,'time_msc',0) else r.time
        return validate_quote(r.bid,r.ask,when,self.source,requested,market,provider_symbol=symbol)
    async def candles(self,market,symbol,timeframe='1m',count=300):
        if timeframe not in TIMEFRAMES:raise BrokerError('Unsupported timeframe')
        symbol=await self.resolve_symbol(symbol)
        if not await self._call('symbol_select',symbol,True):raise BrokerError('MT5 symbol unavailable',code='INSTRUMENT_UNAVAILABLE')
        # Ensure module initialized before accessing TIMEFRAME constants.
        await self.account()
        gran,duration=TIMEFRAMES[timeframe];constant=getattr(self._module,'TIMEFRAME_'+('D1' if gran=='D' else gran),None)
        if constant is None:raise BrokerError('MT5 timeframe unavailable')
        for attempt in range(3):
            rows=await self._call('copy_rates_from_pos',symbol,constant,1,max(2,min(5000,int(count))))
            if rows is not None and len(rows):break
            if attempt<2:await asyncio.sleep(.25*2**attempt)
        if rows is None or len(rows)==0:raise BrokerError('MT5 candles unavailable',code='CANDLES_UNAVAILABLE')
        return validate_candles([{'timestamp':r['time'],'open':r['open'],'high':r['high'],'low':r['low'],'close':r['close'],'volume':r['tick_volume'],'source':self.source} for r in rows],duration)
    async def instrument(self,symbol):
        symbol=await self.resolve_symbol(symbol);r=await self._call('symbol_info',symbol);account=await self.account()
        if r is None:raise BrokerError('MT5 instrument unavailable')
        return {'provider_symbol':symbol,'unit_size':finite(r.trade_contract_size,'contract_size',positive=True),'unit_step':finite(r.volume_step,'volume_step',positive=True),'min_units':finite(r.volume_min,'volume_min',positive=True),'max_units':finite(r.volume_max,'volume_max',positive=True),'quote_currency':r.currency_profit,'account_currency':account['currency'],'digits':int(r.digits),'point':finite(r.point,'point',positive=True),'execution_mode':getattr(r,'trade_exemode',None),'filling_mode':getattr(r,'filling_mode',None),'source':self.source,'timestamp':time.time()}
    async def preflight(self,order):
        spec=await self.instrument(order['symbol']);quote=await self.quote(order.get('market','forex'),order['symbol']);size=finite(order.get('units',order.get('size')),'units',positive=True)
        margin=await self._call('order_calc_margin',0 if order['side']=='buy' else 1,spec['provider_symbol'],size,quote['ask'] if order['side']=='buy' else quote['bid'])
        return {**spec,'costs_verified':False,'expected_cost':None,'margin_verified':margin is not None,'margin_required':finite(margin,'margin_required',nonnegative=True) if margin is not None else None,'quote_to_account_rate':1.0 if spec['quote_currency']==spec['account_currency'] else None,'reason':'MT5 API does not expose an authoritative pretrade commission schedule; execution blocked','timestamp':time.time()}
    async def execute(self,order):
        symbol,side,size,stop,take,client=_order(order)
        if len(client)>31:raise BrokerError('MT5 client identity must fit 31-character terminal comment')
        spec=await self.instrument(symbol);quote=await self.quote(order.get('market','forex'),symbol)
        if order.get('provider_symbol') and order['provider_symbol']!=spec['provider_symbol']:raise BrokerError('Instrument mapping changed after approval')
        if time.time()-quote['timestamp']>15:raise BrokerError('Stale broker quote')
        if size<spec['min_units'] or size>spec['max_units'] or abs(size/spec['unit_step']-round(size/spec['unit_step']))>1e-7:raise BrokerError('MT5 volume outside instrument limits')
        # Market/exchange execution may ignore deviation. A broker-enforceable
        # approved price bound cannot be guaranteed through this terminal path.
        if spec['execution_mode'] not in (0,1):raise BrokerError('MT5 execution mode cannot enforce approved price deviation')
        slippage=finite(order.get('max_slippage_bps',20),'max_slippage_bps',nonnegative=True)
        if slippage>100:raise BrokerError('Adapter slippage exceeds hard limit')
        approved=finite(order.get('entry'),'approved entry',positive=True)
        price=quote['ask'] if side=='buy' else quote['bid']
        bound=approved*(1+slippage/10000 if side=='buy' else 1-slippage/10000)
        remaining=(bound-price) if side=='buy' else (price-bound)
        if remaining<0:raise BrokerError('MT5 quote exceeds approved price bound')
        deviation=min(10,max(0,math.floor(remaining/spec['point'])))
        if abs(stop-round(stop,spec['digits']))>1e-12 or abs(take-round(take,spec['digits']))>1e-12:raise BrokerError('Protective prices exceed instrument precision')
        if not ((side=='buy' and stop<quote['bid']<quote['ask']<take) or (side=='sell' and take<quote['bid']<quote['ask']<stop)):raise BrokerError('Invalid MT5 protective prices')
        mt5=self._module
        request={'action':getattr(mt5,'TRADE_ACTION_DEAL',1),'symbol':spec['provider_symbol'],'volume':size,'type':getattr(mt5,'ORDER_TYPE_BUY',0) if side=='buy' else getattr(mt5,'ORDER_TYPE_SELL',1),'price':quote['ask'] if side=='buy' else quote['bid'],'sl':round(stop,spec['digits']),'tp':round(take,spec['digits']),'deviation':deviation,'type_time':getattr(mt5,'ORDER_TIME_GTC',0),'comment':client[:31]}
        # No automatic retry and no fallback to unprotected orders.
        try:result=await self._call('order_send',request)
        except BrokerError:raise ExecutionUnknown('MT5 submission failed ambiguously; reconcile terminal history') from None
        if result is None:raise ExecutionUnknown('MT5 returned no submission result; reconciliation required')
        code=result.retcode
        if code==getattr(mt5,'TRADE_RETCODE_DONE',10009):return {'status':'filled','broker_order_id':str(result.order),'client_id':client,'filled_units':finite(result.volume,'volume',positive=True),'filled_price':finite(result.price,'price',positive=True),'timestamp':time.time(),'source':self.source}
        if code in (getattr(mt5,'TRADE_RETCODE_PLACED',10008),getattr(mt5,'TRADE_RETCODE_DONE_PARTIAL',10010)):return {'status':'submitted','broker_order_id':str(result.order),'client_id':client,'timestamp':time.time(),'source':self.source}
        if code in (10012,10031):raise ExecutionUnknown('MT5 timeout/connection result; reconcile before retry')
        return {'status':'rejected','broker_order_id':str(getattr(result,'order','')),'client_id':client,'provider_code':int(code),'timestamp':time.time(),'source':self.source}
    async def history(self):
        end=datetime.now(timezone.utc);start=datetime.fromtimestamp(time.time()-30*86400,timezone.utc)
        rows=await self._call('history_deals_get',start,end)
        if rows is None:raise BrokerError('MT5 history unavailable')
        out=[]
        for r in rows:
            if r.type not in (0,1):continue
            out.append({'client_id':str(r.comment),'broker_order_id':str(r.order),'status':'filled','symbol':r.symbol,'side':'buy' if r.type==0 else 'sell','units':finite(r.volume,'volume',positive=True),'filled_units':finite(r.volume,'volume',positive=True),'filled_price':finite(r.price,'price',positive=True),'timestamp':timestamp(r.time_msc/1000 if getattr(r,'time_msc',0) else r.time),'event_id':str(r.ticket),'pnl_currency':None,'realized_pnl':finite(r.profit,'profit'),'commission':finite(r.commission,'commission'),'swap':finite(r.swap,'swap'),'pnl_verified':False,'costs_verified':False,'source':self.source})
        return out

class SolanaReadOnly:
    """Public RPC account observation only; never accepts private key material."""
    def __init__(self,rpc_url='https://api.mainnet-beta.solana.com',*,transport=None):
        if not isinstance(rpc_url,str) or not rpc_url.startswith('https://'):raise BrokerError('HTTPS Solana RPC required')
        self.rpc_url=rpc_url;self.http=HTTPReader(transport=transport)
    async def _rpc(self,method,params):
        p=await self.http.request('POST',self.rpc_url,json={'jsonrpc':'2.0','id':1,'method':method,'params':params})
        if 'error' in p or 'result' not in p:raise BrokerError('Solana RPC observation unavailable')
        return p['result']
    async def account(self,public_key):
        if not isinstance(public_key,str) or not BASE58.fullmatch(public_key):raise BrokerError('Invalid Solana public key')
        r=await self._rpc('getBalance',[public_key,{'commitment':'confirmed'}])
        lamports=r.get('value')
        if isinstance(lamports,bool) or not isinstance(lamports,int) or lamports<0:raise BrokerError('Invalid Solana balance response')
        return {'account_id':public_key,'public_key':public_key,'balance':lamports/1e9,'currency':'SOL','lamports':lamports,'slot':r.get('context',{}).get('slot'),'source':'solana-rpc-confirmed','timestamp':time.time(),'observed_at':time.time(),'timestamp_verified':False,'read_only':True,'equity':None,'available_margin':None}
    async def balance(self,public_key):return await self.account(public_key)
    async def token_risk(self,mint):
        if not isinstance(mint,str) or not BASE58.fullmatch(mint):raise BrokerError('Invalid Solana mint')
        r=await self._rpc('getAccountInfo',[mint,{'encoding':'jsonParsed','commitment':'confirmed'}])
        account=r.get('value') or {};data=account.get('data',{})
        parsed=data.get('parsed',{}) if isinstance(data,dict) else {}
        if parsed.get('type')!='mint':raise BrokerError('Mint account metadata unavailable')
        info=parsed.get('info',{})
        return {'mint':mint,'mint_authority':info.get('mintAuthority'),'freeze_authority':info.get('freezeAuthority'),'supply_raw':str(info.get('supply')),'decimals':info.get('decimals'),'owner':account.get('owner'),'source':'solana-rpc-confirmed','timestamp':time.time(),'assessment':'Authority metadata only; does not establish token safety or sellability'}
