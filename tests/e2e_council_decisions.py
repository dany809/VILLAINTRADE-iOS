"""Real UI + isolated authenticated backend. Synthetic council, never live advice."""
import asyncio,json,os,subprocess,sys,tempfile,time,urllib.request,uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
ARTIFACT_DIR=Path(os.getenv('VT_BROWSER_ARTIFACT_DIR',str(ROOT/'docs')))
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'tests'))
PORT=18864;URL=f'http://127.0.0.1:{PORT}'

async def seed(data):
 from vtcore.council import Council
 from vtcore.store import Store
 from test_council_intelligence import context,model_reply
 statements={
  'Alpha':('WAIT','The fixture shows a tight spread, but no verified executable depth.', 'Delta','Does the intended size fit verified depth?'),
  'Bravo':('WAIT','The setup is marked qualified; the entry still needs a fresh confirmation.',None,None),
  'Charlie':('WAIT','No out-of-sample edge is established in this synthetic snapshot.',None,None),
  'Delta':('WAIT','Sizing approval is missing. I cannot infer liquidity from the spread.',None,None),
  'Echo':('WAIT','A qualified pattern is not evidence of profitability. The missing checks matter.',None,None),
  'Foxtrot':('WAIT','Wait for usable depth, documented sizing, and stronger research evidence.',None,None)}
 class FixtureModel:
  config={'provider':'offline-synthetic','model':'acceptance-only'}
  async def infer(self,role,ctx,*,budget=None):
   if budget:budget.claim(100)
   result=model_reply(ctx,'WAIT');who=ctx['agent'];stance,summary,target,question=statements[who]
   if ctx['phase']=='synthesis':result.update(reason='The entry thesis is interesting, but liquidity and position sizing are not verified.',strongest_support='The synthetic strategy snapshot contains a qualified entry pattern.',counterargument='There is no executable depth or established out-of-sample edge.',changes_needed=['Obtain a fresh depth observation and verify the intended size.','Validate the research claim rather than infer it from unanimous opinion.'])
   elif ctx['phase']=='question':result.update(answer='I check downside and position size. A tight spread alone does not prove that this trade is liquid.')
   else:
    result['summary']=summary
    result['strongest_support']='A supplied fixture observation was checked.'
    if ctx['phase']=='initial' and target:result['questions']=[{'to':target,'kind':'evidence_request','content':question,'material':True,'evidence_refs':[]}]
    for reply in result['responses']:reply.update(answer='Executable depth was not supplied. The sizing question remains unresolved.',disposition='unresolved',evidence_refs=[])
   return result
 now=time.time()
 store=Store(Path(data)/'villaintrade.sqlite')
 quote={'symbol':'INTC','bid':30,'ask':30.02,'price':30.01,'source':'SYNTHETIC_ACCEPTANCE_FIXTURE','timestamp':now,'timestamp_verified':True}
 ctx=context(quote=quote,health={'audit_integrity':True},historical_research={'edge_established':False,'source':'SYNTHETIC_ACCEPTANCE_FIXTURE'},recommendation_checks={'risk_passed':False},user_question='Analyze INTC — SYNTHETIC ACCEPTANCE FIXTURE, NOT LIVE ANALYSIS')
 store.event('user_message',{'message':ctx['user_question'],'timestamp':now})
 result=await Council(store,FixtureModel()).run(ctx)
 # WAIT is completed research; test drawer while snapshot is still new.
 return result


