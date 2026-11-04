"""Chart-only routes, authenticated clock policy and identity-scoped restore."""
import time
import pytest
from test_ecosystem_api import app,client,auth
from test_terminal_clock_upgrade import Shifted
from vtcore.brokers import MT5Broker

@pytest.mark.asyncio
async def test_chart_routes_require_authentication(client):
 async with client:
  for path in ('/settings/mt5-time','/markets/stocks/chart-candles?symbol=%23Intel','/markets/stocks/last-observation?symbol=%23Intel','/markets/stocks/depth?symbol=%23Intel'):
   assert (await client.get('/api/final'+path)).status_code==401

@pytest.mark.asyncio
async def test_time_configuration_requires_enrolled_second_factor(client):
 async with client:
  headers=await auth(client,False)
  r=await client.put('/api/final/settings/mt5-time',headers=headers,json={'market':'hfm-server-eu','history':'utc','measured_shift_confirmed':True})
  assert r.status_code==401

@pytest.mark.asyncio
async def test_measured_clock_policy_persists_per_account_and_does_not_normalize_history(client,app):
 b=MT5Broker(module=Shifted(time.time()-.5));app.state.runtime.broker=b
 try:
  async with client:
   headers=await auth(client)
   assert (await client.get('/api/final/settings/mt5-time',headers=headers)).json()['market']=='utc'
   payload={'market':'hfm-server-eu','history':'utc','measured_shift_confirmed':False}
   assert (await client.put('/api/final/settings/mt5-time',headers=headers,json=payload)).status_code==422
   payload['measured_shift_confirmed']=True
   result=await client.put('/api/final/settings/mt5-time',headers=headers,json=payload)
   assert result.status_code==200,result.text
   assert result.json()['pending_proposals_invalidated']
   assert app.state.runtime.store.get('mt5_time_policies')[str(b._account_identity)]=={'market':'hfm-server-eu','history':'utc'}
   assert b.time_policy=='hfm-server-eu' and b.history_time_policy=='utc'
   quote=await client.get('/api/final/markets/stocks/quote?symbol=%23Intel',headers=headers)
   assert quote.status_code==200,quote.text
   assert quote.json()['timestamp_policy']=='hfm_server_eu_legacy_v1'
   assert quote.json()['requested_timestamp_policy']=='hfm-server-eu'
 finally:await b.close()

@pytest.mark.asyncio
async def test_closed_or_disconnected_session_is_not_invented_from_old_intel_tick(client,app):
 b=MT5Broker(module=Shifted(time.time()-3600),time_policy='hfm-server-eu');app.state.runtime.broker=b
 try:
  async with client:
   headers=await auth(client)
   quote=await client.get('/api/final/markets/stocks/quote?symbol=%23Intel',headers=headers)
   assert quote.status_code!=200
   assert quote.json()['code']=='PRICE_STALE'
   candles=await client.get('/api/final/markets/stocks/chart-candles?symbol=%23Intel&timeframe=5m',headers=headers)
   assert candles.status_code==200 and candles.json()['display_only'] is True
   last=await client.get('/api/final/markets/stocks/last-observation?symbol=%23Intel',headers=headers)
   assert last.status_code==200 and last.json()['executable'] is False
   assert last.json()['session_state']=='unknown'
 finally:await b.close()

@pytest.mark.asyncio
async def test_persisted_policy_restores_only_for_matching_verified_identity(app,monkeypatch):
 from vtcore import brokers
 from vtcore.runtime import Runtime
 rt=app.state.runtime
 first=MT5Broker(module=Shifted(time.time()-.5));await first.account()
 key=str(first._account_identity);await first.close()
 rt.store.set('mt5_time_policies',{key:{'market':'hfm-server-eu','history':'utc'}})
 class Attached(MT5Broker):
  def __init__(self,**kwargs):super().__init__(module=Shifted(time.time()-.5),**kwargs)
 monkeypatch.setattr(brokers,'MT5Broker',Attached)
 monkeypatch.setattr(rt,'ensure_account_monitor',lambda:None)
 await rt.connect('mt5',{},persist=False)
 try:assert rt.broker.time_policy=='hfm-server-eu'
 finally:await rt.broker.close()
 rt.store.set('mt5_time_policies',{'unrelated-account':{'market':'hfm-server-eu','history':'hfm-server-eu'}})
 await rt.connect('mt5',{},persist=False)
 try:assert rt.broker.time_policy=='utc' and rt.broker.history_time_policy=='utc'
 finally:await rt.broker.close()
