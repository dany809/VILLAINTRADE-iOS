"""Persistent local authentication and encrypted provider credential storage.

This module never returns stored provider secrets through a status API. Sessions
are opaque bearer tokens; only their SHA-256 hashes are stored. The encryption
key must be backed up separately from the database and protected by OS ACLs.
"""
from __future__ import annotations

import base64
from contextlib import contextmanager
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
from urllib.parse import quote

from cryptography.fernet import Fernet

ITERATIONS = 650_000


class SecurityError(ValueError):
    pass


@contextmanager
def _connect(path):
    """Own one connection and its transaction, including Windows file handles.

    sqlite3.Connection.__exit__ commits or rolls back but does not close. Keep
    its transaction behavior and deterministically close on every exit, even
    when configuration fails or a caller returns/raises inside the context.
    Materialized sqlite3.Row values remain usable after the connection closes.
    """
    db = sqlite3.connect(str(path), timeout=15)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=15000")
        db.execute("PRAGMA foreign_keys=ON")
        with db:
            yield db
    finally:
        db.close()


def totp_code(secret: str, counter: int) -> str:
    key = base64.b32decode(secret + '=' * (-len(secret) % 8))
    digest = hmac.new(key, counter.to_bytes(8, 'big'), hashlib.sha1).digest()
    offset = digest[-1] & 15
    return f"{(int.from_bytes(digest[offset:offset+4], 'big') & 0x7fffffff) % 1_000_000:06d}"


class CredentialVault:
    def __init__(self, path, fernet):
        self.path, self._fernet = path, fernet

    @staticmethod
    def _name(name):
        if not re.fullmatch(r'[a-zA-Z0-9_.:-]{1,80}', name or ''):
            raise SecurityError('Invalid credential name.')

    def set(self, name: str, value: dict):
        self._name(name)
        if not isinstance(value, dict):
            raise SecurityError('Credentials must be a mapping.')
        encoded = json.dumps(value, allow_nan=False).encode()
        if len(encoded) > 64_000:
            raise SecurityError('Credential payload too large.')
        # Wallet recovery phrases and private keys are never accepted by this
        # provider credential store; browser wallets retain their own signing.
        forbidden = ('private_key', 'privatekey', 'mnemonic', 'seed_phrase', 'recovery_phrase')
        if any(key.lower() in forbidden for key in value):
            raise SecurityError('Wallet signing secrets must remain in the wallet.')
        with _connect(self.path) as db:
            db.execute('INSERT OR REPLACE INTO auth_credentials(name,ciphertext,updated) VALUES(?,?,?)',
                       (name, self._fernet.encrypt(encoded), time.time()))

    def get(self, name: str):
        self._name(name)
        with _connect(self.path) as db:
            row = db.execute('SELECT ciphertext FROM auth_credentials WHERE name=?', (name,)).fetchone()
        return json.loads(self._fernet.decrypt(row['ciphertext'])) if row else None

    def delete(self, name: str):
        self._name(name)
        with _connect(self.path) as db:
            db.execute('DELETE FROM auth_credentials WHERE name=?', (name,))

    def names(self):
        with _connect(self.path) as db:
            return [r['name'] for r in db.execute('SELECT name FROM auth_credentials ORDER BY name')]


