"""Offline Research30 resilience/causality checks; no live provider or orders."""
import asyncio
from datetime import datetime,timedelta,timezone
import json,sqlite3
from pathlib import Path
import httpx,pytest
from research30.core import Study,iso
from research30_resilient import feeds,outcomes
from research30_resilient.service import ensure_tables

MINT='A'*32
POOL='B'*32
OTHER_POOL='C'*32
NOW=datetime(2026,10,21,12,tzinfo=timezone.utc)


def primary(mint=MINT,price='.01'):
 return {'chainId':'solana','pairAddress':POOL,'dexId':'raydium',
  'baseToken':{'address':mint},'quoteToken':{},'priceUsd':price,
  'liquidity':{'usd':100000},'volume':{'h1':10000},'txns':{'h1':{'buys':30,'sells':20}}}


def gecko(mint=MINT,base_mint=None,price='.02'):
 return {'data':[{'attributes':{'address':POOL,'base_token_price_usd':price,
  'reserve_in_usd':'100000','volume_usd':{'h1':'10000'},
  'transactions':{'h1':{'buys':30,'sells':20}}},
  'relationships':{'base_token':{'data':{'id':'solana_'+(base_mint or mint)}},
   'dex':{'data':{'id':'raydium'}}}}]}


@pytest.mark.asyncio
async def test_feed_retries_network_then_preserves_real_provenance(monkeypatch):
 calls=[];delays=[]
 async def sleep(delay):delays.append(delay)
 monkeypatch.setattr(asyncio,'sleep',sleep)
 def handler(request):
  calls.append(request)
  if len(calls)<3:raise httpx.ConnectError('SECRET must not leak',request=request)
  return httpx.Response(200,json=[primary()],request=request)
 async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
  quotes,errors=await feeds.quote_batches(client,[MINT])
 assert len(calls)==3 and delays==[.25,.5]
 assert not errors and quotes[MINT].price_usd>0
 assert quotes[MINT].source_url==feeds.BASE+'/tokens/v1/solana/'+MINT
 assert quotes[MINT].market_tick_timestamp_verified is False


@pytest.mark.asyncio
async def test_feed_timeout_is_bounded(monkeypatch):
 monkeypatch.setattr(feeds,'READ_TIMEOUT_SECONDS',.001)
 class Slow:
  async def get(self,*args,**kwargs):await asyncio.sleep(100)
 with pytest.raises(feeds.FeedFault) as error:await feeds.request_json(Slow(),'/test')
 assert error.value.category=='TIMEOUT'


@pytest.mark.asyncio
async def test_rate_limit_long_retry_after_stops_without_fallback():
 calls=[]
 def handler(request):
  calls.append(request)
  return httpx.Response(429,headers={'retry-after':'120'},json={'message':'secret'},request=request)
 async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
  quotes,errors=await feeds.quote_batches(client,[MINT,'D'*32],batch_size=1)
 assert len(calls)==1 and not quotes
 assert set(errors.values())=={'RATE_LIMIT'}
 assert 'secret' not in str(errors)


@pytest.mark.asyncio
async def test_short_retry_after_retries_once_then_defers(monkeypatch):
 calls=[];delays=[]
 async def sleep(delay):delays.append(delay)
 monkeypatch.setattr(asyncio,'sleep',sleep)
 def handler(request):
  calls.append(request)
  return httpx.Response(429,headers={'retry-after':'1'},json={},request=request)
 async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
  with pytest.raises(feeds.FeedFault) as error:await feeds.request_json(client,'/test')
 assert error.value.category=='RATE_LIMIT' and len(calls)==2 and delays==[1]


@pytest.mark.asyncio
async def test_access_rejection_has_no_fallback():
 calls=[]
 def handler(request):calls.append(request);return httpx.Response(403,json={},request=request)
 async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
  quotes,errors=await feeds.quote_batches(client,[MINT])
 assert len(calls)==1 and not quotes and errors[MINT]=='ACCESS_REJECTED'


@pytest.mark.asyncio
async def test_gecko_fallback_budget_two_and_no_invented_quotes():
 calls=[];mints=[letter*32 for letter in 'ADEF']
 def handler(request):
  calls.append(request)
  mint=request.url.path.split('/tokens/')[-1].split('/')[0]
  data=[] if request.url.host=='api.dexscreener.com' else gecko(mint)
  return httpx.Response(200,json=data,request=request)
 async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
  quotes,errors=await feeds.quote_batches(client,mints)
 assert len(calls)==3 and len(quotes)==2 and len(errors)==2
 assert all(e.source_url.startswith(feeds.GECKO_BASE) for e in quotes.values())


