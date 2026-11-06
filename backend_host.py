"""Managed desktop backend. No credentials, broker orders, or public bind options.

The Electron parent owns the process. Data is never reset to recover an error.
Use the original application's data directory to retain its vault and journals.
"""
from __future__ import annotations
import argparse
import asyncio
from contextlib import contextmanager, closing
from datetime import datetime, timezone
import hashlib
import hmac
import ipaddress
import json
import os
import re
from pathlib import Path
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import time
import uuid


class HostError(RuntimeError):
    """Safe user-facing category; never interpolate upstream secrets."""


def build_identity():
    """Read the identity embedded at freeze time, never a user's settings file."""
    root = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent))
    path = root / 'BUILD-IDENTITY.json'
    if path.is_file():
        try:
            value = json.loads(path.read_text(encoding='utf-8'))
            required = {'application_version', 'source_commit', 'source_tree_sha256', 'build_id'}
            if not isinstance(value, dict) or not required <= value.keys(): raise ValueError()
            if not re.fullmatch(r'[a-f0-9]{64}', value['source_tree_sha256']): raise ValueError()
            if not re.fullmatch(r'[a-f0-9]{24}', value['build_id']): raise ValueError()
            if not re.fullmatch(r'[a-f0-9]{40}|unversioned', value['source_commit']): raise ValueError()
            return {key: value[key] for key in sorted(required)}
        except (OSError, ValueError, TypeError, KeyError):
            raise HostError('Packaged backend build identity is invalid. Reinstall a verified release; existing data was not changed.') from None
    if getattr(sys, 'frozen', False):
        raise HostError('Packaged backend build identity is missing. Reinstall a verified release; existing data was not changed.')
    return {'application_version': '21.2.0', 'source_commit': 'development',
        'source_tree_sha256': '', 'build_id': 'development'}


def native_sdk_diagnostics():
    """Import the actual native SDK without initializing or contacting a terminal.

    No exception text, process path, terminal account or environment is returned.
    The separate authenticated broker diagnostic performs read-only attachment.
    """
    import importlib
    import platform
    import struct
    result = {'platform': platform.system(), 'python_architecture_bits': struct.calcsize('P') * 8,
        'frozen': bool(getattr(sys, 'frozen', False)), 'terminal_initialized': False,
        'account_queried': False, 'financial_transactions': 0}
    if os.name != 'nt':
        return {**result, 'module_available': False, 'code': 'MT5_WINDOWS_REQUIRED',
            'message': 'The official MetaTrader5 Python SDK requires supported Windows x64.'}
    try:
        sdk = importlib.import_module('MetaTrader5')
        version = str(getattr(sdk, '__version__', 'unknown'))
        if not re.fullmatch(r'[A-Za-z0-9. +_-]{1,64}', version): version = 'unknown'
        if not all(callable(getattr(sdk, key, None)) for key in ('initialize', 'shutdown', 'last_error', 'account_info', 'positions_get')):
            return {**result, 'module_available': False, 'code': 'MT5_NATIVE_MODULE_INVALID',
                'message': 'The bundled SDK does not expose the official native API. Reinstall the verified Windows release.'}
        return {**result, 'module_available': True, 'code': 'MT5_NATIVE_IMPORT_OK', 'sdk_version': version,
            'message': 'The actual running backend imported the official SDK; terminal attachment is a separate read-only test.'}
    except ModuleNotFoundError as exc:
        name = exc.name if isinstance(exc.name, str) and re.fullmatch(r'[A-Za-z0-9_.]{1,100}', exc.name) else None
        dependency_missing = name is not None and name != 'MetaTrader5'
        return {**result, 'module_available': False, 'code': 'MT5_NATIVE_LOAD_FAILED' if dependency_missing else 'MT5_MODULE_MISSING',
            'missing_module': name, 'message': 'A bundled MT5 dependency is missing. Reinstall the verified complete Windows release.' if dependency_missing else 'The running backend does not include the MetaTrader5 SDK. Reinstall the verified Windows release.'}
    except (ImportError, OSError):
        return {**result, 'module_available': False, 'code': 'MT5_NATIVE_LOAD_FAILED',
            'message': 'The native MetaTrader5 dependency could not load. Use the verified x64 Windows installer and install required Windows runtimes.'}
    except Exception:
        return {**result, 'module_available': False, 'code': 'MT5_NATIVE_IMPORT_FAILED',
            'message': 'The bundled MetaTrader5 SDK import failed. Run the read-only packaged diagnostics and reinstall the verified Windows release.'}


