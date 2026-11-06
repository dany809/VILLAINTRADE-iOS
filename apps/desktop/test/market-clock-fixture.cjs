/* Authenticated UI contract fixtures; every broker request is intercepted.
   No MT5 terminal, credentials, provider call or financial order is exercised. */
'use strict';
const assert=require('node:assert/strict');

async function stockClockReviewFixture(page,snapshot){
 const checks=[],clockReads=[],clockWrites=[],marketRequests=[],held=[];
 const settingsPattern='**/api/final/settings/mt5-time';
 const quotePattern='**/api/final/markets/stocks/quote?*';
 const candlesPattern='**/api/final/markets/stocks/chart-candles?*';
 let phase='future',marketPolicy='utc';
 const stamp=Math.floor(Date.now()/1000)-1;
 const futureError=kind=>({code:'PROVIDER_DATA_INVALID',detail:'ENGINEERING_OLD_CLOCK: selected UTC fixture is in the future',
  validation_reason:'timestamp_in_future',diagnostic_stage:kind==='quote'?'quote_validation':'candle_validation',
  timestamp_basis:'utc',timestamp_policy:'utc_v1',timestamp_offset_seconds:0,
  provider_timestamp_raw:stamp+7200,provider_timestamp:stamp+7200,observed_at:stamp,clock_skew_seconds:7200});
 const provenance=timestamp=>({timestamp_basis:'hfm_server',timestamp_policy:'hfm_server_calendar_v1',
  timestamp_offset_seconds:7200,provider_timestamp_raw:timestamp+7200});
 const freshRows=Array.from({length:20},(_,i)=>{const timestamp=Math.floor(stamp/300)*300-300*(20-i);
  return {timestamp,open:65.4,high:65.6,low:65.3,close:65.42,volume:10,complete:true,
   source:'ENGINEERING_NEW_CLOCK_NOT_LIVE',...provenance(timestamp)};});
 const marketHandler=kind=>async route=>{
  assert.ok(route.request().headers().authorization?.startsWith('Bearer '));
  assert.equal(new URL(route.request().url()).searchParams.get('symbol'),'#Intel');
  marketRequests.push({kind,phase});
  if(phase==='held'){held.push({route,kind,settled:false});return;}
  if(phase==='future')return route.fulfill({status:503,json:futureError(kind)});
  return route.fulfill({json:kind==='quote'?{
   market:'stocks',symbol:'#Intel',provider_symbol:'#Intel',price:65.42,bid:65.41,ask:65.43,
   timestamp:stamp,observed_at:stamp,timestamp_verified:true,executable:false,
   source:'ENGINEERING_NEW_CLOCK_NOT_LIVE',...provenance(stamp)
  }:{candles:freshRows,source:'ENGINEERING_NEW_CLOCK_NOT_LIVE',display_only:true}});
 };
 const quoteHandler=marketHandler('quote'),candlesHandler=marketHandler('candles');
 const settingsHandler=async route=>{
  assert.ok(route.request().headers().authorization?.startsWith('Bearer '));
  if(route.request().method()==='GET'){
   clockReads.push({market:marketPolicy,history:'utc'});
   return route.fulfill({json:{connected:true,market:marketPolicy,history:'utc',default:'utc',auto_detect:false}});
  }
  assert.equal(route.request().method(),'PUT');
  const body=route.request().postDataJSON();clockWrites.push(body);
  assert.deepEqual(Object.keys(body).sort(),['history','market','measured_shift_confirmed']);
  assert.equal(body.market,'hfm-server-calendar');assert.equal(body.history,'utc');
  if(body.measured_shift_confirmed!==true)return route.fulfill({status:422,json:{detail:'ENGINEERING_FIXTURE: confirm the measured feed interpretation'}});
  marketPolicy=body.market;snapshot.connection.market_timestamp_basis='hfm_server';phase='fresh';
  return route.fulfill({json:{saved:true,market:marketPolicy,history:'utc',pending_proposals_invalidated:true}});
 };
 await page.route(settingsPattern,settingsHandler);
 await page.route(quotePattern,quoteHandler);await page.route(candlesPattern,candlesHandler);
 try{
  snapshot.connection.market_timestamp_basis='utc';
  await page.locator('[data-market=stocks]').click();await page.locator('#market-symbol').fill('#Intel');
  await page.locator('#market-timeframe').selectOption('5m');
  await page.locator('#market-form button[type=submit]').click();
  await page.locator('#review-market-clock').waitFor({state:'visible'});
  const summary=await page.locator('#market-clock-summary').innerText();
  assert.match(summary,/UTC \(SDK default\)/);assert.match(summary,/7,?200/);
  assert.equal(clockWrites.length,0,'A future tick must not automatically change the clock profile');
  await page.locator('#review-market-clock').click();
  await page.locator('.mt-dialog').waitFor({state:'visible'});
  assert.equal(await page.locator('.mt-dialog').getByLabel('Quotes and candles',{exact:true}).inputValue(),'utc');
  assert.equal(await page.locator('.mt-dialog').getByLabel('Deal history (verify separately)',{exact:true}).inputValue(),'utc');
  assert.equal(await page.locator('.mt-dialog input[type=checkbox]').isChecked(),false);
  assert.equal(clockReads.length,1);assert.equal(clockWrites.length,0);
  await page.locator('.mt-dialog').getByRole('button',{name:'Cancel',exact:true}).click();
  checks.push('Stock future-time diagnostics show the active UTC basis and skew; contextual review opens the real clock dialog without an automatic policy write');

  phase='held';
  const oldQuote=page.waitForRequest(r=>r.url().includes('/markets/stocks/quote?'));
  const oldCandles=page.waitForRequest(r=>r.url().includes('/markets/stocks/chart-candles?'));
  await page.locator('#market-form button[type=submit]').click();await Promise.all([oldQuote,oldCandles]);
  assert.equal(held.length,2);
  // Starting a new read clears the old error context. The chart's settings
  // remain available while that request is pending.
  await page.locator('.mt-menubar summary').filter({hasText:'Tools'}).click();
  await page.getByRole('button',{name:'Broker timestamp settings…',exact:true}).click();
  await page.locator('.mt-dialog').waitFor({state:'visible'});
  await page.locator('.mt-dialog').getByLabel('Quotes and candles',{exact:true}).selectOption('hfm-server-calendar');
  const rejected=page.waitForResponse(r=>r.url().endsWith('/settings/mt5-time')&&r.request().method()==='PUT');
  await page.locator('.mt-dialog').getByRole('button',{name:'Apply',exact:true}).click();
  assert.equal((await rejected).status(),422);await page.locator('.mt-dialog .mt-error').waitFor({state:'visible'});
  assert.equal(marketPolicy,'utc');assert.equal(clockWrites.length,1);
  assert.equal(clockWrites[0].measured_shift_confirmed,false);
  assert.equal(marketRequests.filter(r=>r.phase==='fresh').length,0);
  checks.push('An unconfirmed clock change is rejected without changing the policy or issuing replacement market requests');

  await page.locator('.mt-dialog input[type=checkbox]').check();
  const confirmed=page.waitForResponse(r=>r.url().endsWith('/settings/mt5-time')&&r.request().method()==='PUT');
  const newQuote=page.waitForRequest(r=>r.url().includes('/markets/stocks/quote?'));
  const newCandles=page.waitForRequest(r=>r.url().includes('/markets/stocks/chart-candles?'));
  await page.locator('.mt-dialog').getByRole('button',{name:'Apply',exact:true}).click();
  assert.equal((await confirmed).status(),200);await Promise.all([newQuote,newCandles]);
  await page.locator('.mt-dialog').waitFor({state:'hidden'});
  await page.waitForFunction(()=>document.getElementById('quote-price').textContent==='65.42'&&
   document.getElementById('market-source').textContent.includes('ENGINEERING_NEW_CLOCK_NOT_LIVE')&&
   document.getElementById('professional-chart').data?.[0]?.close?.at(-1)===65.42);
  assert.deepEqual(clockWrites[1],{market:'hfm-server-calendar',history:'utc',measured_shift_confirmed:true});
  assert.ok(marketRequests.some(r=>r.kind==='quote'&&r.phase==='fresh'));
  assert.ok(marketRequests.some(r=>r.kind==='candles'&&r.phase==='fresh'));
  assert.equal(await page.locator('#market-clock-review').isVisible(),false);
  for(const pending of held){await pending.route.fulfill({status:503,json:futureError(pending.kind)});pending.settled=true;}
  await page.waitForTimeout(100);
  assert.equal(await page.locator('#quote-price').innerText(),'65.42');
  assert.equal(await page.locator('#professional-chart').evaluate(e=>e.data[0].close.at(-1)),65.42);
  assert.doesNotMatch(await page.locator('#feed-diagnostics').innerText(),/ENGINEERING_OLD_CLOCK/);
  assert.equal(await page.locator('#market-clock-review').isVisible(),false);
  checks.push('Confirmed stock clock changes reload quote and candles while the old requests are pending; late old-policy responses cannot overwrite the fresh chart or price');

  await page.locator('.mt-menubar summary').filter({hasText:'Tools'}).click();
  await page.getByRole('button',{name:'Broker timestamp settings…',exact:true}).click();
  await page.locator('.mt-dialog').waitFor({state:'visible'});
  assert.equal(await page.locator('.mt-dialog').getByLabel('Quotes and candles',{exact:true}).inputValue(),'hfm-server-calendar');
  assert.equal(await page.locator('.mt-dialog').getByLabel('Deal history (verify separately)',{exact:true}).inputValue(),'utc');
  assert.equal(clockWrites.length,2,'Reviewing the saved settings must not issue another write');
  await page.locator('.mt-dialog').getByRole('button',{name:'Cancel',exact:true}).click();
  checks.push('Reopening clock settings reads the explicitly saved market profile and preserves the separate UTC history interpretation');
  return checks;
 }finally{
  for(const pending of held)if(!pending.settled)await pending.route.abort().catch(()=>{});
  for(const [pattern,handler]of [[settingsPattern,settingsHandler],[quotePattern,quoteHandler],[candlesPattern,candlesHandler]])await page.unroute(pattern,handler);
  await page.evaluate(()=>document.querySelectorAll('dialog.mt-dialog').forEach(dialog=>dialog.close()));
 }
}

