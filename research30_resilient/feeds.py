"""Bounded public collection; source-correct fallback, never wallet/order access.
Promotion feeds are biased marketing samples. HTTP receipt time is not a verified
market-event timestamp. Missing observations are never reconstructed as quotes.
"""
from __future__ import annotations
import asyncio
from dataclasses import replace
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import math
import httpx
from research.market_data import normalize_pairs, MarketUnavailable, SOLANA_ADDRESS

BASE='https://api.dexscreener.com'
GECKO_BASE='https://api.geckoterminal.com/api/v2'
DISCOVERY_PATHS=(('latest_profile_listing','/token-profiles/latest/v1'),
 ('latest_paid_boost','/token-boosts/latest/v1'),('community_takeover','/community-takeovers/latest/v1'))
SKIP_DISCOVERY={'So11111111111111111111111111111111111111112','EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v'}
MAX_READ_ATTEMPTS=3
READ_TIMEOUT_SECONDS=12
MAX_RETRY_SLEEP_SECONDS=2
MAX_GECKO_FALLBACKS=2

class FeedFault(RuntimeError):
 def __init__(self,category:str,detail:str=''):
  self.category=category
  super().__init__(detail or category)

def fail_type(exc):
 if isinstance(exc,FeedFault):return exc.category
 if isinstance(exc,(httpx.TimeoutException,asyncio.TimeoutError)):return 'TIMEOUT'
 if isinstance(exc,(httpx.NetworkError,httpx.TransportError)):return 'NETWORK'
 if isinstance(exc,httpx.HTTPStatusError):
  code=exc.response.status_code
  if code==429:return 'RATE_LIMIT'
  if code in (401,403):return 'ACCESS_REJECTED'
  return 'UPSTREAM_5XX' if code>=500 else 'UPSTREAM_4XX'
 return 'INVALID_RESPONSE'

def _retry_after(response):
 value=getattr(response,'headers',{}).get('retry-after')
 if value is None:return None
 try:delay=float(value)
 except (ValueError,TypeError):
  try:
   stamp=parsedate_to_datetime(str(value))
   if stamp.tzinfo is None:return None
   delay=(stamp-datetime.now(timezone.utc)).total_seconds()
  except (ValueError,TypeError,OverflowError):return None
 return max(0,delay) if math.isfinite(delay) else None

async def request_json(client,path,*,base=BASE):
 if base not in (BASE,GECKO_BASE) or not isinstance(path,str) or not path.startswith('/') or path.startswith('//'):
  raise FeedFault('INVALID_REQUEST')
 for attempt in range(MAX_READ_ATTEMPTS):
  response=None
  try:
   response=await asyncio.wait_for(client.get(base+path,headers={'Accept':'application/json'}),timeout=READ_TIMEOUT_SECONDS)
   status=response.status_code
   if status==429:raise FeedFault('RATE_LIMIT')
   if status in (401,403):raise FeedFault('ACCESS_REJECTED')
   if status>=500:raise FeedFault('UPSTREAM_5XX')
   if status>=400:raise FeedFault('UPSTREAM_4XX')
   if status>=300:raise FeedFault('UPSTREAM_REDIRECT')
   content=getattr(response,'content',b'')
   if isinstance(content,bytes) and len(content)>4*1024*1024:raise FeedFault('INVALID_RESPONSE')
   return response.json()
  except (httpx.HTTPError,ValueError,TypeError,asyncio.TimeoutError,FeedFault) as exc:
   category=fail_type(exc)
   retryable=category in ('TIMEOUT','NETWORK','UPSTREAM_5XX')
   if category=='RATE_LIMIT':
    # Never truncate a long Retry-After and retry earlier than provider allows.
    after=_retry_after(response) if response is not None else None
    if attempt>0 or after is None or after>MAX_RETRY_SLEEP_SECONDS:raise FeedFault(category) from None
    delay,retryable=after,True
   else:delay=min(MAX_RETRY_SLEEP_SECONDS,.25*2**attempt)
   if not retryable or attempt+1==MAX_READ_ATTEMPTS:raise FeedFault(category) from None
   await asyncio.sleep(delay)
 raise FeedFault('UPSTREAM_UNAVAILABLE')

