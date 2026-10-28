"""Loopback-only, authenticated local provider credentials management.

No blockchain signing, key import, automated trading, or secret disclosure.
Never print provider API keys, .env contents or credential request bodies.
"""
from __future__ import annotations

import hmac
import ipaddress
import os
import re
import secrets
import shutil
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

router = APIRouter(prefix='/local-settings', tags=['Local credentials'])
_ALLOWED_ORIGINS = {
    'http://127.0.0.1:8000', 'http://localhost:8000',
}
_MANAGED = ('GROQ_API_KEY', 'ZEROX_API_KEY', 'JUPITER_API_KEY', 'SOLANA_READONLY_RPC_URL')
_LOCK = threading.RLock()
_PAIRING: dict[str, object] = {'value': None, 'expires': 0.0, 'tries': 0}
_RUNTIME: dict = {}
_ROOT = Path(__file__).resolve().parent


def set_runtime_globals(values: dict, root: Path | None = None) -> None:
    """Bind to the existing app globals, without changing trade execution."""
    global _RUNTIME, _ROOT
    _RUNTIME = values
    if root is not None:
        _ROOT = root


def _configured() -> bool:
    val = str(_RUNTIME.get('API_ACCESS_KEY') or '')
    return bool(val) and not val.startswith('REPLACE_WITH_')


def _require_local(request: Request) -> None:
    # Prevent remote administration and cross-origin credentials submission,
    # including origin=null pages and DNS-rebinding host headers.
    client = request.client.host if request.client else ''
    if client not in ('127.0.0.1', '::1'):
        raise HTTPException(403, 'Local settings require a loopback client.')
    host = request.headers.get('host', '').lower()
    if host not in ('localhost:8000', '127.0.0.1:8000', '[::1]:8000'):
        raise HTTPException(403, 'Local settings require the local backend host.')
    origin = request.headers.get('origin')
    if origin is not None and origin not in _ALLOWED_ORIGINS:
        raise HTTPException(403, 'Open the protected dashboard at http://127.0.0.1:8000/login.')


def _require_key(key: str | None) -> None:
    if not _configured():
        raise HTTPException(503, 'API_ACCESS_KEY has not been initialized.')
    if not key or not hmac.compare_digest(str(key), str(_RUNTIME['API_ACCESS_KEY'])):
        raise HTTPException(401, 'Invalid API Access Key.')


def _validate_secret(raw: str, name: str) -> str:
    value = raw.strip()
    if not 1 <= len(value) <= 1024 or any(c.isspace() or c in '#\'"\\' for c in value):
        raise HTTPException(422, f'{name} contains unsupported characters.')
    if value.startswith('REPLACE_WITH_'):
        raise HTTPException(422, f'{name} cannot be a placeholder.')
    return value


def _validate_rpc(raw: str) -> str:
    value = raw.strip()
    if len(value) > 2048 or any(c.isspace() or c in (chr(92), chr(39)) for c in value):
        raise HTTPException(422, 'Invalid Solana RPC URL.')
    try:
        parts = urlsplit(value)
        if (parts.scheme != 'https' or not parts.hostname or parts.username or parts.password
                or parts.fragment or parts.port not in (None, 443)):
            raise ValueError('bad URL')
        host = parts.hostname.lower()
        if host == 'localhost' or host.endswith(('.localhost', '.local', '.internal')):
            raise ValueError('private host')
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            ip = None
        if ip is not None and not ip.is_global:
            raise ValueError('nonpublic IP')
    except (ValueError, OverflowError):
        raise HTTPException(422, 'Solana RPC must be a public HTTPS endpoint.') from None
    return value


def _write_env(changes: dict[str, str]) -> None:
    """Atomic update with timestamped backup; never returns file contents."""
    env = _ROOT / '.env'
    template = _ROOT / '.env.example'
    with _LOCK:
        if env.exists():
            original = env.read_text(encoding='utf-8-sig')
        elif template.exists():
            original = template.read_text(encoding='utf-8-sig')
        else:
            original = 'TRADING_ENABLED=false\nALLOW_WALLET_IMPORT=false\n'
        updated = original
        for key, val in changes.items():
            if key not in _MANAGED and key != 'API_ACCESS_KEY':
                raise ValueError('Unmanaged environment key')
            rule = re.compile(r'^\s*' + re.escape(key) + r'\s*=.*$', re.M)
            entry = f'{key}={val}'
            updated = rule.sub(lambda _m: entry, updated, count=1) if rule.search(updated) else updated.rstrip('\n') + '\n' + entry + '\n'
        if env.exists():
            stamp = datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S_%f_UTC')
            backup = _ROOT / ('.env.backup_' + stamp)
            shutil.copy2(env, backup)
            if os.name != 'nt': os.chmod(backup, 0o600)
        tmp = _ROOT / ('.env.pending_' + secrets.token_hex(6))
        try:
            with open(tmp, 'x', encoding='utf-8', newline='\n') as f:
                f.write(updated)
            if os.name != 'nt': os.chmod(tmp, 0o600)
            os.replace(tmp, env)
            if os.name != 'nt': os.chmod(env, 0o600)
        finally:
            tmp.unlink(missing_ok=True)


