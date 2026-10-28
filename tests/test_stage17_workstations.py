"""Stage 17 acceptance contracts. No external APIs, signatures, or mock profits."""
from pathlib import Path
import ast
import re
import subprocess

ROOT=Path(__file__).resolve().parents[1]
HTML=(ROOT/'index.html').read_text('utf-8')
JS=(ROOT/'assets/agent_command_center.js').read_text('utf-8')
CSS=(ROOT/'assets/agent_command_center.css').read_text('utf-8')
PY=(ROOT/'main.py').read_text('utf-8')
NAMES=('Alpha','Bravo','Charlie','Delta','Echo','Foxtrot')


def test_exact_six_stars_own_agent_workstations_and_no_giant_orbit():
    assert 'id="vt3d-command"' in HTML
    assert 'id="agentGrid"' in HTML
    assert 'class="vt17-star-canvas"' in HTML
    assert 'data-star-agent="${name}"' in HTML
    assert 'data-agent-card="${name}"' in HTML
    assert 'THE AI <strong>ORBIT</strong>' not in HTML
    assert 'Drag to orbit' not in HTML
    assert 'getContext(\'webgl2\')' not in JS
    assert HTML.index('id="agentGrid"') < HTML.index('id="vt-research"')


def test_star_renderer_is_three_dimensional_but_has_no_remote_assets_or_trading():
    assert 'const facets=[]' in JS
    assert 'function transform(p,t,seed)' in JS
    assert 'function normal' not in JS or 'const normal=' in JS
    assert "canvas.getContext('2d'" in JS
    assert 'document.hidden' in JS
    assert 'prefers-reduced-motion: reduce' in JS
    for term in ('fetch(', '/swap/execute', 'private_key', 'signAndSendTransaction'):
        assert term not in JS
    assert all(name in JS for name in NAMES)


def test_honest_status_and_dedicated_monitoring_controls():
    assert 'let agentsAvailable = false' in HTML
    assert 'const connected = agentsAvailable && Boolean(backend)' in HTML
    assert 'data-agent-action="start"' in HTML
    assert 'data-agent-action="stop"' in HTML
    assert 'data-agent-chat="${name}"' in HTML
    assert 'agentResearchFindings.set(item.name, item)' in HTML
    assert 'execution_approved !== false' in HTML
    assert 'BACKEND UNAVAILABLE' in HTML
    assert "if (focused && grid.contains(focused) && focused.matches('input')) return;" in HTML


def test_decorative_visual_mirrors_embedded_and_public_assets():
    assert '<style id="vt3d-inline-style">\n'+CSS+'\n</style>' in HTML
    assert '<script id="vt3d-inline-renderer">\n'+JS+'\n</script>' in HTML
    assert HTML == (ROOT/'public/index.html').read_text('utf-8')
    assert CSS == (ROOT/'public/assets/agent_command_center.css').read_text('utf-8')
    assert JS == (ROOT/'public/assets/agent_command_center.js').read_text('utf-8')


def test_new_system_readiness_is_api_key_protected_and_non_transactional():
    tree=ast.parse(PY)
    fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='stage17_agent_readiness')
    code=ast.get_source_segment(PY,fn)
    assert any(isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.args and getattr(d.args[0], 'value', None) == '/system/stage17/agent-readiness' for d in fn.decorator_list)
    assert 'Depends(verify_api_key)' in code
    assert '"devnet_execution_verified": False' in code
    assert '"research_strategy_profitability_verified": False' in code
    for forbidden in ('send_transaction', 'send_raw_transaction', 'private_key', 'get_account(', 'requests.post'):
        assert forbidden not in code
    assert 'mainnet_execution_enabled === false' in HTML


def test_setup_and_all_embedded_scripts_parse_cleanly(tmp_path):
    assert (ROOT/'Verify-Stage17.cmd').is_file()
    assert (ROOT/'Setup-Windows.cmd').is_file()
    scripts=re.findall(r'<script(?:\s[^>]*)?>(.*?)</script>', HTML,re.S)
    for n,script in enumerate(scripts):
        f=tmp_path/f'stage17_inline_{n}.js';f.write_text(script,'utf-8')
        res=subprocess.run(['node','--check',str(f)],capture_output=True,text=True)
        assert res.returncode==0,res.stderr