def run():
 from playwright.sync_api import sync_playwright,expect
 checks=[];errors=[];requests=[]
 with tempfile.TemporaryDirectory(prefix='vt-decision-browser-') as tmp:
  log=open(Path(tmp)/'backend.log','w')
  proc=subprocess.Popen([sys.executable,'-m','uvicorn','final_app:app','--host','127.0.0.1','--port',str(PORT),'--log-level','warning'],cwd=ROOT,env={**os.environ,'VT_DATA_DIR':tmp,'VT_PORT':str(PORT),'VT_ENABLE_LIVE_EXECUTION':'false','VT_AI_PROVIDER':'groq','VT_AI_API_KEY':'','GROQ_API_KEY':'','VT_AI_MODEL':''},stdout=log,stderr=log)
  try:
   for _ in range(150):
    try:urllib.request.urlopen(URL+'/api/final/health',timeout=.5).close();break
    except Exception:time.sleep(.1)
   else:raise RuntimeError('Isolated backend did not start')
   with sync_playwright() as p:
    browser=p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
    page=browser.new_page(viewport={'width':1600,'height':1040},device_scale_factor=1)
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.on('request',lambda req:requests.append([req.method,req.url]))
    if os.getenv('VT_BROWSER_DOM_FIXTURE')=='1':
     from urllib.error import HTTPError
     from bs4 import BeautifulSoup
     def bridge(path,options):
      req=urllib.request.Request(URL+path,data=(options.get('body') or '').encode() if options.get('body') is not None else None,headers=options.get('headers') or {},method=options.get('method','GET'))
      requests.append([req.method,URL+path])
      try:
       with urllib.request.urlopen(req,timeout=20) as response:return {'status':response.status,'body':response.read().decode(),'headers':dict(response.headers)}
      except HTTPError as error:return {'status':error.code,'body':error.read().decode(),'headers':dict(error.headers)}
     page.expose_function('__fixtureBridge',bridge)
     page.evaluate("""()=>{for(const k of ['sessionStorage','localStorage']){const m=new Map();Object.defineProperty(window,k,{value:{getItem:k=>m.get(k)||null,setItem:(k,v)=>m.set(k,String(v)),removeItem:k=>m.delete(k),clear:()=>m.clear()}})};window.fetch=async(path,options={})=>{const r=await window.__fixtureBridge(String(path),options);return new Response(r.body,{status:r.status,headers:r.headers})};window.WebSocket=class{constructor(){this.readyState=3;}close(){}addEventListener(){}};}""")
     html=BeautifulSoup((ROOT/'public/final.html').read_text(),'html.parser')
     scripts=[e.get('src') for e in html.find_all('script') if e.get('src')]
     for e in html.find_all('script'):e.decompose()
     styles=[e.get('href') for e in html.find_all('link',rel='stylesheet')]
     for e in html.find_all('link'):e.decompose()
     page.set_content(str(html))
     for asset in styles:page.add_style_tag(path=str(ROOT/'public'/asset.lstrip('/')))
     for asset in scripts:page.add_script_tag(path=str(ROOT/'public'/asset.lstrip('/')))
    else:page.goto(URL)
    page.locator('#auth-password').fill('Browser-fixture-'+uuid.uuid4().hex);page.locator('#auth-submit').click();expect(page.locator('#auth-dialog')).not_to_be_visible(timeout=15000)
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=1) as pool:result=pool.submit(lambda:asyncio.run(seed(tmp))).result(timeout=20)
    rid=result['run_id']
    page.locator('.nav[data-page=agents]').click();expect(page.locator('#page-agents')).to_be_visible()
    assert page.locator('.nav[data-page=warroom]').count()==0 and page.locator('#const-stage .node').count()==6
    page.wait_for_function('() => window.VT_V11_AGENTS && window.VT_V11_AGENTS.ready()')
    checks.append('Original six V11 worlds and one unified Agents navigation preserved')
    page.locator('#warroom-refresh').click()
    card=page.locator('.council-decision-card[data-run-id="'+rid+'"]')
    expect(card).to_be_visible(timeout=15000);expect(card.locator('.council-verdict')).to_have_text('WAIT')
    assert card.locator('.council-why').is_hidden() and card.locator('.council-private-message').count()==0
    assert page.locator('.council-decision-card').count()==1
    checks.append('One compact WAIT card; full evidence and discussion hidden by default')
    page.evaluate("document.querySelector('.council-heading p').textContent='SYNTHETIC ACCEPTANCE FIXTURE · NOT LIVE ANALYSIS';document.getElementById('toast').hidden=true;")
    page.screenshot(path=str(ARTIFACT_DIR/'VILLAINTRADE-Council-Decision-Preview.png'),full_page=True)
    card.locator('.council-why-button').click();expect(card.locator('.council-positions')).to_be_visible()
    assert card.locator('.council-position').count()==6
    checks.append('Why performs authenticated detail retrieval and shows six specialist positions')
    details=card.locator('details').filter(has=page.locator('summary',has_text='Recorded specialist discussion'))
    details.locator('summary').click();expect(details).to_contain_text('Alpha → Delta');expect(details).to_contain_text('Executable depth was not supplied')
    assert details.locator('[data-message-ref]').count()>=9
    checks.append('Drawer exposes actual persisted targeted question, response, revision and references')
    page.locator('#warroom-refresh').click();expect(card.locator('.council-why')).to_be_visible()
    checks.append('Periodic journal refresh preserves the open explanation instead of collapsing it')
    page.evaluate("document.getElementById('warroom-feed').scrollTop=0;document.getElementById('toast').hidden=true;")
    page.screenshot(path=str(ARTIFACT_DIR/'VILLAINTRADE-Council-Why-Preview.png'),full_page=True)
    for w,h in [(1920,1080),(1440,1000),(1024,900),(390,844)]:
     page.set_viewport_size({'width':w,'height':h});page.wait_for_timeout(80)
     assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),f'Overflow at {w}'
    checks.append('No document horizontal overflow at 1920,1440,1024,390 pixels')
    page.set_viewport_size({'width':1600,'height':1040})
    # Render adversarial text through the exact production renderer, not HTML.
    page.evaluate("""()=>{const r={run_id:'xss-fixture',asset:{symbol:'<img src=x onerror=window.__unsafe=1>',market:'test'},mode:'question',status:'complete',answer:'<img src=x onerror=window.__unsafe=1>',created_at:Date.now()/1000,valid_until:Date.now()/1000+300};const c=VT_COUNCIL_UI.render(r,{});document.getElementById('warroom-feed').append(c)}""")
    assert page.evaluate('window.__unsafe===undefined')
    checks.append('Untrusted model/asset text is rendered as text, not executable HTML')
    page.evaluate("""()=>{const r={run_id:'expiry-fixture',asset:{symbol:'SYNTHETIC EXPIRY FIXTURE',market:'test'},mode:'analysis',verdict:'BUY',status:'complete',created_at:Date.now()/1000,valid_until:Date.now()/1000+.2};document.getElementById('warroom-feed').append(VT_COUNCIL_UI.render(r,{}))}""")
    expect(page.locator('[data-run-id=expiry-fixture] .council-verdict')).to_have_text('STALE',timeout=3000)
    checks.append('A verdict expires locally even without another backend refresh')
    assert not any(method!='GET' and any(x in url for x in ['/proposals/','/paper/positions/','/execute']) for method,url in requests)
    checks.append('Opening explanations performs no authorization, proposal or order request')
    # Authentication enforced by the real backend.
    try:urllib.request.urlopen(URL+'/api/final/council/decisions/'+rid,timeout=4);raise AssertionError('Unauthenticated trace exposed')
    except urllib.error.HTTPError as e:assert e.code==401
    checks.append('Decision details reject unauthenticated access')
    page.locator('#logout').click();expect(page.locator('#auth-dialog')).to_be_visible()
    assert page.locator('#warroom-feed .council-decision-card').count()==0
    checks.append('Lock clears private decisions and cached drawer DOM')
    assert not errors,errors
    report={'platform':sys.platform,'dom_bridge_fixture':os.getenv('VT_BROWSER_DOM_FIXTURE')=='1','synthetic_model_and_data':True,'checks':checks,'browser_errors':errors}
    (ROOT/'docs/COUNCIL_DECISION_BROWSER_ACCEPTANCE.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2));browser.close()
  finally:proc.terminate();proc.wait(timeout=10);log.close()

if __name__=='__main__':run()
