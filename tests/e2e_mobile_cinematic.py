"""Production mobile UI acceptance with explicitly synthetic isolated API fixtures.

This exercises shipped HTML/CSS/JS and real Plotly rendering, not a native iPhone,
Keychain, real provider, broker or financial transaction. No credentials are used.
Run after npm run build; --dist also accepts public/ extracted from the actual IPA.
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import http.server
import json
from pathlib import Path
import threading
import time
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def run(dist: Path, output: Path):
    assert (dist / 'index.html').is_file(), 'Build the actual mobile production assets first'
    output.mkdir(parents=True, exist_ok=True)
    checks, errors, commands, sockets = [], [], [], []
    now = int(time.time())
    token = 'isolated-cinematic-browser-fixture-token'
    private_marker = 'PRIVATE-ENGINEERING-QUESTION-ONLY'
    version = 1
    market_unavailable = False
    research = {
        'phase': 'paused', 'message': 'Isolated engineering fixture — no live research study.',
        'metadata': {'start_utc': '2026-10-01T00:00:00Z', 'end_utc': '2026-10-31T00:00:00Z', 'observations': 12, 'candidates': 6},
        'theses': [{'mint': 'ENGINEERING-FIXTURE-' + str(i + 1), 'stance': 'WAIT', 'score': 0,
                    'scored_utc': '2026-10-15T00:00:00Z', 'detail': {'classification': 'WAIT',
                    'growth_hypothesis': 'Synthetic UI fixture. No investment recommendation or provider assessment.'}}
                   for i in range(6)], 'gaps': [], 'assessments': [],
    }
    state = {
        'health': {'execution_locked': True, 'emergency_engaged': False, 'provider_configured': False, 'live_execution_enabled': False},
        'account': {'balance': 123.45, 'equity': 124.5, 'currency': 'USD', 'source': 'ISOLATED ENGINEERING FIXTURE', 'timestamp': now},
        'positions': [{'symbol': 'EURUSD.FIXTURE', 'entry': 1.1, 'side': 'buy', 'units': 1, 'profit': 1.05}],
        'connection': {'health': 'connected', 'provider': 'FIXTURE'},
        'live': {'mode': 'LIVE', 'active': True, 'expires_at': now + 300, 'reason': 'Isolated desktop-authorization fixture', 'blockers': [], 'requires_fresh_auth': True},
        'performance': {'realized_net_pnl': 17.25, 'verified_realized_events': 2, 'message': 'ISOLATED fixture provider window'},
        'executions': [{'id': 'fixture-execution', 'state': 'unknown', 'order': {'symbol': 'EURUSD.FIXTURE', 'side': 'buy', 'units': 1}, 'created': now}],
        'agents': [{'status': 'unavailable'} for _ in range(6)], 'research30': research,
        'warroom': [], 'paper': {'config': {'enabled': True}, 'balance': 998888, 'positions': [], 'history': [], 'statistics': {'realized_net_pnl': 777777}},
    }

    signal = {
        'mode': 'LIVE_RESEARCH', 'execution_authorized': False,
        'id': 'a' * 32, 'market': 'stocks', 'symbol': '#Intel.FIXTURE', 'provider': 'ISOLATED ENGINEERING FIXTURE',
        'timeframe': '5m', 'side': 'buy', 'entry': 105, 'stop': 98, 'target': 115,
        'created_at': now - 30, 'expires_at': now + 3600, 'status': 'active',
        'approval_count': 7, 'required_approvals': 7, 'net_rr': 1.3, 'expected_cost': 0.5,
        'reason': 'Synthetic UI fixture. This is not a market signal or investment recommendation.',
        'votes': [{'agent_id': i + 1, 'name': 'Fixture specialist ' + str(i + 1), 'approved': True,
                   'decision': 'approve', 'model_generated': True, 'reason': 'Synthetic approval fixture only.',
                   'evidence_keys': ['fixture.strategy']} for i in range(7)],
        'evidence': {'fixture.strategy': 'Synthetic measured-state fixture'},
        'cost_assumptions': {'source': 'Isolated fixture assumptions'},
    }
    signal_state = {'scout': {'enabled': False, 'status': 'paused'},
                    'coverage': {'eligible': 12, 'scanned': 4, 'blocked': 3},
                    'signals': [signal, {**signal, 'id': 'b' * 32, 'votes': signal['votes'][:6]}],
                    'total': 2, 'limit': 25, 'offset': 0}

    def snapshot():
        return {'state': state, 'version': version, 'cursor': version, 'server_time': time.time()}

    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *_):
            pass

    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(QuietHandler, directory=str(dist)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = 'http://127.0.0.1:' + str(server.server_port)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path='/usr/bin/chromium', args=['--no-sandbox'])
            context = browser.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True,
                                          device_scale_factor=1, service_workers='block')
            page = context.new_page()
            page.on('pageerror', lambda error: errors.append(str(error)))

            def api(route):
                nonlocal version
                request = route.request
                path = urlsplit(request.url).path.removeprefix('/api/v1')
                body = request.post_data_json if request.method == 'POST' and request.post_data else {}
                status = 200
                if path == '/auth/login':
                    if body.get('password') == 'fixture-password' and body.get('totp') == '123456':
                        result = {'token': token, 'expires_at': time.time() + 3600}
                    else:
                        status, result = 401, {'detail': 'Engineering fixture: invalid password or authenticator code.'}
                elif request.headers.get('authorization') != 'Bearer ' + token:
                    status, result = 401, {'detail': 'Fixture authentication required'}
                elif path == '/sync/snapshot':
                    result = snapshot()
                elif path == '/signals/state':
                    result = signal_state
                elif path == '/signals/' + signal['id']:
                    result = signal
                elif path == '/research30/state':
                    result = research
                elif path == '/notifications':
                    result = {'notifications': [], 'preferences': {}}
                elif market_unavailable and path.endswith(('/quote', '/candles')):
                    status, result = 503, {'detail': 'Engineering fixture: provider temporarily unavailable.'}
                elif path.endswith('/quote'):
                    result = {'symbol': 'SOLUSD', 'price': 100, 'bid': 99.9, 'ask': 100.1, 'source': 'ISOLATED ENGINEERING FIXTURE',
                              'timestamp': now, 'observed_at': now, 'timestamp_verified': True}
                elif path.endswith('/candles'):
                    result = {'candles': [{'timestamp': now - (61 - i) * 300, 'open': 100 + i / 10,
                                          'high': 101 + i / 10, 'low': 99 + i / 10, 'close': 100.5 + i / 10,
                                          'volume': 10, 'source': 'ENGINEERING FIXTURE'} for i in range(60)]}
                elif path == '/research/backtests':
                    result = {'items': []}
                elif path == '/sync/commands':
                    commands.append(body)
                    assert request.headers.get('idempotency-key'), 'State changes must preserve idempotency'
                    version += 1
                    if body.get('operation') in ('signals.start', 'signals.pause', 'signals.scan'):
                        assert body['payload'] == {}, 'Scout controls cannot carry order instructions'
                        signal_state['scout'].update({'enabled': body['operation'] == 'signals.start',
                                                      'status': 'waiting' if body['operation'] == 'signals.start' else 'paused'})
                    if body.get('operation') == 'live.stop':
                        assert body['payload'] == {}
                        state['live'].update({'active': False, 'reason': 'Stopped by fixture operator'})
                    if body.get('operation') == 'warroom.message':
                        state['warroom'].append({'kind': 'user_message', 'timestamp': time.time(),
                                                 'payload': {'message': body['payload']['message']}})
                    result = {'version': version, 'result': {'recorded': True}}
                elif path == '/auth/logout':
                    result = {'ok': True}
                else:
                    status, result = 404, {'detail': 'Unsupported isolated fixture endpoint ' + path}
                route.fulfill(status=status, json=result)

            context.route('**/api/v1/**', api)

            def websocket(ws):
                sockets.append(ws)
                def receive(message):
                    assert json.loads(message)['token'] == token
                    ws.send(json.dumps({'type': 'snapshot', 'snapshot': snapshot()}))
                ws.on_message(receive)
            context.route_web_socket('**/api/v1/events', websocket)

            page.goto(origin, wait_until='networkidle')
            expect(page.locator('#login-form')).to_be_visible()
            expect(page.locator('.planet,.orbit,.orbit-dot')).to_have_count(0)
            mobile_version = json.loads((ROOT / 'apps/mobile/package.json').read_text())['version']
            expect(page.locator('.mobile-edition')).to_have_text('Mobile ' + mobile_version + ' · Cinematic')
            checks.append('Opening login screen has no decorative planet and identifies the current mobile version')
            assert page.locator('body').evaluate('(el) => el.classList.contains("cinematic-mobile")')
            image_path = dist / 'cinematic/penthouse-dusk.webp'
            assert image_path.is_file()
            assert hashlib.sha256(image_path.read_bytes()).hexdigest() == hashlib.sha256((ROOT / 'public/assets/cinematic/penthouse-dusk.webp').read_bytes()).hexdigest()
            assert page.evaluate("async () => {const i=new Image();i.src='/cinematic/penthouse-dusk.webp';await i.decode();return i.naturalWidth>1000;}")
            checks.append('Actual production assets load the same byte-identical dusk scene used by desktop')
            page.screenshot(path=str(output / 'login.png'))
            page.screenshot(path=str(output / 'login-full.png'), full_page=True)

            page.locator('#backend-origin').fill('http://untrusted.example')
            page.locator('#login-password').fill('fixture-password')
            page.locator('#login-totp').fill('123456')
            page.locator('#login-form button[type=submit]').click()
            expect(page.locator('#login-error')).to_contain_text('HTTPS')
            checks.append('Untrusted HTTP backend is rejected by the preserved origin policy')
            page.locator('#backend-origin').fill(origin)
            page.locator('#local-preview-choice').check()
            page.locator('#login-password').fill('incorrect-fixture-password')
            page.locator('#login-form button[type=submit]').click()
            expect(page.locator('#login-error')).to_contain_text('invalid password')
            expect(page.locator('#login-form')).to_be_visible()
            checks.append('Rejected fixture login remains locked with an actionable error')
            page.locator('#login-password').fill('fixture-password')
            page.locator('#login-form button[type=submit]').click()
            expect(page.locator('#content h1')).to_have_text('Command Center')
            expect(page.locator('#connection-badge')).to_contain_text('SYNCED')
            stored = page.evaluate('JSON.stringify({...localStorage})+JSON.stringify({...sessionStorage})')
            assert token not in stored and 'fixture-password' not in stored
            checks.append('Fixture authentication synchronizes the real client without storing password or bearer in browser storage')

            def go(section):
                if section in ('home', 'agents', 'markets', 'research', 'more'):
                    page.locator(f'.bottom-nav [data-page={section}]').click()
                else:
                    page.locator('.bottom-nav [data-page=more]').click()
                    page.locator(f'#content [data-page={section}]').click()
                page.wait_for_timeout(80)

            sections = ('home', 'agents', 'warroom', 'markets', 'research', 'account', 'performance', 'notifications', 'settings', 'signals', 'more')
            for width, height in ((320, 844), (390, 844), (430, 932), (844, 390)):
                page.set_viewport_size({'width': width, 'height': height})
                for section in sections:
                    go(section)
                    assert page.evaluate('() => document.documentElement.scrollWidth <= innerWidth'), f'Overflow: {section}/{width}'
                    assert page.locator('#content h1').is_visible()
                    if section not in ('agents', 'warroom'):
                        expect(page.locator('.planet,.orbit,.orbit-dot')).to_have_count(0)
                    bad_fonts = page.locator('input:not([type=checkbox]),select,textarea').evaluate_all('(els) => els.filter(e => parseFloat(getComputedStyle(e).fontSize)<16).map(e=>e.id)')
                    assert not bad_fonts, f'iOS focus zoom risk: {section}/{width}/{bad_fonts}'
                    short_controls = page.locator('.bottom-nav button,.segmented button,.chart-tools button').evaluate_all(
                        '(els) => els.filter(e=>e.getBoundingClientRect().height<44).map(e=>e.textContent)')
                    assert not short_controls, f'Small touch controls: {section}/{width}/{short_controls}'
                    if width == 390:
                        page.screenshot(path=str(output / f'{section}.png'))
                        page.screenshot(path=str(output / f'{section}-full.png'), full_page=True)
            checks.append('All 11 navigation destinations fit 320/390/430 portrait and 844 landscape; every form field retains 16px text')
            page.set_viewport_size({'width': 390, 'height': 844})
            go('agents')
            assert page.locator('.agent-card .planet').count() == 6
            for index in range(6):
                page.locator(f'[data-agent="{index}"]').click()
                expect(page.locator(f'[data-agent="{index}"]')).to_have_attribute('aria-pressed', 'true')
            checks.append('All six distinct agent planets and selected specialist controls work')
            page.emulate_media(reduced_motion='reduce')
            assert page.locator('.agent-card .planet').evaluate_all('(els) => els.map(el => getComputedStyle(el).animationName)') == ['none'] * 6
            checks.append('Reduced-motion setting disables animation on all six specialist planets')
            page.emulate_media(reduced_motion='no-preference')
            go('warroom')
            expect(page.locator('#content')).to_contain_text('no model response was generated')
            page.locator('#chat-message').fill(private_marker)
            version += 1
            for ws in sockets:
                ws.send(json.dumps({'type': 'snapshot', 'snapshot': snapshot()}))
            page.wait_for_timeout(100)
            expect(page.locator('#chat-message')).to_be_focused()
            expect(page.locator('#chat-message')).to_have_value(private_marker)
            page.locator('#chat-form button[type=submit]').click()
            expect(page.locator('.message.mine')).to_contain_text(private_marker)
            assert page.locator('.agent-message').count() == 0
            checks.append('Typing survives a pushed snapshot; discussion submits with deduplication and invents no AI reply')
            go('markets')
            page.wait_for_function("() => Boolean(document.querySelector('#market-chart')?.data?.[0]?.type==='candlestick')")
            # Plotly renders financial traces through its SVG box layer.
            expect(page.locator('#market-chart .boxlayer path').first).to_be_visible()
            expect(page.locator('#market-chart')).not_to_contain_text('Rendering provider candles')
            page.locator('#indicator').select_option('RSI')
            page.wait_for_function("() => document.querySelector('#market-chart')?.data?.some(x=>x.name==='RSI14')")
            page.locator('#chart-style').select_option('line')
            page.wait_for_function("() => document.querySelector('#market-chart')?.data?.[0]?.type==='scatter'")
            page.locator('#chart-style').select_option('candles')
            zoom = page.evaluate("async () => {const n=document.querySelector('#market-chart');await window.Plotly.relayout(n,{'xaxis.range':[n.data[0].x[30],n.data[0].x[59]]});return JSON.stringify(n.layout.xaxis.range)}")
            page.locator('#connection-badge').click()
            page.wait_for_timeout(100)
            assert page.evaluate("() => JSON.stringify(document.querySelector('#market-chart').layout.xaxis.range)") == zoom
            checks.append('Real Plotly SVG candles, RSI and chart styles render fixture history; zoom survives refresh')
            go('signals')
            expect(page.locator('.signal-card')).to_have_count(1)
            expect(page.locator('#content')).to_contain_text('invalid signal record')
            page.locator('.signal-card > details > summary').click()
            expect(page.locator('.signal-votes section')).to_have_count(7)
            page.locator('[data-action=signals-start]').click()
            expect(page.locator('.signal-scout .pill')).to_have_text('waiting')
            page.locator('[data-action=signals-pause]').click()
            expect(page.locator('.signal-scout .pill')).to_have_text('paused')
            assert [x['operation'] for x in commands if x['operation'].startswith('signals.')] == ['signals.start', 'signals.pause']
            page.locator('[data-signal-chart]').click()
            expect(page.locator('#market-symbol')).to_have_value('#Intel.FIXTURE')
            expect(page.locator('#timeframe')).to_have_value('5m')
            page.wait_for_function("() => document.querySelector('#market-chart')?.layout?.shapes?.length===3")
            shapes = page.locator('#market-chart').evaluate('(e) => e.layout.shapes')
            assert [shape['y0'] for shape in shapes] == [105, 98, 115]
            assert all(shape['editable'] is False for shape in shapes)
            visible_range = page.locator('#market-chart').evaluate('(e) => e.layout.yaxis.range')
            assert visible_range[0] < signal['stop'] < signal['target'] < visible_range[1]
            assert page.locator('#market-chart').evaluate('(e) => e.layout.plot_bgcolor') == '#000000'
            expect(page.locator('.signal-chart-notice')).to_contain_text('no order placed')
            page.screenshot(path=str(output / 'signal-chart.png'), full_page=True)
            page.locator('[data-action=signal-clear]').click()
            page.wait_for_function("() => document.querySelector('#market-chart')?.layout?.shapes?.length===0")
            checks.append('Signals renders only seven approved fixtures, preserves Why votes, controls Scout through authenticated idempotent commands and opens exact stock context with readonly levels on a black Plotly chart')
            market_unavailable = True
            page.locator('#market-form button[type=submit]').click()
            expect(page.locator('#content')).to_contain_text('provider temporarily unavailable')
            expect(page.locator('#market-chart')).to_contain_text('No historical candles')
            assert page.locator('#market-chart .boxlayer path').count() == 0
            expect(page.locator('.quote-card h2')).to_have_text('—')
            checks.append('Failed feed requests clear old chart/price and show explicit unavailable data')
            go('performance')
            expect(page.locator('#content')).to_contain_text('17.25')
            expect(page.locator('#content')).not_to_contain_text('777777')
            expect(page.locator('[data-page=paper],[data-scope=paper],[data-action=paper-toggle]')).to_have_count(0)
            checks.append('Performance uses the provider fixture window and never relabels archived simulated values as actual returns')
            go('account')
            expect(page.locator('#content')).to_contain_text('Desktop authorization active')
            expect(page.locator('#content')).to_contain_text('EURUSD.FIXTURE')
            expect(page.locator('#content')).to_contain_text('unknown')
            expect(page.locator('[data-action=live-start]')).to_have_count(0)
            before = len(commands)
            page.locator('[data-action=live-stop]').click()
            expect(page.locator('#confirm-dialog')).to_be_visible()
            page.locator('#confirm-dialog [value=cancel]').click()
            assert len(commands) == before
            page.locator('[data-action=live-stop]').click()
            page.locator('#confirm-dialog [value=confirm]').click()
            expect(page.locator('#content')).to_contain_text('Live session stopped')
            assert commands[-1]['operation'] == 'live.stop' and commands[-1]['payload'] == {}
            assert all(command['operation'] != 'live.start' and not command['operation'].startswith('paper.') for command in commands)
            checks.append('Phone observes desktop live status and can only stop after confirmation; cancellation sends nothing and no order or start permission is exported')
            go('home')
            for ws in sockets:
                ws.close(code=1001)
            page.evaluate('window.dispatchEvent(new Event("offline"))')
            expect(page.locator('#connection-badge')).to_contain_text('OFFLINE')
            page.evaluate('window.dispatchEvent(new Event("online"))')
            page.locator('#connection-badge').click()
            expect(page.locator('#connection-badge')).to_contain_text('SYNC', timeout=15000)
            checks.append('Offline and reconnect indicators remain distinct from authenticated synchronized state')
            go('settings')
            page.locator('[data-action=logout]').click()
            page.locator('#confirm-dialog [value=confirm]').click()
            expect(page.locator('#login-form')).to_be_visible()
            assert private_marker not in page.locator('body').inner_text()
            assert page.locator('.agent-message,.thesis,#market-chart').count() == 0
            expect(page.locator('.planet,.orbit,.orbit-dot')).to_have_count(0)
            checks.append('Confirmed logout removes private discussions, research, charts and authenticated views')
            assert not errors, errors
            checks.append('No uncaught JavaScript errors in production bundle')
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
    report = {'passed': len(checks), 'checks': checks, 'page_errors': errors, 'fixture_api': True,
              'test_type': 'Real Chromium touch rendering of production web assets; isolated synthetic API fixtures',
              'native_iphone_verified': False, 'real_provider_verified': False, 'financial_transactions': 0,
              'production_entry_sha256': hashlib.sha256((dist / 'index.html').read_bytes()).hexdigest(),
              'scene_sha256': hashlib.sha256((dist / 'cinematic/penthouse-dusk.webp').read_bytes()).hexdigest(),
              'asset_directory': str(dist), 'limitations': ['No physical iPhone, Keychain, Face ID or real account/provider acceptance']}
    (output / 'report.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--dist', type=Path, default=ROOT / 'apps/mobile/dist')
    parser.add_argument('--output', type=Path, default=Path('/workspace/iphone-cinematic-preview'))
    args = parser.parse_args()
    run(args.dist.resolve(), args.output.resolve())
