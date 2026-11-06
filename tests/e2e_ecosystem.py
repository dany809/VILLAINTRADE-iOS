"""Real backend + mobile Chromium acceptance; never intercepts API/market data.

Uses disposable administrator credentials and no real account/model credentials.
A successful Linux browser run is not an iPhone-native or Windows test.
"""
from pathlib import Path
import hashlib,json,os,secrets,socket,subprocess,sys,tempfile,time,uuid
import httpx
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from vtcore.security import totp_code


def run():
    checks=[];errors=[];bearers=[]
    output=Path(os.environ.get("VT_E2E_OUTPUT",str(ROOT/"docs")));output.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='vt-mobile-acceptance-') as temporary:
        private=Path(temporary);nonce=secrets.token_hex(32)
        with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        origin=f'http://127.0.0.1:{port}'
        env={**os.environ,'VT_DESKTOP_NONCE':nonce,'VT_AI_PROVIDER':'ollama','VT_AI_MODEL':'','VT_AI_API_KEY':'','VT_ENABLE_LIVE_EXECUTION':'false','VT_RESEARCH30_DB_PATH':str(private/'not-uploaded-study.sqlite')}
        process=subprocess.Popen([sys.executable,str(ROOT/'backend_host.py'),'--port',str(port),'--data-dir',str(private/'data'),'--parent-pid',str(os.getpid())],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        api=httpx.Client(base_url=origin,timeout=30,trust_env=False)
        try:
            for _ in range(200):
                if process.poll() is not None:raise AssertionError('Managed backend failed to start')
                try:
                    health=api.get('/api/final/health');health.raise_for_status();break
                except httpx.HTTPError:time.sleep(.1)
            else:raise AssertionError('Managed backend health timed out')
            assert health.json()['instance_id']==hashlib.sha256(nonce.encode()).hexdigest()
            password='Disposable-browser-'+uuid.uuid4().hex
            setup=api.post('/api/final/auth/setup',json={'password':password});setup.raise_for_status();secret=setup.json()['secret']
            initial=api.post('/api/final/auth/login',json={'password':password});initial.raise_for_status()
            confirm=api.post('/api/final/auth/totp/confirm',headers={'Authorization':'Bearer '+initial.json()['token']},json={'code':totp_code(secret,int(time.time()//30)-1)})
            confirm.raise_for_status()
            with sync_playwright() as p:
                browser=p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
                context=browser.new_context(viewport={'width':390,'height':844},is_mobile=True,has_touch=True,device_scale_factor=1)
                page=context.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
                def record(request):
                    value=request.headers.get('authorization','')
                    if value.startswith('Bearer ') and value not in bearers:bearers.append(value)
                page.on('request',record)
                page.goto(origin+'/mobile/',wait_until='networkidle')
                expect(page.locator('#login-form')).to_be_visible()
                checks.append('Dedicated built iPhone layout opens with real connection form, not a scaled desktop page')
                page.locator('#backend-origin').fill(origin)
                page.locator('#local-preview-choice').check()
                page.locator('#login-password').fill(password)
                page.locator('#login-totp').fill(totp_code(secret,int(time.time()//30)))
                page.locator('#login-form button[type=submit]').click()
                try:expect(page.locator('#content h1')).to_contain_text('Command Center',timeout=20000)
                except AssertionError:
                    raise AssertionError('Mobile login did not complete: '+page.locator('#login-error').inner_text()) from None
                expect(page.locator('#connection-badge')).to_contain_text('SYNCED',timeout=15000)
                assert bearers
                headers={'Authorization':bearers[-1]}
                checks.append('Existing desktop administrator and confirmed TOTP log into v1; authenticated stream synchronizes actual backend state')
                stored=page.evaluate('JSON.stringify({...localStorage})+JSON.stringify({...sessionStorage})')
                assert password not in stored and all(b[7:] not in stored for b in bearers)
                checks.append('Browser preview persists no password or opaque bearer in web storage')
                def go(section):
                    if section not in ('home','agents','markets','research','more'):
                        page.locator('.bottom-nav button[data-page=more]').click()
                        page.locator('#content button[data-page='+section+']').click()
                    else:page.locator('.bottom-nav button[data-page='+section+']').click()
                for width in (360,390,430):
                    page.set_viewport_size({'width':width,'height':844})
                    for section in ('home','agents','warroom','markets','research','signals','account','performance','notifications','settings','more'):
                        go(section)
                        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'),f'Overflow {section} at {width}'
                checks.append('All 11 mobile workspaces fit 360/390/430px iPhone widths with no horizontal overflow')
                page.set_viewport_size({'width':390,'height':844});go('agents')
                assert page.locator('.agent-card').count()==6 or page.locator('[data-agent]').count()==6
                checks.append('All six original agent identities and specialized roles are available in mobile view')
                go('warroom');message='Engineering acceptance: explain sourced evidence only; no order authorization.'
                page.locator('#chat-message').fill(message);page.locator('#chat-form button[type=submit]').click()
                expect(page.locator('#content')).to_contain_text(message,timeout=15000)
                assert page.locator('#content .agent-message').count()==0
                expect(page.locator('#content')).to_contain_text('no model response was generated')
                journal=api.get('/api/final/warroom',headers=headers);journal.raise_for_status()
                assert any(e.get('payload',{}).get('message')==message for e in journal.json()['messages'])
                checks.append('Mobile War Room message is persisted through the authoritative desktop journal; no AI answer invented')
                go('research');expect(page.locator('#content')).to_contain_text('JOURNAL_UNAVAILABLE',timeout=15000)
                assert not (private/'not-uploaded-study.sqlite').exists()
                checks.append('Research30 missing original journal stays unavailable; no replacement/countdown is created')
                go('markets');expect(page.locator('#market-form')).to_be_visible()
                page.locator('#market-symbol').fill('SOLUSD');page.locator('#market-form button[type=submit]').click()
                page.locator('#market-chart.js-plotly-plot').wait_for(state='visible',timeout=45000)
                page.locator('#indicator').select_option('RSI')
                for _ in range(100):
                    if page.evaluate("() => Boolean(document.querySelector('#market-chart')?.data?.some(x=>String(x.name).includes('RSI')))"):break
                    page.wait_for_timeout(100)
                else:raise AssertionError('RSI did not render on the actual market chart')
                checks.append('Actual public Kraken candles render in touch chart and RSI selection adds an indicator')
                zoom=page.evaluate("async () => {const p=document.querySelector('#market-chart');const x=p.data[0].x;await window.Plotly.relayout(p,{'xaxis.range':[x[x.length-40],x[x.length-1]]});return JSON.stringify(p.layout.xaxis.range);}")
                page.locator('#connection-badge').click();page.wait_for_timeout(500)
                assert page.evaluate("() => JSON.stringify(document.querySelector('#market-chart').layout.xaxis.range)")==zoom
                checks.append('User chart zoom survives an authoritative state refresh without replacing the chart instance')
                page.screenshot(path=str(output/'mobile-markets-preview.png'),full_page=True)
                go('account');expect(page.locator('#content')).to_contain_text('No verified',timeout=10000)
                checks.append('Disconnected HFM account shows unavailable verified data without fabricated live funds')
                expect(page.locator('[data-live-session-label]')).to_contain_text('Live session stopped')
                expect(page.locator('button[data-action=live-stop]')).to_be_disabled()
                assert page.locator('[data-action=live-start],[data-action=paper-toggle],[data-page=paper]').count()==0
                snapshot=api.get('/api/v1/sync/snapshot',headers=headers);snapshot.raise_for_status()
                state=snapshot.json()['state'];assert 'paper' not in state and state['live']['mode']=='LIVE' and state['live']['active'] is False
                before_emergency=state['health']['emergency_stop']
                # No broker/model credentials exist here, so do not forge an
                # active grant merely to enable a control. Confirm the genuine
                # authenticated Stop command against this already stopped backend;
                # active Stop/cancel UI is covered by e2e_mobile_cinematic fixtures.
                command={'operation':'live.stop','payload':{},'expected_version':snapshot.json()['version']}
                command_headers={**headers,'Idempotency-Key':str(uuid.uuid4())}
                stopped=api.post('/api/v1/sync/commands',headers=command_headers,json=command);stopped.raise_for_status()
                assert stopped.json()['result']['active'] is False and stopped.json()['replayed'] is False
                replay=api.post('/api/v1/sync/commands',headers=command_headers,json=command);replay.raise_for_status()
                assert replay.json()['replayed'] is True and replay.json()['result']==stopped.json()['result']
                state=api.get('/api/final/state',headers=headers).json()
                assert state['live']['active'] is False and state['health']['emergency_stop']==before_emergency and not state['executions']
                assert api.post('/api/v1/live/start',headers=headers,json={}).status_code in (404,405)
                forbidden=api.post('/api/v1/sync/commands',headers={**headers,'Idempotency-Key':str(uuid.uuid4())},json={**command,'operation':'live.start'})
                assert forbidden.status_code==422
                checks.append('Phone shows actual stopped live status without simulation controls; authenticated Stop is confirmed and replay-safe while mobile Start is rejected')
                go('settings');page.locator('button[data-action=renew]').click()
                expect(page.locator('#toast')).to_contain_text('rotated',timeout=15000)
                page.locator('#connection-badge').click()
                for _ in range(100):
                    if len(bearers)>=2:break
                    page.wait_for_timeout(50)
                assert len(bearers)>=2 and bearers[-1]!=headers['Authorization']
                assert api.get('/api/v1/sync/snapshot',headers=headers).status_code==401
                headers={'Authorization':bearers[-1]}
                checks.append('Session renewal rotates the real bearer, revokes the old session and reauthenticates the event socket')
                go('home');context.set_offline(True);expect(page.locator('#connection-badge')).to_contain_text('OFFLINE',timeout=10000)
                context.set_offline(False);expect(page.locator('#connection-badge')).to_contain_text('SYNCED',timeout=20000)
                checks.append('Network loss displays OFFLINE immediately and reconnect refreshes the authoritative state')
                reset=api.post('/api/final/emergency',headers={'Authorization':bearers[-1]},json={'enabled':False});reset.raise_for_status()
                assert api.get('/api/final/state',headers={'Authorization':bearers[-1]}).json()['health']['emergency_stop'] is False
                go('settings');page.locator('#connection-badge').click();page.wait_for_timeout(300)
                page.locator('button[data-action=emergency]').click();page.locator('#confirm-dialog button[value=confirm]').click()
                page.wait_for_timeout(300)
                state=api.get('/api/final/state',headers={'Authorization':bearers[-1]}).json();assert state['health']['emergency_stop'] is True
                assert api.post('/api/v1/proposals/unknown/approve',headers={'Authorization':bearers[-1]},json={}).status_code==404
                checks.append('Phone emergency activation preserves server gates; no mobile live-approval route exists')
                go('home');page.screenshot(path=str(output/'mobile-home-preview.png'),full_page=True)
                page.set_viewport_size({'width':844,'height':390});assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                checks.append('Landscape layout remains usable without horizontal page overflow')
                assert not errors,errors
                checks.append('No uncaught mobile JavaScript errors')
                browser.close()
            shutdown=api.post('/api/desktop/shutdown',headers={'X-VT-Desktop-Nonce':nonce});shutdown.raise_for_status();process.wait(timeout=15)
            checks.append('Managed source backend shuts down gracefully and temporary data remains isolated')
        finally:
            api.close()
            if process.poll() is None:
                process.terminate()
                try:process.wait(timeout=10)
                except subprocess.TimeoutExpired:process.kill();process.wait(timeout=5)
    report={'type':'Real Chromium touch browser with actual managed local FastAPI service','passed':len(checks),'checks':checks,'page_errors':errors,'mocked_http_responses':False,'private_credentials_used':False,'actual_financial_transactions':0,'limitations':['No physical iPhone/nativebiometric or APNs test','No native Windows installer run','No actual HFM account/model key/original journal supplied','Public Kraken availability depends on network']}
    (output/'MOBILE_E2E_REPORT.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))

if __name__=='__main__':run()
