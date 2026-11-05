/* Independent quote/history delivery using real UI and controlled responses.
   Synthetic engineering observations only. No provider or financial operations. */
'use strict';
const assert=require('node:assert/strict');

async function marketLoadingFixture(page,{logout=false}={}){
 const checks=[],held=[],routes=[],requests=[];
 const original=await page.evaluate(()=>({market:document.querySelector('[data-market].selected')?.dataset.market||'crypto',symbol:document.getElementById('market-symbol').value,timeframe:document.getElementById('market-timeframe').value}));
 const stamp=Math.floor(Date.now()/1000)-1,source='ISOLATED_DELIVERY_FIXTURE';
 const candles=price=>Array.from({length:24},(_,i)=>({timestamp:Math.floor(stamp/300)*300-(24-i)*300,open:price-Math.min(.1,price*.01),high:price+Math.min(.2,price*.02),low:price-Math.min(.2,price*.02),close:price,volume:20+i,complete:true,source}));
 const quote=(symbol,price)=>({symbol,provider_symbol:symbol,market:'stocks',price,bid:price-Math.min(.01,price*.001),ask:price+Math.min(.01,price*.001),timestamp:stamp,observed_at:stamp,timestamp_verified:true,executable:false,source});
 let phase='quote-first',value=71,symbol='VT_DELIVERY_FIXTURE';
 const add=async(pattern,handler)=>{routes.push([pattern,handler]);await page.route(pattern,handler);};
 const marketHandler=kind=>async route=>{
  assert.ok(route.request().headers().authorization?.startsWith('Bearer '));
  const requested=new URL(route.request().url()).searchParams.get('symbol');requests.push({phase,kind,symbol:requested});
  if(phase==='held'||phase==='quote-first'&&kind==='candles'||phase==='candles-first'&&kind==='quote'||phase==='fallback'&&kind==='fallback'){
   held.push({route,kind,symbol:requested,settled:false});return;
  }
  if(phase==='fallback'&&kind==='quote')return route.fulfill({status:503,json:{code:'PRICE_STALE',detail:'Fixture quote is stale'}});
  if(phase==='candle-error'&&kind==='candles')return route.fulfill({status:503,json:{code:'CANDLES_UNAVAILABLE',detail:'ISOLATED_HISTORY_FAILURE'}});
  return route.fulfill({json:kind==='candles'?{candles:candles(value),source}:quote(requested,value)});
 };
 for(const [part,kind]of [['quote','quote'],['chart-candles','candles'],['last-observation','fallback']])await add('**/api/final/markets/stocks/'+part+'?*',marketHandler(kind));
 const waitHeld=async count=>{for(let i=0;i<100&&held.filter(x=>!x.settled).length<count;i++)await page.waitForTimeout(10);assert.equal(held.filter(x=>!x.settled).length,count);};
 const release=async(price,kind)=>{
  for(const request of held.filter(x=>!x.settled&&(!kind||x.kind===kind))){request.settled=true;await request.route.fulfill({json:request.kind==='candles'?{candles:candles(price),source}:quote(request.symbol,price)}).catch(()=>{});}
 };
 const start=async(name)=>{
  symbol=name;await page.locator('#market-symbol').fill(symbol);await page.locator('#market-symbol').dispatchEvent('change');
  await page.locator('#market-form button[type=submit]').click();
 };
 const settled=()=>page.waitForFunction(()=>!document.querySelector('#market-form button[type=submit]').disabled);
 try{
  await page.locator('.nav[data-page=markets]').click();await page.locator('[data-market=stocks]').click();await page.locator('#market-timeframe').selectOption('5m');
  await start('VT_DELIVERY_QUOTE_FIRST');await waitHeld(1);
  await page.waitForFunction(()=>document.getElementById('quote-price').textContent==='71');
  assert.equal(await page.locator('#market-form button[type=submit]').isDisabled(),true,'History is still held while the new quote is visible');
  assert.match(await page.locator('#feed-diagnostics').innerText(),/Candle request pending/);
  assert.equal(await page.locator('#professional-chart').evaluate(e=>e.data?.[0]?.close?.length||0),0);
  await release(71);await settled();await page.waitForFunction(()=>document.getElementById('professional-chart').data?.[0]?.close?.length===24);
  checks.push('Fresh quote appears before delayed history; no candles are invented while the history request is held');

  phase='candles-first';value=72;await start('VT_DELIVERY_CANDLES_FIRST');await waitHeld(1);
  await page.waitForFunction(()=>document.getElementById('professional-chart').data?.[0]?.close?.at(-1)===72);
  assert.equal(await page.locator('#market-form button[type=submit]').isDisabled(),true);
  assert.equal(await page.locator('#quote-price').innerText(),'—');assert.match(await page.locator('#feed-diagnostics').innerText(),/Quote request pending/);
  await release(72);await settled();assert.equal(await page.locator('#quote-price').innerText(),'72');
  checks.push('Provider candles render before a delayed quote, with an explicit pending quote state');

  phase='fallback';value=73;await start('VT_DELIVERY_FALLBACK');await waitHeld(1);
  await page.waitForFunction(()=>document.getElementById('professional-chart').data?.[0]?.close?.at(-1)===73);
  assert.equal(await page.locator('#quote-price').innerText(),'—');assert.equal(await page.locator('#market-form button[type=submit]').isDisabled(),true);
  const fallback=held.find(x=>!x.settled);fallback.settled=true;
  await fallback.route.fulfill({json:{...quote(symbol,73),display_only:true,observation_state:'last_known'}});await settled();
  assert.match(await page.locator('#quote-symbol').innerText(),/LAST OBSERVATION — NOT EXECUTABLE/);
  assert.match(await page.locator('#feed-diagnostics').innerText(),/Last known broker quote/);
  checks.push('A slow last-observation fallback does not block the chart and remains explicitly historical and non-executable');

  phase='candle-error';value=74;await start('VT_DELIVERY_HISTORY_ERROR');await settled();
  assert.equal(await page.locator('#quote-price').innerText(),'74');assert.match(await page.locator('#chart-status').innerText(),/ISOLATED_HISTORY_FAILURE/);
  assert.equal(await page.locator('#professional-chart').evaluate(e=>e.data?.[0]?.close?.length||0),0);
  checks.push('History failure preserves a separately successful quote and shows no stale candle trace');

  phase='fresh';value=.000000000123;await start('VT_DELIVERY_TINY_PRICE');await settled();
  assert.equal(Number((await page.locator('#quote-price').innerText()).replaceAll(',','')),value);
  checks.push('A genuine tiny positive quote retains significant digits instead of being displayed as zero');

  phase='held';await start('VT_DELIVERY_OLD_SELECTION');await waitHeld(2);
  await page.locator('#market-symbol').fill('VT_DELIVERY_NEW_SELECTION');await page.locator('#market-symbol').dispatchEvent('change');
  phase='fresh';value=75;await page.locator('#market-form button[type=submit]').click();await settled();
  await page.waitForFunction(()=>document.getElementById('professional-chart').data?.[0]?.close?.at(-1)===75);
  await release(999);await page.waitForTimeout(100);
  assert.equal(await page.locator('#quote-price').innerText(),'75');assert.equal(await page.locator('#professional-chart').evaluate(e=>e.data[0].close.at(-1)),75);
  checks.push('Late independent quote and candle replies cannot overwrite a newer instrument selection');

  // The disconnect response is intercepted, preserving the isolated backend's
  // actual account state. The production UI must still invalidate old requests.
  await add('**/api/final/accounts/disconnect',route=>{assert.equal(route.request().method(),'POST');return route.fulfill({json:{disconnected:true,source}});});
  phase='held';await start('VT_DELIVERY_OLD_ACCOUNT');await waitHeld(2);
  await page.locator('.nav[data-page=accounts]').click();const disconnected=page.waitForResponse(r=>r.url().endsWith('/api/final/accounts/disconnect'));
  await page.locator('#disconnect-account').click();await disconnected;
  await page.waitForFunction(()=>!document.getElementById('disconnect-account').disabled);
  await release(998);await page.waitForTimeout(100);
  assert.equal(await page.locator('#quote-price').innerText(),'—');assert.equal(await page.locator('#professional-chart').evaluate(e=>e.data?.length||0),0);
  checks.push('Account disconnect invalidates both pending delivery paths before an old response can restore private prices');

  await page.locator('.nav[data-page=markets]').click();
  let catalog,catalogMode='ready';
  const catalogRows=[{symbol:'VT_DELIVERY_WATCH_ONE',description:'Controlled stock one'},{symbol:'VT_DELIVERY_WATCH_TWO',description:'Controlled stock two'}];
  await add('**/api/final/markets/stocks/instruments',route=>{if(catalogMode==='ready')return route.fulfill({json:{provider:source,instruments:catalogRows}});catalog=route;held.push({route,kind:'catalog',settled:false});});
  phase='fresh';value=76;
  await page.getByRole('button',{name:'Load actual broker instrument list',exact:true}).click();
  await page.locator('.mt-watch tr[data-symbol=VT_DELIVERY_WATCH_TWO]').waitFor({state:'visible'});
  await page.locator('.mt-watch tr[data-symbol=VT_DELIVERY_WATCH_ONE]').click();
  await page.waitForFunction(()=>document.getElementById('professional-chart').data?.[0]?.name==='VT_DELIVERY_WATCH_ONE'&&document.getElementById('quote-price').textContent==='76');
  assert.equal(await page.locator('.mt-watch tr[data-symbol=VT_DELIVERY_WATCH_TWO]').count(),1);
  checks.push('Selecting a Market Watch instrument retains the same-account catalog for the next selection');

  catalogMode='held';
  let heldCatalogRequest=page.waitForRequest(r=>r.url().endsWith('/markets/stocks/instruments'));
  await page.getByRole('button',{name:'Load actual broker instrument list',exact:true}).click();await heldCatalogRequest;
  await page.locator('.nav[data-page=accounts]').click();
  const accountBoundary=page.waitForResponse(r=>r.url().endsWith('/api/final/accounts/disconnect'));
  await page.locator('#disconnect-account').click();await accountBoundary;await page.waitForFunction(()=>!document.getElementById('disconnect-account').disabled);
  held.find(x=>x.kind==='catalog'&&!x.settled).settled=true;await catalog.fulfill({json:{provider:source,instruments:catalogRows}});
  await page.waitForTimeout(100);await page.locator('.nav[data-page=markets]').click();
  assert.equal(await page.locator('.mt-watch tr[data-symbol=VT_DELIVERY_WATCH_TWO]').count(),0);
  checks.push('Account changes clear Market Watch and a delayed previous-account catalog cannot restore it');

  const catalogRequest=page.waitForRequest(r=>r.url().endsWith('/markets/stocks/instruments'));
  await page.locator('#broker-instruments').click();await catalogRequest;
  await page.locator('[data-market=forex]').click();
  const pendingCatalog=held.find(x=>x.kind==='catalog'&&!x.settled);pendingCatalog.settled=true;
  await catalog.fulfill({json:{provider:source,instruments:[{symbol:'VT_DELIVERY_STOCK_ONLY',description:'Controlled stock catalog'}]}});
  await page.waitForFunction(()=>!document.getElementById('broker-instruments').disabled);
  assert.equal(await page.locator('#broker-symbols option').count(),0);
  assert.doesNotMatch(await page.locator('#feed-diagnostics').innerText(),/Loaded 1 forex instrument/);
  await page.locator('[data-market=stocks]').click();
  checks.push('A delayed stock catalog cannot populate or be mislabeled as the newly selected Forex instrument list');

  if(logout){
   // Standalone isolated backend only: deliberately expire the real local test
   // session. Native shared smoke calls omit this option to preserve its login.
   await page.locator('.nav[data-page=markets]').click();phase='held';await start('VT_DELIVERY_LOGOUT');await waitHeld(2);
   await page.locator('#logout').click();await page.locator('#auth-dialog').waitFor({state:'visible'});
   await release(997);await page.waitForTimeout(100);
   assert.equal(await page.locator('#quote-price').innerText(),'—');assert.equal(await page.locator('#professional-chart').evaluate(e=>e.data?.length||0),0);
   assert.equal(await page.evaluate(()=>sessionStorage.getItem('vt_session')),null);
   checks.push('Logout aborts in-flight quote and candle requests and late responses cannot restore the authenticated chart');
  }
  assert.ok(requests.every(r=>r.symbol.startsWith('VT_DELIVERY_')));
  return checks;
 }finally{
  for(const request of held)if(!request.settled){request.settled=true;await request.route.abort().catch(()=>{});}
  for(const [pattern,handler]of routes)await page.unroute(pattern,handler);
  await page.evaluate(original=>{
   document.querySelector('[data-market="'+original.market+'"]').click();
   const symbol=document.getElementById('market-symbol'),timeframe=document.getElementById('market-timeframe');symbol.value=original.symbol;timeframe.value=original.timeframe;symbol.dispatchEvent(new Event('change'));
  },original);
 }
}
module.exports={marketLoadingFixture};

