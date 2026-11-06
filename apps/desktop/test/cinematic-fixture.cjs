/* Actual production presentation with explicitly isolated API fixtures.
   Shared by Chromium and installed Electron acceptance; no real provider evidence. */
'use strict';
const assert=require('node:assert/strict');

async function cinematicFixture(page,{responsive=true,logout=false}={}){
 const checks=[],originalViewport=page.viewportSize();
 const originalPage=await page.locator('.nav.active').getAttribute('data-page');
 const originalSelection=await page.locator('#const-stage .node.selected').getAttribute('data-agent');
 const originalSearch=await page.locator('#warroom-search').inputValue();
 await page.evaluate(()=>document.getElementById('warroom-search').value='');
 const snapshot=await page.evaluate(async()=>{
  const response=await fetch('/api/final/state',{headers:{Authorization:'Bearer '+sessionStorage.getItem('vt_session')}});
  if(!response.ok)throw new Error('Cinematic fixture requires an authenticated isolated workspace');
  return response.json();
 });
 const names=['Alpha','Bravo','Charlie','Delta','Echo','Foxtrot'],now=Date.now()/1000;
 const start=Math.floor(now/86400)*86400-6*86400;
 let state=structuredClone(snapshot),messages=[],detailsRequests=0,heldWarroom=null,heldState=null;
 const runId='CINEMATIC_ENGINEERING_FIXTURE',marker='ENGINEERING FIXTURE — NOT LIVE ANALYSIS';
 const result={run_id:runId,mode:'analysis',status:'complete',verdict:'WAIT',asset:{market:'forex',symbol:'FIXTURE_ONLY'},created_at:now,valid_until:now+600,scope:'research',freshness:'unverified',reason:marker,agents:names.map(name=>({name,stance:'WAIT',summary:marker}))};
 const record={result:{...result,reason:marker+' / Missing measured entry confirmation',counterargument:marker+' / Spread evidence must be refreshed',blockers:['Engineering fixture; not a provider response'],agents:result.agents},snapshot:{evidence:[{path:'fixture.quote',value:'No real price supplied',evidence_ref:'ENGINEERING_ONLY',source:marker,availability:'fixture',event_time:now}]},messages:[{message_ref:'FIXTURE_OBJECTION',sender:'Delta',recipient:'Bravo',kind:'objection',round:1,created_at:now,content:marker+' / Entry evidence is insufficient',evidence_refs:['ENGINEERING_ONLY']},{message_ref:'FIXTURE_REVISION',sender:'Bravo',recipient:'Council',kind:'revision',round:2,created_at:now,content:marker+' / Hold pending verified observation',reply_to:'FIXTURE_OBJECTION',payload:{prior_stance:'BUY',stance:'WAIT'}}]};
 const stateRoute=route=>route.fulfill({json:state}),warroomRoute=route=>route.fulfill({json:{messages}}),detailRoute=route=>{detailsRequests++;return route.fulfill({json:record});};
 await page.route('**/api/final/state',stateRoute);
 await page.route('**/api/final/warroom',warroomRoute);
 await page.route('**/api/final/council/decisions/'+runId,detailRoute);
 async function refresh(){await page.locator('#refresh').click();await page.locator('#refresh').waitFor({state:'visible'});await page.waitForFunction(()=>!document.getElementById('refresh').disabled);}
 async function go(name){await page.locator('.nav[data-page="'+name+'"]').click();await page.locator('#page-'+name).waitFor({state:'visible'});}
 try{
  assert.equal(await page.locator('.sidebar .nav').count(),9);
  assert.equal(await page.locator('.nav[data-page=warroom]').count(),0);
  for(const name of ['command','agents','markets','accounts','strategy','performance','research','security','signals']){
   await go(name);assert.equal(await page.locator('.page.active').count(),1);
   assert.equal(await page.locator('.nav.active').getAttribute('data-page'),name);
  }
  checks.push('Nine real navigation controls open exactly one workspace; Agents and War Room remain unified');
  checks.push(...await require('./icon-reuse-fixture.cjs').iconReuseFixture(page,snapshot));
  await go('agents');await page.waitForFunction(()=>window.VT_V11_AGENTS?.ready());
  assert.equal(await page.locator('#page-agents #page-warroom').isVisible(),true);
  assert.equal(await page.locator('#const-stage .node').count(),6);
  const drawn=await page.waitForFunction(()=>{
   const c=document.getElementById('v11-agent-canvas'),box=c.getBoundingClientRect();
   if(!box.width||!box.height||!c.width||!c.height)return false;
   const context=c.getContext('2d'),nodes=[...document.querySelectorAll('#const-stage .node')];
   const worlds=nodes.map(node=>{const rect=node.getBoundingClientRect(),x=Math.floor((rect.left-box.left+rect.width*.5)*c.width/box.width),y=Math.floor((rect.top-box.top+rect.height*.3)*c.height/box.height);return x>=0&&y>=0&&x<c.width&&y<c.height&&context.getImageData(x,y,1,1).data[3]>0;});
   if(worlds.length!==6||!worlds.every(Boolean))return false;
   const data=context.getImageData(0,0,c.width,c.height).data;let pixels=0;
   for(let i=3;i<data.length&&pixels<=1000;i+=4)if(data[i])pixels++;
   return pixels>1000?{pixels,worlds}:false;
  },null,{timeout:15000});
  const rendering=await drawn.jsonValue();
  assert.ok(rendering.pixels>1000,'V11 canvas must draw actual worlds, not only expose six buttons');
  assert.deepEqual(rendering.worlds,[true,true,true,true,true,true],'Every accessible agent must have its own rendered world');
  const delta=page.locator('#const-stage .node[data-member=Delta]');await delta.focus();await page.keyboard.press('Enter');
  assert.equal(await page.locator('#world-name').innerText(),'Delta');assert.equal(await page.locator('#warroom-agent').inputValue(),'Delta');
  await page.locator('#council-ask-selected').focus();await page.keyboard.press('Enter');
  assert.equal(await page.locator('#warroom-message').evaluate(element=>element===document.activeElement),true);
  checks.push('Six V11 worlds draw visible canvas pixels; keyboard agent selection and Ask focus use the real shared composer');
  const priorMotion=await page.locator('#motion').getAttribute('aria-pressed');await page.locator('#motion').click();
  assert.equal(await page.locator('#motion').getAttribute('aria-pressed'),String(priorMotion!=='true'));await page.locator('#motion').click();
  checks.push('Animation pause toggles and restores the existing accessible motion control');
  checks.push(...await require('./agent-motion-fixture.cjs').agentMotionFixture(page));

  state.warroom=[];await go('command');await refresh();
  assert.equal(await page.locator('#activity-total').innerText(),'0 recorded events');
  assert.equal(await page.locator('#activity-chart rect').count(),0);
  assert.match(await page.locator('#activity-chart').innerText(),/No recent events/);
  state.agents=names.map((name,index)=>({name,status:index===0?'ready':'inactive'}));
  state.warroom=[{kind:'user_message',timestamp:now-5,payload:{message:marker}},{kind:'analysis_unavailable',timestamp:now-10,payload:{reason:marker}},{kind:'user_message',timestamp:start+10,payload:{message:marker}},{kind:'user_message',timestamp:start-10,payload:{message:'OLD FIXTURE'}},{kind:'user_message',timestamp:now+60,payload:{message:'FUTURE FIXTURE'}},{kind:'user_message',timestamp:'malformed',payload:{message:'MALFORMED FIXTURE'}}];
  await refresh();assert.equal(await page.locator('#activity-total').innerText(),'3 recorded events');
  assert.equal(await page.locator('#activity-chart rect').count(),2);
  assert.match(await page.locator('#activity-chart').getAttribute('aria-label'),/1, 0, 0, 0, 0, 0, 2/);
  assert.equal(await page.locator('#cinematic-council-presence button').count(),6);
  assert.equal(await page.locator('#cinematic-council-presence small').first().textContent(),'ready');
  assert.equal(await page.locator('#market-overview .market-row').count(),4);
  // Hold the navigation's older response to exercise the installed-build race.
  await page.route('**/api/final/warroom',route=>{heldWarroom=route;},{times:1});
  const oldRoomRequested=page.waitForRequest(request=>request.url().endsWith('/api/final/warroom'));
  await page.getByRole('button',{name:'Open Delta in the council',exact:true}).click();await oldRoomRequested;
  assert.equal(await page.locator('#world-name').innerText(),'Delta');
  checks.push('Dashboard counts actual fixture journal timestamps only, excludes old/future/malformed rows, and navigates six real agent statuses');

  const archiveMarker='ARCHIVED_SIMULATION_COUNCIL_MUST_STAY_ARCHIVED',researchMarker='CURRENT_RESEARCH_ACADEMIC_PAPER_REFERENCE';
  const archived=[{scope:'paper'},{mode:'PAPER_EVALUATION'},{execution_mode:'PAPER_SIMULATION'},{simulated:true},{result:{scope:'paper'}}].map((flags,index)=>({kind:'council_result',timestamp:now,payload:{...result,...flags,run_id:runId+'_ARCHIVED_'+index,reason:archiveMarker,agents:[]}}));
  archived.push({kind:'agent_message',timestamp:now,scope:'paper',payload:{reason:archiveMarker,model_generated:true,message_kind:'research_answer'}});
  archived.push({kind:'council_started',timestamp:now,payload:{run_id:archived[0].payload.run_id}});
  messages=[{kind:'council_result',timestamp:now,payload:result},...archived,{kind:'agent_message',timestamp:now,payload:{reason:researchMarker,model_generated:true,message_kind:'research_answer'}}];state.warroom=messages;
  const originalAudit=state.audit;state.audit=[{kind:'paper_trade',timestamp:now,payload:{reason:archiveMarker}}];
  await page.locator('#warroom-refresh').click();
  await page.locator('.council-decision-card').waitFor({state:'visible'});
  const olderRoomResponse=page.waitForResponse(response=>response.url().endsWith('/api/final/warroom'));
  await heldWarroom.fulfill({json:{messages:[]}});heldWarroom=null;await (await olderRoomResponse).finished();
  await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
  assert.equal(await page.locator('.council-decision-card').count(),1,'An older navigation response must not erase the newer council result');
  assert.doesNotMatch(await page.locator('#warroom-feed').innerText(),new RegExp(archiveMarker));assert.match(await page.locator('#warroom-feed').innerText(),new RegExp(researchMarker));assert.doesNotMatch(await page.locator('#warroom-feed').innerText(),/REVIEW IN PROGRESS/);assert.equal(await page.locator('#wr-agent-count').innerText(),'6 / 6 REVIEWED');
  const retained=await page.evaluate(async()=>{const response=await fetch('/api/final/warroom',{headers:{Authorization:'Bearer '+sessionStorage.getItem('vt_session')}});return response.json();});assert.equal(retained.messages.filter(e=>e.payload?.reason===archiveMarker).length,6,'Archived source records remain unchanged in the read-only response');
  await page.locator('#warroom-search').fill(archiveMarker);assert.equal(await page.locator('.council-decision-card').count(),0);assert.doesNotMatch(await page.locator('#warroom-feed').innerText(),new RegExp(archiveMarker));await page.locator('#warroom-search').fill('');assert.equal(await page.locator('.council-decision-card').count(),1);
  await refresh();assert.doesNotMatch(await page.locator('#system-feed').textContent(),new RegExp(archiveMarker),'Command Center omits archived simulation previews');assert.match(await page.locator('#audit-history').textContent(),new RegExp(archiveMarker),'The security audit retains archived simulation events');state.audit=originalAudit;
  checks.push('A delayed navigation response cannot overwrite the newer explicitly refreshed council decision');
  for(const verdict of ['WAIT','NO BUY','BUY']){
   result.verdict=verdict;await page.locator('#warroom-refresh').click();
   await page.waitForFunction(expected=>document.querySelector('.council-verdict')?.textContent===expected,verdict);
   assert.equal(await page.locator('.council-decision-card').count(),1);
   assert.equal(await page.locator('.council-why').isVisible(),false);
  }
  assert.equal(detailsRequests,0,'Private evidence is fetched only on explicit expansion');
  const why=page.getByRole('button',{name:'Why this council result?',exact:true});await why.focus();await page.keyboard.press('Enter');
  await page.locator('.council-why-content').waitFor({state:'visible'});
  assert.equal(detailsRequests,1);assert.equal(await why.getAttribute('aria-expanded'),'true');
  assert.match(await page.locator('.council-why-content').innerText(),/ENGINEERING FIXTURE — NOT LIVE ANALYSIS/);
  const discussion=page.locator('summary').filter({hasText:'Recorded specialist discussion'});await discussion.focus();await page.keyboard.press('Enter');
  assert.equal(await page.locator('[data-message-ref=FIXTURE_OBJECTION]').isVisible(),true);
  assert.equal(await page.locator('[data-message-ref=FIXTURE_REVISION]').isVisible(),true);
  await why.focus();await page.keyboard.press('Enter');assert.equal(await page.locator('.council-why').isVisible(),false);
  await page.keyboard.press('Enter');assert.equal(detailsRequests,1,'Reopening the same evidence uses the authenticated in-memory record');
  checks.push('Isolated WAIT / NO BUY / BUY records remain one compact result; keyboard Why loads actual endpoint evidence and recorded objections/revisions once');

  // A state poll captured before a newer council request must not clear its result.
  await page.route('**/api/final/state',route=>{heldState=route;},{times:1});
  const oldStateRequested=page.waitForRequest(request=>request.url().endsWith('/api/final/state'));
  await page.locator('#refresh').click();await oldStateRequested;
  result.verdict='WAIT';messages=[{kind:'council_result',timestamp:now,payload:result}];state.warroom=messages;
  await page.locator('#warroom-refresh').click();
  await page.waitForFunction(()=>document.querySelector('.council-verdict')?.textContent==='WAIT');
  const olderStateResponse=page.waitForResponse(response=>response.url().endsWith('/api/final/state'));
  await heldState.fulfill({json:{...state,warroom:[]}});heldState=null;await (await olderStateResponse).finished();
  await page.waitForFunction(()=>!document.getElementById('refresh').disabled);
  assert.equal(await page.locator('.council-verdict').innerText(),'WAIT','An older state snapshot must not erase the newer council result');
  checks.push('A delayed state poll cannot overwrite the newer council response');

  await go('command');await refresh();
  const icons=await page.evaluate(()=>({navigation:[...document.querySelectorAll('.sidebar .nav')].every(button=>button.querySelector('svg path,svg circle')),inline:document.querySelectorAll('svg.inline-glyph').length,broken:[...document.querySelectorAll('img')].filter(img=>img.complete&&!img.naturalWidth).map(img=>img.getAttribute('src'))}));
  assert.equal(icons.navigation,true);assert.ok(icons.inline>=4);assert.deepEqual(icons.broken,[]);
  await page.locator('.nav[data-page=markets]').focus();await page.keyboard.press('Enter');assert.equal(await page.locator('#page-markets').isVisible(),true);
  assert.equal(await page.locator('[data-top-page=markets]').getAttribute('aria-current'),'page');
  checks.push('Navigation and action arrows use actual SVG icons; keyboard navigation synchronizes the visible page and quick-navigation state');

  if(responsive){
   for(const width of [320,390,768,1440]){
    await page.setViewportSize({width,height:900});
    for(const name of ['command','agents','markets','accounts','strategy','performance','research','security','signals']){
     await go(name);await page.waitForTimeout(70);
     const layout=await page.evaluate(()=>({viewport:innerWidth,document:document.documentElement.scrollWidth,body:document.body.scrollWidth,main:document.getElementById('main').getBoundingClientRect().right}));
     assert.ok(layout.document<=width+1&&layout.body<=width+1&&layout.main<=width+1,`${name} overflows at ${width}: ${JSON.stringify(layout)}`);
     if(width<=390){const small=await page.locator('.page.active input:not([type=checkbox]):not([type=radio]),.page.active select,.page.active textarea').evaluateAll(elements=>elements.filter(element=>element.getBoundingClientRect().height>0&&parseFloat(getComputedStyle(element).fontSize)<16).map(element=>({id:element.id,size:getComputedStyle(element).fontSize})));assert.deepEqual(small,[],`Focus text below iPhone zoom threshold on ${name}`);}
    }
   }
   for(const width of [320,390]){await page.setViewportSize({width,height:844});await go('command');const rail=await page.locator('.sidebar').boundingBox();assert.ok(rail.height<=70,'Mobile navigation must remain a compact single-row rail');assert.equal(await page.locator('#logout').isVisible(),true);await page.locator('#logout').focus();assert.equal(await page.locator('#logout').evaluate(e=>e===document.activeElement),true);}
   await page.setViewportSize({width:390,height:844});await go('agents');await page.locator('#warroom-message').focus();
   assert.equal(await page.locator('#warroom-message').evaluate(e=>e===document.activeElement),true);
   assert.equal(await page.evaluate(()=>Math.round(visualViewport.scale*100)/100),1);
   checks.push('All nine pages fit 320 / 390 / 768 / 1440px without document overflow; visible phone inputs use at least 16px and the composer remains focusable; compact phone navigation keeps Lock accessible');
  }
  if(logout){
   await go('command');await refresh();assert.equal(await page.locator('#activity-total').innerText(),'1 recorded events');
   await page.locator('#logout').click();await page.locator('#auth-dialog').waitFor({state:'visible'});
   assert.equal(await page.locator('#activity-total').innerText(),'Authenticate to view');
   assert.equal(await page.locator('#activity-chart rect').count(),0);
   assert.equal(await page.locator('#cinematic-council-presence button').count(),0);
   assert.equal(await page.locator('.council-decision-card').count(),0);
   assert.equal(await page.evaluate(()=>sessionStorage.getItem('vt_session')),null);
   assert.equal((await page.locator('body').innerText()).includes(marker),false);
   checks.push('Actual logout removes activity bars, agent presence, private verdict/evidence and session credential');
  }
 }finally{
  for(const route of [heldWarroom,heldState])if(route)await route.abort().catch(()=>{});
  await page.unroute('**/api/final/state',stateRoute);await page.unroute('**/api/final/warroom',warroomRoute);await page.unroute('**/api/final/council/decisions/'+runId,detailRoute);
  if(originalViewport&&responsive)await page.setViewportSize(originalViewport);
  if(!logout){await page.evaluate(({agent,search})=>{document.querySelector('#const-stage .node[data-agent="'+agent+'"]')?.click();document.getElementById('warroom-search').value=search;},{agent:originalSelection,search:originalSearch});await go(originalPage||'command');await refresh();}
 }
 return checks;
}

