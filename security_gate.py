"""Local-only, deny-by-default password + TOTP login for the dashboard and API.

Only loopback localhost:8000 is supported. No wallet secrets or signing.
Passwords use PBKDF2-HMAC-SHA256 with individual random salt. Real session IDs
stay in HttpOnly cookies, not localStorage; requests use per-session CSRF tokens.
"""
from __future__ import annotations

import base64
from collections import defaultdict, deque
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import threading
import time
from urllib.parse import urlsplit

from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ConfigDict

ROOT = Path(__file__).resolve().parent
CREDENTIAL_FILE = ROOT / '.security_auth.json'
PUBLIC = ROOT / 'public'
SECURE_ASSETS = ROOT / 'security_assets'
ITERATIONS = 650_000
IDLE_SECONDS = 20 * 60
MAX_SESSION_SECONDS = 8 * 60 * 60
LOCK_SECONDS = 10 * 60
LIMIT_ATTEMPTS = 5
COOKIE = 'vt_session'
CSRFC = 'vt_csrf'
HOSTS = {'127.0.0.1:8000', 'localhost:8000', '[::1]:8000'}
ORIGINS = {'http://' + h for h in HOSTS if not h.startswith('[::1]')}
_lock = threading.RLock()
_sessions: dict[str, dict] = {}
_failures: dict[str, deque] = defaultdict(deque)
_last_totp_counter = -1


def _b64(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode('ascii').rstrip('=')


def make_credentials(password: str) -> tuple[dict, str]:
    if not isinstance(password, str) or len(password) < 15 or len(password) > 1024:
        raise ValueError('Password must contain at least 15 characters.')
    salt = secrets.token_bytes(32)
    seed = base64.b32encode(secrets.token_bytes(20)).decode('ascii').strip('=')
    derived = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, ITERATIONS)
    result = {
        'schema': 1,
        'iterations': ITERATIONS,
        'salt': _b64(salt),
        'password_hash': _b64(derived),
        'totp_seed': seed,
    }
    return result, seed


def save_credentials(payload: dict) -> None:
    if CREDENTIAL_FILE.exists():
        raise FileExistsError('Credentials already exist. Refusing to overwrite.')
    # Prevent temporary files from being readable by other local users on Unix.
    path = CREDENTIAL_FILE.with_name('.security_auth.pending_' + secrets.token_hex(7))
    with open(path, 'x', encoding='utf-8') as out:
        json.dump(payload, out, separators=(',', ':'))
    if os.name != 'nt':
        os.chmod(path, 0o600)
    os.replace(path, CREDENTIAL_FILE)
    if os.name != 'nt':
        os.chmod(CREDENTIAL_FILE, 0o600)


def _load() -> dict | None:
    try:
        data = json.loads(CREDENTIAL_FILE.read_text(encoding='utf-8'))
        if data.get('schema') != 1 or not 500_000 <= int(data.get('iterations', 0)) <= 2_000_000:
            return None
        return data
    except (FileNotFoundError, json.JSONDecodeError, KeyError, TypeError, ValueError):
        return None


def check_password(password: str, data: dict) -> bool:
    try:
        salt = base64.urlsafe_b64decode(data['salt'] + '==')
        expected = base64.urlsafe_b64decode(data['password_hash'] + '==')
        actual = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, int(data['iterations']))
        return hmac.compare_digest(expected, actual)
    except (ValueError, KeyError, TypeError):
        return False


def totp_code(seed: str, counter: int) -> str:
    key = base64.b32decode(seed + '=' * ((-len(seed)) % 8))
    digest = hmac.new(key, counter.to_bytes(8, 'big'), hashlib.sha1).digest()
    offset = digest[-1] & 0xf
    n = int.from_bytes(digest[offset:offset + 4], 'big') & 0x7fffffff
    return f'{n % 1_000_000:06d}'


