"""Desktop motion acceptance using production assets and isolated empty API fixtures.

No account/provider credentials or financial actions. Requires Playwright and a
Chromium executable (VT_TEST_CHROMIUM, default /usr/bin/chromium). These bounded
headless observations do not establish physical Windows/GPU frame rates.
"""
from __future__ import annotations
import argparse
import functools
import hashlib
import http.server
import json
import os
from pathlib import Path
import subprocess
import threading
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def run(output: Path):
    output.mkdir(parents=True, exist_ok=True)
    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *_):
            pass
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(QuietHandler, directory=str(ROOT / 'public')))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    fixture = {
        'health': {'execution_locked': True, 'live_execution_enabled': False, 'monitoring': False, 'provider_configured': False},
        'account': {}, 'positions': [], 'markets': {}, 'warroom': [], 'paper': None, 'performance': {},
        'agents': [{'name': name, 'status': 'stopped'} for name in ('Alpha', 'Bravo', 'Charlie', 'Delta', 'Echo', 'Foxtrot')],
        'connection': {'provider': 'none', 'health': 'disconnected'},
    }
    checks, samples, errors = [], [], []
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.getenv('VT_TEST_CHROMIUM', '/usr/bin/chromium'), args=['--no-sandbox', '--disable-dev-shm-usage'])
            page = browser.new_page(viewport={'width': 1440, 'height': 1000})
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.add_init_script("""sessionStorage.setItem('vt_session','ISOLATED-MOTION-FIXTURE');
                window.__motionPaints=0;const clear=CanvasRenderingContext2D.prototype.clearRect;
                CanvasRenderingContext2D.prototype.clearRect=function(...args){
                    if(this.canvas.id==='v11-agent-canvas')window.__motionPaints++;
                    return clear.apply(this,args);
                };""")
            def api(route):
                assert route.request.method == 'GET', 'Motion test must not submit a state-changing command'
                path = route.request.url.split('/api/final/', 1)[1].split('?')[0]
                route.fulfill(json={'health': {'status': 'ok'}, 'auth/status': {'initialized': True},
                                    'state': fixture, 'warroom': {'messages': []},
                                    'settings/ai': {'provider': 'unconfigured', 'model': ''}}.get(path, {}))
            page.route('**/api/final/**', api)
            page.goto(f'http://127.0.0.1:{server.server_port}/final.html', wait_until='networkidle')
            expect(page.locator('#auth-dialog')).not_to_be_visible()
            scene = page.locator('.cinematic-scene').evaluate('(el)=>getComputedStyle(el).backgroundImage')
            assert 'gradient(' in scene and 'url(' not in scene
            for selector in ('.panel', '.metric'):
                filters = page.locator(selector).evaluate_all('(els)=>els.map(el=>getComputedStyle(el).backdropFilter)')
                assert filters and set(filters) == {'none'}
            checks.append('Desktop uses a static CSS environment and avoids large panel backdrop filters')
            page.screenshot(path=str(output / 'command.png'))
            page.locator('.nav[data-page=agents]').click()
            page.wait_for_function('window.VT_V11_AGENTS.ready()')
            expect(page.locator('#const-stage .node')).to_have_count(6)
            def settle():
                page.evaluate('()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))')
                page.wait_for_timeout(100)
            def sample(label):
                start = page.evaluate('window.__motionPaints')
                before = page.locator('#v11-agent-canvas').evaluate('(c)=>c.toDataURL()')
                page.wait_for_timeout(1500)
                end = page.evaluate('window.__motionPaints')
                after = page.locator('#v11-agent-canvas').evaluate('(c)=>c.toDataURL()')
                result = {'label': label, 'duration_ms': 1500, 'canvas_repaints': end-start, 'pixels_changed': before != after}
                samples.append(result)
                return result
            settle()
            animated = sample('animated_agents')
            assert animated['canvas_repaints'] > 1 and animated['pixels_changed']
            checks.append('Six original V11 worlds render and animate when motion is enabled')
            page.locator('#motion').click()
            settle()
            paused = sample('paused_agents')
            assert paused['canvas_repaints'] == 0 and not paused['pixels_changed']
            checks.append('User pause stops canvas repaint work without hiding the worlds')
            before = page.locator('#v11-agent-canvas').evaluate('(c)=>c.toDataURL()')
            page.locator('#const-stage .node[data-agent="3"]').click()
            settle()
            expect(page.locator('#world-name')).to_have_text('Delta')
            assert before != page.locator('#v11-agent-canvas').evaluate('(c)=>c.toDataURL()')
            assert sample('selected_while_paused')['canvas_repaints'] == 0
            page.set_viewport_size({'width': 1180, 'height': 850})
            settle()
            canvas = page.locator('#v11-agent-canvas')
            assert canvas.evaluate('(c)=>Math.abs(c.width-c.getBoundingClientRect().width*Math.min(2,devicePixelRatio))<2')
            assert sample('resized_while_paused')['canvas_repaints'] == 0
            checks.append('Selection and resizing repaint once while paused and then return to idle')
            page.locator('#motion').click()
            page.emulate_media(reduced_motion='reduce')
            settle()
            reduced = sample('dynamic_reduced_motion')
            assert reduced['canvas_repaints'] == 0 and not reduced['pixels_changed']
            page.emulate_media(reduced_motion='no-preference')
            settle()
            assert sample('restored_motion')['pixels_changed']
            checks.append('Changing OS reduced motion takes effect immediately and can restore animation')
            page.screenshot(path=str(output / 'agents.png'))
            page.locator('.nav[data-page=command]').click()
            settle()
            assert sample('hidden_agent_page')['canvas_repaints'] == 0
            page.locator('.nav[data-page=agents]').click()
            settle()
            assert sample('returned_agent_page')['pixels_changed']
            checks.append('Hidden agent workspace suspends repaint work and resumes when visible')
            assert not errors, errors
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
    report = {'passed': len(checks), 'checks': checks, 'samples': samples, 'page_errors': errors,
              'source_commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
              'asset_sha256': {name: hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in ('public/assets/cinematic.css', 'public/assets/v11-worlds.js')},
              'test_type': 'Production assets in headless Chromium; isolated empty API fixtures',
              'real_provider_calls': 0, 'financial_transactions': 0,
              'limitations': ['Not physical Windows/Electron GPU evidence', 'Bounded sample; no frame-rate guarantee']}
    (output/'report.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    run(parser.parse_args().output)