class Security:
    """One local administrator. Server route guards must restrict bootstrap to loopback."""
    def __init__(self, db_path, data_dir=None, session_seconds=3600):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.data_dir = Path(data_dir or self.db_path.parent / '.security')
        self.data_dir.mkdir(parents=True, exist_ok=True)
        if os.name != 'nt':
            os.chmod(self.data_dir, 0o700)
        keyfile = self.data_dir / 'master.key'
        if not keyfile.exists():
            # Never silently replace a lost key when encrypted state exists.
            if self.db_path.exists():
                with _connect(self.db_path) as existing:
                    tables = {r[0] for r in existing.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                    has_admin = 'auth_admin' in tables and existing.execute('SELECT 1 FROM auth_admin LIMIT 1').fetchone()
                    has_credentials = 'auth_credentials' in tables and existing.execute('SELECT 1 FROM auth_credentials LIMIT 1').fetchone()
                    if has_admin or has_credentials:
                        raise SecurityError('Encryption key missing. Restore the matching protected key backup.')
            try:
                fd = os.open(keyfile, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, 'wb') as out:
                    out.write(Fernet.generate_key())
                    out.flush()
                    os.fsync(out.fileno())
            except FileExistsError:
                pass
        if os.name != 'nt':
            os.chmod(keyfile, 0o600)
        self._key = keyfile.read_bytes()
        self._fernet = Fernet(self._key)
        self.session_seconds = min(max(int(session_seconds), 60), 28_800)
        with _connect(self.db_path) as db:
            db.executescript('''
            CREATE TABLE IF NOT EXISTS auth_admin(
                id INTEGER PRIMARY KEY CHECK(id=1), salt BLOB NOT NULL, pwd BLOB NOT NULL,
                iterations INTEGER NOT NULL, totp BLOB NOT NULL, enabled INTEGER NOT NULL DEFAULT 0,
                last_counter INTEGER NOT NULL DEFAULT -1);
            CREATE TABLE IF NOT EXISTS auth_sessions(
                hash TEXT PRIMARY KEY, created REAL NOT NULL, expires REAL NOT NULL,
                last_used REAL NOT NULL, two_factor INTEGER NOT NULL, revoked INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS auth_attempts(timestamp REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS auth_credentials(name TEXT PRIMARY KEY, ciphertext BLOB NOT NULL, updated REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS auth_devices(
                hash TEXT PRIMARY KEY, created REAL NOT NULL, expires REAL NOT NULL,
                last_used REAL NOT NULL, revoked INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS auth_device_sessions(
                session_hash TEXT PRIMARY KEY, device_hash TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS auth_device_attempts(timestamp REAL NOT NULL);
            ''')
        if os.name != 'nt':
            os.chmod(self.db_path, 0o600)
        self.credentials = CredentialVault(self.db_path, self._fernet)

    def sign(self, value: str) -> str:
        """Internal order/audit integrity tag; not a broker or wallet signature."""
        return hmac.new(self._key, value.encode(), hashlib.sha256).hexdigest()

    def status(self):
        with _connect(self.db_path) as db:
            row = db.execute('SELECT enabled FROM auth_admin WHERE id=1').fetchone()
        return {'configured': row is not None, 'two_factor_enabled': bool(row and row['enabled'])}

    def setup(self, password: str):
        if not isinstance(password, str) or not 15 <= len(password) <= 1024:
            raise SecurityError('Use a password between 15 and 1024 characters.')
        salt = secrets.token_bytes(32)
        derived = hashlib.pbkdf2_hmac('sha256', password.encode(), salt, ITERATIONS)
        secret = base64.b32encode(secrets.token_bytes(20)).decode().rstrip('=')
        with _connect(self.db_path) as db:
            try:
                db.execute('INSERT INTO auth_admin(id,salt,pwd,iterations,totp) VALUES(1,?,?,?,?)',
                           (salt, derived, ITERATIONS, self._fernet.encrypt(secret.encode())))
            except sqlite3.IntegrityError as exc:
                raise SecurityError('Administrator already configured.') from exc
        return {'secret': secret, 'uri': 'otpauth://totp/VILLAINTRADE:LocalAdmin?secret=' + quote(secret) + '&issuer=VILLAINTRADE&algorithm=SHA1&digits=6&period=30'}

    @staticmethod
    def _counter(secret, code, now):
        if not re.fullmatch(r'\d{6}', str(code or '')):
            return None
        counter = int(now // 30)
        for candidate in (counter - 1, counter, counter + 1):
            if candidate >= 0 and hmac.compare_digest(str(code), totp_code(secret, candidate)):
                return candidate
        return None

    def login(self, password: str, totp=None):
        if not isinstance(password, str) or len(password) > 1024:
            raise SecurityError('Invalid password or authentication code.')
        now = time.time()
        with _connect(self.db_path) as db:
            # Serialize TOTP replay checking and lockout across processes/restarts.
            db.execute('BEGIN IMMEDIATE')
            db.execute('DELETE FROM auth_attempts WHERE timestamp<?', (now - 900,))
            if db.execute('SELECT count(*) FROM auth_attempts').fetchone()[0] >= 5:
                raise SecurityError('Login rate limit reached. Retry after 15 minutes.')
            row = db.execute('SELECT * FROM auth_admin WHERE id=1').fetchone()
            valid, counter = False, None
            if row:
                actual = hashlib.pbkdf2_hmac('sha256', password.encode(), row['salt'], row['iterations'])
                valid = hmac.compare_digest(actual, row['pwd'])
                if row['enabled']:
                    secret = self._fernet.decrypt(row['totp']).decode()
                    counter = self._counter(secret, totp, now)
                    valid = valid and counter is not None and counter > row['last_counter']
            if not valid:
                db.execute('INSERT INTO auth_attempts VALUES(?)', (now,))
                db.commit()
                raise SecurityError('Invalid password or authentication code.')
            db.execute('DELETE FROM auth_attempts')
            if counter is not None:
                db.execute('UPDATE auth_admin SET last_counter=? WHERE id=1', (counter,))
            token = secrets.token_urlsafe(48)
            expires = now + self.session_seconds
            db.execute('INSERT INTO auth_sessions VALUES(?,?,?,?,?,0)',
                       (hashlib.sha256(token.encode()).hexdigest(), now, expires, now, row['enabled']))
        return {'token': token, 'expires_at': expires, 'two_factor': bool(row['enabled']), 'fresh_auth': True}

    def _verify_in(self, db, token: str, require_2fa=False, require_fresh=False):
        """Validate in the caller's transaction so revocation and privileged
        mutations have one serialization point. Does not start/commit a DB.
        """
        if not isinstance(token, str) or not 20 <= len(token) <= 128:
            raise SecurityError('Authentication required.')
        now = time.time()
        digest = hashlib.sha256(token.encode()).hexdigest()
        row = db.execute('SELECT * FROM auth_sessions WHERE hash=?', (digest,)).fetchone()
        if not row or row['revoked'] or row['expires'] <= now or row['last_used'] < now - 1200:
            raise SecurityError('Session expired or invalid.')
        remembered = db.execute('SELECT device_hash FROM auth_device_sessions WHERE session_hash=?', (digest,)).fetchone()
        if remembered:
            device = db.execute('SELECT revoked,expires FROM auth_devices WHERE hash=?', (remembered['device_hash'],)).fetchone()
            if not device or device['revoked'] or device['expires'] <= now:
                raise SecurityError('Remembered device expired or revoked. Sign in again.')
        if require_fresh and (remembered or now - row['created'] > 300):
            raise SecurityError('Fresh password authentication is required for this action.')
        if require_2fa and not row['two_factor']:
            raise SecurityError('Confirmed two-factor authentication is required for this action.')
        return {'session_id': digest, 'two_factor': bool(row['two_factor']), 'expires_at': row['expires'], 'remembered_device': bool(remembered), 'fresh_auth': not remembered and now - row['created'] <= 300}

    def verify(self, token: str, require_2fa=False, require_fresh=False):
        with _connect(self.db_path) as db:
            result = self._verify_in(db, token, require_2fa, require_fresh)
            db.execute('UPDATE auth_sessions SET last_used=? WHERE hash=?', (time.time(), result['session_id']))
        return result

    def enable_totp(self, token: str, code: str):
        self.verify(token, require_fresh=True)
        now = time.time()
        with _connect(self.db_path) as db:
            db.execute('BEGIN IMMEDIATE')
            self._verify_in(db, token, require_fresh=True)
            row = db.execute('SELECT * FROM auth_admin WHERE id=1').fetchone()
            if row['enabled']:
                raise SecurityError('Two-factor authentication already enabled.')
            counter = self._counter(self._fernet.decrypt(row['totp']).decode(), code, now)
            if counter is None:
                raise SecurityError('Invalid authentication code.')
            db.execute('UPDATE auth_admin SET enabled=1,last_counter=? WHERE id=1', (counter,))
            db.execute('UPDATE auth_sessions SET revoked=1')
            db.execute('UPDATE auth_devices SET revoked=1')
        return {'two_factor_enabled': True, 'login_required': True}

    def enrollment(self, token: str):
        """Recover interrupted initial enrollment after password authentication.

        This secret is never available once two-factor enrollment is confirmed.
        """
        self.verify(token, require_fresh=True)
        with _connect(self.db_path) as db:
            db.execute('BEGIN IMMEDIATE')
            self._verify_in(db, token, require_fresh=True)
            row = db.execute('SELECT totp,enabled FROM auth_admin WHERE id=1').fetchone()
        if not row or row['enabled']:
            raise SecurityError('Two-factor enrollment is already complete or unavailable.')
        secret = self._fernet.decrypt(row['totp']).decode()
        return {'secret': secret, 'uri': 'otpauth://totp/VILLAINTRADE:LocalAdmin?secret=' + quote(secret) + '&issuer=VILLAINTRADE&algorithm=SHA1&digits=6&period=30'}

    def sessions(self, token: str):
        current = self.verify(token)
        now = time.time()
        with _connect(self.db_path) as db:
            rows = db.execute('''SELECT s.*, m.device_hash, d.revoked AS device_revoked, d.expires AS device_expires
                FROM auth_sessions s LEFT JOIN auth_device_sessions m ON m.session_hash=s.hash
                LEFT JOIN auth_devices d ON d.hash=m.device_hash ORDER BY s.created DESC LIMIT 100''').fetchall()
        return [{'session_id': r['hash'], 'created_at': r['created'], 'expires_at': r['expires'],
                 'last_used': r['last_used'], 'two_factor': bool(r['two_factor']),
                 'active': not r['revoked'] and r['expires'] > now and r['last_used'] >= now - 1200
                    and (not r['device_hash'] or (r['device_revoked'] == 0 and r['device_expires'] > now)),
                 'current': r['hash'] == current['session_id']} for r in rows]

    def revoke_session(self, token: str, session_id: str):
        self.verify(token, require_2fa=True, require_fresh=True)
        if not re.fullmatch(r'[0-9a-f]{64}', session_id or ''):
            raise SecurityError('Invalid session identifier.')
        with _connect(self.db_path) as db:
            db.execute('BEGIN IMMEDIATE')
            self._verify_in(db, token, require_2fa=True, require_fresh=True)
            db.execute('UPDATE auth_sessions SET revoked=1 WHERE hash=?', (session_id,))
            db.execute('UPDATE auth_devices SET revoked=1 WHERE hash IN (SELECT device_hash FROM auth_device_sessions WHERE session_hash=?)', (session_id,))

    def logout(self, token: str):
        digest = hashlib.sha256(str(token).encode()).hexdigest()
        with _connect(self.db_path) as db:
            db.execute('UPDATE auth_sessions SET revoked=1 WHERE hash=?', (digest,))
            db.execute('UPDATE auth_devices SET revoked=1 WHERE hash IN (SELECT device_hash FROM auth_device_sessions WHERE session_hash=?)', (digest,))

    def revoke_all(self, token: str):
        self.verify(token, require_2fa=True, require_fresh=True)
        with _connect(self.db_path) as db:
            db.execute('BEGIN IMMEDIATE')
            self._verify_in(db, token, require_2fa=True, require_fresh=True)
            db.execute('UPDATE auth_sessions SET revoked=1')
            db.execute('UPDATE auth_devices SET revoked=1')


    def enroll_device(self, token: str):
        """Issue a revocable, hashed device credential after fresh authentication.

        The native desktop must encrypt this opaque value with OS protection.
        It never contains a password and cannot establish a 2FA session.
        """
        self.verify(token, require_fresh=True,
                    require_2fa=self.status()['two_factor_enabled'])
        now = time.time()
        credential = secrets.token_urlsafe(48)
        digest = hashlib.sha256(credential.encode()).hexdigest()
        expires = now + 30 * 86400
        with _connect(self.db_path) as db:
            # Revocation and credential minting have one serialization point.
            # A prior verify cannot authorize enrollment after logout/revoke-all.
            db.execute('BEGIN IMMEDIATE')
            admin = db.execute('SELECT enabled FROM auth_admin WHERE id=1').fetchone()
            self._verify_in(db, token, require_fresh=True, require_2fa=bool(admin and admin['enabled']))
            now = time.time()
            db.execute('INSERT INTO auth_devices VALUES(?,?,?,?,0)', (digest, now, expires, now))
        return {'device_token': credential, 'expires_at': expires, 'two_factor': False}

    def unlock_device(self, device_token: str):
        # Uniform rejection and a separate persistent quota protect this route.
        valid_shape = isinstance(device_token, str) and 40 <= len(device_token) <= 128
        digest = hashlib.sha256((device_token if valid_shape else '').encode()).hexdigest()
        now = time.time()
        with _connect(self.db_path) as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('DELETE FROM auth_device_attempts WHERE timestamp<?', (now - 900,))
            if db.execute('SELECT count(*) FROM auth_device_attempts').fetchone()[0] >= 20:
                raise SecurityError('Device unlock rate limit reached. Retry after 15 minutes.')
            row = db.execute('SELECT * FROM auth_devices WHERE hash=?', (digest,)).fetchone()
            if not valid_shape or not row or row['revoked'] or row['expires'] <= now:
                db.execute('INSERT INTO auth_device_attempts VALUES(?)', (now,))
                db.commit()
                raise SecurityError('Remembered device expired or revoked. Sign in again.')
            token = secrets.token_urlsafe(48)
            session_hash = hashlib.sha256(token.encode()).hexdigest()
            expires = min(now + self.session_seconds, row['expires'])
            db.execute('INSERT INTO auth_sessions VALUES(?,?,?,?,0,0)', (session_hash, now, expires, now))
            db.execute('INSERT INTO auth_device_sessions VALUES(?,?)', (session_hash, digest))
            db.execute('UPDATE auth_devices SET last_used=? WHERE hash=?', (now, digest))
        return {'token': token, 'expires_at': expires, 'two_factor': False,
                'fresh_auth': False, 'remembered_device': True}

    def revoke_device(self, token: str, device_token: str):
        self.verify(token)
        if not isinstance(device_token, str) or not 40 <= len(device_token) <= 128:
            raise SecurityError('Invalid remembered device.')
        digest = hashlib.sha256(device_token.encode()).hexdigest()
        with _connect(self.db_path) as db:
            db.execute('BEGIN IMMEDIATE')
            self._verify_in(db, token)
            db.execute('UPDATE auth_devices SET revoked=1 WHERE hash=?', (digest,))
            db.execute('UPDATE auth_sessions SET revoked=1 WHERE hash IN (SELECT session_hash FROM auth_device_sessions WHERE device_hash=?)', (digest,))
        return {'revoked': True}