async function marketClockFixture(page){
 const state=await page.evaluate(async()=>{const r=await fetch('/api/final/state',{headers:{Authorization:'Bearer '+sessionStorage.getItem('vt_session')}});if(!r.ok)throw new Error('Fixture requires an authenticated isolated workspace');return r.json();});
 const snapshot=structuredClone(state),requests=[],checks=[];
 snapshot.connection={provider:'mt5',health:'ENGINEERING_FIXTURE',market_timestamp_basis:'utc'};
 const statePattern='**/api/final/state',connectPattern='**/api/final/accounts/connect';
 let reject=false;
 await page.route(statePattern,route=>route.fulfill({json:snapshot}));
 await page.route(connectPattern,route=>{
  assert.ok(route.request().headers().authorization?.startsWith('Bearer '));
  requests.push(route.request().postDataJSON());
  return route.fulfill(reject?{status:400,json:{detail:'ENGINEERING_FIXTURE connection rejected'}}:{json:{connected:true,source:'ENGINEERING_FIXTURE'}});
 });
 const refresh=async()=>{const response=page.waitForResponse(r=>r.url().endsWith('/api/final/state'));await page.locator('#refresh').click();await response;await page.waitForFunction(()=>!document.getElementById('refresh').disabled);};
 try{
  await refresh();await page.locator('.nav[data-page=accounts]').click();await page.locator('#broker-provider').selectOption('mt5');
  const choice=page.locator('#broker-market-timestamp-basis');
  assert.equal(await choice.inputValue(),'utc');
  await choice.selectOption('hfm_server');await refresh();assert.equal(await choice.inputValue(),'hfm_server');
  checks.push('MT5 clock interpretation defaults to UTC; polling preserves an unapplied HFM selection');

  snapshot.connection.market_timestamp_basis='hfm_server';await refresh();
  await page.locator('#broker-provider').selectOption('oanda');await page.locator('#broker-provider').selectOption('mt5');
  assert.equal(await choice.inputValue(),'hfm_server');
  await page.locator('#broker-login').fill('100000');await page.locator('#broker-password').fill('ENGINEERING_FIXTURE_NOT_A_SECRET');await page.locator('#broker-server').fill('ENGINEERING_FIXTURE');
  await page.locator('#broker-path').fill('C:\\Fixture MT5\\terminal64.exe');
  let response=page.waitForResponse(r=>r.url().endsWith('/api/final/accounts/connect'));
  await page.locator('#broker-form button[type=submit]').click();await response;await page.waitForFunction(()=>!document.querySelector('#broker-form button[type=submit]').disabled);
  assert.equal(requests.at(-1).provider,'mt5');assert.equal(requests.at(-1).credentials.market_timestamp_basis,'hfm_server');assert.equal(requests.at(-1).credentials.login,100000);
  await page.waitForFunction(()=>document.getElementById('broker-password').value==='');
  assert.equal(await choice.inputValue(),'hfm_server');
  checks.push('Saved HFM interpretation restores and is sent by authenticated credential-based connection');

  snapshot.connection.market_timestamp_basis='hfm_server_eu';await refresh();assert.equal(await choice.inputValue(),'hfm_server_eu');assert.match(await choice.locator('option:checked').innerText(),/assumed transition hour/);
  checks.push('A saved legacy EU clock stays distinct from the calendar profile and exposes its unverified transition-hour assumption');

  await choice.selectOption('utc');await page.locator('#broker-path').fill('C:\\Fixture MT5\\terminal64.exe');
  snapshot.connection.market_timestamp_basis='utc';response=page.waitForResponse(r=>r.url().endsWith('/api/final/accounts/connect'));
  await page.locator('#attach-mt5').click();await response;await page.waitForFunction(()=>!document.getElementById('attach-mt5').disabled);
  assert.equal(requests.at(-1).provider,'mt5');assert.deepEqual(requests.at(-1).credentials,{market_timestamp_basis:'utc',path:'C:\\Fixture MT5\\terminal64.exe'});
  checks.push('Attach signed-in terminal sends the explicit clock setting and selected path without requiring a password');

  reject=true;await choice.selectOption('hfm_server');response=page.waitForResponse(r=>r.url().endsWith('/api/final/accounts/connect'));
  await page.locator('#attach-mt5').click();await response;await page.waitForFunction(()=>!document.getElementById('attach-mt5').disabled);await refresh();assert.equal(await choice.inputValue(),'hfm_server');
  checks.push('Rejected attachment retains the unapplied clock selection for correction');

  await page.locator('.nav[data-page=markets]').click();await page.locator('[data-market=forex]').click();await page.locator('#market-symbol').fill('EURUSD');
  const stamp=Math.floor(Date.now()/1000)-300;
  const rows=Array.from({length:20},(_,i)=>({timestamp:stamp-300*(20-i),open:1.1,high:1.102,low:1.099,close:1.101,volume:10,timestamp_basis:'hfm_server',timestamp_offset_seconds:7200}));
  await page.route('**/api/final/markets/forex/quote?*',route=>route.fulfill({json:{symbol:'EURUSD',price:1.101,bid:1.1,ask:1.102,source:'ENGINEERING_FIXTURE',timestamp:stamp,observed_at:stamp,timestamp_basis:'hfm_server',timestamp_offset_seconds:7200,provider_timestamp_raw:stamp+7200}}));
  await page.route('**/api/final/markets/forex/chart-candles?*',route=>route.fulfill({json:{candles:rows,source:'ENGINEERING_FIXTURE',timestamp_basis:'hfm_server',timestamp_offset_seconds:7200}}));
  await page.locator('#market-form button[type=submit]').click();
  await page.waitForFunction(()=>document.getElementById('market-source').textContent.includes('20 provider candles'));
  assert.match(await page.locator('#market-source').innerText(),/UTC interpreted from HFM server time \(raw server offset \+2h; user configured\)/);
  checks.push('Market UI explicitly attributes HFM timestamp conversion to the user-configured interpretation');

  await page.unroute('**/api/final/markets/forex/quote?*');await page.unroute('**/api/final/markets/forex/chart-candles?*');
  let heldQuote;
  await page.route('**/api/final/markets/forex/quote?*',route=>{if(new URL(route.request().url()).searchParams.get('timeframe')==='5m'){heldQuote=route;return;}return route.fulfill({json:{symbol:'EURUSD',price:1.105,bid:1.104,ask:1.106,source:'ENGINEERING_NEW_TIMEFRAME',timestamp:stamp,observed_at:stamp}});});
  await page.route('**/api/final/markets/forex/chart-candles?*',route=>route.fulfill({json:{candles:rows,source:'ENGINEERING_NEW_TIMEFRAME'}}));
  const priorRequest=page.waitForRequest(r=>r.url().includes('/markets/forex/quote?')&&r.url().includes('timeframe=5m'));
  await page.locator('#market-form button[type=submit]').click();await priorRequest;
  await page.locator('.mt-periods button[data-timeframe="1h"]').click();
  await page.waitForFunction(()=>document.getElementById('market-source').textContent.includes('20 provider candles · 1h'));
  assert.equal(await page.locator('#market-timeframe').inputValue(),'1h');assert.equal(await page.locator('#quote-price').innerText(),'1.105');
  await heldQuote.fulfill({json:{symbol:'EURUSD',price:999,source:'ENGINEERING_OLD_TIMEFRAME',timestamp:stamp,observed_at:stamp}});
  await page.waitForTimeout(100);assert.equal(await page.locator('#quote-price').innerText(),'1.105');
  checks.push('Changing terminal timeframe during a pending request loads the newest selection and discards the delayed prior quote');
  checks.push(...await stockClockReviewFixture(page,snapshot));
  return checks;
 }finally{
  for(const pattern of [statePattern,connectPattern,'**/api/final/markets/forex/quote?*','**/api/final/markets/forex/chart-candles?*'])await page.unroute(pattern);
  await page.locator('.nav[data-page=accounts]').click();await page.locator('#broker-provider').selectOption('oanda');
  await refresh();await page.locator('.nav[data-page=markets]').click();await page.locator('[data-market=crypto]').click();
 }
}
module.exports={marketClockFixture};

