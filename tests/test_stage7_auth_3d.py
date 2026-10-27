"""Offline Stage 7 regression tests; do not send, sign, or create transactions."""
from pathlib import Path
import ast
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / 'index.html').read_text(encoding='utf-8')
PY = (ROOT / 'main.py').read_text(encoding='utf-8')
JS = (ROOT / 'assets' / 'agent_command_center.js').read_text(encoding='utf-8')
CSS = (ROOT / 'assets' / 'agent_command_center.css').read_text(encoding='utf-8')


def test_3d_selfcontained_in_html():
    assert HTML.count('id="vt3d-inline-renderer"') == 1
    assert HTML.count('id="vt3d-inline-style"') == 1
    assert HTML.count('id="vt3d-command"') == 1
    assert 'id="vt3d-command"' in HTML
    assert 'Meet your <span>six agents.</span>' in HTML
    assert 'window.villaintrade3D=state' in HTML
    assert "function render(canvas,index,t)" in HTML


def test_inline_3d_matches_assets_exactly():
    assert '<style id="vt3d-inline-style">\n' + CSS + '\n</style>' in HTML
    assert '<script id="vt3d-inline-renderer">\n' + JS + '\n</script>' in HTML


def test_six_distinct_council_members_not_fake_live_trades():
    assert all(f"{name}" in JS for name in ('Alpha','Bravo','Charlie','Delta','Echo','Foxtrot'))
    assert 'BACKEND UNAVAILABLE' in HTML
    assert 'Motion is decorative' in JS
    assert 'async function loadAgents' in HTML
    assert '/swap/execute' not in JS


def test_protected_access_check_has_original_auth_dependency():
    tree = ast.parse(PY)
    matches=[n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name=='auth_check']
    assert len(matches)==1
    f=matches[0]
    assert any(ast.unparse(d) == "app.get('/auth/check')" for d in f.decorator_list)
    assert 'Depends(verify_api_key)' in ast.get_source_segment(PY,f)
    assert 'API_ACCESS_KEY' not in ast.get_source_segment(PY,f)


def test_agent_buttons_preflight_existing_auth_without_bypass():
    assert 'await checkAgentAccess();' in HTML
    assert 'const result = await api("/auth/check")' in HTML
    assert HTML.index('await checkAgentAccess();\n        const data = await api("/agents/start-all"') > 0
    assert 'Backend authentication is not configured (503)' in HTML
    assert 'The backend rejected the local API Access Key (401)' in HTML
    assert 'backend is an older version' in HTML


def test_access_key_session_not_long_term_browser_storage():
    assert 'sessionSet(STORE.apiKey, API_KEY);' in HTML
    # The protected UI keeps API_ACCESS_KEY exclusively in the server; legacy mode
    # retains short-lived sessionStorage only for earlier test compatibility.
    assert 'let API_KEY = SECURE_UI_MODE ?' in HTML
    assert ': sessionGet(STORE.apiKey)' in HTML
    assert "sessionSet(STORE.apiKey,'');" in HTML
    assert 'storageRemove(STORE.apiKey);' in HTML
    assert 'storageSet(STORE.apiKey, API_KEY)' not in HTML
    assert 'seed phrase' in HTML


def test_original_execution_paths_unchanged_by_stage7():
    # Regression hashes are pinned by test_safe_stage.py and run in this suite.
    assert '@app.post("/swap/execute")' in PY
    assert '@app.post("/agents/start-all")' in PY
    assert 'TRADING_ENABLED=false' in (ROOT/'.env.example').read_text()
    assert 'TRADING_PRIVATE_KEY=' not in (ROOT/'.env.example').read_text()


def test_embedded_javascript_parses_in_node(tmp_path):
    scripts=re.findall(r'<script(?:\s[^>]*)?>(.*?)</script>',HTML,re.S)
    assert len(scripts)>=3
    for i, script in enumerate(scripts):
        f=tmp_path/f'inline_{i}.js';f.write_text(script,encoding='utf-8')
        result=subprocess.run(['node','--check',str(f)],capture_output=True,text=True)
        assert result.returncode==0,result.stderr