@pytest.mark.asyncio
async def test_fallback_rejects_wrong_base_asset_and_nonfinite_price():
 for data in (gecko(base_mint='D'*32),gecko(price='NaN')):
  def handler(request):return httpx.Response(200,json=[] if request.url.host=='api.dexscreener.com' else data,request=request)
  async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
   quotes,errors=await feeds.quote_batches(client,[MINT])
  assert not quotes and errors[MINT]=='NO_VALID_PAIR'


@pytest.mark.asyncio
async def test_invalid_mint_never_sent_to_provider():
 def handler(request):raise AssertionError('No HTTP call expected')
 async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
  quotes,errors=await feeds.quote_batches(client,['bad/key?credential=secret'])
 assert not quotes and list(errors.values())==['INVALID_MINT']


@pytest.mark.asyncio
async def test_feed_rejects_arbitrary_hosts_and_redirects():
 calls=[]
 def handler(request):calls.append(request);return httpx.Response(302,headers={'location':'https://evil.invalid'},request=request)
 async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
  with pytest.raises(feeds.FeedFault):await feeds.request_json(client,'/test',base='https://evil.invalid')
  with pytest.raises(feeds.FeedFault) as error:await feeds.request_json(client,'/test')
 assert error.value.category=='UPSTREAM_REDIRECT' and len(calls)==1


@pytest.fixture
def journal(tmp_path):
 path=tmp_path/'study.sqlite'
 study=Study(path);study.start(datetime(2026,10,20,16,54,23,tzinfo=timezone.utc));ensure_tables(path)
 return path