def initialize_pairing() -> None:
    """Called once from app startup. Pairing code appears ONLY in local console."""
    with _LOCK:
        if _configured():
            _PAIRING.update(value=None, expires=0.0, tries=0)
            return
        code = secrets.token_urlsafe(24)
        _PAIRING.update(value=code, expires=time.monotonic() + 900.0, tries=0)
        print('\nVILLAINTRADE LOCAL SETUP CODE (15 minutes, use once): ' + code, flush=True)
        print('Open Settings > API Keys after signing in at http://127.0.0.1:8000/login.\n', flush=True)


class BootstrapRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    setup_code: str = Field(min_length=15, max_length=100)
    new_access_key: str = Field(min_length=32, max_length=256)


class ProviderUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    groq_api_key: str | None = Field(default=None, max_length=1024)
    zerox_api_key: str | None = Field(default=None, max_length=1024)
    jupiter_api_key: str | None = Field(default=None, max_length=1024)
    solana_rpc_url: str | None = Field(default=None, max_length=2048)


@router.get('/status')
def local_settings_status(request: Request):
    _require_local(request)
    return {
        'authentication_configured': _configured(),
        'setup_needed': not _configured(),
        'groq_configured': bool(_RUNTIME.get('GROQ_API_KEY')),
        'zerox_configured': bool(_RUNTIME.get('ZEROX_API_KEY')),
        'jupiter_key_saved_not_integrated': bool(os.getenv('JUPITER_API_KEY')),
        'solana_rpc_configured': bool(os.getenv('SOLANA_READONLY_RPC_URL')),
        'provider_values_returned': False,
        'live_trading_changed': False,
    }


@router.post('/bootstrap')
def local_settings_bootstrap(data: BootstrapRequest, request: Request):
    _require_local(request)
    new_key = _validate_secret(data.new_access_key, 'API_ACCESS_KEY')
    if len(new_key) < 32:
        raise HTTPException(422, 'Local access key must be at least 32 characters.')
    with _LOCK:
        if _configured():
            raise HTTPException(409, 'Backend authentication is already configured.')
        _PAIRING['tries'] = int(_PAIRING['tries']) + 1
        if (int(_PAIRING['tries']) > 5 or not _PAIRING['value'] or
                time.monotonic() >= float(_PAIRING['expires']) or
                not hmac.compare_digest(data.setup_code, str(_PAIRING['value']))):
            raise HTTPException(403, 'Invalid or expired local setup code. Restart the backend to generate a new code.')
        _write_env({'API_ACCESS_KEY': new_key})
        _RUNTIME['API_ACCESS_KEY'] = new_key
        os.environ['API_ACCESS_KEY'] = new_key
        _PAIRING.update(value=None, expires=0.0, tries=0)
    return {'configured': True, 'provider_values_returned': False}


@router.post('/providers')
def local_settings_providers(data: ProviderUpdate, request: Request, x_api_key: str | None = Header(default=None)):
    _require_local(request)
    _require_key(x_api_key)
    fields = {
        'GROQ_API_KEY': data.groq_api_key,
        'ZEROX_API_KEY': data.zerox_api_key,
        'JUPITER_API_KEY': data.jupiter_api_key,
        'SOLANA_READONLY_RPC_URL': data.solana_rpc_url,
    }
    changes: dict[str, str] = {}
    for field, val in fields.items():
        if val is not None and val.strip():
            changes[field] = _validate_rpc(val) if field == 'SOLANA_READONLY_RPC_URL' else _validate_secret(val, field)
    if not changes:
        raise HTTPException(422, 'Enter at least one value to update. Blank fields are left unchanged.')
    with _LOCK:
        _write_env(changes)
        for key, value in changes.items():
            os.environ[key] = value
            if key in ('GROQ_API_KEY', 'ZEROX_API_KEY'):
                _RUNTIME[key] = value
        if 'SOLANA_READONLY_RPC_URL' in changes:
            try:
                import solana_readiness
                solana_readiness._CACHE.update(expires=0, payload=None)
            except ImportError:
                pass
    return {
        'saved': sorted(changes),
        'secrets_returned': False,
        'jupiter_integration_ready': False,
        'live_trading_changed': False,
    }
