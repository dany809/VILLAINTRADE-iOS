"""Touch-browser acceptance of shipped assets using explicit isolated API fixtures.

No provider/broker/iPhone integration is asserted. Run after npm run build.
"""
import functools
import http.server
import json
from pathlib import Path
import threading
import time
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

MOBILE = Path(__file__).resolve().parents[1]
OUTPUT = Path('/workspace/signals-feed-mobile-preview')

def run():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    now = time.time()
    candidate = {'scope': 'candidate', 'checked_at': now - 30, 'market': 'crypto', 'symbol': '#ALGOUSDr',
                 'provider': 'mt5', 'timeframe': '5m', 'code': 'PROVIDER_DATA_INVALID',
                 'validation_reason': 'timestamp_invalid', 'detail': 'Engineering fixture: invalid market timestamp.',
                 'hint': 'Fixture hint <img src=x onerror=alert(1)>', 'provider_timestamp_raw': 0}
    rows = [{**candidate, 'checked_at': now - 30 + i} for i in range(12)]
    state = {'scout': {'status': 'scanning', 'enabled': True, 'running': True, 'last_candidate': candidate,
                      'last_error': None, 'current': {'market': 'stocks', 'symbol': '#OTHER_FIXTURE', 'timeframe': '5m'}},
             'coverage': {'eligible': 50, 'scanned': 12, 'blocked': 12,
                          'per_market': {'crypto': {'eligible': 25, 'scanned': 12, 'blocked': 12}}},
             'config': {'markets': ['crypto', 'stocks']}, 'diagnostics': rows, 'signals': [], 'total': 0}
    snapshot = {'state': {'health': {'execution_locked': True}, 'account': {}, 'positions': [], 'paper': {}},
                'version': 1, 'cursor': 1, 'server_time': now}
    token = 'ISOLATED-BROWSER-SESSION-FIXTURE'
    checks, errors = [], []
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *_): pass
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Quiet, directory=str(MOBILE / 'dist')))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = 'http://127.0.0.1:' + str(server.server_port)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path='/usr/bin/chromium', args=['--no-sandbox'])
            context = browser.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True, service_workers='block')
            page = context.new_page()
            page.on('pageerror', lambda error: errors.append(str(error)))
            def api(route):
                path = urlsplit(route.request.url).path.removeprefix('/api/v1')
                if path == '/auth/login': result = {'token': token, 'expires_at': now + 3600}
                elif route.request.headers.get('authorization') != 'Bearer ' + token:
                    route.fulfill(status=401, json={'detail': 'Fixture authentication required'}); return
                elif path == '/sync/snapshot': result = snapshot
                elif path == '/signals/state': result = state
                else: route.fulfill(status=404, json={'detail': 'Unsupported engineering fixture endpoint'}); return
                route.fulfill(json=result)
            context.route('**/api/v1/**', api)
            context.route_web_socket('**/api/v1/events', lambda ws: ws.on_message(lambda _: ws.send(json.dumps({'type': 'snapshot', 'snapshot': snapshot}))))
            page.goto(origin)
            page.locator('#backend-origin').fill(origin)
            page.locator('#local-preview-choice').check()
            page.locator('#login-password').fill('fixture-password')
            page.locator('#login-totp').fill('123456')
            page.locator('#login-form button[type=submit]').click()
            page.locator('.bottom-nav [data-page=more]').click()
            page.locator('#content [data-page=signals]').click()
            expect(page.locator('.signal-health')).to_contain_text('Last withheld candidate')
            assert not page.locator('.signal-health').evaluate('(e) => e.classList.contains("error")')
            expect(page.locator('.signal-current')).to_contain_text('#OTHER_FIXTURE')
            expect(page.locator('.signal-scout .pill')).to_have_text('scanning')
            expect(page.locator('[data-signal-chart]')).to_have_count(0)
            checks.append('Withheld candidate remains neutral while actual scan status and current instrument remain visible; no signal is invented')
            page.locator('#signal-diagnostics-summary').click()
            expect(page.locator('.signal-diagnostic')).to_have_count(1)
            expect(page.locator('.signal-diagnostics-count')).to_contain_text('12 recorded checks · 1 distinct issue')
            expect(page.locator('.signal-diagnostic pre:visible')).to_have_count(0)
            assert page.locator('.signal-diagnostic img,.signal-health img').count() == 0
            page.locator('.signal-diagnostic summary').click()
            assert json.loads(page.locator('.signal-diagnostic pre').text_content()) == rows
            checks.append('Repeated timestamp failures group with exact safe original records available only when expanded')
            for width, height in ((320, 844), (390, 844), (430, 932), (844, 390)):
                page.set_viewport_size({'width': width, 'height': height})
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), f'Overflow at {width}'
                page.screenshot(path=str(OUTPUT / f'diagnostics-{width}.png'), full_page=True)
            checks.append('Expanded diagnostics fit 320, 390, 430 portrait and 844 landscape touch viewports')
            page.set_viewport_size({'width': 390, 'height': 844})
            focused_id = page.locator('.signal-diagnostic summary').get_attribute('id')
            page.locator('#' + focused_id).focus()
            state['coverage'] = {**state['coverage'], 'eligible': 51}
            page.wait_for_function("() => document.querySelector('.signal-coverage b').textContent==='51'", timeout=12000)
            expect(page.locator('#' + focused_id)).to_be_focused()
            assert page.locator('#' + focused_id).evaluate('(e) => e.parentElement.open')
            checks.append('Foreground polling preserves expanded technical evidence and keyboard focus after changed state')
            page.locator('.signal-diagnostic pre').scroll_into_view_if_needed()
            page.screenshot(path=str(OUTPUT / 'technical-details-viewport.png'))
            state['scout']['last_error'] = {'scope': 'provider', 'code': 'AI_AUTH', 'detail': 'Fixture credential rejected', 'hint': 'Review the provider configuration on desktop.'}
            page.locator('[data-action=signals-refresh]').click()
            expect(page.locator('.signal-health')).to_contain_text('AI provider needs attention')
            assert page.locator('.signal-health').evaluate('(e) => e.classList.contains("error")')
            assert '{' not in page.locator('.signal-health').inner_text()
            checks.append('Genuine provider failure takes priority and remains an error with supplied actionable text')
            state['scout']['last_error'] = {'scope': 'worker', 'detail': 'Fixture worker failure'}
            page.locator('[data-action=signals-refresh]').click()
            expect(page.locator('.signal-health')).to_contain_text('Scanner needs attention')
            checks.append('Genuine worker failure is distinguished from an unavailable instrument')
            assert not errors, errors
            checks.append('Production bundle has no uncaught JavaScript errors; synthetic fixture only, no orders')
            browser.close()
    finally:
        server.shutdown(); server.server_close()
    report = {'passed': len(checks), 'checks': checks, 'page_errors': errors, 'fixture_api': True,
              'native_iphone_verified': False, 'real_provider_verified': False, 'financial_transactions': 0,
              'mobile_version': json.loads((MOBILE / 'package.json').read_text())['version']}
    (OUTPUT / 'report.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))

if __name__ == '__main__': run()
