'use strict';
const assert=require('node:assert/strict');

async function strategyWorkspaceFixture(page){
 const checks=[],routes=[],requests=[],symbol='#VT_LAB_FIXTURE';
 const initial=await page.evaluate(async()=>({market:document.querySelector('.market-tabs [data-market].selected')?.dataset.market||'crypto',symbol:document.getElementById('market-symbol').value,timeframe:document.getElementById('market-timeframe').value,config:await(await fetch('/api/final/strategy',{headers:{Authorization:'Bearer '+sessionStorage.getItem('vt_session')}})).json()}));
 const api=async(path,body)=>page.evaluate(async({path,body})=>{const r=await fetch('/api/final'+path,{method:body?'PUT':'GET',headers:{Authorization:'Bearer '+sessionStorage.getItem('vt_session'),'Content-Type':'application/json'},...(body?{body:JSON.stringify(body)}:{})});if(!r.ok)throw Error('Fixture API rejected '+r.status);return r.json();},{path,body});
 const listener=req=>{if(req.method()!=='GET')requests.push(new URL(req.url()).pathname);};page.on('request',listener);
 const stats={completed_trades:3,net_return_pct:-.5,max_drawdown_pct:1.1,win_rate_pct:33.3,profit_factor:.6,expectancy_net_r:-.2};
 const report={mode:'HISTORICAL_RESEARCH',live_execution:false,market:'stocks',symbol,timeframe:'5m',bars:400,source:'ISOLATED_LAB_FIXTURE',training:{statistics:stats},out_of_sample:{statistics:{...stats,completed_trades:0,win_rate_pct:null,profit_factor:null,expectancy_net_r:null}},edge_established:false,edge_assessment:'Synthetic browser fixture only; no profitability evidence.'};
 async function route(pattern,handler){await page.route(pattern,handler);routes.push([pattern,handler]);}
 try{
  await route('**/api/final/research/backtest*',async r=>{if(r.request().method()==='POST'){const body=r.request().postDataJSON();assert.equal(body.market,'stocks');assert.equal(body.symbol,symbol);assert.equal(body.timeframe,'5m');assert.equal(body.config.rr,3);await r.fulfill({json:report});}else await r.fulfill({json:{status:'exact',report,matches_saved_strategy:false}});});
  await route('**/api/final/markets/stocks/*?*',async r=>{const url=new URL(r.request().url());if(url.searchParams.get('symbol')!==symbol)return r.fallback();const now=Math.floor(Date.now()/300000)*300;const rows=Array.from({length:50},(_,i)=>({timestamp:now-(50-i)*300,open:90.2,high:90.3,low:90.1,close:90.23,volume:10,complete:true,source:'ISOLATED_LAB_FIXTURE'}));await r.fulfill({json:url.pathname.endsWith('/quote')?{market:'stocks',symbol,price:90.23,bid:90.22,ask:90.24,source:'ISOLATED_LAB_FIXTURE',timestamp:Date.now()/1000,observed_at:Date.now()/1000,timestamp_verified:true}:{candles:rows}});});
  await page.locator('.nav[data-page=strategy]').click();await page.waitForFunction(()=>document.getElementById('lab-rule-rr').value!=='');
  assert.equal(await page.locator('#strategy-config').isVisible(),false,'Advanced JSON is optional, not the primary workflow');
  await page.locator('#lab-market').selectOption('stocks');await page.locator('#lab-symbol').fill(symbol);await page.locator('#lab-timeframe').selectOption('5m');await page.locator('#lab-context-form button').click();
  await page.waitForFunction(s=>document.getElementById('lab-subject').textContent.includes(s),symbol);
  assert.equal(await page.locator('#market-symbol').inputValue(),symbol);assert.match(await page.locator('#lab-timeframes').innerText(),/structure: 1h/);
  await page.waitForFunction(()=>document.getElementById('lab-run-status').textContent.includes('differs from current saved rules'));
  assert.match(await page.locator('#lab-run-status').innerText(),/differs from current saved rules/);
  await page.locator('#lab-rule-rr').fill('3');assert.match(await page.locator('#lab-draft-status').innerText(),/UNSAVED/);
  await page.locator('[data-lab-page=agents]').click();assert.match(await page.locator('#council-subject-copy').innerText(),/#VT_LAB_FIXTURE/);
  await page.locator('.nav[data-page=strategy]').click();await page.waitForTimeout(100);assert.equal(await page.locator('#lab-rule-rr').inputValue(),'3');
  checks.push('Strategy Lab carries the exact instrument into council review and retains unsaved rules across navigation without activating trading');
  await page.locator('#strategy-form button[type=submit]').click();await page.waitForFunction(()=>document.getElementById('lab-draft-status').textContent==='SAVED RULES');
  assert.equal((await api('/strategy')).rr,3);
  await page.locator('#backtest-count').fill('400');await page.locator('#backtest-form button').click();await page.waitForFunction(()=>document.getElementById('lab-run-status').textContent.startsWith('Completed historical test'));
  assert.equal(await page.locator('.lab-result-card').count(),2);assert.match(await page.locator('.lab-result-card').last().innerText(),/No completed simulations/);assert.match(await page.locator('#lab-live-policy').innerText(),/freshly verified broker costs/);
  checks.push('Guided strategy edits reach the shared backend and historical tests retain exact context with separate held-out results and live broker cost requirements');
  await page.locator('[data-lab-page=markets]').click();await page.waitForFunction(()=>window.VT_PRO_CHART.ready());assert.equal(await page.locator('#market-symbol').inputValue(),symbol);assert.equal(await page.locator('#market-timeframe').inputValue(),'5m');
  await page.locator('.nav[data-page=strategy]').click();await page.locator('[data-lab-page=signals]').click();assert.equal(await page.locator('#signals-filter-search').inputValue(),symbol);assert.equal(await page.locator('#signals-filter-market').inputValue(),'stocks');
  assert.ok(!requests.some(p=>/\/(agents\/start|signals\/start|live\/start|paper\/config|proposals\/.*approve)$/.test(p)), 'Navigation must not authorize live execution');
  checks.push('Strategy chart and signal handoffs retain the same subject without issuing monitoring, live-authorization or order requests');
 }finally{
  page.off('request',listener);for(const [pattern,handler]of routes)await page.unroute(pattern,handler);
  await api('/strategy',initial.config);
  await page.locator('.nav[data-page=markets]').click();await page.evaluate(initial=>{document.querySelector('[data-market="'+initial.market+'"]')?.click();document.getElementById('market-symbol').value=initial.symbol;document.getElementById('market-timeframe').value=initial.timeframe;document.getElementById('market-symbol').dispatchEvent(new Event('change',{bubbles:true}));},initial);
 }
 return checks;
}
module.exports={strategyWorkspaceFixture};