async function main(){
 const {chromium}=require('playwright-core'),crypto=require('node:crypto');
 const browser=await chromium.launch({executablePath:process.env.VT_CHROMIUM||'/usr/bin/chromium',headless:true,args:process.platform==='linux'?['--no-sandbox','--disable-dev-shm-usage']:[]});
 const errors=[],consoleErrors=[],page=await browser.newPage({viewport:{width:1440,height:1000}});page.setDefaultTimeout(15000);
 page.on('pageerror',error=>errors.push(error.message));page.on('console',message=>{if(message.type()==='error')consoleErrors.push({message:message.text(),location:message.location()});});
 try{
  const url=process.env.VT_CINEMATIC_URL;if(!url)throw new Error('Run tests/e2e_cinematic.py to create a disposable isolated backend');
  await page.goto(url);await page.locator('#auth-password').fill('Cinematic-fixture-'+crypto.randomUUID());await page.locator('#auth-submit').click();await page.locator('#auth-dialog').waitFor({state:'hidden'});
  // Exercise the same chart/market fixture sequence as the installed Electron
  // window, then verify responsive presentation and actual session lock.
  await page.locator('.nav[data-page=markets]').click();
  const checks=[
   ...await require('./market-clock-fixture.cjs').marketClockFixture(page),
   ...await require('./chart-fixture.cjs').chartFixture(page),
   ...await require('./chart-workstation-fixture.cjs').chartWorkstationFixture(page),
   ...await require('./signal-chart-fixture.cjs').signalChartFixture(page),
   ...await require('./market-loading-fixture.cjs').marketLoadingFixture(page),
   ...await require('./workspace-performance-fixture.cjs').workspacePerformanceFixture(page),
   ...await require('./signals-fixture.cjs').signalsFixture(page),
   ...await require('./strategy-workspace-fixture.cjs').strategyWorkspaceFixture(page),
   ...await require('./live-controls-fixture.cjs').liveControlsFixture(page),
  ];
  // These eight responses deliberately exercise rejection/recovery paths. Check
  // their exact URLs and statuses; never suppress arbitrary browser errors.
  const expectedRejections=[
   '/api/final/accounts/connect 400',
   '/api/final/markets/stocks/quote?symbol=%23Intel&timeframe=5m 503',
   '/api/final/markets/stocks/chart-candles?symbol=%23Intel&timeframe=5m 503',
   '/api/final/settings/mt5-time 422',
   '/api/final/markets/stocks/quote?symbol=VT_DELIVERY_FALLBACK&timeframe=5m 503',
   '/api/final/markets/stocks/chart-candles?symbol=VT_DELIVERY_HISTORY_ERROR&timeframe=5m 503',
   '/api/final/signals/state?limit=25&offset=0 503',
   '/api/final/live/start 409',
  ].sort();
  const actualRejections=consoleErrors.map(error=>{
   const status=/^Failed to load resource: the server responded with a status of (\d{3}) \([^)]+\)$/.exec(error.message);
   assert.ok(status,'Unexpected browser error: '+error.message);
   const resource=new URL(error.location.url);assert.equal(resource.origin,new URL(url).origin);
   return resource.pathname+resource.search+' '+status[1];
  }).sort();
  assert.deepEqual(actualRejections,expectedRejections);consoleErrors.length=0;
  checks.push(...await cinematicFixture(page,{responsive:true,logout:true}));
  assert.deepEqual(errors,[]);assert.deepEqual(consoleErrors,[]);
  console.log(JSON.stringify({passed:checks.length,checks,page_errors:errors,console_errors:consoleErrors,expected_fixture_http_rejections:actualRejections,evidence:'Actual Chromium and isolated FastAPI; intercepted engineering journal and council records, no external provider or transaction evidence'},null,2));
 }finally{await browser.close();}
}
module.exports={cinematicFixture};if(require.main===module)main().catch(error=>{console.error(error.stack);process.exitCode=1;});
