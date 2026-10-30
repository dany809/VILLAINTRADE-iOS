/* Controlled chart-rendering fixtures only: never provider or execution evidence.
   Shared by Chromium regression tests and the actual installed Electron smoke. */
'use strict';
const assert=require('node:assert/strict');

async function chartFixture(page){
 const original=await page.locator('#market-symbol').inputValue();
 const prefix='VT_CHART_ENGINEERING_FIXTURE_';
 const rows=Array.from({length:60},(_,i)=>({timestamp:1793361000-300*(60-i),open:1.1+i*.00001,high:1.101+i*.00001,low:1.099+i*.00001,close:1.1003+i*.00001,volume:50+i}));
 const results=[];
 async function render(suffix,saved){
  await page.evaluate(({symbol,saved,rows})=>{
   document.getElementById('market-symbol').value=symbol;
   if(saved!==undefined)localStorage.setItem('vt-chart-layout:'+symbol,JSON.stringify(saved));
   window.VT_PRO_CHART.render(rows,null,{});
  },{symbol:prefix+suffix,saved,rows});
  await page.waitForFunction(()=>document.getElementById('professional-chart')._fullData?.length>0);
 }
 async function visibleCandles(){
  return page.evaluate(()=>{
   const host=document.getElementById('professional-chart'),axis=host._fullLayout;
   if(!axis)return 0;
   const rect=host.getBoundingClientRect();
   const left=rect.left+axis.xaxis._offset,top=rect.top+axis.yaxis._offset;
   const right=left+axis.xaxis._length,bottom=top+axis.yaxis._length;
   return [...host.querySelectorAll('.boxlayer path.box')].filter(path=>{
    const box=path.getBoundingClientRect();
    return box.width>0&&box.height>0&&box.left<right&&box.right>left&&box.top<bottom&&box.bottom>top;
   }).length;
  });
 }
 async function saved(){return page.evaluate(()=>JSON.parse(localStorage.getItem('vt-chart-layout:'+document.getElementById('market-symbol').value)));}
 try{
  await render('NORMAL',{type:'Candles'});
  assert.equal(await visibleCandles(),60,'All fixture candles must have real visible SVG bodies/wicks within the price pane');
  results.push('Shipped Plotly renders 60 visible candlesticks from controlled OHLC fixtures');

  const shape={type:'line',xref:'paper',x0:0,x1:1,y0:1.1001,y1:1.1001,line:{color:'#dfbd83'}};
  await render('DISJOINT',{type:'Candles',x_range:['2020-01-01','2020-01-02'],y_range:[100,120],shapes:[shape]});
  assert.equal(await visibleCandles(),60);
  assert.equal((await saved()).x_range,undefined);assert.equal((await saved()).y_range,undefined);
  assert.equal((await saved()).shapes.length,1);
  assert.match(await page.locator('[role=status]').filter({hasText:'saved view outside current data'}).innerText(),/reset/);
  results.push('Disjoint saved time/price viewport recovers without deleting drawings');

  await render('INVALID',{type:'Candles',x_range:['invalid','Infinity'],y_range:[null,1.1]});
  assert.equal(await visibleCandles(),60);assert.equal((await saved()).x_range,undefined);assert.equal((await saved()).y_range,undefined);
  await render('NULL',null);assert.equal(await visibleCandles(),60);
  results.push('Non-finite and malformed saved viewports do not break candlestick rendering');

  await render('SHAPE_OBJECT',{type:'Candles',shapes:{}});assert.equal(await visibleCandles(),60);
  await render('SHAPE_NULL',{type:'Candles',shapes:[null,shape]});assert.equal(await visibleCandles(),60);
  assert.equal(await page.evaluate(()=>document.getElementById('professional-chart').layout.shapes.length),1);
  results.push('Malformed saved drawing containers cannot prevent valid candle rendering');


  const yRange=[1.099,1.102],xRange=[new Date(rows[10].timestamp*1000).toISOString(),new Date(rows[40].timestamp*1000).toISOString()];
  await render('VALID',{type:'Candles',x_range:xRange,y_range:yRange});
  assert.ok(await visibleCandles()>0);assert.deepEqual((await saved()).x_range,xRange);assert.deepEqual((await saved()).y_range,yRange);
  results.push('Valid overlapping saved zoom is preserved');

  await render('LINE',{type:'Line',indicator:'SMA',x_range:['2020-01-01','2020-01-02'],y_range:[100,120],shapes:[shape]});
  assert.equal(await page.locator('#chart-type').inputValue(),'Line');
  assert.equal(await page.evaluate(()=>document.getElementById('professional-chart').data[0].type),'scatter');
  await page.locator('#chart-type').selectOption('Candles');assert.equal(await visibleCandles(),60);
  await page.evaluate(async()=>{const p=document.getElementById('professional-chart');await Plotly.relayout(p,{'xaxis.range':['2020-01-01','2020-01-02'],'yaxis.range':[100,120],shapes:[...(p.layout.shapes||[]),{type:'line',xref:'paper',x0:0,x1:1,y0:100,y1:100}]});});
  assert.equal(await visibleCandles(),0,'Controlled manual pan reproduces axes/drawings with no visible candles');
  await page.getByRole('button',{name:'Reset view',exact:true}).click();
  assert.equal(await visibleCandles(),60,'Reset must focus actual candles even with an off-price drawing');
  assert.equal(await page.locator('#chart-type').inputValue(),'Candles');assert.equal(await page.locator('#chart-indicator').inputValue(),'SMA');
  assert.equal(await page.evaluate(()=>document.getElementById('professional-chart').layout.shapes.length),2);
  await page.locator('#chart-type').selectOption('Line');await page.getByRole('button',{name:'Reset view',exact:true}).click();assert.equal(await page.locator('#chart-type').inputValue(),'Line');
  results.push('Reset view restores candle visibility while preserving drawings, indicators and explicit Line preference');

  await page.evaluate(()=>window.VT_PRO_CHART.render([],null,{}));
  assert.equal(await page.locator('#professional-chart .boxlayer path.box').count(),0);
  assert.equal(await page.evaluate(()=>window.VT_PRO_CHART.ready()),false);
  results.push('Unavailable provider candles leave no fabricated candle trace');

  await page.evaluate(()=>localStorage.setItem('vt-chart-layout:'+document.getElementById('market-symbol').value,JSON.stringify({type:'Candles',x_range:['2026-10-29','2026-10-31'],y_range:[1,2]})));
  const marketLayoutBeforeResearch=await saved();
  await page.evaluate(()=>window.VT_PRO_CHART.renderResearch([{observed_utc:'2026-10-30T10:00:00Z',price_usd:1},{observed_utc:'2026-10-30T10:05:00Z',price_usd:1.1}],'ENGINEERING_FIXTURE'));
  assert.equal(await page.locator('#chart-type').isDisabled(),true);
  assert.equal(await page.evaluate(()=>document.getElementById('professional-chart').data[0].type),'scatter');
  assert.equal(await page.locator('#professional-chart .boxlayer path.box').count(),0);
  await page.getByRole('button',{name:'Reset view',exact:true}).click();
  assert.match(await page.locator('[role=status]').filter({hasText:'Saved research observations'}).innerText(),/view reset/);
  assert.deepEqual(await saved(),marketLayoutBeforeResearch,'Resetting research observations must not edit saved market-candle layout');
  results.push('Research30 observations remain a labeled line; resetting them preserves the saved market layout');
  return results;
 }finally{
  await page.evaluate(({original,prefix})=>{document.getElementById('market-symbol').value=original;for(const key of Object.keys(localStorage))if(key.startsWith('vt-chart-layout:'+prefix))localStorage.removeItem(key);window.VT_PRO_CHART.render([],null,{});},{original,prefix});
 }
}
module.exports={chartFixture};

