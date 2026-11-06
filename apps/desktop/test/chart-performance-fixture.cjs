/* Actual chart renderer with isolated fixture data and controlled polling ticks.
   No provider, account or financial operation is performed. */
'use strict';
const assert=require('node:assert/strict');
const path=require('node:path');

async function chartPerformanceFixture(page){
 const rows=Array.from({length:60},(_,i)=>({timestamp:1793361000-300*(60-i),open:100+i*.01,high:101+i*.01,low:99+i*.01,close:100.4+i*.01,volume:30+i,complete:true,source:'ISOLATED_ENGINEERING_FIXTURE'}));
 const checks=[];
 await page.evaluate(rows=>{window.__chartFixtureRows=rows;document.getElementById('market-symbol').value='FIXTURE_ONLY';window.VT_PRO_CHART.render(rows,null,{market:'stocks',timeframe:'5m'});},rows);
 await page.waitForFunction(()=>window.VT_PRO_CHART.ready());
 await page.waitForTimeout(300);
 await page.evaluate(async()=>{
  const host=document.getElementById('professional-chart');
  await Plotly.relayout(host,{'xaxis.range':['2026-10-30T08:50:00.000Z','2026-10-30T10:30:00.000Z'],'yaxis.range':[99.5,101.5]});
  window.__resizeCounts={resize:0,react:0};const resize=Plotly.Plots.resize,react=Plotly.react;
  Plotly.Plots.resize=function(...args){window.__resizeCounts.resize++;return resize.apply(this,args);};
  Plotly.react=function(...args){window.__resizeCounts.react++;return react.apply(this,args);};
 });
 const before=await page.locator('#professional-chart').evaluate(e=>({range:e.layout.xaxis.range.slice(),prices:e.layout.yaxis.range.slice(),ohlc:e.data[0].close.slice()}));
 await page.evaluate(()=>{document.body.style.width='1080px';for(let i=0;i<100;i++)window.VT_PRO_CHART.resize();});
 await page.waitForTimeout(450);
 const counts=await page.evaluate(()=>window.__resizeCounts);
 assert.equal(counts.react,0,'Size-only changes must not rebuild indicators or provider traces');
 assert.equal(counts.resize,1,'One same-frame resize burst must produce one Plotly layout resize');
 const after=await page.locator('#professional-chart').evaluate(e=>({range:e.layout.xaxis.range.slice(),prices:e.layout.yaxis.range.slice(),ohlc:e.data[0].close.slice(),width:e._fullLayout.width,client:e.clientWidth}));
 assert.deepEqual(after.range,before.range);assert.deepEqual(after.prices,before.prices);assert.deepEqual(after.ohlc,before.ohlc);assert.equal(after.width,after.client);
 checks.push('100 same-frame resize requests become one layout resize, no full render, preserving zoom and provider candles');
 await page.evaluate(()=>{for(let i=0;i<100;i++){window.VT_PRO_CHART.resize();window.dispatchEvent(new Event('resize'));}});await page.waitForTimeout(250);
 assert.deepEqual(await page.evaluate(()=>window.__resizeCounts),counts,'Unchanged geometry must not resize or redraw');
 checks.push('Unchanged chart dimensions perform no Plotly work');
 await page.evaluate(()=>{document.querySelector('.mt-terminal').hidden=true;document.body.style.width='980px';window.VT_PRO_CHART.resize();});await page.waitForTimeout(200);
 assert.deepEqual(await page.evaluate(()=>window.__resizeCounts),counts,'Hidden charts must not perform layout work');
 await page.evaluate(()=>{document.querySelector('.mt-terminal').hidden=false;window.VT_PRO_CHART.resize();});await page.waitForTimeout(400);
 assert.equal(await page.evaluate(()=>window.__resizeCounts.resize),2);assert.equal(await page.evaluate(()=>window.__resizeCounts.react),0);
 assert.equal(await page.locator('#professional-chart').evaluate(e=>e._fullLayout.width===e.clientWidth),true);
 checks.push('Hidden chart size changes wait until visible and then resize exactly once');
 await page.evaluate(()=>{window.__fixtureLoads=0;window.VT_PRO_CHART.bind({getContext:()=>({market:'stocks',symbol:'FIXTURE_ONLY',timeframe:'5m'}),isActive:()=>true,load:async()=>{window.__fixtureLoads++;await new Promise(resolve=>window.__completeFixtureLoad=resolve);},toast:()=>{}});});
 assert.equal(await page.evaluate(()=>window.VT_PRO_CHART.autoRefreshEnabled()),false);
 await page.locator('[data-pref=refresh]').check();
 assert.equal(await page.evaluate(()=>window.VT_PRO_CHART.autoRefreshEnabled()),true);
 await page.evaluate(()=>{window.__firstPoll=window.__chartPollingTick();});
 await page.waitForFunction(()=>window.__fixtureLoads===1);
 await page.evaluate(()=>window.__chartPollingTick());assert.equal(await page.evaluate(()=>window.__fixtureLoads),1);
 await page.evaluate(async()=>{window.__completeFixtureLoad();await window.__firstPoll;});
 await page.locator('[data-pref=refresh]').uncheck();await page.evaluate(()=>window.__chartPollingTick());assert.equal(await page.evaluate(()=>window.__fixtureLoads),1);
 checks.push('Optional five-second polling exposes its ownership, rejects concurrent refresh and stops when disabled');
 await page.locator('[data-pref=refresh]').check();
 await page.evaluate(()=>window.VT_PRO_CHART.renderResearch([{observed_utc:'2026-10-30T10:00:00Z',price_usd:100}],'ENGINEERING_RESEARCH_FIXTURE'));
 assert.equal(await page.evaluate(()=>window.VT_PRO_CHART.autoRefreshEnabled()),false);
 await page.evaluate(()=>window.__chartPollingTick());assert.equal(await page.evaluate(()=>window.__fixtureLoads),1);
 await page.evaluate(()=>{document.body.style.width='1020px';window.VT_PRO_CHART.resize();window.VT_PRO_CHART.clearPrivate();});await page.waitForTimeout(400);
 assert.equal(await page.evaluate(()=>window.VT_PRO_CHART.autoRefreshEnabled()),false);
 assert.equal(await page.locator('#professional-chart').evaluate(e=>e.data?.length||0),0);
 assert.equal(await page.locator('#professional-chart').isVisible(),false);
 checks.push('Research views and private reset stop market polling; pending sizing cannot restore cleared chart data');
 return {checks,resize_burst:counts,financial_transactions:0,data_kind:'controlled_engineering_fixtures'};
}
module.exports={chartPerformanceFixture};
if(require.main===module)(async()=>{
 const {chromium}=require('playwright-core');
 const browser=await chromium.launch({headless:true,...(process.env.VT_CHROMIUM?{executablePath:process.env.VT_CHROMIUM}:{}),args:process.platform==='linux'?['--no-sandbox']:[]});
 try{
  const page=await browser.newPage({viewport:{width:1400,height:900}}),errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.route('http://chart.fixture/**',route=>route.fulfill({contentType:'text/html',body:'<!doctype html><html><body style="width:1200px;margin:0"><input id="market-symbol" value="FIXTURE_ONLY"><select id="market-timeframe"><option value="5m">M5</option></select><div id="page-markets" class="active"><div class="chart-wrap"><canvas id="market-chart"></canvas></div></div></body></html>'}));
  await page.goto('http://chart.fixture/');
  await page.evaluate(()=>{const interval=window.setInterval;window.setInterval=(fn,ms,...args)=>{if(ms===5000){window.__chartPollingTick=()=>fn(...args);return 0;}return interval(fn,ms,...args);};});
  const root=path.resolve(__dirname,'../../..');await page.addStyleTag({path:path.join(root,'public/assets/vt-terminal.css')});
  for(const name of ['plotly-vt.bundle.min.js','vt-terminal-indicators.js','vt-pro-chart.js'])await page.addScriptTag({path:path.join(root,'public/assets',name)});
  const result=await chartPerformanceFixture(page);assert.deepEqual(errors,[]);console.log(JSON.stringify({...result,page_errors:errors,source:'actual Plotly and production chart assets; browser fixture and controlled timer'},null,2));
 }finally{await browser.close();}
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
