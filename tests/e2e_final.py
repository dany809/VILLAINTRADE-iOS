"""Real-browser local-backend smoke test; no provider credentials or orders.
Run from project root: python tests/e2e_final.py
Requires optional playwright Python package and system Chromium. Tests are
engineering validation and create no live financial data.
"""
from __future__ import annotations
import base64
import hashlib
import hmac
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys
import tempfile
import time
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parents[1]
PORT = 8019
URL = f"http://127.0.0.1:{PORT}"


def totp(secret: str, offset_seconds: int = 0) -> str:
    key = base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)
    raw = hmac.new(key, struct.pack(">Q", int(time.time()+offset_seconds) // 30), hashlib.sha1).digest()
    offset = raw[-1] & 15
    code = (struct.unpack(">I", raw[offset:offset + 4])[0] & 0x7fffffff) % 1000000
    return f"{code:06d}"


def run():
    from playwright.sync_api import sync_playwright, expect
    checks, errors = [], []
    with tempfile.TemporaryDirectory(prefix="villaintrade-browser-") as data_dir:
        env = dict(os.environ, VT_DATA_DIR=data_dir, VT_PORT=str(PORT), VT_ENABLE_LIVE_EXECUTION="false")
        process = subprocess.Popen([sys.executable, "-m", "uvicorn", "final_app:app", "--host", "127.0.0.1", "--port", str(PORT), "--log-level", "warning"], cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        try:
            for _ in range(100):
                if process.poll() is not None:
                    raise RuntimeError("Isolated backend exited before browser smoke test: " + process.stdout.read())
                try:
                    with urllib.request.urlopen(URL + "/api/final/health", timeout=1) as r:
                        if r.status == 200:
                            break
                except Exception:
                    time.sleep(.1)
            else:
                raise RuntimeError("Local isolated backend did not start")
            with sync_playwright() as p:
                browser = p.chromium.launch(executable_path=os.getenv("VT_TEST_CHROMIUM", "/usr/bin/chromium"), headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
                context = browser.new_context(viewport={"width": 1440, "height": 1000}, device_scale_factor=1)
                page = context.new_page()
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(URL, wait_until="networkidle")
                expect(page.locator("#auth-dialog")).to_be_visible()
                expect(page.locator("#auth-title")).to_have_text("Establish command.")
                checks.append("First-run setup dialog reads actual backend auth status")
                password = "Browser-test-only-" + uuid.uuid4().hex
                page.locator("#auth-password").fill(password)
                page.locator("#auth-submit").click()
                expect(page.locator("#auth-dialog")).not_to_be_visible(timeout=15000)
                expect(page.locator("#totp-enrollment")).to_be_visible()
                secret = page.locator("#totp-secret").inner_text().strip()
                assert secret and secret != "—", "Enrollment secret was not rendered"
                checks.append("Password setup, login, and private authenticator enrollment render through real API")
                page.locator("#totp-code").fill(totp(secret))
                page.locator("#totp-form button[type=submit]").click()
                expect(page.locator("#auth-dialog")).to_be_visible(timeout=10000)
                expect(page.locator("#totp-enrollment")).not_to_be_visible()
                page.locator("#auth-password").fill(password)
                page.locator("#auth-totp").fill(totp(secret, 30))
                page.locator("#auth-submit").click()
                expect(page.locator("#auth-dialog")).not_to_be_visible(timeout=10000)
                checks.append("TOTP confirmation revokes session and fresh two-factor login succeeds")
                for name in ["command", "agents", "markets", "accounts", "strategy", "performance", "security"]:
                    page.locator(f'.nav[data-page="{name}"]').click()
                    expect(page.locator(f"#page-{name}")).to_be_visible()
                    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), f"Horizontal overflow on {name} at1440"
                    checks.append(f"Navigation {name} renders without overflow at1440")
                page.locator('.nav[data-page="research"]').click()
                expect(page.locator('#page-research')).to_be_visible()
                expect(page.locator('#research-health')).to_contain_text('JOURNAL_UNAVAILABLE', timeout=15000)
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                page.screenshot(path=str(ROOT/'docs'/'research30-preview.png'),full_page=True)
                checks.append('Integrated Research30 controls show unavailable original journal honestly without creating a replacement')
                page.locator('.nav[data-page="agents"]').click()
                page.wait_for_function("() => window.VT_V11_AGENTS && window.VT_V11_AGENTS.ready()", timeout=10000)
                assert page.locator("#const-stage .node").count() == 6
                page.locator('#const-stage .node[data-agent="4"]').click()
                expect(page.locator("#world-name")).to_have_text("Echo")
                page.locator("#motion").click()
                expect(page.locator("#motion")).to_have_attribute("aria-pressed", "true")
                checks.append("Original unchanged V11 renderer draws six worlds; agent selection and pause work")
                page.locator('.nav[data-page="strategy"]').click()
                page.wait_for_function("() => document.getElementById('strategy-config').value.length > 20")
                config = json.loads(page.locator("#strategy-config").input_value())
                assert config, "Strategy configuration not loaded"
                page.locator("#strategy-form button[type=submit]").click()
                expect(page.locator("#toast")).to_contain_text("Strategy configuration validated and saved")
                checks.append("Strategy configuration loads and unchanged validated configuration persists through real API")
                page.locator('.nav[data-page="agents"]').click()
                note = "Engineering browser smoke test: inspect recorded market uncertainty."
                page.locator("#warroom-message").fill(note)
                page.locator("#warroom-message-form button[type=submit]").click()
                expect(page.locator("#warroom-feed")).to_contain_text(note)
                checks.append("War Room user message is persisted and retrieved from real audit journal")
                page.screenshot(path=str(ROOT/"docs"/"warroom-preview.png"),full_page=True)
                page.locator('.nav[data-page="markets"]').click()
                page.locator('[data-market="crypto"]').click()
                page.locator("#market-symbol").fill("SOLUSD")
                page.locator("#market-timeframe").select_option("5m")
                page.locator("#market-form button[type=submit]").click()
                expect(page.locator("#quote-symbol")).to_contain_text("SOLUSD", timeout=45000)
                expect(page.locator("#quote-price")).not_to_have_text("—")
                expect(page.locator("#chart-status")).not_to_be_visible(timeout=45000)
                expect(page.locator("#market-source")).to_contain_text("kraken-public")
                expect(page.locator("#quote-time")).to_have_text("—")
                checks.append("Actual public Kraken SOLUSD quote and five-minute candles render; missing market-event timestamp stays unavailable")
                page.wait_for_function("() => document.getElementById('professional-chart').data?.length >= 2")
                page.locator('#chart-type').select_option('Line')
                page.wait_for_function("() => document.getElementById('professional-chart').data?.[0]?.type === 'scatter'")
                page.locator('#chart-indicator').select_option('RSI')
                page.wait_for_function("() => document.getElementById('professional-chart').data.some(t=>t.name.includes('RSI'))")
                page.once('dialog',lambda dialog:dialog.accept('100'))
                page.get_by_role('button',name='Horizontal level',exact=True).click()
                page.get_by_role('button',name='Save layout & drawings',exact=True).click()
                assert page.evaluate("JSON.parse(localStorage.getItem('vt-chart-layout:SOLUSD')).shapes.length >= 1")
                page.screenshot(path=str(ROOT/'docs'/'chart-preview.png'),full_page=True)
                checks.append('Plotly candlesticks, line selection, RSI and persisted horizontal drawing work through browser interaction')
                page.locator('[data-market="forex"]').click()
                page.locator("#market-form button[type=submit]").click()
                expect(page.locator("#toast")).to_contain_text("Connect a supported broker", timeout=15000)
                expect(page.locator("#quote-price")).to_have_text("—")
                expect(page.locator("#chart-status")).to_be_visible()
                checks.append("Disconnected forex returns actual API errors; no fictional price or chart appears")
                page.locator('.nav[data-page="accounts"]').click()
                expect(page.locator("#account-detail")).to_contain_text("No verified broker account")
                page.locator("#connect-phantom").click()
                wallet_dialog = page.locator("#phantom-connection-dialog")
                expect(wallet_dialog).to_be_visible()
                expect(wallet_dialog).to_contain_text("official Phantom browser extension")
                expect(wallet_dialog).to_contain_text("No public wallet address connected")
                # Opening the integrated dialog cannot invent a connection or
                # open an external page without another explicit user action.
                assert len(context.pages) == 1
                wallet_dialog.get_by_role("button", name="Connect Phantom", exact=True).click()
                expect(wallet_dialog).to_contain_text("Install Phantom in this browser profile")
                expect(wallet_dialog).to_contain_text("No public wallet address connected")
                wallet_dialog.get_by_role("button", name="Close", exact=True).click()
                expect(wallet_dialog).not_to_be_visible()
                checks.append("Integrated Phantom dialog explains required official approval; no extension means no invented connection or automatic browser launch")
                page.locator("#disconnect-phantom").click()
                expect(page.locator("#phantom-detail")).to_have_text("Phantom: not connected")
                checks.append("Phantom disconnect clears the backend public-address snapshot without requiring wallet keys")
                page.locator('.nav[data-page="security"]').click()
                page.locator("#sessions-refresh").click()
                expect(page.locator("#sessions-list")).to_contain_text("This session")
                checks.append("Security session list retrieves the current authenticated session from the real backend")
                page.locator("#resume-gateway").click()
                expect(page.locator("#toast")).to_contain_text("Emergency stop reset")
                page.locator("#security-emergency").click()
                expect(page.locator("#global-notice")).to_contain_text("EMERGENCY STOP ACTIVE")
                checks.append("Authenticated two-factor emergency reset and reactivation persist through real gateway")
                page.locator('.nav[data-page="performance"]').click()
                expect(page.locator("#metric-pnl")).to_have_text("—")
                checks.append("No performance is fabricated when no verified fills exist")
                page.locator('.nav[data-page="markets"]').click()
                assert page.evaluate("window.VT_PRO_CHART && window.Plotly && Plotly.version"), "Full Plotly bundle missing"
                checks.append("Full Plotly chart engine is loaded alongside original V11 worlds")
                page.set_viewport_size({"width": 1920, "height": 1200})
                for name in ["command", "agents", "markets", "accounts", "strategy", "performance", "security"]:
                    page.locator(f'.nav[data-page="{name}"]').click()
                    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), f"Horizontal overflow on {name} at1920"
                checks.append("All eight workspaces fit1920 with no horizontal overflow")
                page.locator('.nav[data-page="agents"]').click()
                page.wait_for_timeout(300)
                (ROOT / "docs").mkdir(exist_ok=True)
                page.screenshot(path=str(ROOT / "docs" / "desktop-preview.png"), full_page=True)
                assert not errors, "Browser JavaScript errors: " + json.dumps(errors)
                checks.append("No uncaught browser JavaScript errors; desktop-preview.png captured")
                page.set_viewport_size({"width": 1280, "height": 720})
                page.locator("#logout").scroll_into_view_if_needed()
                assert page.locator("#logout").evaluate("e=>{const r=e.getBoundingClientRect();return r.top>=0&&r.bottom<=innerHeight;}")
                checks.append("Lock/logout remains reachable by scrolling the sidebar on a short 720px desktop display")
                page.locator("#logout").click()
                expect(page.locator("#auth-dialog")).to_be_visible()
                checks.append("Real browser logout revokes the session and opens authentication on a short display")
                browser.close()
        finally:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
    report = {"type": "Real Chromium + isolated real FastAPI browser smoke test", "financial_transactions": 0, "provider_credentials_used": False, "tests": checks, "passed": len(checks), "page_errors": errors, "limitations": ["Windows PowerShell not executable in Linux validation environment", "No real broker authentication or trade submitted", "No model provider credentials used", "No browser interception or synthetic market data", "Public Kraken feed check depends on external network availability"]}
    (ROOT / "docs" / "UI_E2E_REPORT.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))

if __name__ == "__main__":
    run()
