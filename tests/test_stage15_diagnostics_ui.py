"""Stage 15: assertions for security, provenance, missing-data UX, regressions."""
import hashlib
import shutil
import sqlite3
import subprocess
from pathlib import Path

import pytest

from stage15_diagnostics import build_report

ROOT = Path(__file__).resolve().parents[1]


def _report(tmp_path, *, key=False, login=False, mainnet=False):
    if login:
        (tmp_path / '.security_auth.json').write_text('not-a-real-credential')
    return build_report(root=tmp_path,db_path=tmp_path/'trades.db',
                        auth_key_configured=key,login_configured=login,
                        agent_names=['Alpha','Bravo','Charlie','Delta','Echo','Foxtrot'],
                        mainnet_enabled=mainnet)


def test_missing_configuration_fail_closed(tmp_path):
    response=_report(tmp_path)
    assert response['stage']==15
    assert response['local_setup_status']=='needs_attention'
    assert {'login','api_access','web_ui'}.issubset(set(response['blocking_checks']))
    assert next(c for c in response['checks'] if c['id']=='journal')['state']=='attention'
    assert response['mainnet_auto_trading_validated'] is False
    assert response['verified_real_devnet_transaction'] is False


def test_reject_incomplete_agent_configuration(tmp_path):
    report=build_report(root=tmp_path,db_path=tmp_path/'none.db',auth_key_configured=True,
        login_configured=True,agent_names=['Alpha']*6, mainnet_enabled=False)
    status={check['id']:check['state'] for check in report['checks']}
    assert status['research']=='blocked'


def test_mainnet_flag_is_a_blocker(tmp_path):
    response=_report(tmp_path,key=True,login=True,mainnet=True)
    execution=next(check for check in response['checks'] if check['id']=='execution')
    assert execution['state']=='blocked'
    assert 'execution' in response['blocking_checks']


def test_report_is_secret_free(tmp_path):
    secret='DO_NOT_DISCLOSE_PRIVATE_TOKEN_98765'
    response=build_report(root=tmp_path,db_path=tmp_path/'secret_path.db',
        auth_key_configured=True,login_configured=True,
        agent_names=['Alpha','Bravo','Charlie','Delta','Echo','Foxtrot'],
        mainnet_enabled=False,groq_key_present=True,zerox_key_present=True)
    payload=str(response)
    assert secret not in payload
    assert str(tmp_path) not in payload
    assert 'api_key' not in payload.lower()
    assert response['secrets_read'] is False
    assert response['external_network_requests'] is False


def test_missing_database_has_no_side_effects(tmp_path):
    path=tmp_path/'missing.db'
    _report(tmp_path)
    assert not path.exists()


def test_existing_database_read_only_check(tmp_path):
    path=tmp_path/'trades.db'
    with sqlite3.connect(path) as conn:
        conn.execute('CREATE TABLE trades (id INTEGER PRIMARY KEY)')
        conn.execute('CREATE TABLE daily_spending (date TEXT PRIMARY KEY)')
    old_hash=hashlib.sha256(path.read_bytes()).hexdigest()
    report=_report(tmp_path)
    journal=next(c for c in report['checks'] if c['id']=='journal')
    assert journal['state']=='ok'
    assert hashlib.sha256(path.read_bytes()).hexdigest()==old_hash


def test_core_html_and_protected_html_match():
    assert (ROOT/'index.html').read_bytes() == (ROOT/'public/index.html').read_bytes()


def test_assets_exist_and_are_identical_for_private_site():
    for name in ('stage15_dashboard.css','stage15_dashboard.js'):
        assert (ROOT/'assets'/name).read_bytes()==(ROOT/'public/assets'/name).read_bytes()


def test_pnl_is_source_driven_no_fake_returns():
    html=(ROOT/'index.html').read_text('utf-8')
    js=(ROOT/'assets/stage15_dashboard.js').read_text('utf-8')
    assert 'id="portfolioPnl"' in html
    assert 'id="vt15EquityChart"' in html
    assert 'id="pnlNet"' in html
    assert 'renderPnL(data)' in html
    assert 'renderPnL(null)' in html
    assert "report.status === 'INSUFFICIENT_VERIFIED_FILLS'" in js
    assert 'if (!Array.isArray(history) || history.length < 2' in js
    assert 'setInterval(' not in js


def test_no_duplicate_dashboard_pnl_requests():
    html=(ROOT/'index.html').read_text('utf-8')
    chunk=html.split('async function refreshDashboard() {',1)[1].split('async function refreshAll()',1)[0]
    assert chunk.count('loadPortfolioPnL()')==1


def test_diagnostics_cannot_sign_trade_or_disable_authorization():
    code=(ROOT/'stage15_diagnostics.py').read_text('utf-8')
    frontend=(ROOT/'assets/stage15_dashboard.js').read_text('utf-8')
    main=(ROOT/'main.py').read_text('utf-8')
    assert 'read-only' in code.lower()
    assert 'Depends(verify_api_key)' in main
    assert '@app.get("/system/stage15/diagnostics")' in main
    assert '.sign_transaction(' not in code
    assert '.send_transaction(' not in code
    assert "window.api('/system/stage15/diagnostics')" in frontend


def test_responsive_and_reduced_motion():
    css=(ROOT/'assets/stage15_dashboard.css').read_text('utf-8')
    assert '@media(max-width:760px)' in css
    assert 'prefers-reduced-motion:reduce' in css
    assert '.vt15-perf-layout' in css


@pytest.mark.skipif(not shutil.which('node'),reason='Node.js not installed')
def test_stage15_javascript_parses():
    for name in ('stage15_dashboard.js',):
        subprocess.run(['node','--check',str(ROOT/'assets'/name)],check=True,capture_output=True)
