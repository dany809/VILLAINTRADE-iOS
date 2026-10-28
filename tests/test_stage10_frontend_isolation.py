from pathlib import Path
import ast
ROOT = Path(__file__).resolve().parents[1]

def test_public_only_contains_static_files():
    public = ROOT/'public'
    assert (public/'index.html').is_file()
    assert (public/'index.html').read_bytes() == (ROOT/'index.html').read_bytes()
    assert (public/'assets').is_dir()
    assert not list(public.rglob('.env*'))
    assert not list(public.rglob('*.py'))
    assert not list(public.rglob('*.db'))
    launcher = (ROOT/'serve_frontend.py').read_text()
    # Security stage replaces the old unauthenticated HTTP file server with a redirect.
    assert 'RedirectHandler' in launcher
    assert 'ThreadingHTTPServer' in launcher
    assert '127.0.0.1' in launcher
    assert 'directory=str(PUBLIC)' not in launcher
    assert 'LAN HTTP disabled' in launcher


def test_main_mounts_local_settings_and_startup_pairing():
    main=(ROOT/'main.py').read_text()
    assert 'set_runtime_globals(globals(), BASE_DIR)' in main
    assert 'app.include_router(local_settings_router)' in main
    assert 'initialize_pairing()' in main
    assert 'TRADING_ENABLED=true' not in (ROOT/'.env.example').read_text()