if(require.main===module)(async()=>{
 const{chromium}=require('playwright-core'),{spawn}=require('node:child_process'),fs=require('node:fs'),os=require('node:os'),path=require('node:path'),net=require('node:net'),crypto=require('node:crypto');
 const root=path.resolve(__dirname,'../../..'),tmp=fs.mkdtempSync(path.join(os.tmpdir(),'vt-market-delivery-fixture-'));
 const socket=net.createServer();await new Promise(resolve=>socket.listen(0,'127.0.0.1',resolve));const port=socket.address().port;await new Promise(resolve=>socket.close(resolve));
 const backend=spawn(process.env.VT_PYTHON||'python',['-m','uvicorn','final_app:app','--host','127.0.0.1','--port',String(port),'--log-level','warning'],{cwd:root,stdio:'ignore',env:{...process.env,VT_DATA_DIR:tmp,VT_PORT:String(port),VT_ENABLE_LIVE_EXECUTION:'false',VT_AI_PROVIDER:'ollama',VT_AI_MODEL:'',VT_AI_API_KEY:'',GROQ_API_KEY:'',OPENAI_API_KEY:'',VT_RESEARCH30_DB_PATH:path.join(tmp,'missing-study.sqlite')}});
 let browser;
 try{
  const url='http://127.0.0.1:'+port;let ready=false;
  for(let i=0;i<100;i++){try{if((await fetch(url+'/api/final/health')).ok){ready=true;break;}}catch{}await new Promise(resolve=>setTimeout(resolve,100));}assert.ok(ready);
  browser=await chromium.launch({headless:true,...(process.env.VT_CHROMIUM?{executablePath:process.env.VT_CHROMIUM}:{}),args:process.platform==='linux'?['--no-sandbox']:[]});
  const page=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.goto(url);await page.locator('#auth-password').fill('FixtureOnly-'+crypto.randomUUID());await page.locator('#auth-submit').click();await page.locator('#auth-dialog').waitFor({state:'hidden'});
  const checks=await marketLoadingFixture(page,{logout:true});assert.deepEqual(errors,[]);
  console.log(JSON.stringify({passed:true,checks,page_errors:errors,source:'Actual FastAPI and Chromium with independent held fixture responses; no provider calls or transactions'},null,2));
 }finally{if(browser)await browser.close();backend.kill();await new Promise(resolve=>{if(backend.exitCode!==null)resolve();else backend.once('exit',resolve);});fs.rmSync(tmp,{recursive:true,force:true});}
})().catch(error=>{console.error(error);process.exitCode=1;});