def verify_totp(seed: str, code: str, now: float | None = None) -> int | None:
    if not re.fullmatch(r'\d{6}', code or ''):
        return None
    slot = int((time.time() if now is None else now) // 30)
    for candidate in (slot - 1, slot, slot + 1):
        if candidate >= 0 and hmac.compare_digest(code, totp_code(seed, candidate)):
            return candidate
    return None


def _get_session(token: str | None, now: float | None = None):
    if not token or len(token) > 512:
        return None
    key = hashlib.sha256(token.encode()).hexdigest()
    instant = time.monotonic() if now is None else now
    with _lock:
        session = _sessions.get(key)
        if session is None:
            return None
        if instant > session['absolute_expiry'] or instant - session['last_used'] > IDLE_SECONDS:
            _sessions.pop(key, None)
            return None
        session['last_used'] = instant
        return session


def login(password: str, code: str, client: str, now: float | None = None):
    global _last_totp_counter
    monotonic_now = time.monotonic()
    with _lock:
        tries = _failures[client]
        while tries and monotonic_now - tries[0] > LOCK_SECONDS:
            tries.popleft()
        if len(tries) >= LIMIT_ATTEMPTS:
            return None, 'locked'
        data = _load()
        if data is None:
            return None, 'unconfigured'
        pwd = check_password(password, data)
        slot = verify_totp(data['totp_seed'], code, now=now)
        if not pwd or slot is None or slot <= _last_totp_counter:
            tries.append(monotonic_now)
            return None, 'invalid'
        _last_totp_counter = slot
        tries.clear()
        token = secrets.token_urlsafe(48)
        csrf = secrets.token_urlsafe(32)
        _sessions[hashlib.sha256(token.encode()).hexdigest()] = {
            'created': monotonic_now,
            'absolute_expiry': monotonic_now + MAX_SESSION_SECONDS,
            'last_used': monotonic_now,
            'csrf': csrf,
        }
        return (token, csrf), None


def _same_origin(scope) -> bool:
    headers = {k.lower(): v.decode('latin1') for k,v in scope.get('headers', [])}
    origin = headers.get(b'origin')
    site = headers.get(b'sec-fetch-site', '')
    if site and site not in ('same-origin', 'none'):
        return False
    return origin in ORIGINS


class SecurityGate:
    """ASGI guard applied to all HTTP routes including docs and API.

    Defaults to denial when no administrator password/2FA has been installed.
    Injects the server-side API access key ONLY after validating the session.
    """
    def __init__(self, app, api_key_getter):
        self.app = app
        self.api_key_getter = api_key_getter

    async def __call__(self, scope, receive, send):
        # No websocket endpoints are currently audited. Fail closed rather than
        # letting a future websocket bypass the HTTP session gateway.
        if scope['type'] == 'websocket':
            await send({'type': 'websocket.close', 'code': 1008})
            return
        if scope['type'] != 'http':
            await self.app(scope, receive, send)
            return
        headers = {k.lower(): v.decode('latin1') for k,v in scope.get('headers', [])}
        host = headers.get(b'host', '').lower()
        path = scope.get('path', '/')
        method = scope.get('method', 'GET').upper()
        # Host headers alone are not proof of local origin: also verify the TCP peer.
        peer = (scope.get('client') or ('', 0))[0]
        if host not in HOSTS or peer not in ('127.0.0.1', '::1'):
            return await JSONResponse({'detail': 'Localhost access only.'}, status_code=403)(scope, receive, send)
        if method not in ('GET','HEAD','OPTIONS') and not _same_origin(scope):
            return await JSONResponse({'detail': 'Invalid request origin.'}, status_code=403)(scope, receive, send)
        public = (method == 'GET' and path in ('/login','/secure/status', '/secure/login.js','/secure/login.css')) or (method == 'POST' and path == '/secure/login')
        cookie_str = headers.get(b'cookie', '')
        cookies = {}
        for crumb in cookie_str.split(';'):
            if '=' in crumb:
                k,v = crumb.strip().split('=', 1)
                cookies[k] = v
        session = _get_session(cookies.get(COOKIE))
        if not public and not session:
            if path in ('/','/ui','/ui/') or path.startswith('/ui/'):
                return await RedirectResponse('/login', status_code=303)(scope, receive, send)
            return await JSONResponse({'detail':'Authentication required'}, status_code=401)(scope, receive, send)
        if not public and method not in ('GET','HEAD','OPTIONS'):
            csrf = headers.get(b'x-vt-csrf', '')
            if not csrf or not hmac.compare_digest(csrf, session['csrf']):
                return await JSONResponse({'detail':'CSRF validation failed'}, status_code=403)(scope, receive, send)
        if session and not public:
            key = self.api_key_getter()
            if key and not key.startswith('REPLACE_WITH_'):
                # Prevent user-supplied x-api-key from bypassing the secure gate.
                revised = [(k,v) for k,v in scope['headers'] if k.lower()!=b'x-api-key']
                revised.append((b'x-api-key', key.encode('ascii')))
                scope = dict(scope)
                scope['headers'] = revised
        # Constrain scripts with hashes for inline code, rather than unsafe-inline JS.
        inline = ''
        if path in ('/ui/index.html','/ui/'):
            for block in re.findall(r'<script\b(?![^>]*\bsrc=)[^>]*>(.*?)</script>',
                                    (PUBLIC/'index.html').read_text(encoding='utf-8'), re.S|re.I):
                inline += ' ' + "'sha256-" + base64.b64encode(hashlib.sha256(block.encode('utf-8')).digest()).decode() + "'"
        csp = "default-src 'none'; script-src 'self'" + inline + "; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'"
        async def send_secure(message):
            if message['type'] == 'http.response.start':
                head=list(message.get('headers', []))
                head += [
                    (b'content-security-policy', csp.encode('ascii')),
                    (b'x-content-type-options', b'nosniff'),
                    (b'referrer-policy', b'no-referrer'),
                    (b'x-frame-options', b'DENY'),
                    (b'permissions-policy', b'camera=(), microphone=(), geolocation=()'),
                    (b'cache-control', b'no-store'),
                ]
                message=dict(message, headers=head)
            await send(message)
        await self.app(scope, receive, send_secure)


router = APIRouter(tags=['Secure local login'])

class LoginRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    password: str=Field(min_length=1, max_length=1024)
    totp: str=Field(min_length=6, max_length=6)


@router.get('/login', include_in_schema=False)
def login_page():
    return HTMLResponse((SECURE_ASSETS/'login.html').read_text(encoding='utf-8'))


@router.get('/secure/login.js', include_in_schema=False)
def login_js():
    return Response((SECURE_ASSETS/'login.js').read_bytes(), media_type='application/javascript')


@router.get('/secure/login.css', include_in_schema=False)
def login_css():
    return Response((SECURE_ASSETS/'login.css').read_bytes(), media_type='text/css')


@router.get('/secure/status')
def auth_status():
    return {'configured':_load() is not None, 'session_required':True, 'totp_required':True}


@router.post('/secure/login')
def secure_login(data: LoginRequest, request: Request):
    client = request.client.host if request.client else 'unknown'
    result, error = login(data.password, data.totp, client)
    if error == 'unconfigured':
        raise HTTPException(503, 'Run setup_security.py locally before signing in.')
    if error == 'locked':
        raise HTTPException(429, 'Too many attempts. Try again later.')
    if error:
        raise HTTPException(401, 'Invalid password or authentication code.')
    token, csrf = result
    response = JSONResponse({'authenticated':True, 'next':'/ui/index.html'})
    # Browser session is local-only HTTP over loopback. Never expose remotely.
    response.set_cookie(COOKIE, token, max_age=MAX_SESSION_SECONDS, httponly=True,
                        secure=False, samesite='strict', path='/')
    response.set_cookie(CSRFC, csrf, max_age=MAX_SESSION_SECONDS, httponly=False,
                        secure=False, samesite='strict', path='/')
    return response


@router.post('/secure/logout')
def secure_logout(request: Request):
    token = request.cookies.get(COOKIE, '')
    with _lock:
        _sessions.pop(hashlib.sha256(token.encode()).hexdigest(), None)
    result = JSONResponse({'logged_out':True})
    result.delete_cookie(COOKIE, path='/')
    result.delete_cookie(CSRFC, path='/')
    return result


@router.get('/secure/session')
def secure_session():
    return {'authenticated':True, 'session_mode':'password_totp'}


def install_gate(app, api_key_getter):
    app.include_router(router)
    app.mount('/ui', StaticFiles(directory=str(PUBLIC), html=True), name='secure-ui')
    app.add_middleware(SecurityGate, api_key_getter=api_key_getter)
