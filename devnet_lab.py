"""Isolated Solana Devnet transaction-lifecycle laboratory.

This is NOT a trading engine: it submits at most three zero-lamport
self-transfers from an ephemeral test-only account. It is impossible to pass
an imported wallet, an external destination, a positive transfer amount, or
any mainnet RPC into the production adapter.

Designed for rehearsal of signature, simulation, submission, confirmation,
uncertain outcomes and reproducible operational learning. No profitability
or market-direction claims are made.
"""
from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import time
from typing import Callable

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request

# Use official cluster identity, not a switchable SOLANA_RPC_URL.
DEVNET_RPC = 'https://api.devnet.solana.com'
DEVNET_GENESIS = 'EtWTRABZaYq6iMfeYKouRu166VU2xqa1wcaWoxPkrZBG'
MAX_TEST_TX = 3
MIN_SECONDS_BETWEEN_TESTS = 90
MAX_TEST_WALLET_BALANCE = 2_000_000_000  # 2 TEST SOL: never process a rich account
MIN_BALANCE_FOR_FEE = 20_000


def utc() -> str:
    return datetime.now(timezone.utc).isoformat()


class DevnetSafetyError(Exception):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class LaboratoryJournal:
    """Atomic decision memory. Reject repeated unresolved failure classes."""
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('''CREATE TABLE IF NOT EXISTS devnet_runs (
                id INTEGER PRIMARY KEY, at_utc TEXT NOT NULL,
                event TEXT NOT NULL, code TEXT NOT NULL,
                signature TEXT, detail_json TEXT NOT NULL)''')
            db.execute('''CREATE TABLE IF NOT EXISTS devnet_blocks (
                fingerprint TEXT PRIMARY KEY, first_utc TEXT NOT NULL,
                last_utc TEXT NOT NULL, count INTEGER NOT NULL,
                reason TEXT NOT NULL)''')
            db.execute('''CREATE TABLE IF NOT EXISTS devnet_pending_broadcast (
                id INTEGER PRIMARY KEY CHECK(id=1), at_utc TEXT NOT NULL,
                signature TEXT, wallet_address TEXT)''')
            # Existing Stage 13 journals are upgraded in-place without deleting data.
            columns = {row[1] for row in db.execute('PRAGMA table_info(devnet_pending_broadcast)')}
            if 'wallet_address' not in columns:
                db.execute('ALTER TABLE devnet_pending_broadcast ADD COLUMN wallet_address TEXT')

    def _db(self):
        return sqlite3.connect(str(self.path), timeout=8)

    def record(self, event: str, code: str, *, signature: str | None = None, details: dict | None = None):
        if event not in ('ATTEMPT', 'CONFIRMED', 'BLOCKED', 'FAILED', 'UNKNOWN', 'STARTED', 'STOPPED'):
            raise ValueError('Unsupported event')
        with self._db() as db:
            db.execute('INSERT INTO devnet_runs (at_utc,event,code,signature,detail_json) VALUES (?,?,?,?,?)',
                       (utc(), event, code[:80], (signature or '')[:128], json.dumps(details or {})))

    def block(self, code: str):
        # Only preapproved class identifiers, never raw exceptions or secrets.
        if code not in ('WRONG_CLUSTER', 'RPC_UNAVAILABLE', 'INSUFFICIENT_TEST_SOL',
                        'SIMULATION_FAILED', 'SUBMISSION_UNCERTAIN', 'CONFIRMATION_UNCERTAIN',
                        'TRANSACTION_REJECTED', 'TEST_WALLET_TOO_LARGE'):
            code = 'SUBMISSION_UNCERTAIN'
        fingerprint = 'devnet-self-check:' + code
        with self._db() as db:
            db.execute('''INSERT INTO devnet_blocks VALUES (?,?,?,1,?)
                ON CONFLICT(fingerprint) DO UPDATE SET count=count+1,last_utc=excluded.last_utc''',
                (fingerprint, utc(), utc(), code))
        self.record('FAILED', code)

    def unresolved(self):
        with self._db() as db:
            return [{'fingerprint': row[0], 'reason': row[1], 'occurrences': row[2]}
                    for row in db.execute('SELECT fingerprint,reason,count FROM devnet_blocks ORDER BY first_utc')]

    def history(self, limit=24):
        with self._db() as db:
            return [{'at_utc': r[0], 'event': r[1], 'code': r[2], 'signature': r[3] or None}
                    for r in db.execute('SELECT at_utc,event,code,signature FROM devnet_runs ORDER BY id DESC LIMIT ?', (limit,))]

    def confirmed_count(self):
        with self._db() as db:
            return int(db.execute("SELECT count(*) FROM devnet_runs WHERE event='CONFIRMED'").fetchone()[0])

    def pending_broadcast(self):
        with self._db() as db:
            row = db.execute('SELECT at_utc,signature,wallet_address FROM devnet_pending_broadcast WHERE id=1').fetchone()
            return {'at_utc':row[0], 'signature':row[1], 'wallet_address':row[2]} if row else None

    def reserve_broadcast(self, signature: str | None = None, wallet_address: str | None = None):
        # Commit the uncertainty marker *before* network I/O, so a killed
        # process cannot erase the possibility of an already accepted send.
        with self._db() as db:
            db.execute('INSERT INTO devnet_pending_broadcast (id,at_utc,signature,wallet_address) VALUES (1,?,?,?)',
                       (utc(), signature, wallet_address))

    def note_signature(self, signature: str):
        with self._db() as db:
            db.execute('UPDATE devnet_pending_broadcast SET signature=? WHERE id=1',(signature,))

    def confirm_broadcast(self, signature: str, verified: dict, *, recovered: bool = False):
        # Both durable confirmation evidence and pending-marker removal
        # commit atomically in the same SQLite transaction.
        with self._db() as db:
            previous = db.execute('SELECT signature FROM devnet_pending_broadcast WHERE id=1').fetchone()
            if previous is None or (previous[0] is not None and previous[0] != signature):
                raise DevnetSafetyError('CONFIRMATION_UNCERTAIN')
            db.execute('INSERT INTO devnet_runs(at_utc,event,code,signature,detail_json) VALUES (?,?,?,?,?)',
                       (utc(),'CONFIRMED','RECOVERED_DEVNET_SELF_CHECK' if recovered else 'DEVNET_SELF_CHECK',
                        signature,json.dumps(verified)))
            db.execute('DELETE FROM devnet_pending_broadcast WHERE id=1')

    def clear_blocks(self):
        # Explicit human acknowledgement is separate from turning the worker ON.
        with self._db() as db:
            pending = db.execute('SELECT signature FROM devnet_pending_broadcast WHERE id=1').fetchone()
            db.execute('DELETE FROM devnet_blocks')
            db.execute('DELETE FROM devnet_pending_broadcast WHERE id=1')
            if pending:
                db.execute('INSERT INTO devnet_runs(at_utc,event,code,signature,detail_json) VALUES (?,?,?,?,?)',
                           (utc(),'STOPPED','HUMAN_REVIEW_ACKNOWLEDGED_UNCERTAIN_BROADCAST',pending[0], '{}'))
        self.record('STOPPED', 'ACKNOWLEDGED_FAILURE_REVIEW')


