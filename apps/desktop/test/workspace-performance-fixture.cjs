/* Real authenticated production UI with bounded synthetic display fixtures.
   No provider, research database or financial operation is performed. */
'use strict';
const assert=require('node:assert/strict');

async function workspacePerformanceFixture(page,{logout=false}={}){
 const checks=[],routes=[],held=[],comparisonPages=new Set();
 const originalPage=await page.locator('.nav.active').getAttribute('data-page');
 const originalSearch=await page.locator('#warroom-search').inputValue();
 await page.evaluate(()=>{window.__workspaceOriginalComparison=[...document.getElementById('research-comparison').childNodes].map(node=>node.cloneNode(true));});
 const snapshot=await page.evaluate(async()=>{const response=await fetch('/api/final/state',{headers:{Authorization:'Bearer '+sessionStorage.getItem('vt_session')}});if(!response.ok)throw Error('Fixture requires an authenticated isolated backend');return response.json();});
 const fixture=structuredClone(snapshot),prefix='VT_WORKSPACE_FIXTURE',now=Math.floor(Date.now()/1000);
 fixture.account={source:prefix,account_id:prefix,currency:'USD',equity:120,balance:120,available_margin:100,margin_used:20,timestamp:now,stale:false};
 fixture.connection={provider:'ENGINEERING_FIXTURE',health:'fixture'};
 fixture.proposals=[{id:prefix+'_PROPOSAL',state:'pending',created:now,order:{symbol:prefix,side:'buy',units:1,entry:100,stop_loss:99,take_profit:102}}];
 fixture.executions=Array.from({length:1000},(_,i)=>({id:prefix+'_'+i,created:now-i,state:'filled',order:{symbol:prefix,side:'buy'},result:{broker_order_id:prefix+'ORDER'+i,message:'Synthetic display fixture '+i+'; not an execution'}}));
 fixture.warroom=[{kind:'user_message',timestamp:now,payload:{message:prefix+' recorded UI fixture message'}}];
 const research={available:true,phase:'ISOLATED_FIXTURE',heartbeat_age_seconds:1,collector_running_verified:false,metadata:{start_utc:'2026-01-01T00:00:00Z',end_utc:'2026-01-31T00:00:00Z',observations:1,candidates:1000},gaps:[],assessments:[],theses:Array.from({length:1000},(_,i)=>({mint:prefix+'_MINT_'+i,scored_utc:'2026-01-02T00:00:00Z',stance:'UNAVAILABLE',score:i,detail:{classification:'ENGINEERING FIXTURE',thesis:'Synthetic UI data, not a market thesis',strengths:[],concerns:[],unknowns:['No provider evidence']}}))};
 const add=async(pattern,handler)=>{routes.push([pattern,handler]);await page.route(pattern,handler);};
 await add('**/api/final/state',route=>route.fulfill({json:fixture}));
 await add('**/api/final/warroom',route=>route.fulfill({json:{messages:fixture.warroom}}));
 await add('**/api/final/research30/state',route=>route.fulfill({json:research}));
 const refresh=async()=>{await page.evaluate(()=>document.getElementById('refresh').click());await page.waitForFunction(()=>!document.getElementById('refresh').disabled);};
 const researchRefresh=async()=>{await page.evaluate(()=>document.getElementById('research-refresh').click());await page.waitForFunction(()=>!document.getElementById('research-refresh').disabled);};
 const councilRefresh=async()=>{await page.evaluate(()=>document.getElementById('warroom-refresh').click());await page.waitForFunction(()=>!document.getElementById('warroom-refresh').disabled);};
 try{
  await refresh();await page.locator('.nav[data-page=accounts]').click();
  const reject=page.locator('#proposals button').filter({hasText:'Reject'});await reject.focus();
  await page.evaluate(()=>{window.__workspaceRefs={proposal:document.activeElement,history:document.querySelector('#execution-history tbody tr'),agents:document.querySelector('#agent-details .agent-card'),metric:document.getElementById('metric-agents').firstChild,account:document.querySelector('#account-detail .account-list')};});
  await refresh();
  assert.deepEqual(await page.evaluate(()=>({focus:document.activeElement===window.__workspaceRefs.proposal,proposal:window.__workspaceRefs.proposal.isConnected,history:window.__workspaceRefs.history===document.querySelector('#execution-history tbody tr'),agents:window.__workspaceRefs.agents===document.querySelector('#agent-details .agent-card'),metric:window.__workspaceRefs.metric===document.getElementById('metric-agents').firstChild})),{focus:true,proposal:true,history:true,agents:true,metric:true});
  assert.equal(await page.locator('#execution-history tbody tr').count(),50);
  checks.push('Identical workspace refresh preserves focused controls, six-agent cards and unchanged visible execution-history rows');

  fixture.account.equity=121;fixture.account.timestamp=now+1;fixture.health.last_cycle=now+1;
  await refresh();assert.match(await page.locator('#metric-equity').innerText(),/121/);assert.match(await page.locator('#footer-status').innerText(),/Last analysis/);
  assert.equal(await page.evaluate(()=>window.__workspaceRefs.account===document.querySelector('#account-detail .account-list')),false);
  assert.equal(await page.evaluate(()=>window.__workspaceRefs.history===document.querySelector('#execution-history tbody tr')),true);
  assert.equal(await page.evaluate(()=>document.activeElement===window.__workspaceRefs.proposal),true);
  checks.push('Changed account equity and timestamps update immediately without rebuilding unrelated history or proposals');

  await page.locator('.nav[data-page=performance]').click();
  await page.evaluate(()=>{const wrap=document.querySelector('#execution-history .table-wrap');wrap.style.maxHeight='180px';wrap.style.overflow='auto';wrap.scrollTop=300;window.__workspaceRefs.scroll=wrap.scrollTop;const cell=wrap.querySelector('tbody tr td:nth-child(2)'),range=document.createRange();range.selectNodeContents(cell);const selection=getSelection();selection.removeAllRanges();selection.addRange(range);window.__workspaceRefs.selected=selection.toString();});
  await refresh();assert.equal(await page.evaluate(()=>getSelection().toString()),prefix);
  assert.equal(await page.locator('#execution-history .table-wrap').evaluate(e=>e.scrollTop),await page.evaluate(()=>window.__workspaceRefs.scroll));
  checks.push('Unchanged table refresh preserves reading position and selected text');

  const journalPage=page.getByLabel('Execution history page',{exact:true});
  assert.equal(await journalPage.locator('option').count(),20);assert.match(await page.locator('#execution-history-page-summary').innerText(),/1–50 of 1000/);
  await journalPage.selectOption('19');assert.equal(await page.locator('#execution-history tbody tr').count(),50);assert.match(await page.locator('#execution-history tbody tr').last().innerText(),/fixture 999;/);assert.match(await page.locator('#execution-history-page-summary').innerText(),/951–1000 of 1000/);assert.equal(await page.getByLabel('Next Execution history page',{exact:true}).isDisabled(),true);
  await journalPage.focus();await page.evaluate(()=>{window.__workspaceRefs.lastPage=document.querySelector('#execution-history tbody tr');});fixture.account.timestamp++;await refresh();assert.equal(await journalPage.inputValue(),'19');assert.equal(await page.evaluate(()=>document.activeElement===document.querySelector('#execution-history-pager select')&&window.__workspaceRefs.lastPage===document.querySelector('#execution-history tbody tr')),true);
  const fullHistory=fixture.executions;fixture.executions=fullHistory.slice(0,60);await refresh();assert.equal(await journalPage.inputValue(),'1');assert.equal(await page.locator('#execution-history tbody tr').count(),10);assert.match(await page.locator('#execution-history-page-summary').innerText(),/51–60 of 60/);
  fixture.executions=fullHistory;await refresh();await journalPage.selectOption('0');assert.equal(await page.getByLabel('Previous Execution history page',{exact:true}).isDisabled(),true);
  checks.push('Broker execution history pagination keeps all 1000 fixture records reachable, retains the selected page across polls and clamps shortened results');

  fixture.executions[0].result.message='42.00 synthetic engineering result';fixture.account.stale=true;
  await refresh();assert.match(await page.locator('#execution-history tbody tr').first().innerText(),/42\.00/);assert.equal(await page.locator('#metric-equity').innerText(),'—');
  assert.equal(await page.evaluate(()=>window.__workspaceRefs.history===document.querySelector('#execution-history tbody tr')),false);
  await page.evaluate(()=>{document.getElementById('execution-history').replaceChildren();document.getElementById('agent-details').replaceChildren();});
  await refresh();assert.equal(await page.locator('#execution-history tbody tr').count(),50);assert.equal(await page.locator('#agent-details .agent-card').count(),6);
  checks.push('Changed records and stale-account status render correctly; externally cleared sections rebuild despite identical payloads');

  let rejectRequests=0;
  await add('**/api/final/proposals/'+prefix+'_PROPOSAL/reject',route=>{assert.equal(route.request().method(),'POST');rejectRequests++;held.push(route);});
  await page.locator('.nav[data-page=accounts]').click();
  const requested=page.waitForRequest(r=>r.url().endsWith('/proposals/'+prefix+'_PROPOSAL/reject'));
  await page.locator('#proposals button').filter({hasText:'Reject'}).click();await requested;
  await refresh();assert.equal(await page.locator('#proposals button').filter({hasText:'Reject'}).isDisabled(),true);
  await page.evaluate(()=>[...document.querySelectorAll('#proposals button')].find(b=>b.textContent==='Reject').click());assert.equal(rejectRequests,1);
  fixture.proposals[0].state='rejected';await held.pop().fulfill({json:{rejected:true,fixture_only:true}});
  await page.waitForFunction(()=>document.querySelector('#proposals h4').textContent.includes('rejected'));
  assert.equal(await page.locator('#proposals button').filter({hasText:'Reject'}).isDisabled(),true);
  checks.push('A pending proposal action stays disabled across polling; one explicit fixture request updates the changed proposal');

  await page.locator('.nav[data-page=agents]').click();await councilRefresh();await page.waitForFunction(()=>document.getElementById('warroom-feed').textContent.includes('VT_WORKSPACE_FIXTURE'));
  await page.evaluate(()=>{window.__workspaceRefs.message=document.querySelector('#warroom-feed .vt-council-entry');});
  await refresh();assert.equal(await page.evaluate(()=>window.__workspaceRefs.message===document.querySelector('#warroom-feed .vt-council-entry')),true);
  fixture.warroom.push({kind:'user_message',timestamp:now+1,payload:{message:prefix+' NEW MESSAGE'}});await refresh();assert.match(await page.locator('#warroom-feed').innerText(),/NEW MESSAGE/);
  checks.push('Unchanged council messages retain their DOM while new journal messages still appear');
  fixture.warroom.push({kind:'council_result',timestamp:now,payload:{run_id:prefix+'_COUNCIL',mode:'analysis',asset:{market:'forex',symbol:prefix},status:'complete',verdict:'WAIT',created_at:now,valid_until:now+3600,freshness:'verified',scope:'research',reason:'Synthetic display fixture; no model generated analysis',agents:[]}});
  for(let i=0;i<40;i++)fixture.warroom.push({kind:'council_result',timestamp:now,payload:{run_id:prefix+'_UNAVAILABLE_'+i,mode:'analysis',asset:{market:'forex',symbol:prefix},status:'incomplete',verdict:'UNAVAILABLE',created_at:now,valid_until:now+3600,freshness:'unavailable',scope:'research',reason:'Synthetic unavailable display fixture; no model response',agents:[]}});
  await refresh();assert.equal(await page.locator('.council-decision-card').count(),41);
  const why=page.locator('[data-run-id="'+prefix+'_COUNCIL"] .council-why-button');await why.focus();
  await page.evaluate(()=>{window.__workspaceRefs.council=document.querySelector('.council-decision-card');window.__workspaceRefs.dateNow=Date.now;Date.now=()=>window.__workspaceRefs.dateNow()+7200000;});
  try{await page.waitForFunction(()=>document.querySelector('.council-verdict')?.textContent==='STALE');await refresh();assert.equal(await page.evaluate(()=>window.__workspaceRefs.council===document.querySelector('.council-decision-card')&&document.activeElement===document.querySelector('.council-why-button')),true);}finally{await page.evaluate(()=>{Date.now=window.__workspaceRefs.dateNow;delete window.__workspaceRefs.dateNow;});}
  checks.push('Retained council decisions still expire to STALE on the independent clock without losing focused explanations');


  await page.locator('.nav[data-page=research]').click();await page.locator('#research-theses input[type=checkbox]').first().waitFor({state:'visible'});
  const comparison=page.getByLabel('Compare '+prefix+'_MINT_0',{exact:true});await comparison.check();comparisonPages.add('0');await comparison.focus();
  await page.evaluate(()=>{window.__workspaceRefs.research=document.activeElement;});research.heartbeat_age_seconds=2;
  await researchRefresh();assert.equal(await page.evaluate(()=>document.activeElement===window.__workspaceRefs.research),true);assert.equal(await comparison.isChecked(),true);assert.match(await page.locator('#research-health').innerText(),/Heartbeat age seconds: 2/);
  research.theses[0].detail.thesis='Updated synthetic thesis evidence';await researchRefresh();assert.match(await page.locator('#research-theses').innerText(),/Updated synthetic thesis evidence/);assert.equal(await comparison.isChecked(),true);
  checks.push('Research refresh preserves comparison selection and focus while heartbeat and changed thesis evidence stay current');
  const researchPage=page.getByLabel('Research theses page',{exact:true});assert.equal(await researchPage.locator('option').count(),20);assert.equal(await page.locator('#research-theses article').count(),50);
  await researchPage.selectOption('19');assert.match(await page.locator('#research-theses-page-summary').innerText(),/951–1000 of 1000/);const lastComparison=page.getByLabel('Compare '+prefix+'_MINT_999',{exact:true});await lastComparison.check();comparisonPages.add('19');await lastComparison.focus();
  await researchRefresh();assert.equal(await researchPage.inputValue(),'19');assert.equal(await lastComparison.isChecked(),true);assert.equal(await lastComparison.evaluate(e=>e===document.activeElement),true);
  await page.locator('#research-compare').click();assert.equal(await page.locator('#research-comparison tbody tr').count(),2);assert.match(await page.locator('#research-comparison').innerText(),new RegExp(prefix+'_MINT_0'));assert.match(await page.locator('#research-comparison').innerText(),new RegExp(prefix+'_MINT_999'));
  await lastComparison.uncheck();comparisonPages.delete('19');await researchPage.selectOption('0');assert.equal(await comparison.isChecked(),true);await comparison.uncheck();comparisonPages.delete('0');
  checks.push('Research pagination bounds 1000 theses to 50 visible cards while preserving cross-page comparison and current-page focus');

  if(logout){await page.locator('#logout').click();await page.locator('#auth-dialog').waitFor({state:'visible'});assert.equal(await page.evaluate(()=>sessionStorage.getItem('vt_session')),null);assert.equal(await page.locator('#execution-history tbody tr').count(),0);assert.equal(await page.locator('#research-theses input').count(),0);assert.equal(await page.locator('#research-theses-pager').innerText(),'');assert.equal(await page.locator('#execution-history-pager').isVisible(),false);assert.equal(await page.locator('#proposals').innerText().then(text=>text.includes(prefix)),false);assert.equal(await page.locator('#account-detail').innerText().then(text=>text.includes(prefix)),false);checks.push('Logout clears cached private tables, research controls, proposals and account information');}
  return checks;
 }finally{
  await page.evaluate(pages=>{if(window.__workspaceRefs?.dateNow)Date.now=window.__workspaceRefs.dateNow;const select=document.querySelector('#research-theses-pager select');if(select)for(const page of pages){select.value=page;select.dispatchEvent(new Event('change'));document.querySelectorAll('#research-theses input[type=checkbox]').forEach(input=>{if(input.getAttribute('aria-label')?.includes('VT_WORKSPACE_FIXTURE')){input.checked=false;input.dispatchEvent(new Event('change'));}});}},[...comparisonPages]);
  for(const route of held)await route.abort().catch(()=>{});
  for(const [pattern,handler]of routes)await page.unroute(pattern,handler);
  await page.evaluate(({prefix,search,logout})=>{document.querySelectorAll('#research-theses input[type=checkbox]').forEach(input=>{if(input.getAttribute('aria-label')?.includes(prefix)){input.checked=false;input.dispatchEvent(new Event('change'));}});document.getElementById('warroom-search').value=search;if(!logout)document.getElementById('research-comparison').replaceChildren(...window.__workspaceOriginalComparison);delete window.__workspaceOriginalComparison;delete window.__workspaceRefs;},{prefix,search:originalSearch,logout});
  if(!logout){await refresh();await councilRefresh();await researchRefresh();await page.locator('.nav[data-page='+originalPage+']').click();}
 }
}
module.exports={workspacePerformanceFixture};