async def discover(client,*,maximum=60):
 found,errors={},{}
 maximum=max(0,min(60,int(maximum)))
 if not maximum:return found,errors
 for source,path in DISCOVERY_PATHS:
  per_source=0
  try:
   data=await request_json(client,path)
   if not isinstance(data,list):raise FeedFault('INVALID_RESPONSE')
   for item in data:
    if not isinstance(item,dict) or item.get('chainId')!='solana':continue
    mint=item.get('tokenAddress')
    if not isinstance(mint,str) or not SOLANA_ADDRESS.fullmatch(mint) or mint in SKIP_DISCOVERY:continue
    if mint not in found:
     found[mint]={'source':source,'description':str(item.get('description') or '')[:600],
      'links':[x for x in item.get('links',[]) if isinstance(x,dict)][:8] if isinstance(item.get('links'),list) else []}
     per_source+=1
    if per_source>=20 or len(found)>=maximum:break
  except FeedFault as exc:
   errors[source]=exc.category
   if exc.category in ('RATE_LIMIT','ACCESS_REJECTED'):break
  if len(found)>=maximum:break
 return found,errors

def _mapping(value):return value if isinstance(value,dict) else {}

def _gecko_pairs(mint,payload):
 if not isinstance(payload,dict) or not isinstance(payload.get('data'),list):raise FeedFault('INVALID_RESPONSE')
 pairs=[]
 for item in payload['data']:
  if not isinstance(item,dict):continue
  a,rel=_mapping(item.get('attributes')),_mapping(item.get('relationships'))
  base_id=_mapping(_mapping(rel.get('base_token')).get('data'))
  if base_id.get('id')!='solana_'+mint:continue
  pool=a.get('address')
  if not isinstance(pool,str) or not SOLANA_ADDRESS.fullmatch(pool):continue
  dex=_mapping(_mapping(rel.get('dex')).get('data'))
  pairs.append({'chainId':'solana','pairAddress':pool,'dexId':dex.get('id','UNKNOWN'),
   'baseToken':{'address':mint},'quoteToken':{},'priceUsd':a.get('base_token_price_usd'),
   'liquidity':{'usd':a.get('reserve_in_usd')},'volume':a.get('volume_usd'),
   'priceChange':a.get('price_change_percentage'),'txns':a.get('transactions')})
 return pairs

async def _fallback_quote(client,mint):
 path='/networks/solana/tokens/'+mint+'/pools'
 payload=await request_json(client,path,base=GECKO_BASE)
 try:e=normalize_pairs(mint,_gecko_pairs(mint,payload),datetime.now(timezone.utc).isoformat())
 except (MarketUnavailable,KeyError,TypeError,AttributeError):raise FeedFault('NO_VALID_PAIR') from None
 return replace(e,source_url=GECKO_BASE+path)

async def quote_batches(client,mints,*,batch_size=25):
 """At most two validated fallback mint lookups; none after access/rate denial."""
 if isinstance(batch_size,bool) or not isinstance(batch_size,int) or not 1<=batch_size<=30:raise ValueError('batch_size must be 1-30')
 result,errors={},{}
 valid=[]
 for mint in mints:
  if not isinstance(mint,str) or not SOLANA_ADDRESS.fullmatch(mint):errors[str(mint)[:44]]='INVALID_MINT'
  elif mint not in valid:valid.append(mint)
 blocked=False
 for start in range(0,len(valid),batch_size):
  group=valid[start:start+batch_size]
  path='/tokens/v1/solana/'+','.join(group)
  try:
   payload=await request_json(client,path)
   if not isinstance(payload,list):raise FeedFault('INVALID_RESPONSE')
   stamp=datetime.now(timezone.utc).isoformat()
   for mint in group:
    try:result[mint]=replace(normalize_pairs(mint,payload,stamp),source_url=BASE+path)
    except MarketUnavailable:errors[mint]='NO_VALID_PAIR'
  except FeedFault as exc:
   for mint in group:errors[mint]=exc.category
   if exc.category in ('RATE_LIMIT','ACCESS_REJECTED'):
    for remaining in valid[start+len(group):]:errors[remaining]=exc.category
    blocked=True
    break
 if not blocked:
  fallback_count=0
  primary_has_result=bool(result)
  for mint in valid:
   if mint in result:continue
   # A healthy partial batch can genuinely omit a delisted/unpriced token.
   # Spend scarce fallback requests on a failed provider or empty universe,
   # rather than chase every omission in an otherwise successful batch.
   if errors.get(mint)=='NO_VALID_PAIR' and primary_has_result:continue
   if fallback_count>=MAX_GECKO_FALLBACKS:break
   fallback_count+=1
   try:
    result[mint]=await _fallback_quote(client,mint)
    errors.pop(mint,None)
   except FeedFault as exc:
    errors[mint]=exc.category
    if exc.category in ('RATE_LIMIT','ACCESS_REJECTED'):break
 return result,errors

def client_factory():
 return httpx.AsyncClient(timeout=httpx.Timeout(connect=5,read=9,write=5,pool=5),follow_redirects=False,trust_env=True)
