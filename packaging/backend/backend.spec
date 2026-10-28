# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks import collect_submodules, collect_data_files, collect_all
root = Path(SPECPATH).resolve().parents[1]
hidden = ['final_app', 'uvicorn.logging', 'uvicorn.loops.auto', 'uvicorn.protocols.http.auto', 'uvicorn.protocols.websockets.auto', 'uvicorn.lifespan.on']
for package in ('vtcore', 'research', 'research30', 'research30_resilient'):
    hidden += collect_submodules(package)
sdk_datas, sdk_binaries = [], []
try:
    import MetaTrader5
    sdk_datas, sdk_binaries, sdk_hidden = collect_all('MetaTrader5')
    hidden += sdk_hidden
    # The native MT5 extension imports NumPy through its C API. Static Python
    # import analysis cannot see that dependency; trigger PyInstaller's official
    # NumPy hook so its core modules and platform DLLs are bundled together.
    hidden += ['numpy', 'numpy._core._multiarray_umath']
except ImportError:
    import sys
    if sys.platform == 'win32':
        raise RuntimeError('Official MetaTrader5 SDK is required in every Windows release; refusing an incomplete frozen backend.')
data_files = [(str(root / 'public'), 'public'), (str(root / 'packaging/backend/build-info/BUILD-IDENTITY.json'), '.')] + sdk_datas
if (root / 'apps/mobile/dist/index.html').is_file():
    data_files.append((str(root / 'apps/mobile/dist'), 'apps/mobile/dist'))
analysis = Analysis([str(root / 'backend_host.py')], pathex=[str(root)], binaries=sdk_binaries,
    datas=data_files, hiddenimports=hidden,
    hookspath=[], hooksconfig={}, runtime_hooks=[], excludes=['tkinter', 'pytest', 'playwright'],
    noarchive=False, optimize=0)
pyz = PYZ(analysis.pure)
exe = EXE(pyz, analysis.scripts, [], exclude_binaries=True, name='villaintrade-backend',
    debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
    console=False, disable_windowed_traceback=True)
collection = COLLECT(exe, analysis.binaries, analysis.datas, strip=False, upx=False,
    name='villaintrade-backend')
