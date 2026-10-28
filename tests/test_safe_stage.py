"""Safe static integration invariants. No network, transactions or keys."""
import ast
import hashlib
from html.parser import HTMLParser
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
ORIGINAL_MAIN_HASH = '3280d5e888fd2856ebc6ba13b5f877df953d9beb3b872f1d3941a51ad6f1e7a3'
EXPECTED = ('Alpha','Bravo','Charlie','Delta','Echo','Foxtrot')

class Tags(HTMLParser):
    def __init__(self):
        super().__init__();self.ids=[];self.scripts=[];self.links=[]
    def handle_starttag(self,tag,attrs):
        d=dict(attrs)
        if 'id' in d:self.ids.append(d['id'])
        if tag=='script' and 'src' in d:self.scripts.append(d['src'])
        if tag=='link' and 'href' in d:self.links.append(d['href'])

def test_existing_transaction_and_agent_functions_unchanged():
    # Stage 3 adds optional imports/routes and safe Groq diagnostics, not swap logic.
    expected = {
        'init_database':'f6dcb6787873c3f825da0d4bddc6a0c0e3c1a87e8fcb667dcd8fd3eb71c9faf4',
        'record_trade':'c909dc8ce03c5e0b5707e843b4088e7718e10c0b4371fdbd7b99b620053d1d91',
        'check_trade_limits':'ad449cf81706531438d1928b0dda021dcbb36edb253d79fd19055f95885b7c13',
        'get_quote':'78527f62ea4fb8d2814df50490f82433b4939878860cee6d64aa9a187e8b33de',
        'execute_swap':'7eb6a701e5c285659c6f5246bfc183b6098412256238d2f064a70f8e79330a49',
        'agent_loop':'03ebfc97af3b64605055c4f5eeeb8082e46985d33cdffb88c6213b63f4a931b6',
        'start_agent':'d6c18868c09e7fcdbd172bdc90c9cad45c89529faeca6270fed93e5c7efc374a',
        'start_all_agents':'fef097dc1d95350672ed2d1223250f04f1c4a2a9a0b668953ab6a73dca7aba83',
    }
    source=(ROOT/'main.py').read_text(encoding='utf-8')
    tree=ast.parse(source)
    current={node.name: hashlib.sha256(ast.get_source_segment(source,node).encode()).hexdigest()
             for node in tree.body if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef))
             and node.name in expected}
    assert current==expected

def test_python_source_parses_without_execution():
    ast.parse((ROOT/'main.py').read_text(encoding='utf-8'))

def test_six_original_agents_and_existing_routes_unchanged():
    source=(ROOT/'main.py').read_text()
    assert all(f'"name": "{name}"' in source for name in EXPECTED)
    assert all(route in source for route in ("@app.get(\"/agents\")", "@app.post(\"/chat\")", "@app.post(\"/swap/execute\")"))

def test_six_star_workstations_are_isolated_to_agents_page():
    html=(ROOT/'index.html').read_text(encoding='utf-8')
    assert html.index('id="page-agents"')<html.index('id="vt3d-command"')<html.index('id="page-markets"')
    p=Tags();p.feed(html)
    assert p.ids.count('vt3d-command')==1
    assert len(p.ids)==len(set(p.ids))
    # Stage 7 embeds the visual renderer in HTML so copying index.html alone
    # cannot silently drop the six robots. The separately versioned assets remain.
    assert p.scripts.count('assets/agent_command_center.js')==0
    assert p.ids.count('vt3d-inline-renderer')==1
    assert p.ids.count('vt3d-inline-style')==1
    assert "window.villaintrade3D=state" in html
    assert "id=\"agentGrid\"" in html
    assert "THE AI <strong>ORBIT</strong>" not in html

def test_visualization_is_readonly():
    js=(ROOT/'assets/agent_command_center.js').read_text()
    assert "function render(canvas,index,t)" in js
    assert 'submitTransaction' not in js
    assert '/swap/execute' not in js
    assert 'private_key' not in js
    assert 'seed_phrase' not in js
    assert 'canvas.getContext(' in js and 'const facets=[]' in js
    assert all(name in js for name in EXPECTED)

def test_renderer_js_parses_in_node():
    completed=subprocess.run(['node','--check',str(ROOT/'assets/agent_command_center.js')],capture_output=True,text=True)
    assert completed.returncode==0,completed.stderr

def test_visual_state_is_linked_to_existing_backend_results():
    html=(ROOT/'index.html').read_text()
    assert 'villaintrade:agents-updated' in html
    assert 'available: Boolean(data)' in html
    assert 'BACKEND UNAVAILABLE' in html
    assert 'agentsAvailable = false' in html

def test_no_external_runtime_dependencies_for_new_visualization():
    js=(ROOT/'assets/agent_command_center.js').read_text()
    assert not re.search(r"\b(import\s|require\(|https?://|fetch\()",js)

def test_env_example_is_nonsecret_and_paper_safe():
    e=(ROOT/'.env.example').read_text()
    assert 'TRADING_ENABLED=false' in e
    assert 'ALLOW_WALLET_IMPORT=false' in e
    assert 'TRADING_PRIVATE_KEY=' not in e
    assert 'API_ACCESS_KEY=REPLACE_WITH_RANDOM_LOCAL_SECRET' in e

def test_local_backup_script_has_no_project_mutation():
    s=(ROOT/'Backup-VILLAINTRADE.ps1').read_text()
    assert 'robocopy.exe' in s
    assert 'Remove-Item' not in s
    assert 'Get-FileHash' in s