class RpcAdapter:
    """Fixed official Devnet RPC with short timeouts, no auto-retry for submits."""
    def __init__(self, client: httpx.AsyncClient | None = None):
        self.client = client

    async def call(self, method: str, params: list | None = None):
        # Explicit allowlist; cannot be repurposed into arbitrary RPC proxy.
        if method not in ('getGenesisHash', 'getBalance', 'getLatestBlockhash',
                          'simulateTransaction', 'sendTransaction', 'getSignatureStatuses', 'getTransaction'):
            raise DevnetSafetyError('RPC_METHOD_DENIED')
        async def send(client):
            response = await client.post(DEVNET_RPC, json={
                'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params or []
            })
            response.raise_for_status()
            result = response.json()
            if not isinstance(result, dict) or 'error' in result or 'result' not in result:
                raise DevnetSafetyError('RPC_UNAVAILABLE')
            return result['result']
        try:
            if self.client is not None:
                return await send(self.client)
            async with httpx.AsyncClient(timeout=9.0, follow_redirects=False) as client:
                return await send(client)
        except (httpx.HTTPError, ValueError, TypeError) as exc:
            raise DevnetSafetyError('RPC_UNAVAILABLE') from exc


def verify_devnet_self_check_receipt(receipt, address: str, signature: str):
    """Fail closed unless the chain confirms the intended self-check and fee.

    This validator NEVER authorizes another transaction. Receipt data may be
    unavailable temporarily; that is an uncertain result, not a success.
    """
    if not isinstance(receipt, dict) or not isinstance(receipt.get('slot'), int) or receipt['slot'] <= 0:
        raise DevnetSafetyError('CONFIRMATION_UNCERTAIN')
    meta = receipt.get('meta')
    tx = receipt.get('transaction')
    if not isinstance(meta, dict) or not isinstance(tx, dict) or meta.get('err') is not None:
        raise DevnetSafetyError('TRANSACTION_REJECTED')
    if not isinstance(tx.get('signatures'), list) or signature not in tx['signatures']:
        raise DevnetSafetyError('CONFIRMATION_UNCERTAIN')
    msg = tx.get('message')
    keys = msg.get('accountKeys') if isinstance(msg, dict) else None
    if not isinstance(keys, list) or not keys or keys[0] != address:
        raise DevnetSafetyError('CONFIRMATION_UNCERTAIN')
    # We created exactly one system self-transfer of 0 lamports. Reject any
    # unexpected instruction or destination in the returned transaction.
    instructions = msg.get('instructions') if isinstance(msg, dict) else None
    if not isinstance(instructions, list) or len(instructions) != 1:
        raise DevnetSafetyError('CONFIRMATION_UNCERTAIN')
    instr = instructions[0]
    if not isinstance(instr, dict) or instr.get('programIdIndex') != 1 or instr.get('accounts') != [0,0]:
        raise DevnetSafetyError('CONFIRMATION_UNCERTAIN')
    # Encoded SystemProgram::Transfer instruction (tag 2, 0 lamports).
    # Do not infer a harmless transfer merely from a program ID.
    encoded = instr.get('data')
    alphabet = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'
    if not isinstance(encoded,str) or not 1 <= len(encoded) <= 64 or any(c not in alphabet for c in encoded):
        raise DevnetSafetyError('CONFIRMATION_UNCERTAIN')
    value = 0
    for c in encoded:
        value = value * 58 + alphabet.index(c)
    decoded = (b'\x00' * (len(encoded)-len(encoded.lstrip('1')))) + (value.to_bytes((value.bit_length()+7)//8,'big') if value else b'')
    if decoded != b'\x02' + b'\x00'*11:
        raise DevnetSafetyError('CONFIRMATION_UNCERTAIN')
    # Account keys are: signer and SystemProgram, no external destination.
    if len(keys) != 2 or keys[1] != '11111111111111111111111111111111':
        raise DevnetSafetyError('CONFIRMATION_UNCERTAIN')
    pre, post, fee = meta.get('preBalances'), meta.get('postBalances'), meta.get('fee')
    if not isinstance(pre, list) or not isinstance(post, list) or len(pre) != 2 or len(post) != 2:
        raise DevnetSafetyError('CONFIRMATION_UNCERTAIN')
    if not isinstance(fee, int) or fee < 0 or not all(isinstance(n,int) and n>=0 for n in pre+post):
        raise DevnetSafetyError('CONFIRMATION_UNCERTAIN')
    if pre[0] - post[0] != fee or pre[1] != post[1]:
        raise DevnetSafetyError('CONFIRMATION_UNCERTAIN')
    return {'slot': receipt['slot'], 'fee_lamports': fee}


class EphemeralDevnetSigner:
    """Solders in-process keypair; never accepts/imports/exports a secret."""
    def __init__(self):
        try:
            from solders.keypair import Keypair
        except ImportError as exc:
            raise DevnetSafetyError('SOLDERS_NOT_INSTALLED') from exc
        self._key = Keypair()  # LOST at process restart: intentionally test-only
        self.address = str(self._key.pubkey())

    def sign_self_check(self, blockhash: str) -> str:
        from solders.hash import Hash
        from solders.transaction import Transaction
        from solders.system_program import transfer, TransferParams
        pub = self._key.pubkey()
        ix = transfer(TransferParams(from_pubkey=pub, to_pubkey=pub, lamports=0))
        tx = Transaction.new_signed_with_payer([ix], pub, [self._key], Hash.from_string(blockhash))
        # A deterministic signature is known *before* broadcasting. Recording it
        # before network I/O makes crash recovery possible without the private key.
        self.last_signature = str(tx.signatures[0])
        return base64.b64encode(bytes(tx)).decode('ascii')


class DevnetLaboratory:
    def __init__(self, journal: LaboratoryJournal, rpc=None, signer_factory: Callable | None = None,
                 now: Callable[[], float] = time.monotonic):
        self.journal = journal
        self.rpc = rpc or RpcAdapter()
        self.signer_factory = signer_factory or EphemeralDevnetSigner
        self.now = now
        self.signer = None
        self.task: asyncio.Task | None = None
        self.lock = asyncio.Lock()
        self.in_flight = False
        self.last_attempt = float('-inf')
        self.last_error: str | None = None
        self.broadcast_maybe = False
        self.emergency_stopped = False
        self.run_confirmed = 0

    def status(self):
        return {
            'network': 'solana-devnet', 'rpc': DEVNET_RPC,
            'scope': 'ZERO_LAMPORT_SELF_TRANSFER_TEST_ONLY',
            'active': bool(self.task and not self.task.done()),
            'test_wallet_address': self.signer.address if self.signer else None,
            'test_wallet_ephemeral': True, 'mainnet_enabled': False,
            'phantom_wallet_authority': False, 'jupiter_swaps_supported': False,
            'confirmed_this_session': self.run_confirmed,
            'max_confirmed_this_session': MAX_TEST_TX,
            'emergency_stopped': self.emergency_stopped,
            'unresolved_failures': self.journal.unresolved(),
            'pending_broadcast_review': self.journal.pending_broadcast(),
            'recent': self.journal.history(),
            'last_error': self.last_error,
            'learning': 'persistent deterministic incident blocking, not model retraining',
        }

    async def validate_cluster(self):
        try:
            genesis = await self.rpc.call('getGenesisHash')
        except Exception as exc:
            raise DevnetSafetyError('RPC_UNAVAILABLE') from exc
        if genesis != DEVNET_GENESIS:
            raise DevnetSafetyError('WRONG_CLUSTER')

    async def run_one(self):
        async with self.lock:
            if self.in_flight:
                raise DevnetSafetyError('DUPLICATE_REJECTED')
            if self.emergency_stopped or self.journal.unresolved() or self.journal.pending_broadcast():
                raise DevnetSafetyError('BLOCKED_UNRESOLVED_FAILURE')
            if self.run_confirmed >= MAX_TEST_TX:
                raise DevnetSafetyError('SESSION_LIMIT_REACHED')
            if self.now() - self.last_attempt < MIN_SECONDS_BETWEEN_TESTS:
                raise DevnetSafetyError('COOLDOWN')
            self.last_attempt = self.now()
            self.in_flight = True
            signature = None
            self.broadcast_maybe = False
            try:
                # Validate before every transaction, not only when starting.
                await self.validate_cluster()
                if not self.signer:
                    self.signer = self.signer_factory()
                addr = self.signer.address
                balance = await self.rpc.call('getBalance', [addr, {'commitment':'confirmed'}])
                amount = balance['value']
                if not isinstance(amount, int) or amount < MIN_BALANCE_FOR_FEE:
                    raise DevnetSafetyError('INSUFFICIENT_TEST_SOL')
                if amount > MAX_TEST_WALLET_BALANCE:
                    raise DevnetSafetyError('TEST_WALLET_TOO_LARGE')
                block = await self.rpc.call('getLatestBlockhash', [{'commitment':'confirmed'}])
                raw = self.signer.sign_self_check(block['value']['blockhash'])
                check = await self.rpc.call('simulateTransaction', [raw, {
                    'encoding':'base64', 'sigVerify':True, 'commitment':'confirmed'}])
                if check.get('value', {}).get('err') is not None:
                    raise DevnetSafetyError('SIMULATION_FAILED')
                self.journal.record('ATTEMPT','SELF_CHECK_SIMULATED')
                # Do NOT retry after uncertain submission. Even a timeout may mean broadcast succeeded.
                expected_signature = getattr(self.signer, 'last_signature', None)
                if expected_signature is not None and (not isinstance(expected_signature, str)
                                                       or not 40 <= len(expected_signature) <= 128):
                    raise DevnetSafetyError('SUBMISSION_UNCERTAIN')
                self.journal.reserve_broadcast(expected_signature, addr)  # durable crash/restart protection
                self.broadcast_maybe = True  # Never assume a timeout means no submission.
                try:
                    signature = await self.rpc.call('sendTransaction', [raw, {
                        'encoding':'base64', 'skipPreflight':False, 'preflightCommitment':'confirmed',
                        'maxRetries':0}])
                except Exception as exc:
                    raise DevnetSafetyError('SUBMISSION_UNCERTAIN') from exc
                if not isinstance(signature, str) or len(signature) < 40:
                    raise DevnetSafetyError('SUBMISSION_UNCERTAIN')
                if expected_signature is not None and signature != expected_signature:
                    # The RPC response must match the locally signed transaction.
                    # An unexpected response is uncertain, never a confirmed success.
                    raise DevnetSafetyError('SUBMISSION_UNCERTAIN')
                # Persist signature before polling so an uncertain outcome can be reviewed.
                self.journal.note_signature(signature)
                self.journal.record('ATTEMPT','BROADCAST_ACCEPTED_UNCONFIRMED',signature=signature)
                # No transaction is counted until on-chain confirmation.
                for _ in range(12):
                    if self.emergency_stopped:
                        raise DevnetSafetyError('CONFIRMATION_UNCERTAIN')
                    await asyncio.sleep(2)
                    try:
                        result = await self.rpc.call('getSignatureStatuses', [[signature], {'searchTransactionHistory':True}])
                        item = result['value'][0]
                    except Exception:
                        continue
                    if item is None:
                        continue
                    if item.get('err') is not None:
                        raise DevnetSafetyError('TRANSACTION_REJECTED')
                    if item.get('confirmationStatus') in ('confirmed','finalized'):
                        # The RPC accepting a signature is not evidence of a completed
                        # self-check. Obtain the recorded transaction and verify the fee.
                        try:
                            receipt = await self.rpc.call('getTransaction', [signature, {
                                'encoding':'json', 'commitment':'confirmed',
                                'maxSupportedTransactionVersion':0}])
                            verified = verify_devnet_self_check_receipt(receipt, addr, signature)
                            verified['wallet_address'] = addr
                        except Exception:
                            # Never retry submission after a positive status with an
                            # unavailable/mismatched receipt: operator review required.
                            raise DevnetSafetyError('CONFIRMATION_UNCERTAIN')
                        self.run_confirmed += 1
                        self.broadcast_maybe = False
                        self.last_error = None
                        self.journal.confirm_broadcast(signature,verified)
                        return {'result':'CONFIRMED', 'signature':signature, 'network':'devnet', **verified}
                raise DevnetSafetyError('CONFIRMATION_UNCERTAIN')
            except asyncio.CancelledError:
                # May have been broadcast; conservatively block any future automatic operation.
                if self.broadcast_maybe:
                    self.journal.record('UNKNOWN', 'CONFIRMATION_UNCERTAIN', signature=signature)
                    self.journal.block('CONFIRMATION_UNCERTAIN')
                    self.last_error = 'CONFIRMATION_UNCERTAIN'
                raise
            except DevnetSafetyError as exc:
                if self.broadcast_maybe:
                    self.journal.record('UNKNOWN',exc.code,signature=signature)
                self.journal.block(exc.code)
                self.last_error = exc.code
                raise
            except Exception as exc:
                self.journal.block('SUBMISSION_UNCERTAIN')
                self.last_error = 'SUBMISSION_UNCERTAIN'
                raise DevnetSafetyError('SUBMISSION_UNCERTAIN') from exc
            finally:
                self.in_flight = False

    async def reconcile_pending(self):
        """Read-only Devnet recovery. NEVER sends, signs, or retries a transaction."""
        async with self.lock:
            if self.in_flight or (self.task and not self.task.done()):
                raise DevnetSafetyError('STOP_DEVNET_WORKER_FIRST')
            pending = self.journal.pending_broadcast()
            if not pending:
                return {'result':'NO_PENDING_BROADCAST', 'no_broadcast':True}
            signature, wallet = pending['signature'], pending['wallet_address']
            if not signature or not wallet:
                return {'result':'MANUAL_REVIEW_REQUIRED', 'reason':'MISSING_RECOVERY_IDENTIFIERS',
                        'no_broadcast':True}
            await self.validate_cluster()
            try:
                statuses = await self.rpc.call('getSignatureStatuses', [
                    [signature], {'searchTransactionHistory':True}])
                item = statuses['value'][0]
            except (KeyError, IndexError, TypeError, DevnetSafetyError):
                return {'result':'MANUAL_REVIEW_REQUIRED', 'reason':'STATUS_UNAVAILABLE',
                        'signature':signature, 'no_broadcast':True}
            if not isinstance(item, dict) or item.get('confirmationStatus') not in ('confirmed','finalized'):
                return {'result':'MANUAL_REVIEW_REQUIRED', 'reason':'NOT_CONFIRMED',
                        'signature':signature, 'no_broadcast':True}
            if item.get('err') is not None:
                return {'result':'MANUAL_REVIEW_REQUIRED', 'reason':'ON_CHAIN_FAILURE',
                        'signature':signature, 'no_broadcast':True}
            try:
                receipt = await self.rpc.call('getTransaction', [signature, {
                    'encoding':'json', 'commitment':'confirmed',
                    'maxSupportedTransactionVersion':0}])
                verified = verify_devnet_self_check_receipt(receipt, wallet, signature)
                verified['wallet_address'] = wallet
            except (DevnetSafetyError, KeyError, TypeError, ValueError):
                return {'result':'MANUAL_REVIEW_REQUIRED', 'reason':'RECEIPT_UNVERIFIED',
                        'signature':signature, 'no_broadcast':True}
            self.journal.confirm_broadcast(signature, verified, recovered=True)
            # Past failure blocks remain until an explicit operator review/acknowledgment.
            return {'result':'CONFIRMED_AFTER_RECOVERY', 'signature':signature,
                    'no_broadcast':True, 'still_blocked_until_acknowledged':bool(self.journal.unresolved()),
                    **verified}

    async def _worker(self):
        try:
            while self.run_confirmed < MAX_TEST_TX and not self.emergency_stopped:
                try:
                    await self.run_one()
                except DevnetSafetyError:
                    break
                await asyncio.sleep(MIN_SECONDS_BETWEEN_TESTS)
        finally:
            self.task = None

    def prepare(self):
        if self.emergency_stopped:
            raise DevnetSafetyError('EMERGENCY_STOP_ACTIVE')
        if not self.signer:
            self.signer = self.signer_factory()
        return self.status()

    async def start(self):
        if self.task and not self.task.done():
            return self.status()
        if self.emergency_stopped or self.journal.unresolved() or self.journal.pending_broadcast():
            raise DevnetSafetyError('BLOCKED_UNRESOLVED_FAILURE')
        if self.run_confirmed >= MAX_TEST_TX:
            raise DevnetSafetyError('SESSION_LIMIT_REACHED')
        await self.validate_cluster()
        if not self.signer:
            self.signer = self.signer_factory()
        balance = await self.rpc.call('getBalance', [self.signer.address, {'commitment':'confirmed'}])
        if not isinstance(balance.get('value'), int) or balance['value'] < MIN_BALANCE_FOR_FEE:
            raise DevnetSafetyError('INSUFFICIENT_TEST_SOL')
        if balance['value'] > MAX_TEST_WALLET_BALANCE:
            raise DevnetSafetyError('TEST_WALLET_TOO_LARGE')
        self.journal.record('STARTED','EXPLICIT_OPERATOR_START')
        self.task = asyncio.create_task(self._worker(), name='devnet-only-signature-lab')
        return self.status()

    async def stop(self, emergency=False):
        if emergency:
            self.emergency_stopped = True
        task = self.task
        if task and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        self.task = None
        self.journal.record('STOPPED','EMERGENCY_STOP' if emergency else 'OPERATOR_STOP')
        return self.status()


router = APIRouter(prefix='/devnet-lab', tags=['Devnet only signing lab'])
_lab: DevnetLaboratory | None = None


def get_lab():
    global _lab
    if _lab is None:
        _lab = DevnetLaboratory(LaboratoryJournal(Path(__file__).resolve().parent / 'devnet_lab.db'))
    return _lab


def local_operator(request: Request):
    # Even if Uvicorn is mistakenly bound to 0.0.0.0, write operations remain local.
    if not request.client or request.client.host not in ('127.0.0.1', '::1'):
        raise HTTPException(403, 'Devnet operator controls are local-PC only')


def authenticated():
    from main import verify_api_key
    return verify_api_key


from fastapi import Header

def require_auth(x_api_key: str | None = Header(default=None)):
    from main import API_ACCESS_KEY
    import hmac
    if not API_ACCESS_KEY or API_ACCESS_KEY.startswith('REPLACE_WITH_'):
        raise HTTPException(503, 'API authentication not configured')
    if not x_api_key or not hmac.compare_digest(x_api_key, API_ACCESS_KEY):
        raise HTTPException(401, 'API authentication required')


@router.get('/status', dependencies=[Depends(require_auth)])
def state():
    return get_lab().status()


@router.get('/probe', dependencies=[Depends(require_auth), Depends(local_operator)])
async def probe():
    """Non-mutating RPC readiness; never signs or sends a transaction."""
    lab = get_lab()
    try:
        await lab.validate_cluster()
        latest = await lab.rpc.call('getLatestBlockhash', [{'commitment':'confirmed'}])
        item = latest.get('value') if isinstance(latest,dict) else None
        if not isinstance(item,dict) or not isinstance(item.get('blockhash'),str) or not item.get('blockhash'):
            raise DevnetSafetyError('RPC_UNAVAILABLE')
        return {'network':'solana-devnet','genesis_verified':True,
                'blockhash_available':True,'execution_enabled':False,
                'message':'Read-only live Devnet RPC probe; no transaction submitted.'}
    except DevnetSafetyError as exc:
        raise HTTPException(503, {'network':'solana-devnet','probe_failed':exc.code}) from None


@router.post('/reconcile', dependencies=[Depends(local_operator), Depends(require_auth)])
async def reconcile():
    """Operator-triggered Devnet verification of a prior uncertain broadcast."""
    try:
        return await get_lab().reconcile_pending()
    except DevnetSafetyError as exc:
        raise HTTPException(409, exc.code) from None


@router.post('/prepare', dependencies=[Depends(local_operator), Depends(require_auth)])
def prepare():
    try:
        return get_lab().prepare()
    except DevnetSafetyError as exc:
        raise HTTPException(409, exc.code) from None


@router.post('/start', dependencies=[Depends(local_operator), Depends(require_auth)])
async def start():
    try:
        return await get_lab().start()
    except DevnetSafetyError as exc:
        raise HTTPException(409, exc.code) from None


@router.post('/stop', dependencies=[Depends(local_operator), Depends(require_auth)])
async def stop():
    return await get_lab().stop()


@router.post('/emergency-stop', dependencies=[Depends(local_operator), Depends(require_auth)])
async def emergency_stop():
    return await get_lab().stop(emergency=True)


@router.post('/acknowledge', dependencies=[Depends(local_operator), Depends(require_auth)])
def acknowledge():
    lab = get_lab()
    if lab.task and not lab.task.done():
        raise HTTPException(409, 'Stop first')
    lab.journal.clear_blocks()
    # Emergency stop cannot be overridden by this endpoint; server restart required.
    return lab.status()


@router.get('/chain-audit', dependencies=[Depends(local_operator), Depends(require_auth)])
async def chain_audit():
    """Re-read up to 3 recorded receipts from the real Devnet (no submission)."""
    from devnet_chain_audit import audit_verified_journal
    from pathlib import Path
    return await audit_verified_journal(Path(__file__).resolve().parent / 'devnet_lab.db')


@router.get('/learning', dependencies=[Depends(require_auth)])
def learning():
    lab = get_lab()
    from solana_monitor_routes import get_monitor
    from research.lessons import summarize_observations
    try:
        research_lessons = summarize_observations(get_monitor().store.history(limit=50))
    except (OSError, sqlite3.Error, ValueError):
        research_lessons = {'status':'unavailable','cases': []}
    return {'research_lessons': research_lessons, 'mode':'DETERMINISTIC_POSTMORTEM', 'events':lab.journal.history(50),
            'blocked_failure_types':lab.journal.unresolved(),
            'pending_broadcast_review':lab.journal.pending_broadcast(),
            'claim':'Blocks recurrence of the same known failure class; no guarantee new mistakes cannot happen.'}
