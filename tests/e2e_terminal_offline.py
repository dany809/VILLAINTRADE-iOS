"""Offline renderer acceptance; explicit engineering fixtures and API/storage doubles."""
import json,math,time,sys
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
root=Path(__file__).resolve().parents[1];checks=[];errors=[]
# Offline, intentionally synthetic fixture. Actual production assets are injected
# because this browser environment disallows navigations, including localhost.
start=int(time.time()//300)*300-300*240-3600
bars=[]
for i in range(240):
 o=64+i*.006+math.sin(i/8)*.31+math.sin(i/2)*.05;c=o+math.sin(i*1.7)*.08
 bars.append(dict(timestamp=start+i*300,raw_provider_timestamp=start+i*300+7200,timestamp_policy='hfm-server-eu',open=o,high=max(o,c)+.06,low=min(o,c)-.06,close=c,volume=int(350+220*math.sin(i/7)**2),complete=True,source='ENGINEERING_FIXTURE_NOT_LIVE',volume_kind='tick_volume'))
q=dict(symbol='#Intel',market='stocks',bid=bars[-1]['close']-.01,ask=bars[-1]['close']+.01,price=bars[-1]['close'],timestamp=bars[-1]['timestamp']+299,observed_at=time.time(),timestamp_verified=True,executable=False,display_only=True,observation_state='last_known',source='ENGINEERING_FIXTURE_NOT_LIVE',timestamp_policy='hfm-server-eu')
with sync_playwright() as p:
 browser=p.chromium.launch(executable_path=__import__('os').environ.get('VT_TEST_CHROMIUM','/usr/bin/chromium'),headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
 page=browser.new_page(viewport={'width':1600,'height':1120},device_scale_factor=1)
 page.set_default_timeout(5000)
 page.on('pageerror',lambda e:(errors.append(str(e)),print('PAGE ERROR:',e,flush=True)))
 page.set_content('''<!doctype html><html><head><meta charset=utf-8></head><body><div style="background:#262b33;color:#ebd7a2;padding:12px 16px;font:12px Segoe UI,sans-serif">ENGINEERING PREVIEW — SYNTHETIC TEST FIXTURE — NOT LIVE DATA</div><div id="page-markets"><div style="padding:8px 14px;display:flex;gap:16px;align-items:center;font:12px Segoe UI,sans-serif;color:#ccc"><label>Symbol <input id="market-symbol" value="#Intel"></label><label>Period <select id="market-timeframe"><option value="5m">M5</option><option value="1h">H1</option></select></label><span id="quote-symbol">#Intel · LAST OBSERVATION — NOT LIVE</span><span id="quote-price">65.20</span><input id="price-alert" hidden><span id="toast"></span></div><div class="chart-wrap"><canvas id="market-chart"></canvas><p id="chart-status" class="chart-status" hidden>No candles.</p></div></div></body></html>''')
 page.add_style_tag(content='body{margin:0;background:#14181d}*{box-sizing:border-box}'+(root/'public/assets/vt-terminal.css').read_text())
 page.add_script_tag(content="""{const store=new Map();Object.defineProperty(window,'localStorage',{value:{getItem:k=>store.has(k)?store.get(k):null,setItem:(k,v)=>store.set(k,String(v)),removeItem:k=>store.delete(k)}})}""")
 for f in ['plotly-vt.bundle.min.js','vt-terminal-indicators.js','vt-pro-chart.js']:
  print('Loading',f,flush=True);page.add_script_tag(content=(root/'public/assets'/f).read_text())
 print('Scripts loaded',flush=True)
 page.evaluate('''({bars,q})=>{window.fixtureBars=bars;window.fixtureQuote=q;window.fixtureLoads=[];window.VT_PRO_CHART.bind({isActive:()=>true,getContext:()=>({market:'stocks',symbol:'#Intel',timeframe:document.getElementById('market-timeframe').value}),toast:(s)=>document.getElementById('toast').textContent=s,goto:()=>{},load:async(m,s,t)=>{window.fixtureLoads.push(t);document.getElementById('market-timeframe').value=t;window.VT_PRO_CHART.render(bars,q,{market:m,timeframe:t});},api:async path=>{if(path.includes('depth'))throw Error('Broker has no market depth for this stock');if(path.includes('instruments'))return {instruments:[{symbol:'#Intel',description:'Intel — fixture'},{symbol:'#Apple',description:'Apple — fixture'}]};return {connected:false,market:'utc',history:'utc'};}});window.VT_PRO_CHART.render(bars,q,{market:'stocks',timeframe:'5m'});}''',{'bars':bars,'q':q})
 page.wait_for_function("() => document.getElementById('professional-chart').data?.[0]?.type==='candlestick'")
 print('Check reached',len(checks)+1,flush=True);checks.append('Actual bundled Plotly and chart code render 240 labelled fixture candles')
 assert page.locator('.mt-periods button[data-timeframe]').count()==21
 expect(page.locator('.mt-status-age')).to_contain_text('LAST')
 for kind,trace in [('Bars','ohlc'),('Line','scatter'),('Area','scatter'),('Candles','candlestick')]:
  page.locator('#chart-type').select_option(kind);page.wait_for_function(f"() => document.getElementById('professional-chart').data?.[0]?.type==='{trace}'")
 print('Check reached',len(checks)+1,flush=True);checks.append('Four chart types render')
 page.locator('#chart-indicator').select_option('RSI');page.wait_for_function("() => document.getElementById('professional-chart').data.some(t=>t.name.includes('RSI'))")
 page.get_by_role('button',name='Add another indicator',exact=True).click()
 page.locator('.mt-dialog').get_by_label('Indicator',exact=True).select_option('MACD')
 page.locator('.mt-dialog').get_by_role('button',name='Apply',exact=True).click()
 page.wait_for_function("() => document.getElementById('professional-chart').data.some(t=>t.name.includes('MACD'))")
 print('Check reached',len(checks)+1,flush=True);checks.append('RSI and MACD subpanes render together through real controls')
 page.once('dialog',lambda d:d.accept('65.50'));page.get_by_role('button',name='Horizontal level',exact=True).filter(visible=True).click()
 page.wait_for_function("() => document.getElementById('professional-chart').layout.shapes.some(s=>s.y0===65.5)")
 page.get_by_role('button',name='Save layout & drawings',exact=True).filter(visible=True).click()
 assert page.evaluate("JSON.parse(localStorage.getItem('vt-chart-layout:#Intel')).shapes.some(s=>s.y0===65.5)")
 page.get_by_role('button',name='Undo drawing change',exact=True).click();page.wait_for_function("() => !document.getElementById('professional-chart').layout.shapes.some(s=>s.y0===65.5)")
 page.get_by_role('button',name='Redo drawing change',exact=True).click();page.wait_for_function("() => document.getElementById('professional-chart').layout.shapes.some(s=>s.y0===65.5)")
 print('Check reached',len(checks)+1,flush=True);checks.append('Horizontal drawing, serialization, undo and redo; storage is an in-memory test double')
 page.get_by_role('button',name='Load actual broker instrument list',exact=True).click();expect(page.locator('.mt-watch')).to_contain_text('#Apple')
 page.get_by_role('button',name='Market depth',exact=True).click();expect(page.locator('.mt-toolbox-content')).to_contain_text('no market depth')
 print('Check reached',len(checks)+1,flush=True);checks.append('Catalog control and unavailable-depth state work with explicit adapter test double')
 page.locator('.mt-menubar summary').filter(has_text='Help').click();page.get_by_role('button',name='Implemented features / native features',exact=True).click();expect(page.locator('.mt-dialog')).to_contain_text('Not a full MT5 clone');page.locator('.mt-dialog').get_by_role('button',name='Close',exact=True).first.click()
 print('Check reached',len(checks)+1,flush=True);checks.append('Native capability limits are visible in the UI')
 page.locator('.mt-periods button[data-timeframe="1h"]').click();page.wait_for_function("() => window.fixtureLoads.includes('1h')")
 page.locator('.mt-periods button[data-timeframe="5m"]').click();page.wait_for_timeout(300)
 print('Check reached',len(checks)+1,flush=True);checks.append('Timeframe invokes the bound loader')
 page.get_by_role('button',name='Data Window',exact=True).filter(visible=True).click()
 page.wait_for_timeout(500);page.screenshot(path=str(root/'docs'/'terminal-upgrade-preview.png'),full_page=True)
 assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
 print('Check reached',len(checks)+1,flush=True);checks.append('Desktop 1600px renderer has no horizontal overflow')
 page.evaluate('()=>window.VT_PRO_CHART.clearPrivate()');page.wait_for_timeout(150)
 assert page.evaluate("!document.getElementById('professional-chart').data?.length")
 print('Check reached',len(checks)+1,flush=True);checks.append('Private renderer reset removes chart observations')
 assert not errors,errors
 report=dict(checks=checks,page_errors=errors,mode='offline Chromium actual production chart assets; API and storage test doubles; not full installed app acceptance')
 (root/'docs/TERMINAL_OFFLINE_BROWSER_ACCEPTANCE.json').write_text(json.dumps(report,indent=2))
 print(json.dumps(report,indent=2));browser.close()
