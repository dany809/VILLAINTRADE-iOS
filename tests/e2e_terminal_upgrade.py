"""Offline browser acceptance with visibly-labelled engineering fixtures, not quotes.
Uses a temporary backend directory. No broker account or order is connected.
"""
import json,math,os,subprocess,sys,tempfile,time,urllib.request,uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
PORT=18851;URL=f'http://127.0.0.1:{PORT}'

def run():
 from playwright.sync_api import sync_playwright,expect
 checks=[];errors=[];calls=[]
 with tempfile.TemporaryDirectory(prefix='vt-terminal-browser-') as data:
  process=subprocess.Popen([sys.executable,'-m','uvicorn','final_app:app','--host','127.0.0.1','--port',str(PORT),'--log-level','warning'],cwd=ROOT,env={**os.environ,'VT_DATA_DIR':data,'VT_PORT':str(PORT),'VT_ENABLE_LIVE_EXECUTION':'false'},stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
  try:
   for _ in range(150):
    try:urllib.request.urlopen(URL+'/api/final/health',timeout=.5).close();break
    except Exception:time.sleep(.1)
   else:raise RuntimeError('Isolated backend did not start')
   with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.getenv('VT_TEST_CHROMIUM','/usr/bin/chromium'),headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
    page=browser.new_page(viewport={'width':1600,'height':1120},device_scale_factor=1)
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(URL);page.locator('#auth-password').fill('Browser-fixture-'+uuid.uuid4().hex);page.locator('#auth-submit').click();expect(page.locator('#auth-dialog')).not_to_be_visible(timeout=15000)
    page.locator('.nav[data-page="markets"]').click()
    start=int(time.time()//300)*300-300*240-3600
    bars=[]
    for i in range(240):
     o=64+i*.006+math.sin(i/8)*.31+math.sin(i/2)*.05;c=o+math.sin(i*1.7)*.08
     bars.append({'timestamp':start+i*300,'raw_provider_timestamp':start+i*300+7200,'timestamp_policy':'hfm-server-eu','open':o,'high':max(o,c)+.06,'low':min(o,c)-.06,'close':c,'volume':int(350+220*math.sin(i/7)**2),'complete':True,'volume_kind':'tick_volume','source':'ENGINEERING_FIXTURE_NOT_LIVE'})
    def route_chart(route):
     calls.append(route.request.url);route.fulfill(json={'candles':bars,'source':'ENGINEERING_FIXTURE_NOT_LIVE','display_only':True})
    page.route('**/api/final/markets/stocks/quote?*',lambda r:r.fulfill(status=503,json={'code':'PRICE_STALE','detail':'ENGINEERING FIXTURE: broker tick exceeds live-price freshness limit'}))
    page.route('**/api/final/markets/stocks/chart-candles?*',route_chart)
    page.route('**/api/final/markets/stocks/last-observation?*',lambda r:r.fulfill(json={'market':'stocks','symbol':'#Intel','bid':bars[-1]['close']-.01,'ask':bars[-1]['close']+.01,'price':bars[-1]['close'],'timestamp':bars[-1]['timestamp']+299,'observed_at':time.time(),'source':'ENGINEERING_FIXTURE_NOT_LIVE','timestamp_policy':'hfm-server-eu','timestamp_verified':True,'executable':False,'display_only':True,'observation_state':'last_known','quote_age_seconds':3600,'session_state':'unknown'}))
    page.route('**/api/final/markets/stocks/instruments',lambda r:r.fulfill(json={'provider':'ENGINEERING_FIXTURE_NOT_LIVE','instruments':[{'symbol':'#Intel','description':'Intel — ENGINEERING FIXTURE'},{'symbol':'#Apple','description':'Apple — ENGINEERING FIXTURE'}]}))
    page.route('**/api/final/markets/stocks/depth?*',lambda r:r.fulfill(status=409,json={'detail':'ENGINEERING FIXTURE: broker has no market depth for this stock'}))
    page.locator('[data-market="stocks"]').click();page.locator('#market-symbol').fill('#Intel');page.locator('#market-form button[type=submit]').click()
    page.wait_for_function("() => document.getElementById('professional-chart').data?.[0]?.type==='candlestick'",timeout=15000)
    expect(page.locator('#market-source')).to_contain_text('ENGINEERING_FIXTURE_NOT_LIVE')
    assert page.locator('#professional-chart').evaluate('(e)=>e.data[0].open.length')==240
    expect(page.locator('.mt-status-age')).to_contain_text('LAST')
    checks.append('Stale Intel tick is display-only; real chart route succeeds independently')
    assert page.locator('.mt-periods button[data-timeframe]').count()==21
    for kind,trace in [('Bars','ohlc'),('Line','scatter'),('Area','scatter'),('Candles','candlestick')]:
     page.locator('#chart-type').select_option(kind);page.wait_for_function(f"() => document.getElementById('professional-chart').data?.[0]?.type==='{trace}'")
    checks.append('Candlestick, OHLC, line and area charts actually render')
    page.locator('#chart-indicator').select_option('RSI')
    page.wait_for_function("() => document.getElementById('professional-chart').data.some(t=>t.name.includes('RSI'))")
    page.locator('#chart-indicator').select_option('MACD')
    page.wait_for_function("() => document.getElementById('professional-chart').data.some(t=>t.name.includes('MACD'))")
    checks.append('RSI and MACD render actual calculation subpanes')
    page.once('dialog',lambda d:d.accept('65.50'))
    page.get_by_role('button',name='Horizontal level',exact=True).filter(visible=True).click()
    page.wait_for_function("() => document.getElementById('professional-chart').layout.shapes.some(s=>s.y0===65.5)")
    page.get_by_role('button',name='Save layout & drawings',exact=True).filter(visible=True).click()
    assert page.evaluate("JSON.parse(localStorage.getItem('vt-chart-layout:#Intel')).shapes.some(s=>s.y0===65.5)")
    page.get_by_role('button',name='Undo drawing change',exact=True).click()
    page.wait_for_function("() => !document.getElementById('professional-chart').layout.shapes.some(s=>s.y0===65.5)")
    page.get_by_role('button',name='Redo drawing change',exact=True).click()
    page.wait_for_function("() => document.getElementById('professional-chart').layout.shapes.some(s=>s.y0===65.5)")
    checks.append('Drawing creation, local save, undo and redo work')
    page.get_by_role('button',name='Zoom in',exact=True).filter(visible=True).click();page.wait_for_timeout(150)
    page.locator('.mt-menubar summary').filter(has_text='Help').click()
    page.get_by_role('button',name='Implemented features / native features',exact=True).click()
    expect(page.locator('.mt-dialog')).to_contain_text('native');page.locator('.mt-dialog').get_by_role('button',name='Close',exact=True).first.click()
    checks.append('Capability dialog distinguishes native-only functions')
    page.locator('.mt-menubar summary').filter(has_text='Tools').click();page.get_by_role('button',name='Depth of Market',exact=True).click()
    expect(page.locator('.mt-toolbox-content')).to_contain_text('no market depth')
    checks.append('Unsupported depth is shown as unavailable, not fabricated')
    # Confirm toolbar timeframe actually requests a different provider timeframe.
    page.locator('.mt-periods button[data-timeframe="1h"]').click()
    page.wait_for_function("() => document.getElementById('market-timeframe').value==='1h'")
    page.wait_for_timeout(250);assert any('timeframe=1h' in url for url in calls)
    page.locator('.mt-periods button[data-timeframe="5m"]').click();page.wait_for_timeout(350)
    checks.append('Timeframe control performs a provider request, not cosmetic selection')
    # Label the screenshot prominently: the fixture prices are not broker data.
    page.evaluate("()=>{document.querySelector('.mt-titlebar>span:nth-child(2)').textContent='ENGINEERING PREVIEW — SYNTHETIC TEST FIXTURE — NOT LIVE DATA';}")
    page.locator('.mt-menubar summary').filter(has_text='View').click();page.get_by_role('button',name='Fullscreen   F11',exact=True).click();page.wait_for_timeout(700)
    out=Path(os.environ.get('VT_TERMINAL_PREVIEW',str(ROOT/'docs'/'terminal-upgrade-preview.png')))
    page.screenshot(path=str(out));checks.append('Full-screen desktop layout rendered at 1600 × 1120')
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    page.evaluate('()=>document.exitFullscreen()');page.wait_for_timeout(150)
    # Clear the private renderer and check the plotted observations disappear.
    page.evaluate('()=>window.VT_PRO_CHART.clearPrivate()');page.wait_for_timeout(150)
    assert page.evaluate("!document.getElementById('professional-chart').data?.length")
    checks.append('Private chart data cleared on renderer lock/reset')
    assert not errors,errors
    report={'checks':checks,'page_errors':errors,'data_kind':'engineering_fixture_not_live','platform':sys.platform}
    (ROOT/'docs'/'TERMINAL_BROWSER_ACCEPTANCE.json').write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2));browser.close()
  finally:process.terminate();process.wait(timeout=10)

if __name__=='__main__':run()