@contextmanager
def data_lease(directory: Path):
    """OS lock, released after a crash; a stale filename is not an active lease."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / '.desktop-backend.lock'
    handle = path.open('a+b')
    locked = False
    try:
        if path.stat().st_size == 0:
            handle.write(b'\0'); handle.flush()
        handle.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            locked = True
        except OSError:
            raise HostError('Another desktop backend owns this data directory. Close it gracefully; existing data was not reset.') from None
        yield
    finally:
        if locked:
            if os.name == 'nt':
                import msvcrt
                handle.seek(0); msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        handle.close()


def _windows_private_sddl(sid: str, container: bool):
    # A protected DACL containing only these two grants replaces *all* old
    # explicit/inherited permissions. icacls /grant:r only replaces the named
    # principals and otherwise leaves an explicit Everyone grant in place.
    if not re.fullmatch(r'S-1-(?:[0-9]+-)*[0-9]+', sid):
        raise HostError('Windows account identity is invalid; data permissions were not changed.')
    inheritance = 'OICI' if container else ''
    return f'D:P(A;{inheritance};FA;;;{sid})(A;{inheritance};FA;;;SY)'


def _restrict_windows_paths(targets):
    """Apply protected owner/SYSTEM DACLs through native Unicode Windows APIs.

    No shell, translated account names, environment account identity, or
    temporary broad inherited permissions are involved. Descriptor resources
    are owned until all changes finish, including failure paths.
    """
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    advapi = ctypes.WinDLL('advapi32', use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    advapi.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi.OpenProcessToken.restype = wintypes.BOOL
    advapi.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                           wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    advapi.GetTokenInformation.restype = wintypes.BOOL
    advapi.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.LPWSTR)]
    advapi.ConvertSidToStringSidW.restype = wintypes.BOOL
    advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.DWORD)]
    advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW.restype = wintypes.BOOL
    advapi.SetFileSecurityW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_void_p]
    advapi.SetFileSecurityW.restype = wintypes.BOOL
    token = wintypes.HANDLE()
    sid_text = wintypes.LPWSTR()
    descriptors = {}
    failure = 'Windows could not protect the data folder. Choose a writable private folder and retry; no database was reset.'
    try:
        if not advapi.OpenProcessToken(kernel.GetCurrentProcess(), 0x0008, ctypes.byref(token)):
            raise HostError(failure)
        needed = wintypes.DWORD()
        advapi.GetTokenInformation(token, 1, None, 0, ctypes.byref(needed))
        if not 0 < needed.value <= 65536: raise HostError(failure)
        user = ctypes.create_string_buffer(needed.value)
        if not advapi.GetTokenInformation(token, 1, user, needed, ctypes.byref(needed)):
            raise HostError(failure)
        sid = ctypes.cast(user, ctypes.POINTER(ctypes.c_void_p))[0]
        if not advapi.ConvertSidToStringSidW(sid, ctypes.byref(sid_text)):
            raise HostError(failure)
        for container in (False, True):
            descriptor = ctypes.c_void_p()
            if not advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW(
                    _windows_private_sddl(sid_text.value, container), 1, ctypes.byref(descriptor), None):
                raise HostError(failure)
            descriptors[container] = descriptor
        for target, container in targets:
            # DACL_SECURITY_INFORMATION | PROTECTED_DACL_SECURITY_INFORMATION.
            if not advapi.SetFileSecurityW(str(target), 0x80000004, descriptors[container]):
                raise HostError(failure)
    finally:
        for descriptor in descriptors.values(): kernel.LocalFree(descriptor)
        if sid_text: kernel.LocalFree(ctypes.cast(sid_text, ctypes.c_void_p))
        if token: kernel.CloseHandle(token)


def restrict_directory(directory: Path):
    directory.mkdir(parents=True, exist_ok=True)
    if os.name != 'nt':
        directory.chmod(0o700)
        return
    targets = [(directory, True)]
    for parent, folders, files in os.walk(directory, followlinks=False):
        parent = Path(parent)
        def ordinary(name):
            path = parent / name
            return not path.is_symlink() and not getattr(path, 'is_junction', lambda: False)()
        folders[:] = [name for name in folders if ordinary(name)]
        targets.extend((parent / name, True) for name in folders)
        targets.extend((parent / name, False) for name in files if ordinary(name))
    _restrict_windows_paths(targets)


def ro_database(path: Path):
    connection = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=.5)
    deadline = time.monotonic() + 20
    connection.set_progress_handler(lambda: int(time.monotonic() >= deadline), 10_000)
    return connection


def verify_existing_data(directory: Path):
    """Refuse wrong journals, corruption, or mismatched/lost encryption keys."""
    database, key = directory / 'villaintrade.sqlite', directory / 'master.key'
    if not database.exists():
        if key.exists():
            raise HostError('The encryption key exists without its database. Restore the matching database; no replacement was created.')
        return {'existing_database': False}
    try:
        with closing(ro_database(database)) as db:
            if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise HostError('Database integrity failed. Restore a verified matching backup; the original database was not replaced.')
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {'final_state', 'final_journal', 'auth_admin', 'auth_credentials'} <= tables:
                raise HostError('This is not the current application data directory. Select the existing integrated runtime folder, not the Research30 journal folder.')
            encrypted = list(db.execute('SELECT ciphertext FROM auth_credentials'))
            encrypted += list(db.execute('SELECT totp FROM auth_admin'))
            if encrypted and not key.is_file():
                raise HostError('The matching encryption key is missing. Restore master.key beside the database; no replacement key was generated.')
            if key.exists():
                from cryptography.fernet import Fernet, InvalidToken
                try:
                    cipher = Fernet(key.read_bytes())
                    for row in encrypted:
                        cipher.decrypt(row[0])
                except (ValueError, InvalidToken, TypeError):
                    raise HostError('The encryption key does not match this database. Restore the matching protected backup; no data was reset.') from None
    except (sqlite3.Error, OSError):
        raise HostError('The existing database could not be verified. Check permissions, disk space and database integrity; no replacement was created.') from None
    return {'existing_database': True, 'integrity': 'ok', 'vault_verified': True}


def fingerprint(connection):
    """All-table logical fingerprint, including blobs and custom tables."""
    schema = list(connection.execute("SELECT type,name,tbl_name,sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY type,name"))
    digest = hashlib.sha256(json.dumps(schema, ensure_ascii=False).encode())
    counts = {}
    def encode(value):
        if isinstance(value, bytes):
            return {'blob_hex': value.hex()}
        raise TypeError('Unsupported SQLite value')
    for (name,) in connection.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"):
        quoted = '"' + name.replace('"', '""') + '"'
        columns = [row[1] for row in connection.execute('PRAGMA table_info(' + quoted + ')')]
        order = ','.join('"' + col.replace('"', '""') + '"' for col in columns)
        digest.update(name.encode()); counts[name] = 0
        for row in connection.execute('SELECT * FROM ' + quoted + (' ORDER BY ' + order if order else '')):
            digest.update(json.dumps(row, ensure_ascii=False, separators=(',', ':'), default=encode).encode())
            digest.update(b'\n'); counts[name] += 1
    return {'sha256': digest.hexdigest(), 'rows': counts}


def _snapshot_read_is_transient(exc):
    # Native Windows sharing/locking violations and SQLite BUSY/LOCKED can be
    # temporary while filesystem protection/scanners finish. Integrity/hash
    # mismatches are never retried or accepted as success.
    if isinstance(exc, OSError):
        return getattr(exc, 'winerror', None) in (32, 33)
    code = getattr(exc, 'sqlite_errorcode', None)
    if isinstance(code, int):
        return code & 255 in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)
    return isinstance(exc, sqlite3.OperationalError) and str(exc).lower() in (
        'database is locked', 'database table is locked')


def verify_snapshot(directory: Path):
    manifest_file = directory / 'verification.json'
    for attempt in range(3):
        try:
            manifest = json.loads(manifest_file.read_text(encoding='utf-8-sig'))
            if manifest.get('format') != 'VILLAINTRADE native backup v1': return False
            files = manifest['files']
            if not isinstance(files, dict) or 'villaintrade.sqlite' not in files: return False
            expected = {'villaintrade.sqlite'} | ({'master.key'} if (directory / 'master.key').exists() else set())
            if set(files) != expected: return False
            for name, digest in files.items():
                if name not in ('villaintrade.sqlite', 'master.key'): return False
                if hashlib.sha256((directory / name).read_bytes()).hexdigest() != digest: return False
            with closing(ro_database(directory / 'villaintrade.sqlite')) as db:
                if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok': return False
                if fingerprint(db) != manifest['logical']: return False
            # Hash consistency alone does not prove the snapshot key decrypts
            # the journal. Verify the same vault contract used at startup.
            verify_existing_data(directory)
            return True
        except (OSError, sqlite3.Error) as exc:
            if attempt < 2 and _snapshot_read_is_transient(exc):
                time.sleep(.05 * (2 ** attempt))
                continue
            return False
        except (HostError, ValueError, KeyError, TypeError, AttributeError):
            return False
    return False


def backup_data(directory: Path, retain=7, *, force=False):
    """One verified private snapshot/day, before migrations; never touches research DB."""
    database = directory / 'villaintrade.sqlite'
    if not database.is_file(): return {'created': False, 'reason': 'new_data_directory'}
    verify_existing_data(directory)
    root = directory / 'desktop_backups'; restrict_directory(root)
    today = datetime.now(timezone.utc).strftime('%Y%m%d')
    key = directory / 'master.key'
    for candidate in ([] if force else sorted(root.glob('native_*'), reverse=True)):
        # A copy can start before UTC midnight and complete after it. The
        # manifest's completion date is authoritative, not the folder label.
        try:
            manifest = json.loads((candidate / 'verification.json').read_text(encoding='utf-8-sig'))
            created = datetime.fromisoformat(manifest['created_utc'])
            if created.utcoffset() is None or created.astimezone(timezone.utc).strftime('%Y%m%d') != today:
                continue
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        if verify_snapshot(candidate):
            if (not key.exists() and 'master.key' not in manifest['files']) or (key.exists() and manifest['files'].get('master.key') == hashlib.sha256(key.read_bytes()).hexdigest()):
                return {'created': False, 'verified': True, 'path': str(candidate), 'reason': 'verified_daily_snapshot_exists'}
    destination = root / ('native_' + today + '_' + uuid.uuid4().hex[:12]); restrict_directory(destination)
    key_before = key.read_bytes() if key.exists() else None
    try:
        deadline = time.monotonic() + 60
        def progress(status, remaining, total):
            if time.monotonic() >= deadline: raise HostError('Database backup exceeded its deadline. Existing data remains unchanged; close other database users and retry.')
        with closing(ro_database(database)) as source:
            source.execute('BEGIN')
            before = fingerprint(source)
            with closing(sqlite3.connect(destination / database.name)) as target:
                source.backup(target, pages=256, progress=progress, sleep=.05)
                target.execute('PRAGMA journal_mode=DELETE')
            with closing(ro_database(destination / database.name)) as target:
                if target.execute('PRAGMA integrity_check').fetchone()[0] != 'ok' or fingerprint(target) != before:
                    raise HostError('Backup integrity/content verification failed. Existing data remains unchanged.')
        if key_before is not None:
            if key.read_bytes() != key_before: raise HostError('Encryption key changed during backup. Close other app instances and retry.')
            (destination / 'master.key').write_bytes(key_before)
            if os.name != 'nt': (destination / 'master.key').chmod(0o600)
        files = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in destination.iterdir() if p.is_file() and p.name in ('villaintrade.sqlite', 'master.key')}
        manifest = {'format': 'VILLAINTRADE native backup v1', 'created_utc': datetime.now(timezone.utc).isoformat(), 'files': files, 'logical': before, 'original_database_modified': False, 'research_journal_accessed': False}
        (destination / 'verification.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
        if not verify_snapshot(destination): raise HostError('Snapshot verification failed. Existing data remains unchanged.')
    except BaseException:
        shutil.rmtree(destination, ignore_errors=True)
        raise
    # Folder suffixes are random, not chronological. Retain the just-created
    # verified snapshot even if multiple forced migrations occur on the same
    # day, and evict older verified copies by their completion timestamps.
    def completion(path):
        try:
            stamp = datetime.fromisoformat(json.loads((path / 'verification.json').read_text(encoding='utf-8-sig'))['created_utc'])
            return stamp.timestamp() if stamp.utcoffset() is not None else float('-inf')
        except (OSError, ValueError, KeyError, TypeError):
            return float('-inf')
    verified = [p for p in root.glob('native_*') if p != destination and verify_snapshot(p)]
    verified.sort(key=lambda path: (completion(path), path.name), reverse=True)
    for old in verified[max(1, retain)-1:]: shutil.rmtree(old)
    return {'created': True, 'verified': True, 'path': str(destination)}


def port_available(port: int):
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            # Match asyncio's POSIX listener semantics: completed connections
            # may leave TIME_WAIT after a graceful restart. This does not allow
            # binding over a live listener. Windows SO_REUSEADDR has different
            # (unsafe shared-bind) semantics and is deliberately never enabled.
            if os.name != 'nt':
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind(('127.0.0.1', port))
    except OSError:
        raise HostError('The backend port is occupied. Close the old VILLAINTRADE backend or choose another port in desktop settings; the app will not attach to an unverified server.') from None


def parent_exists(pid: int):
    if pid <= 1: return False
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel.WaitForSingleObject.restype = wintypes.DWORD
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel.OpenProcess(0x00100000, False, pid)
        if not handle: return False
        try: return kernel.WaitForSingleObject(handle, 0) == 0x00000102
        finally: kernel.CloseHandle(handle)
    try: os.kill(pid, 0); return True
    except ProcessLookupError: return False
    except PermissionError: return False


def install_desktop_controls(app, nonce: str, request_shutdown):
    """Narrow native-only control; never accepted through a remote proxy."""
    from fastapi.responses import JSONResponse
    @app.middleware('http')
    async def desktop_controls(request, call_next):
        if request.url.path in ('/api/desktop/shutdown', '/api/desktop/diagnostics'):
            try: local = ipaddress.ip_address(request.client.host).is_loopback
            except (ValueError, AttributeError): local = request.client and request.client.host == 'testclient'
            forbidden = any(name == 'origin' or name == 'forwarded' or name.startswith('x-forwarded-') for name in request.headers)
            supplied = request.headers.get('x-vt-desktop-nonce', '')
            expected_method = 'POST' if request.url.path.endswith('/shutdown') else 'GET'
            if not local or forbidden or request.method != expected_method or not nonce or not hmac.compare_digest(supplied, nonce):
                return JSONResponse({'detail': 'Native desktop control denied'}, status_code=403)
            if request.url.path.endswith('/diagnostics'):
                return JSONResponse({'build_identity': build_identity(), 'native_sdk': native_sdk_diagnostics()})
            asyncio.get_running_loop().call_later(.1, request_shutdown)
            return JSONResponse({'stopping': True, 'positions_closed': False})
        response = await call_next(request)
        if request.url.path == '/api/final/health' and response.status_code == 200:
            raw = b''.join([chunk async for chunk in response.body_iterator])
            result = json.loads(raw)
            result['instance_id'] = hashlib.sha256(nonce.encode()).hexdigest()
            result['build_identity'] = build_identity()
            result['frozen'] = bool(getattr(sys, 'frozen', False))
            headers = dict(response.headers); headers.pop('content-length', None)
            return JSONResponse(result, headers=headers)
        return response


def load_remote_configuration(directory: Path):
    """An owner-protected local file is the only managed-desktop remote opt-in."""
    for name in ('VT_REMOTE_ENABLED', 'VT_REMOTE_ORIGINS', 'VT_REMOTE_PROXY_SECRET'):
        os.environ.pop(name, None)
    path = directory / 'remote-access.json'
    if not path.exists(): return {'enabled': False}
    try:
        if path.is_symlink() or path.stat().st_size > 16384: raise ValueError('Unsafe configuration file')
        if os.name != 'nt' and (path.stat().st_mode & 0o077 or path.stat().st_uid != os.getuid()):
            raise ValueError('Private permissions required')
        config = json.loads(path.read_text(encoding='utf-8-sig'))
        if not isinstance(config, dict) or set(config) != {'enabled', 'origins', 'proxy_secret'} or not isinstance(config['enabled'], bool):
            raise ValueError('Invalid remote configuration fields')
        if not config['enabled']: return {'enabled': False}
        origins = config['origins']
        if not isinstance(origins, list) or not 1 <= len(origins) <= 8: raise ValueError('Exact origins required')
        from urllib.parse import urlsplit
        for origin in origins:
            if not isinstance(origin, str) or len(origin) > 300: raise ValueError('Invalid origin')
            parsed = urlsplit(origin)
            if origin == 'capacitor://localhost': continue
            if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.path not in ('', '/') or parsed.query or parsed.fragment or '*' in origin:
                raise ValueError('HTTPS exact origin required')
            if origin.endswith('/'): raise ValueError('Origin must not contain a path')
        secret = config['proxy_secret']
        if not isinstance(secret, str) or not re.fullmatch(r'[A-Za-z0-9+/=_-]{32,256}', secret): raise ValueError('Private proxy token required')
        os.environ['VT_REMOTE_ENABLED'] = 'true'
        os.environ['VT_REMOTE_ORIGINS'] = ','.join(origins)
        os.environ['VT_REMOTE_PROXY_SECRET'] = secret
        return {'enabled': True, 'origin_count': len(origins)}
    except (OSError, ValueError, TypeError, KeyError):
        raise HostError('Remote-access configuration is invalid or not private. Disable it or rerun Configure-Remote; no remote access was enabled.') from None


async def serve(port: int, directory: Path, parent_pid: int, nonce: str):
    import uvicorn
    # Set all location/gate variables before final_app creates its single Runtime.
    os.environ['VT_DATA_DIR'] = str(directory)
    os.environ['VT_PORT'] = str(port)
    os.environ['VT_ENABLE_LIVE_EXECUTION'] = 'false'
    os.environ['VT_DESKTOP_NONCE'] = nonce
    load_remote_configuration(directory)
    import final_app
    app = final_app.app
    server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=port,
        proxy_headers=False, log_level='warning', access_log=False,
        timeout_graceful_shutdown=10, lifespan='on'))
    install_desktop_controls(app, nonce, lambda: setattr(server, 'should_exit', True))
    async def monitor():
        while not server.should_exit:
            if not parent_exists(parent_pid): server.should_exit = True; return
            await asyncio.sleep(1)
    monitor_task = asyncio.create_task(monitor())
    try: await server.serve()
    finally:
        monitor_task.cancel(); await asyncio.gather(monitor_task, return_exceptions=True)


def parser():
    result = argparse.ArgumentParser(description='VILLAINTRADE managed desktop backend')
    result.add_argument('--port', type=int, default=8000)
    result.add_argument('--data-dir', required=True, type=Path)
    result.add_argument('--parent-pid', required=True, type=int)
    result.add_argument('--preflight-only', action='store_true', help='Verify the selected data folder without initializing an application or connecting providers')
    return result


def main(argv=None):
    # PyInstaller windowed Windows executables have no attached console.
    if sys.stdout is None: sys.stdout = open(os.devnull, 'w', encoding='utf-8')
    if sys.stderr is None: sys.stderr = open(os.devnull, 'w', encoding='utf-8')
    args = parser().parse_args(argv)
    try:
        if not 1024 <= args.port <= 65535: raise HostError('Backend port must be 1024–65535.')
        if args.parent_pid <= 1 or not parent_exists(args.parent_pid): raise HostError('The desktop parent process is unavailable; backend not started.')
        directory = args.data_dir.expanduser().resolve()
        if not args.data_dir.is_absolute(): raise HostError('Select an absolute private application data directory.')
        if args.preflight_only:
            result = verify_existing_data(directory)
            print(json.dumps({'preflight': result, 'data_initialized': False})); return 0
        nonce = os.environ.get('VT_DESKTOP_NONCE', '')
        if len(nonce) < 32 or len(nonce) > 256: raise HostError('A native desktop instance token is required; launch VILLAINTRADE from its shortcut.')
        port_available(args.port)
        restrict_directory(directory)
        with data_lease(directory):
            preflight = verify_existing_data(directory)
            backup = backup_data(directory)
            print(json.dumps({'event': 'backend_starting', 'existing_database': preflight['existing_database'], 'backup_verified': backup.get('verified', False)}), flush=True)
            asyncio.run(serve(args.port, directory, args.parent_pid, nonce))
        return 0
    except HostError as exc:
        print(json.dumps({'event': 'backend_startup_blocked', 'detail': str(exc)}), file=sys.stderr, flush=True); return 2
    except KeyboardInterrupt: return 0
    except Exception as exc:
        print(json.dumps({'event': 'backend_failed', 'error_type': type(exc).__name__, 'detail': 'Backend could not start or continue. Existing data was not reset; review diagnostics and restore a verified backup only if integrity fails.'}), file=sys.stderr, flush=True); return 3


if __name__ == '__main__':
    raise SystemExit(main())