if(require.main===module){
 (async()=>{
  const{chromium}=require('playwright-core'),{spawn}=require('node:child_process'),fs=require('node:fs'),os=require('node:os'),path=require('node:path'),net=require('node:net'),crypto=require('node:crypto');
  const root=path.resolve(__dirname,'../../..'),tmp=fs.mkdtempSync(path.join(os.tmpdir(),'vt-market-chart-fixture-'));
  const socket=net.createServer();await new Promise(resolve=>socket.listen(0,'127.0.0.1',resolve));const port=socket.address().port;await new Promise(resolve=>socket.close(resolve));
  const backend=spawn(process.env.VT_PYTHON||'python',['-m','uvicorn','final_app:app','--host','127.0.0.1','--port',String(port),'--log-level','warning'],{cwd:root,stdio:'ignore',env:{...process.env,VT_DATA_DIR:tmp,VT_PORT:String(port),VT_ENABLE_LIVE_EXECUTION:'false',VT_AI_PROVIDER:'ollama',VT_AI_MODEL:'',VT_AI_API_KEY:'',GROQ_API_KEY:'',VT_RESEARCH30_DB_PATH:path.join(tmp,'missing-study.sqlite')}});
  let browser;
  try{
   const url='http://127.0.0.1:'+port;let ready=false;
   for(let i=0;i<100;i++){try{if((await fetch(url+'/api/final/health')).ok){ready=true;break;}}catch{}await new Promise(resolve=>setTimeout(resolve,100));}
   assert.ok(ready,'Isolated backend must start');
   browser=await chromium.launch({headless:true,...(process.env.VT_CHROMIUM?{executablePath:process.env.VT_CHROMIUM}:{}),args:process.platform==='linux'?['--no-sandbox']:[]});
   const page=await browser.newPage({viewport:{width:1280,height:800}}),errors=[];page.on('pageerror',error=>errors.push(error.message));
   await page.goto(url);await page.locator('#auth-password').fill('FixtureOnly-'+crypto.randomUUID());await page.locator('#auth-submit').click();await page.locator('#auth-dialog').waitFor({state:'hidden'});
   const checks=[...await marketClockFixture(page),...await require('./chart-fixture.cjs').chartFixture(page)];assert.deepEqual(errors,[]);
   console.log(JSON.stringify({passed:true,checks,source:'Actual Chromium/FastAPI UI with intercepted broker and market fixtures; no live integration'},null,2));
  }finally{if(browser)await browser.close();backend.kill();await new Promise(resolve=>{if(backend.exitCode!==null)resolve();else backend.once('exit',resolve);});fs.rmSync(tmp,{recursive:true,force:true});}
 })().catch(error=>{console.error(error);process.exitCode=1;});
}