def quote(path,mint=MINT,when=NOW,price=.01,pair=POOL):
 bucket=when.replace(minute=when.minute//10*10,second=0,microsecond=0)
 with sqlite3.connect(path) as db:
  db.execute('INSERT OR IGNORE INTO tokens VALUES(?,?,?,?)',(mint,iso(NOW-timedelta(hours=1)),'FIXTURE',0))
  cursor=db.execute("INSERT INTO observations(mint,seen_utc,bucket_utc,price_usd,liquidity_usd,pair,dex,decision,analysis_json) VALUES(?,?,?,?,?,?,?,'HOLD','{}')",(mint,iso(when),iso(bucket),price,100000,pair,'FIXTURE'))
 return cursor.lastrowid


def label(path,mint=MINT,when=NOW,stance='HIGH_INTEREST',pair=POOL,detail=None):
 bucket=when.replace(minute=when.minute//10*10,second=0,microsecond=0)
 with sqlite3.connect(path) as db:
  db.execute('INSERT INTO research19_theses VALUES(?,?,?,?,?,?,?)',(mint,iso(bucket),iso(when),pair,stance,75,json.dumps(detail or {})))


def result(path,asof,stance='HIGH_INTEREST'):
 return outcomes.evaluate_sampled_outcomes(path,asof=asof)[stance]


def test_all_four_horizons_and_raw_returns_not_pnl(journal):
 quote(journal);label(journal)
 for hours,price in ((1,.011),(6,.012),(24,.013),(168,.014)):quote(journal,when=NOW+timedelta(hours=hours),price=price)
 data=result(journal,NOW+timedelta(days=8))
 assert set(data)=={'1h','6h','24h','7d'}
 assert data['6h']['mean_raw_price_change_pct']==20
 assert data['7d']['mean_raw_price_change_pct']==40
 assert all(d['returns_are_trade_pnl'] is False for d in data.values())


def test_retrospective_labels_excluded_from_prospective_success(journal):
 quote(journal);label(journal,detail={'derivation':'reconstructed_only_from_original_saved_snapshot'})
 quote(journal,when=NOW+timedelta(hours=1),price=.1)
 d=result(journal,NOW+timedelta(days=2))['1h']
 assert d['pair_matched']==0 and d['positive_fraction'] is None
 assert d['excluded_retrospective_labels']==1


def test_asof_blocks_future_endpoint_and_extrema(journal):
 quote(journal);label(journal)
 quote(journal,when=NOW+timedelta(hours=1),price=.02)
 quote(journal,when=NOW+timedelta(hours=2),price=999)
 d=result(journal,NOW+timedelta(minutes=30))['1h']
 assert d['pending']==1 and d['pair_matched']==0 and d['mean_sampled_mfe_pct'] is None
 d=result(journal,NOW+timedelta(hours=1))['1h']
 assert d['mean_sampled_mfe_pct']==100 and d['mean_sampled_mae_pct']==0


def test_sampled_mfe_mae_same_pool_before_horizon_only(journal):
 quote(journal);label(journal)
 for minutes,price,pair in ((15,.008,POOL),(30,.013,POOL),(45,5,OTHER_POOL),(60,.011,POOL),(120,99,POOL)):
  quote(journal,when=NOW+timedelta(minutes=minutes),price=price,pair=pair)
 d=result(journal,NOW+timedelta(hours=3))['1h']
 assert d['mean_sampled_mfe_pct']==30 and d['mean_sampled_mae_pct']==-20
 assert d['mean_raw_price_change_pct']==10 and d['excursions_full_path_verified'] is False


def test_missing_and_pool_change_remain_in_denominator(journal):
 for mint in ('A'*32,'D'*32,'E'*32):quote(journal,mint=mint);label(journal,mint=mint)
 quote(journal,when=NOW+timedelta(hours=1),price=.02)
 quote(journal,mint='D'*32,when=NOW+timedelta(hours=1),price=.02,pair=OTHER_POOL)
 d=result(journal,NOW+timedelta(hours=2))['1h']
 assert d['samples_eligible']==3 and d['pair_matched']==1 and d['pool_changed']==1 and d['missing']==1
 assert d['positive_fraction']==1 and d['coverage_fraction_of_matured']==pytest.approx(1/3,abs=.0001)
 assert d['positive_fraction_lower_bound_all_matured']==pytest.approx(1/3,abs=.0001)
 assert d['positive_fraction_upper_bound_all_matured']==1


def test_false_positive_denominator_explicit_and_no_missing_loss_assumption(journal):
 for mint,price in (('A'*32,.011),('D'*32,.009),('E'*32,None)):
  quote(journal,mint=mint);label(journal,mint=mint)
  if price:quote(journal,mint=mint,when=NOW+timedelta(hours=1),price=price)
 d=result(journal,NOW+timedelta(hours=2))['1h']
 assert d['false_positive_rate_among_observed']==.5 and d['matured_denominator_including_missing']==3
 assert d['missing']==1


def test_first_prospective_label_only_and_future_label_not_backfilled(journal):
 quote(journal);label(journal)
 quote(journal,when=NOW+timedelta(hours=1),price=.02)
 label(journal,when=NOW+timedelta(hours=1))
 d=result(journal,NOW+timedelta(hours=2))['1h']
 assert d['samples_eligible']==1 and d['mean_raw_price_change_pct']==100


def test_explicit_baseline_anchor_matches_persisted_observation(journal):
 identifier=quote(journal)
 label(journal,detail={'observation_id':identifier,'baseline_price_usd':.01,'evidence_observed_utc':iso(NOW)})
 quote(journal,when=NOW+timedelta(hours=1),price=.012)
 assert result(journal,NOW+timedelta(hours=2))['1h']['mean_raw_price_change_pct']==20


@pytest.mark.parametrize('detail',[{'observation_id':999},{'baseline_price_usd':.02},{'evidence_observed_utc':iso(NOW-timedelta(hours=1))},{'observation_id':True}])
def test_invalid_explicit_baseline_never_uses_different_quote(journal,detail):
 quote(journal);label(journal,detail=detail)
 quote(journal,when=NOW+timedelta(hours=1),price=.02)
 d=result(journal,NOW+timedelta(hours=2))['1h']
 assert d['pair_matched']==0 and d['excluded_invalid_labels_or_baselines']==1


def test_horizon_gap_does_not_use_arbitrary_late_quote(journal):
 quote(journal);label(journal)
 quote(journal,when=NOW+timedelta(hours=4),price=.1)
 d=result(journal,NOW+timedelta(hours=5))['1h']
 assert d['missing']==1 and d['mean_raw_price_change_pct'] is None


def test_missing_extrema_not_presented_as_zero(journal):
 quote(journal);label(journal)
 quote(journal,when=NOW+timedelta(minutes=70),price=.02)
 d=result(journal,NOW+timedelta(hours=2))['1h']
 assert d['pair_matched']==1 and d['mean_sampled_mfe_pct'] is None and d['mean_sampled_mae_pct'] is None


def test_outcomes_requires_aware_asof(journal):
 with pytest.raises(ValueError):outcomes.evaluate_sampled_outcomes(journal,asof=datetime(2026,10,25))