if(require.main===module){
 (async()=>{
  const {chromium}=require('playwright-core'),path=require('node:path');
  const browser=await chromium.launch({headless:true,...(process.env.VT_CHROMIUM?{executablePath:process.env.VT_CHROMIUM}:{}),args:process.platform==='linux'?['--no-sandbox']:[]});
  try{
   const page=await browser.newPage({viewport:{width:1200,height:800}}),errors=[];
   page.on('pageerror',error=>errors.push(error.message));
   await page.route('http://chart.fixture/**',route=>route.fulfill({contentType:'text/html',body:'<input id="market-symbol" value="EURUSD"><div style="width:1000px;height:500px"><canvas id="market-chart"></canvas></div>'}));
   await page.goto('http://chart.fixture/');
   const root=path.resolve(__dirname,'../../..');
   for(const name of ['plotly-vt.bundle.min.js','vt-pro-chart.js'])await page.addScriptTag({path:path.join(root,'public/assets',name)});
   const checks=await chartFixture(page);assert.deepEqual(errors,[]);console.log(JSON.stringify({passed:true,checks,source:'actual shipped Plotly and chart renderer; controlled OHLC fixtures'},null,2));
  }finally{await browser.close();}
 })().catch(error=>{console.error(error);process.exitCode=1;});
}
