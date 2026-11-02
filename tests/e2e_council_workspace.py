"""Real Chromium + isolated backend; synthetic research messages explicitly labelled."""
import json,os,subprocess,sys,tempfile,time,urllib.request,uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
ARTIFACT_DIR=Path(os.getenv('VT_BROWSER_ARTIFACT_DIR',str(ROOT/'docs')))
PORT=18861;URL=f'http://127.0.0.1:{PORT}'

def run():
 from playwright.sync_api import sync_playwright,expect
 checks=[];errors=[]
 with tempfile.TemporaryDirectory(prefix='vt-council-browser-') as tmp:
  log=open(Path(tmp)/'backend.log','w')
  proc=subprocess.Popen([sys.executable,'-m','uvicorn','final_app:app','--host','127.0.0.1','--port',str(PORT),'--log-level','warning'],cwd=ROOT,env={**os.environ,'VT_DATA_DIR':tmp,'VT_PORT':str(PORT),'VT_ENABLE_LIVE_EXECUTION':'false','VT_AI_PROVIDER':'groq','VT_AI_API_KEY':'','GROQ_API_KEY':'','VT_AI_MODEL':''},stdout=log,stderr=log)
  try:
   for _ in range(150):
    try:urllib.request.urlopen(URL+'/api/final/health',timeout=.5).close();break
    except Exception:time.sleep(.1)
   else:raise RuntimeError('Isolated backend did not start')
   with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.getenv('VT_TEST_CHROMIUM','/usr/bin/chromium'),headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
    page=browser.new_page(viewport={'width':1600,'height':1040},device_scale_factor=1)
    page.on('pageerror',lambda e:errors.append(str(e)))
    if os.getenv('VT_BROWSER_DOM_FIXTURE')=='1':
     # Restricted container browser: exercise real DOM/scripts and backend through
     # an explicit bridge, with in-memory browser storage. Not native Electron.
     from urllib.error import HTTPError
     from bs4 import BeautifulSoup
     def bridge(path,options):
      req=urllib.request.Request(URL+path,data=(options.get('body') or '').encode() if options.get('body') is not None else None,headers=options.get('headers') or {},method=options.get('method','GET'))
      try:
       with urllib.request.urlopen(req,timeout=20) as response:return {'status':response.status,'body':response.read().decode(),'headers':dict(response.headers)}
      except HTTPError as error:return {'status':error.code,'body':error.read().decode(),'headers':dict(error.headers)}
     page.expose_function('__fixtureBridge',bridge)
     page.evaluate("""()=>{for(const k of ['sessionStorage','localStorage']){const m=new Map();Object.defineProperty(window,k,{value:{getItem:k=>m.get(k)||null,setItem:(k,v)=>m.set(k,String(v)),removeItem:k=>m.delete(k),clear:()=>m.clear()}})};window.fetch=async(path,options={})=>{if(window.__discussionFixture&&path==='/api/final/warroom')return new Response(JSON.stringify({messages:window.__discussionFixture}),{status:200,headers:{'Content-Type':'application/json'}});const r=await window.__fixtureBridge(String(path),options);return new Response(r.body,{status:r.status,headers:r.headers})};window.WebSocket=class{constructor(){this.readyState=3;}close(){}addEventListener(){}};}""")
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
    page.locator('.nav[data-page=agents]').click();expect(page.locator('#page-agents')).to_be_visible();expect(page.locator('#page-warroom')).to_be_visible()
    assert page.locator('.nav[data-page=warroom]').count()==0
    assert page.locator('#const-stage .node').count()==6
    page.wait_for_function('() => window.VT_V11_AGENTS && window.VT_V11_AGENTS.ready()')
    checks.append('One AI Agents navigation item opens original six V11 worlds and shared discussion together')
    page.locator('#const-stage .node[data-member=Delta]').click()
    expect(page.locator('#world-name')).to_have_text('Delta');expect(page.locator('#warroom-agent')).to_have_value('Delta')
    page.locator('#council-ask-selected').click();expect(page.locator('#warroom-message')).to_be_focused()
    page.locator('#warroom-agent').select_option('Alpha');expect(page.locator('#world-name')).to_have_text('Alpha')
    checks.append('Agent selection and recipient dropdown stay synchronized; Ask button focuses composer')
    page.locator('#motion').click();expect(page.locator('#motion')).to_have_attribute('aria-pressed','true')
    checks.append('Animation pause control retained')
    # Actual auth, endpoint and journal; provider is deliberately unconfigured.
    note='Engineering acceptance: explain your role. Do not authorize an order.'
    page.locator('#warroom-message').fill(note);page.locator('#warroom-message-form button[type=submit]').click()
    expect(page.locator('#warroom-feed')).to_contain_text(note,timeout=15000)
    actual=page.evaluate("async()=>{let r=await fetch('/api/final/warroom',{headers:{Authorization:'Bearer '+sessionStorage.getItem('vt_session')}});return r.json();}")
    assert any(e.get('payload',{}).get('message')==note for e in actual['messages'])
    checks.append('Real authenticated research message persists in the isolated journal')
    now=time.time()
    fixture=[{'kind':'user_message','timestamp':now-35,'payload':{'message':'What evidence do you need to analyze a token? [DEMO]'}},
       {'kind':'agent_message','timestamp':now-30,'payload':{'agent_id':1,'name':'Market Intelligence','role':'Market Intelligence','decision':'abstain','message_kind':'research_answer','research_only':True,'execution_authorized':False,'model_generated':True,'reason':'DEMO / NOT LIVE ANALYSIS\n\nI can research a token without approving a trade. I first verify the mint, then examine sourced pool liquidity, volume and completed candles.\n\nMissing holder or sellability checks must stay explicitly unavailable. A market observation is not an executable quote.','evidence_keys':['user_question']}},
       {'kind':'agent_message','timestamp':now-25,'payload':{'agent_id':4,'name':'Risk Commander','role':'Risk Commander','decision':'abstain','message_kind':'research_answer','research_only':True,'execution_authorized':False,'model_generated':True,'reason':'DEMO / NOT LIVE ANALYSIS\n\nResearch and trade permission are separate. I report verified risks and unknowns rather than rejecting your question because monitoring has no setup.','evidence_keys':['user_question']}}]
    page.route('**/api/final/warroom',lambda r:r.fulfill(json={'messages':fixture}))
    page.evaluate('(data)=>window.__discussionFixture=data',fixture) if os.getenv('VT_BROWSER_DOM_FIXTURE')=='1' else None
    page.locator('#warroom-refresh').click();expect(page.locator('#warroom-feed')).to_contain_text('RESEARCH ANSWER')
    # XSS must be rendered as text, not HTML.
    fixture.append({'kind':'user_message','timestamp':now,'payload':{'message':'<img src=x onerror="window.__unsafe=1"> SECURITY TEST'}})
    page.evaluate('(data)=>window.__discussionFixture=data',fixture) if os.getenv('VT_BROWSER_DOM_FIXTURE')=='1' else None
    page.locator('#warroom-refresh').click();expect(page.locator('#warroom-feed')).to_contain_text('SECURITY TEST')
    assert page.evaluate('window.__unsafe===undefined')
    fixture.pop()
    page.evaluate('(data)=>window.__discussionFixture=data',fixture) if os.getenv('VT_BROWSER_DOM_FIXTURE')=='1' else None
    page.locator('#warroom-refresh').click()
    page.locator('#warroom-search').fill('Risk Commander');expect(page.locator('#warroom-feed')).not_to_contain_text('Market Intelligence')
    page.locator('#warroom-search').fill('');expect(page.locator('#warroom-feed')).to_contain_text('Market Intelligence')
    checks.append('Research answers are labelled separately, search restores history, untrusted text stays escaped')
    for w,h in [(1920,1080),(1600,1040),(1440,1000),(1024,900),(390,844)]:
     page.set_viewport_size({'width':w,'height':h});page.wait_for_timeout(120)
     assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),f'Overflow at {w}'
     assert page.locator('#warroom-message').is_visible()
     assert page.locator('#const-stage .node').count()==6
    checks.append('No horizontal overflow at 1920, 1600, 1440, 1024 and 390 pixels; all controls retained')
    page.set_viewport_size({'width':1600,'height':1040})
    page.evaluate("document.querySelector('.council-heading p').textContent='ENGINEERING PREVIEW · SYNTHETIC MESSAGES · NOT LIVE ANALYSIS';")
    page.locator('#warroom-refresh').click();page.wait_for_timeout(400)
    page.evaluate("()=>{document.getElementById('toast').hidden=true;document.getElementById('warroom-feed').scrollTop=0;window.scrollTo(0,0);}")
    # Avoid preview showing an accidentally open setup secret: page is not Security.
    page.screenshot(path=str(ARTIFACT_DIR/'VILLAINTRADE-Unified-Council-Preview.png'),full_page=True)
    checks.append('Actual rendered combined workspace screenshot saved with synthetic-data label')
    page.locator('#logout').click();expect(page.locator('#auth-dialog')).to_be_visible()
    assert 'DEMO / NOT LIVE ANALYSIS' not in page.locator('#warroom-feed').text_content()
    checks.append('Lock clears private conversation from the renderer')
    assert not errors,errors
    report={'platform':sys.platform,'dom_bridge_fixture':os.getenv('VT_BROWSER_DOM_FIXTURE')=='1','fixture_data_not_live':True,'checks':checks,'browser_errors':errors}
    (ROOT/'docs/COUNCIL_BROWSER_ACCEPTANCE.json').write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2));browser.close()
  finally:proc.terminate();proc.wait(timeout=10);log.close()

if __name__=='__main__':run()
