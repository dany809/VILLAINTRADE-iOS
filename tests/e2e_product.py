"""Real browser with isolated API; intercepted responses are labeled fixtures."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import urllib.request
import uuid

ROOT=Path(__file__).resolve().parents[1]
PORT=18847;URL=f'http://127.0.0.1:{PORT}'


def run():
    from playwright.sync_api import sync_playwright,expect
    checks=[];errors=[]
    with tempfile.TemporaryDirectory(prefix='vt-product-browser-') as data:
        process=subprocess.Popen([sys.executable,'-m','uvicorn','final_app:app','--host','127.0.0.1','--port',str(PORT),'--log-level','warning'],cwd=ROOT,env={**os.environ,'VT_DATA_DIR':data,'VT_PORT':str(PORT),'VT_ENABLE_LIVE_EXECUTION':'false'},stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            for _ in range(100):
                try:
                    urllib.request.urlopen(URL+'/api/final/health',timeout=.5).close();break
                except Exception:time.sleep(.1)
            else:raise RuntimeError('Isolated backend did not start')
            with sync_playwright() as p:
                browser=p.chromium.launch(executable_path=os.getenv('VT_TEST_CHROMIUM','/usr/bin/chromium'),headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
                page=browser.new_page(viewport={'width':1280,'height':720});page.on('pageerror',lambda e:errors.append(str(e)))
                password='Fixture-only-'+uuid.uuid4().hex
                page.goto(URL);page.locator('#auth-password').fill(password);page.locator('#auth-submit').click();expect(page.locator('#auth-dialog')).not_to_be_visible(timeout=15000)
                page.locator('.nav[data-page="markets"]').click()
                held=[]
                page.route('**/api/final/markets/crypto/quote?*',lambda route:held.append(route))
                page.route('**/api/final/markets/crypto/chart-candles?*',lambda route:route.fulfill(json={'candles':[],'source':'ENGINEERING_FIXTURE'}))
                page.locator('#market-form button[type=submit]').click()
                for _ in range(100):
                    if held:break
                    page.wait_for_timeout(20)
                assert held
                page.locator('[data-market="gold"]').click()
                held.pop().fulfill(json={'symbol':'SOLUSD','price':999,'source':'ENGINEERING_FIXTURE'})
                page.wait_for_timeout(150)
                expect(page.locator('#quote-symbol')).to_have_text('NO FEED LOADED')
                expect(page.locator('#quote-price')).to_have_text('—')
                checks.append('Delayed crypto fixture response cannot overwrite selected Gold chart or quote')
                page.unroute('**/api/final/markets/crypto/quote?*');page.unroute('**/api/final/markets/crypto/chart-candles?*')
                # The real research UI must retain a sampled-observation chart
                # across its queued market navigation draw and resize callbacks.
                page.route('**/api/final/research30/state',lambda route:route.fulfill(json={'phase':'FIXTURE_ONLY','theses':[{'mint':'ENGINEERING-RESEARCH-FIXTURE','score':1,'scored_utc':'2026-10-28T00:00:00Z','detail':{'classification':'FIXTURE_ONLY'}}]}))
                page.route('**/api/final/research30/token/*/observations',lambda route:route.fulfill(json={'observations':[{'observed_utc':'2026-10-28T00:00:00Z','price_usd':10},{'observed_utc':'2026-10-28T00:01:00Z','price_usd':11}]}))
                page.locator('.nav[data-page="research"]').click()
                page.get_by_role('button',name='Chart saved observations',exact=True).click()
                expect(page.locator('#quote-price')).to_have_text('HISTORICAL RESEARCH')
                page.wait_for_function("() => document.getElementById('professional-chart').data?.[0]?.name==='Preserved sampled quotes'")
                page.set_viewport_size({'width':1200,'height':760});page.wait_for_timeout(250)
                assert page.evaluate("document.getElementById('professional-chart').data?.[0]?.y?.join(',')")=='10,11'
                checks.append('Saved research observation chart survives navigation redraw and actual viewport resize')
                page.unroute('**/api/final/research30/state');page.unroute('**/api/final/research30/token/*/observations')
                # Exercise real Plotly/alert timer: a previous instrument and a
                # cached quote cannot invent a fresh price crossing.
                page.evaluate("""()=>{window.__fixtureAlerts=[];window.addEventListener('vt-price-alert',event=>window.__fixtureAlerts.push(event.detail));window.__fixtureDraw=(symbol,price,mode='live',age=0)=>{const now=Date.now()/1000-age;document.getElementById('market-symbol').value=symbol;window.VT_PRO_CHART.render([{timestamp:now-60,open:price,high:price+1,low:price-1,close:price,volume:1}],{symbol,price,source:'ENGINEERING_FIXTURE',observed_at:now,timestamp:now,timestamp_verified:true,observation_state:mode},{positions:[]});};window.__fixtureDraw('SOLUSD',100);}""")
                page.wait_for_timeout(5100)
                page.evaluate("()=>{localStorage.setItem('vt-alert:XAU_USD','2000');window.__fixtureDraw('XAU_USD',2400);}")
                page.wait_for_timeout(5100)
                assert page.evaluate('window.__fixtureAlerts.length')==0
                page.evaluate("()=>window.__fixtureDraw('XAU_USD',1900,'cached')")
                page.wait_for_timeout(5100)
                assert page.evaluate('window.__fixtureAlerts.length')==0
                page.evaluate("()=>window.__fixtureDraw('XAU_USD',2100)")
                page.wait_for_timeout(5100)
                page.evaluate("()=>{window.VT_PRO_CHART.render([],null,{positions:[]});window.__fixtureDraw('XAU_USD',1900);}")
                page.wait_for_timeout(5100)
                assert page.evaluate('window.__fixtureAlerts.length')==1
                checks.append('Actual alert timer rejects cross-instrument/cached crossings and accepts a fresh same-instrument fixture crossing')
                page.locator('[data-market="crypto"]').click()
                partial=[]
                page.route('**/api/final/markets/crypto/quote?*',lambda route:route.fulfill(json={'symbol':'PRIVATE-QUOTE-FIXTURE','price':555,'source':'ENGINEERING_FIXTURE'}))
                page.route('**/api/final/markets/crypto/chart-candles?*',lambda route:partial.append(route))
                page.locator('#market-form button[type=submit]').click()
                for _ in range(100):
                    if partial:break
                    page.wait_for_timeout(20)
                assert partial
                partial.pop().fulfill(status=401,json={'detail':'Fixture session expiry'})
                expect(page.locator('#auth-dialog')).to_be_visible()
                expect(page.locator('#quote-price')).to_have_text('—')
                expect(page.locator('#quote-symbol')).to_have_text('NO FEED LOADED')
                checks.append('A fulfilled quote cannot repopulate the chart after its parallel candles request expires the session')
                page.unroute('**/api/final/markets/crypto/quote?*');page.unroute('**/api/final/markets/crypto/chart-candles?*')
                page.locator('#auth-password').fill(password);page.locator('#auth-submit').click();expect(page.locator('#auth-dialog')).not_to_be_visible()
                page.route('**/api/final/settings/ai/models',lambda route:route.fulfill(status=200,content_type='text/html',body='<html>Proxy login</html>'))
                page.locator('.nav[data-page="security"]').click();page.locator('#ai-model-list').click()
                expect(page.locator('#toast')).to_contain_text('invalid response')
                checks.append('HTTP200 HTML fixture is rejected and shown as invalid backend response')
                page.unroute('**/api/final/settings/ai/models')
                # Populate private broker/research/conversation DOM through real
                # controls and controlled authenticated API responses before logout.
                original=page.evaluate("async()=>await(await fetch('/api/final/state',{headers:{Authorization:'Bearer '+sessionStorage.getItem('vt_session')}})).json()")
                private_snapshot=json.loads(json.dumps(original))
                assert 'paper' not in private_snapshot
                private_snapshot['account']={'account_id':'PRIVATE-ACCOUNT-FIXTURE','source':'ENGINEERING_FIXTURE','currency':'USD','equity':123456,'balance':123455,'free_margin':123450,'timestamp':time.time()}
                private_snapshot['positions']=[{'id':'fixture','symbol':'PRIVATE-POSITION-FIXTURE','side':'buy','units':1,'entry':1,'unrealized_pnl':0,'source':'ENGINEERING_FIXTURE'}]
                private_snapshot['executions']=[{'id':'fixture','symbol':'PRIVATE-EXECUTION-FIXTURE','state':'confirmed','timestamp':time.time(),'source':'ENGINEERING_FIXTURE'}]
                private_snapshot['warroom']=[{'kind':'user_message','timestamp':time.time(),'payload':{'message':'PRIVATE-WARROOM-FIXTURE'}}]
                page.route('**/api/final/state',lambda route:route.fulfill(json=private_snapshot))
                page.locator('#refresh').click()
                expect(page.locator('#account-detail')).to_contain_text('PRIVATE-ACCOUNT-FIXTURE')
                expect(page.locator('#open-positions')).to_contain_text('PRIVATE-POSITION-FIXTURE')
                expect(page.locator('#execution-history')).to_contain_text('PRIVATE-EXECUTION-FIXTURE')
                page.route('**/api/final/warroom',lambda route:route.fulfill(json={'messages':private_snapshot['warroom']}))
                page.locator('.nav[data-page="agents"]').click();expect(page.locator('#warroom-feed')).to_contain_text('PRIVATE-WARROOM-FIXTURE')
                page.route('**/api/final/research30/state',lambda route:route.fulfill(json={'phase':'FIXTURE_ONLY','theses':[{'mint':'PRIVATE-RESEARCH-FIXTURE','score':1,'detail':{'classification':'FIXTURE_ONLY'}}]}))
                page.locator('.nav[data-page="research"]').click();expect(page.locator('#research-theses')).to_contain_text('PRIVATE-RESEARCH-FIXTURE')
                page.unroute('**/api/final/state');page.unroute('**/api/final/warroom');page.unroute('**/api/final/research30/state')
                pending=[]
                snapshot=page.evaluate("async()=>await(await fetch('/api/final/state',{headers:{Authorization:'Bearer '+sessionStorage.getItem('vt_session')}})).json()")
                page.route('**/api/final/state',lambda route:pending.append(route))
                for _ in range(120):
                    if pending:break
                    page.wait_for_timeout(100)
                assert pending,'Periodic refresh should request current state'
                page.locator('#logout').scroll_into_view_if_needed();page.locator('#logout').click();expect(page.locator('#auth-dialog')).to_be_visible()
                snapshot['account']={'equity':123456,'source':'ENGINEERING_FIXTURE'}
                for route in pending:route.fulfill(json=snapshot)
                page.wait_for_timeout(150)
                expect(page.locator('#metric-equity')).to_have_text('—')
                assert page.evaluate("sessionStorage.getItem('vt_session')") is None
                checks.append('Delayed authenticated state fixture cannot repopulate account data after logout')
                assert 'PRIVATE-ACCOUNT-FIXTURE' not in page.locator('#account-detail').text_content()
                assert 'PRIVATE-POSITION-FIXTURE' not in page.locator('#open-positions').text_content()
                assert 'PRIVATE-EXECUTION-FIXTURE' not in page.locator('#execution-history').text_content()
                assert 'PRIVATE-WARROOM-FIXTURE' not in page.locator('#warroom-feed').text_content()
                assert 'PRIVATE-RESEARCH-FIXTURE' not in page.locator('#research-theses').text_content()
                expect(page.locator('#live-readiness-evidence')).to_have_text('No readiness check recorded.')
                assert page.locator('#paper-open, #paper-config').count()==0
                checks.append('Logout clears private broker account, positions, executions, War Room, research and readiness DOM, including hidden pages')
                assert not errors,errors
                browser.close()
        finally:
            process.terminate()
            try:process.wait(timeout=10)
            except subprocess.TimeoutExpired:process.kill();process.wait(timeout=5)
    report={'tests':checks,'passed':len(checks),'page_errors':errors,'evidence':'Real Chromium/FastAPI; controlled market, malformed proxy and delayed-state fixtures; no external execution'}
    output=Path(os.environ.get('VT_E2E_OUTPUT',str(ROOT/'docs')));output.mkdir(parents=True,exist_ok=True)
    (output/'PRODUCT_BROWSER_REPORT.json').write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2))

if __name__=='__main__':run()
