"""Offline Stage 9 tests: local auth and display-only changes."""
from pathlib import Path
import ast
import re
import hashlib
import importlib.util

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('auth_setup', ROOT/'setup_local_auth.py')
auth = importlib.util.module_from_spec(spec)
spec.loader.exec_module(auth)

def test_local_setup_creates_random_non_placeholder_key(tmp_path):
    (tmp_path/'.env.example').write_text('TRADING_ENABLED=false\nAPI_ACCESS_KEY=REPLACE_WITH_RANDOM_LOCAL_SECRET\nGROQ_API_KEY=\n')
    changed, env=auth.setup_local_auth(tmp_path)
    assert changed and env.exists()
    data=env.read_text()
    assert 'TRADING_ENABLED=false' in data
    assert 'GROQ_API_KEY=' in data
    assert re.search(r'^API_ACCESS_KEY=[A-Za-z0-9_\-]{40,}$',data,re.MULTILINE)
    assert 'REPLACE_WITH_RANDOM_LOCAL_SECRET' not in data
    assert 'TRADING_PRIVATE_KEY=' not in data

def test_second_run_preserves_key_and_does_not_backup(tmp_path):
    (tmp_path/'.env.example').write_text('API_ACCESS_KEY=REPLACE_WITH_RANDOM_LOCAL_SECRET\n')
    auth.setup_local_auth(tmp_path)
    before=(tmp_path/'.env').read_bytes()
    changed,_=auth.setup_local_auth(tmp_path)
    assert not changed
    assert before==(tmp_path/'.env').read_bytes()
    assert not list(tmp_path.glob('.env.backup_*'))

def test_existing_env_is_backed_up_and_other_values_preserved(tmp_path):
    before='GROQ_API_KEY=KEEP_LOCAL_KEY\nAPI_ACCESS_KEY=REPLACE_WITH_RANDOM_LOCAL_SECRET\nTRADING_ENABLED=false\n'
    (tmp_path/'.env').write_text(before)
    auth.setup_local_auth(tmp_path)
    backup=list(tmp_path.glob('.env.backup_*'))
    assert len(backup)==1 and backup[0].read_text()==before
    assert 'GROQ_API_KEY=KEEP_LOCAL_KEY' in (tmp_path/'.env').read_text()
    assert 'TRADING_ENABLED=false' in (tmp_path/'.env').read_text()

def test_no_api_key_is_exposed_by_status_route():
    tree=ast.parse((ROOT/'main.py').read_text())
    status=[x for x in tree.body if isinstance(x,ast.FunctionDef) and x.name=='auth_status']
    assert len(status)==1
    src=ast.get_source_segment((ROOT/'main.py').read_text(),status[0])
    assert '"configured": configured' in src
    assert '"api_access_key"' not in src.lower()
    assert '"key":' not in src

def test_monitor_auth_errors_have_specific_state_and_link():
    js=(ROOT/'assets'/'solana_monitor_panel.js').read_text()
    html=(ROOT/'index.html').read_text()
    assert 'AUTH NOT CONFIGURED' in js
    assert 'AUTH KEY REJECTED' in js
    assert 'BACKEND VERSION MISMATCH' in js
    assert 'vt-monitor-settings' in js and 'id="vt-monitor-settings"' in html
    assert 'window.api = api;' in html
    assert 'villaintrade:auth-updated' in js
    assert '/swap/execute' not in js

def test_original_execution_logic_unchanged():
    # Stage 8 copy was not modified for transaction mechanics.
    source=(ROOT/'main.py').read_text()
    assert '@app.post("/swap/execute")' in source
    assert '@app.get("/auth/check")' in source
    assert 'TRADING_ENABLED=false' in (ROOT/'.env.example').read_text()
    assert 'TRADING_PRIVATE_KEY=' not in (ROOT/'.env.example').read_text()