if(require.main===module)(async()=>{
 const{chromium}=require('playwright-core'),{spawn}=require('node:child_process'),fs=require('node:fs'),os=require('node:os'),path=require('node:path'),net=require('node:net'),crypto=require('node:crypto');
 const root=path.resolve(__dirname,'../../..'),tmp=fs.mkdtempSync(path.join(os.tmpdir(),'vt-workspace-fixture-'));
 const socket=net.createServer();await new Promise(resolve=>socket.listen(0,'127.0.0.1',resolve));const port=socket.address().port;await new Promise(resolve=>socket.close(resolve));
 const backend=spawn(process.env.VT_PYTHON||'python',['-m','uvicorn','final_app:app','--host','127.0.0.1','--port',String(port),'--log-level','warning'],{cwd:root,stdio:'ignore',env:{...process.env,VT_DATA_DIR:tmp,VT_PORT:String(port),VT_ENABLE_LIVE_EXECUTION:'false',VT_AI_PROVIDER:'ollama',VT_AI_MODEL:'',VT_AI_API_KEY:'',GROQ_API_KEY:'',OPENAI_API_KEY:'',VT_RESEARCH30_DB_PATH:path.join(tmp,'missing-study.sqlite')}});
 let browser;
 try{
  const url='http://127.0.0.1:'+port;let ready=false;
  for(let i=0;i<100;i++){try{if((await fetch(url+'/api/final/health')).ok){ready=true;break;}}catch{}await new Promise(resolve=>setTimeout(resolve,100));}assert.ok(ready);
  browser=await chromium.launch({headless:true,...(process.env.VT_CHROMIUM?{executablePath:process.env.VT_CHROMIUM}:{}),args:process.platform==='linux'?['--no-sandbox']:[]});
  const page=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.goto(url);await page.locator('#auth-password').fill('FixtureOnly-'+crypto.randomUUID());await page.locator('#auth-submit').click();await page.locator('#auth-dialog').waitFor({state:'hidden'});
  const shared=await workspacePerformanceFixture(page);assert.equal(shared.length,10);assert.equal(await page.evaluate(()=>Boolean(sessionStorage.getItem('vt_session'))),true);assert.equal(await page.locator('#research-theses').innerText().then(text=>text.includes('VT_WORKSPACE_FIXTURE')),false);
  const checks=await workspacePerformanceFixture(page,{logout:true});assert.deepEqual(errors,[]);
  console.log(JSON.stringify({passed:true,checks,shared_cleanup_verified:true,page_errors:errors,source:'Actual FastAPI and Chromium with bounded display fixtures; no provider calls or financial transactions'},null,2));
 }finally{if(browser)await browser.close();backend.kill();await new Promise(resolve=>{if(backend.exitCode!==null)resolve();else backend.once('exit',resolve);});fs.rmSync(tmp,{recursive:true,force:true});}
})().catch(error=>{console.error(error);process.exitCode=1;});
