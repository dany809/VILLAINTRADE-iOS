"""Fail-closed, approval-controlled broker order gateway.

Broker calls are deliberately outside SQLite transactions. A durable submitting
claim is committed first; failures after it produce UNKNOWN, never a retry. A
restart preserves this claim until broker reconciliation resolves the outcome.
This is an execution control, not an assurance of trading profitability.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import secrets
import sqlite3
import time
from pathlib import Path

from .security import _connect


class GatewayError(ValueError):
    pass


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _number(value, name, positive=False, nonnegative=False):
    try:
        if isinstance(value, bool):
            raise ValueError()
        number = float(value)
    except (ValueError, TypeError, OverflowError) as exc:
        raise GatewayError(f'{name} must be a finite number.') from exc
    if not math.isfinite(number) or (positive and number <= 0) or (nonnegative and number < 0):
        raise GatewayError(f'{name} is outside allowed bounds.')
    return number


class Gateway:
    def __init__(self, db_path, security, limits=None, *, execution_enabled=True):
        self.db_path = Path(db_path)
        self.security = security
        self.execution_enabled = bool(execution_enabled)
        self.limits = {'max_risk_fraction': .01, 'max_total_risk_fraction': .03,
                       'max_notional_leverage': 5.0, 'max_price_age': 15.0,
                       'max_account_age': 30.0, 'max_entry_deviation_bps': 20.0,
                       'proposal_ttl': 300.0, 'approval_ttl': 60.0,
                       'max_analysis_age': 120.0,
                       'max_observed_drawdown_fraction': .10, 'max_observed_daily_loss_fraction': .03}
        if limits:
            unknown = set(limits) - set(self.limits)
            if unknown:
                raise GatewayError('Unknown risk limits: ' + ', '.join(sorted(unknown)))
            self.limits.update(limits)
        for key, value in self.limits.items():
            self.limits[key] = _number(value, key, positive=True)
        if self.limits['max_risk_fraction'] > .05 or self.limits['max_total_risk_fraction'] > .20:
            raise GatewayError('Risk settings exceed hard safety ceilings.')
        if self.limits['max_observed_drawdown_fraction'] > .30 or self.limits['max_observed_daily_loss_fraction'] > .10:
            raise GatewayError('Drawdown settings exceed hard safety ceilings.')
        with _connect(self.db_path) as db:
            db.executescript('''
            CREATE TABLE IF NOT EXISTS gate_state(key TEXT PRIMARY KEY,value TEXT NOT NULL);
            INSERT OR IGNORE INTO gate_state VALUES('emergency','true');
            CREATE TABLE IF NOT EXISTS gate_proposals(
                id TEXT PRIMARY KEY, fingerprint TEXT UNIQUE NOT NULL, created REAL NOT NULL,
                expires REAL NOT NULL, order_json TEXT NOT NULL, decisions_json TEXT NOT NULL,
                quote_json TEXT NOT NULL, account_json TEXT NOT NULL, integrity TEXT NOT NULL,
                state TEXT NOT NULL, approved_by TEXT, approved_at REAL, result_json TEXT,
                updated REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS gate_events(
                seq INTEGER PRIMARY KEY AUTOINCREMENT, timestamp REAL NOT NULL,
                kind TEXT NOT NULL, proposal_id TEXT, payload TEXT NOT NULL,
                previous_hash TEXT NOT NULL, hash TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS gate_account_equity(
                identity TEXT PRIMARY KEY, day TEXT NOT NULL, peak REAL NOT NULL,
                day_start REAL NOT NULL, last_equity REAL NOT NULL, observed REAL NOT NULL);
            ''')

    def _audit(self, db, kind, proposal_id=None, payload=None):
        # Caller holds write transaction. Payloads are explicit, never raw
        # exceptions, credentials, provider request headers or account passwords.
        previous = db.execute('SELECT hash FROM gate_events ORDER BY seq DESC LIMIT 1').fetchone()
        prev = previous[0] if previous else 'GENESIS'
        now = time.time()
        encoded = _json(payload or {})
        digest = self.security.sign(_json([now, kind, proposal_id, encoded, prev]))
        db.execute('INSERT INTO gate_events(timestamp,kind,proposal_id,payload,previous_hash,hash) VALUES(?,?,?,?,?,?)',
                   (now, kind, proposal_id, encoded, prev, digest))

    def verify_audit(self):
        previous = 'GENESIS'
        with _connect(self.db_path) as db:
            for row in db.execute('SELECT * FROM gate_events ORDER BY seq'):
                expected = self.security.sign(_json([row['timestamp'], row['kind'], row['proposal_id'], row['payload'], previous]))
                if row['previous_hash'] != previous or not hmac.compare_digest(row['hash'], expected):
                    return False
                previous = row['hash']
        return True

    def status(self):
        with _connect(self.db_path) as db:
            enabled = json.loads(db.execute("SELECT value FROM gate_state WHERE key='emergency'").fetchone()[0])
            pending = db.execute("SELECT count(*) FROM gate_proposals WHERE state IN ('pending','approved')").fetchone()[0]
            unknown = db.execute("SELECT count(*) FROM gate_proposals WHERE state IN ('submitting','unknown')").fetchone()[0]
        # The original bootstrap lock remains enforced. Only an explicit saved
        # intervention is an emergency incident; startup never clears either.
        with _connect(self.db_path) as db:
            intervention = db.execute("SELECT kind FROM gate_events WHERE kind IN ('emergency_stop','emergency_resume') ORDER BY seq DESC LIMIT 1").fetchone()
        integrity = self.verify_audit()
        engaged = enabled and bool(intervention and intervention['kind'] == 'emergency_stop')
        return {'emergency_stop': enabled, 'emergency_engaged': engaged,
                'execution_locked': not self.execution_enabled,
                'execution_lock_reason': 'Real-money execution is disabled in this paper-evaluation release' if not self.execution_enabled else None,
                'emergency_reason': 'Explicit safety intervention is preserved. Authenticate with fresh password and 2FA to resume.' if engaged else None,
                'bootstrap_order_lock': enabled and not engaged,
                'pending_proposals': pending, 'unreconciled_orders': unknown,
                'system_fault': not integrity or bool(unknown),
                'audit_integrity': integrity, 'limits': self.limits.copy()}

    def emergency_stop(self, token, enabled=True):
        # Any authenticated user may stop immediately; resuming requires 2FA.
        session = self.security.verify(token, require_2fa=not enabled, require_fresh=not enabled)
        if not isinstance(enabled, bool):
            raise GatewayError('Emergency state must be boolean.')
        with _connect(self.db_path) as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute("UPDATE gate_state SET value=? WHERE key='emergency'", (_json(enabled),))
            if enabled:
                db.execute("UPDATE gate_proposals SET state='cancelled',updated=? WHERE state IN ('pending','approved')", (time.time(),))
            self._audit(db, 'emergency_stop' if enabled else 'emergency_resume', payload={'session_id': session['session_id']})
        return self.status()

    def invalidate_pending(self, token, reason):
        session = self.security.verify(token)
        with _connect(self.db_path) as db:
            db.execute('BEGIN IMMEDIATE')
            count = db.execute("UPDATE gate_proposals SET state='cancelled',updated=? WHERE state IN ('pending','approved')", (time.time(),)).rowcount
            self._audit(db, 'account_connection_changed', payload={'session_id': session['session_id'], 'cancelled': count, 'reason': reason})
        return count

    @staticmethod
    def _decisions(decisions):
        if not isinstance(decisions, list) or len(decisions) != 6:
            raise GatewayError('Exactly six agent approvals are required.')
        approved = set()
        for decision in decisions:
            if not isinstance(decision, dict):
                raise GatewayError('Invalid agent decision.')
            agent = str(decision.get('agent_id', ''))
            if agent not in {str(n) for n in range(1, 7)} or agent in approved:
                raise GatewayError('Each of the six specialized agents must approve once.')
            if (decision.get('approved') is not True and decision.get('decision') != 'approve') or ('decision' in decision and decision['decision'] != 'approve'):
                raise GatewayError('Unanimous agent approval is required.')
            approved.add(agent)

    def _fresh(self, record, max_age, kind):
        if not isinstance(record, dict) or not record.get('source'):
            raise GatewayError(f'{kind} has no verified provider source.')
        ts = _number(record.get('timestamp'), kind + ' timestamp', positive=True)
        age = time.time() - ts
        if age < -2 or age > max_age:
            raise GatewayError(f'{kind} is stale or has a future timestamp.')

    def _drawdown(self, account, equity):
        """Conservative guard since first observed equity, not broker daily PnL.

        Deposits/withdrawals are not adjusted without verified cash-flow events;
        a withdrawal can therefore block new orders rather than hide a loss.
        """
        now = time.time()
        day = time.strftime('%Y-%m-%d', time.gmtime(now))
        identity = hashlib.sha256(_json([account['source'], account['account_id'], account['currency']]).encode()).hexdigest()
        with _connect(self.db_path) as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM gate_account_equity WHERE identity=?', (identity,)).fetchone()
            peak = max(equity, row['peak']) if row else equity
            baseline = row['day_start'] if row and row['day'] == day else equity
            db.execute('INSERT OR REPLACE INTO gate_account_equity VALUES(?,?,?,?,?,?)', (identity, day, peak, baseline, equity, now))
        drawdown = max(0.0, (peak - equity) / peak)
        daily_loss = max(0.0, (baseline - equity) / baseline)
        if drawdown > self.limits['max_observed_drawdown_fraction']:
            raise GatewayError('Observed account equity drawdown limit exceeded.')
        if daily_loss > self.limits['max_observed_daily_loss_fraction']:
            raise GatewayError('Observed daily equity loss limit exceeded.')
        return {'observed_drawdown_fraction': drawdown, 'observed_daily_loss_fraction': daily_loss}

    def _risk(self, order, quote, account, positions=None):
        for field in ('analysis_timestamp', 'strategy_timestamp'):
            if field in order:
                timestamp = _number(order[field], field, positive=True)
                age = time.time() - timestamp
                maximum = self.limits['max_analysis_age']
                if field == 'strategy_timestamp' and 'strategy_timeframe_seconds' in order:
                    duration = _number(order['strategy_timeframe_seconds'], 'Strategy timeframe', positive=True)
                    if duration not in (60, 300, 900):
                        raise GatewayError('Unsupported strategy confirmation timeframe.')
                    maximum = 2 * duration
                if age < -2 or age > maximum:
                    raise GatewayError('Agent analysis or strategy confirmation is stale or future-dated.')
        self._fresh(quote, self.limits['max_price_age'], 'Quote')
        self._fresh(account, self.limits['max_account_age'], 'Account')
        if quote.get('executable') is not True:
            raise GatewayError('An executable broker quote is required.')
        if not account.get('account_id') or not account.get('currency'):
            raise GatewayError('Verified account identity and currency are required.')
        if order.get('side') not in ('buy', 'sell') or order.get('market') not in ('forex', 'gold', 'crypto'):
            raise GatewayError('Unsupported order direction or market.')
        if not isinstance(order.get('symbol'), str) or not order['symbol'] or len(order['symbol']) > 80:
            raise GatewayError('Instrument is required.')
        if quote.get('symbol') and str(quote['symbol']) != str(order['symbol']):
            raise GatewayError('Quote instrument does not match order.')
        bid = _number(quote.get('bid'), 'Bid', positive=True)
        ask = _number(quote.get('ask'), 'Ask', positive=True)
        if bid > ask:
            raise GatewayError('Crossed broker quote.')
        units = _number(order.get('units', order.get('size')), 'Units', positive=True)
        unit_size = _number(order.get('unit_size', 1), 'Unit size', positive=True)
        entry = _number(order.get('entry'), 'Proposed entry', positive=True)
        stop = _number(order.get('stop_loss'), 'Stop loss', positive=True)
        take = _number(order.get('take_profit'), 'Take profit', positive=True)
        price = ask if order['side'] == 'buy' else bid
        if order['side'] == 'buy' and not stop < price < take:
            raise GatewayError('Buy stop and target must surround executable price.')
        if order['side'] == 'sell' and not take < price < stop:
            raise GatewayError('Sell stop and target must surround executable price.')
        if abs(price - entry) / entry * 10_000 > self.limits['max_entry_deviation_bps']:
            raise GatewayError('Executable price moved beyond approved entry tolerance.')
        if order.get('costs_verified') is not True:
            raise GatewayError('Verified transaction costs are required before live execution.')
        cost = _number(order.get('expected_cost'), 'Expected transaction costs', nonnegative=True)
        quote_currency = order.get('quote_currency')
        if not quote_currency:
            raise GatewayError('Instrument quote currency is not verified.')
        if quote_currency == account['currency']:
            conversion = 1.0
        else:
            conversion = _number(order.get('quote_to_account_rate'), 'Quote-to-account conversion', positive=True)
            self._fresh(order.get('conversion_quote'), self.limits['max_price_age'], 'Currency conversion')
        equity = _number(account.get('equity'), 'Equity', positive=True)
        free_margin = _number(account.get('free_margin', account.get('available_margin')), 'Available margin', nonnegative=True)
        drawdown = self._drawdown(account, equity)
        risk = abs(price - stop) * units * unit_size * conversion + cost
        notional = price * units * unit_size * conversion
        if risk > equity * self.limits['max_risk_fraction']:
            raise GatewayError('Per-order risk limit exceeded.')
        if notional > equity * self.limits['max_notional_leverage']:
            raise GatewayError('Maximum account notional leverage exceeded.')
        # A provider-computed margin requirement is required for leveraged
        # accounts; the gateway does not guess contract leverage or lot value.
        margin = _number(order.get('margin_required'), 'Verified margin requirement', nonnegative=True)
        if order.get('margin_verified') is not True:
            raise GatewayError('Verified margin requirement is unavailable.')
        if margin + cost > free_margin:
            raise GatewayError('Insufficient available margin.')
        open_risk = 0.0
        if positions is not None:
            if not isinstance(positions, list):
                raise GatewayError('Position reconciliation is unavailable.')
            for pos in positions:
                if not isinstance(pos, dict) or pos.get('risk_verified') is not True:
                    raise GatewayError('Existing position risk is unverified; cannot add exposure.')
                open_risk += _number(pos.get('risk_amount'), 'Open position risk', nonnegative=True)
        else:
            if account.get('positions_verified') is not True:
                raise GatewayError('Account position exposure is unverified.')
            open_risk = _number(account.get('open_risk_amount'), 'Open risk', nonnegative=True)
        if open_risk + risk > equity * self.limits['max_total_risk_fraction']:
            raise GatewayError('Aggregate account exposure limit exceeded.')
        return {'risk_amount': risk, 'notional': notional, 'margin_required': margin,
                'expected_cost': cost, 'price': price, 'spread': ask - bid, 'open_risk': open_risk, **drawdown}

    def create_proposal(self, order, agent_decisions, quote, account):
        self._decisions(agent_decisions)
        # Canonical JSON rejects NaNs and detaches caller-owned mutable objects.
        order = json.loads(_json(order))
        decisions = json.loads(_json(agent_decisions))
        assessment = self._risk(order, quote, account)
        now = time.time()
        immutable = _json([order, decisions, quote, account])
        fingerprint = hashlib.sha256(_json(order).encode()).hexdigest()
        # MT5 comments have a 31-character limit. A 30-character client ID
        # survives intact and still carries 176 bits of cryptographic entropy.
        pid = secrets.token_urlsafe(22)
        with _connect(self.db_path) as db:
            db.execute('BEGIN IMMEDIATE')
            if json.loads(db.execute("SELECT value FROM gate_state WHERE key='emergency'").fetchone()[0]):
                raise GatewayError('Emergency stop is active; resume before preparing orders.')
            existing = db.execute('SELECT id FROM gate_proposals WHERE fingerprint=?', (fingerprint,)).fetchone()
            if existing:
                return self.get_proposal(existing['id'])
            db.execute('INSERT INTO gate_proposals(id,fingerprint,created,expires,order_json,decisions_json,quote_json,account_json,integrity,state,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                       (pid, fingerprint, now, now + self.limits['proposal_ttl'], _json(order), _json(decisions), _json(quote), _json(account), self.security.sign(immutable), 'pending', now))
            self._audit(db, 'proposal_created', pid, {'risk': assessment, 'account_id': account['account_id']})
        return self.get_proposal(pid)

    @staticmethod
    def _parse(row):
        result = dict(row)
        for key in ('order_json', 'decisions_json', 'quote_json', 'account_json', 'result_json'):
            raw = result.pop(key)
            result[key.removesuffix('_json')] = json.loads(raw) if raw else None
        result.pop('integrity', None)
        result.pop('approved_by', None)
        return result

    def get_proposal(self, proposal_id):
        with _connect(self.db_path) as db:
            row = db.execute('SELECT * FROM gate_proposals WHERE id=?', (proposal_id,)).fetchone()
        if not row:
            raise GatewayError('Proposal not found.')
        return self._parse(row)

    def list_proposals(self, limit=100):
        with _connect(self.db_path) as db:
            rows = db.execute('SELECT * FROM gate_proposals ORDER BY created DESC LIMIT ?', (min(max(int(limit), 1), 500),)).fetchall()
        return [self._parse(r) for r in rows]

    def approve(self, proposal_id, token):
        if not self.execution_enabled:
            raise GatewayError('Live execution is locked in this paper-evaluation release.')
        session = self.security.verify(token, require_2fa=True)
        now = time.time()
        with _connect(self.db_path) as db:
            db.execute('BEGIN IMMEDIATE')
            if json.loads(db.execute("SELECT value FROM gate_state WHERE key='emergency'").fetchone()[0]):
                raise GatewayError('Emergency stop is active.')
            row = db.execute('SELECT * FROM gate_proposals WHERE id=?', (proposal_id,)).fetchone()
            if not row or row['state'] not in ('pending', 'approved') or row['expires'] <= now:
                raise GatewayError('Proposal is expired or no longer approvable.')
            db.execute("UPDATE gate_proposals SET state='approved',approved_by=?,approved_at=?,updated=? WHERE id=?",
                       (session['session_id'], now, now, proposal_id))
            self._audit(db, 'user_approved', proposal_id, {'session_id': session['session_id']})
        return self.get_proposal(proposal_id)

    def reject(self, proposal_id, token):
        session = self.security.verify(token)
        with _connect(self.db_path) as db:
            db.execute('BEGIN IMMEDIATE')
            changed = db.execute("UPDATE gate_proposals SET state='rejected',updated=? WHERE id=? AND state IN ('pending','approved')", (time.time(), proposal_id)).rowcount
            if not changed:
                raise GatewayError('Proposal cannot be rejected in its current state.')
            self._audit(db, 'user_rejected', proposal_id, {'session_id': session['session_id']})
        return self.get_proposal(proposal_id)

    def events(self, limit=100):
        with _connect(self.db_path) as db:
            rows = db.execute('SELECT * FROM gate_events ORDER BY seq DESC LIMIT ?', (min(max(int(limit), 1), 1000),)).fetchall()
        return [{**dict(row), 'payload': json.loads(row['payload'])} for row in rows]

    async def reconcile(self, proposal_id, token, broker):
        """Resolve only an exact matching provider history event.

        The caller selects a trusted connected adapter, never supplies a history
        payload. Absence of a matching event is not proof of non-execution.
        """
        self.security.verify(token, require_2fa=True)
        if not self.verify_audit():
            raise GatewayError('Execution audit integrity check failed.')
        with _connect(self.db_path) as db:
            row = db.execute('SELECT * FROM gate_proposals WHERE id=?', (proposal_id,)).fetchone()
        if not row or row['state'] not in ('submitting', 'submitted', 'unknown'):
            raise GatewayError('Order does not require reconciliation.')
        order, decisions, quote, original_account = [json.loads(row[k]) for k in ('order_json', 'decisions_json', 'quote_json', 'account_json')]
        if not hmac.compare_digest(row['integrity'], self.security.sign(_json([order, decisions, quote, original_account]))):
            raise GatewayError('Proposal integrity check failed.')
        account = await broker.account()
        self._fresh(account, self.limits['max_account_age'], 'Account')
        if str(account.get('account_id')) != str(original_account.get('account_id')):
            raise GatewayError('Connected broker account changed after order submission.')
        history = await broker.history()
        if not isinstance(history, list):
            raise GatewayError('Provider order history is unavailable.')
        matched = []
        for event in history:
            if not isinstance(event, dict) or event.get('client_id') != proposal_id:
                continue
            if event.get('symbol') != order['symbol'] or event.get('side') != order['side']:
                continue
            if not event.get('source') or event.get('status') not in ('filled', 'rejected', 'cancelled'):
                continue
            reference = event.get('broker_order_id') or event.get('order_id') or event.get('transaction_id')
            if not reference:
                continue
            try:
                timestamp = _number(event.get('timestamp'), 'History event timestamp', positive=True)
                if timestamp < row['created'] - 2 or timestamp > time.time() + 2:
                    continue
                if event['status'] == 'filled':
                    filled = _number(event.get('filled_units', event.get('units')), 'Verified fill units', positive=True)
                    _number(event.get('filled_price'), 'Verified fill price', positive=True)
                    requested = _number(order.get('units', order.get('size')), 'Units', positive=True)
                    if filled > requested * 1.00000001:
                        continue
            except GatewayError:
                continue
            matched.append(event)
        if len(matched) != 1:
            with _connect(self.db_path) as db:
                db.execute('BEGIN IMMEDIATE')
                self._audit(db, 'reconciliation_unresolved', proposal_id, {'matching_events': len(matched)})
            return {**self.get_proposal(proposal_id), 'reconciliation': 'unresolved; no unique verified provider event'}
        event = matched[0]
        safe = {k: v for k, v in event.items() if k in {'status', 'broker_order_id', 'order_id', 'transaction_id', 'filled_units', 'filled_price', 'fees', 'realized_pnl', 'currency', 'timestamp', 'source'}}
        _json(safe)
        self.security.verify(token, require_2fa=True)
        with _connect(self.db_path) as db:
            db.execute('BEGIN IMMEDIATE')
            changed = db.execute("UPDATE gate_proposals SET state=?,result_json=?,updated=? WHERE id=? AND state IN ('submitting','submitted','unknown')", (safe['status'], _json(safe), time.time(), proposal_id)).rowcount
            if not changed:
                raise GatewayError('Order state changed during reconciliation.')
            self._audit(db, 'reconciled_' + safe['status'], proposal_id, safe)
        return self.get_proposal(proposal_id)

    async def execute(self, proposal_id, token, broker):
        if not self.execution_enabled:
            raise GatewayError('Live execution is locked in this paper-evaluation release.')
        session = self.security.verify(token, require_2fa=True)
        if not self.verify_audit():
            raise GatewayError('Execution audit integrity check failed.')
        with _connect(self.db_path) as db:
            row = db.execute('SELECT * FROM gate_proposals WHERE id=?', (proposal_id,)).fetchone()
            snapshot_generation = db.execute("SELECT COALESCE(MAX(seq),0) FROM gate_events WHERE kind='submission_claimed'").fetchone()[0]
        if not row:
            raise GatewayError('Proposal not found.')
        if row['state'] != 'approved':
            raise GatewayError('Explicit user approval is required, or order already submitted.')
        order, decisions, original_quote, original_account = [json.loads(row[k]) for k in ('order_json', 'decisions_json', 'quote_json', 'account_json')]
        immutable = _json([order, decisions, original_quote, original_account])
        if not hmac.compare_digest(row['integrity'], self.security.sign(immutable)):
            raise GatewayError('Proposal integrity check failed.')
        self._decisions(decisions)
        # Fresh read-only broker calls happen before the durable submission claim.
        # Any failure here leaves the proposal approved without sending an order.
        quote = await broker.quote(order['market'], order['symbol'])
        account = await broker.account()
        positions = await broker.positions()
        if str(account.get('account_id')) != str(original_account.get('account_id')):
            raise GatewayError('Connected broker account changed after proposal creation.')
        if not hasattr(broker, 'preflight'):
            raise GatewayError('Fresh broker trade economics are unavailable.')
        fresh_economics = await broker.preflight(dict(order))
        if not isinstance(fresh_economics, dict):
            raise GatewayError('Fresh broker trade economics are invalid.')
        required_economics = {'expected_cost', 'costs_verified', 'margin_required', 'margin_verified', 'quote_currency'}
        if not required_economics.issubset(fresh_economics):
            raise GatewayError('Fresh broker trade economics are incomplete.')
        self._fresh(fresh_economics, self.limits['max_price_age'], 'Trade economics')
        economic_fields = {'expected_cost', 'costs_verified', 'margin_required', 'margin_verified',
                           'quote_currency', 'quote_to_account_rate', 'conversion_quote', 'unit_size'}
        current_order = {**order, **{key: value for key, value in fresh_economics.items() if key in economic_fields}}
        # A preflight may veto an approved order but cannot expand its scope or
        # silently increase the transaction cost/margin authorized by the user.
        for key in ('expected_cost', 'margin_required'):
            if _number(current_order.get(key), key, nonnegative=True) > _number(order.get(key), key, nonnegative=True) + 1e-9:
                raise GatewayError('Broker trade costs or margin increased beyond the approved order.')
        if current_order.get('quote_currency') != order.get('quote_currency') or current_order.get('unit_size', 1) != order.get('unit_size', 1):
            raise GatewayError('Instrument contract economics changed after approval.')
        assessment = self._risk(current_order, quote, account, positions)
        self.security.verify(token, require_2fa=True)
        now = time.time()
        with _connect(self.db_path) as db:
            db.execute('BEGIN IMMEDIATE')
            current = db.execute('SELECT * FROM gate_proposals WHERE id=?', (proposal_id,)).fetchone()
            current_generation = db.execute("SELECT COALESCE(MAX(seq),0) FROM gate_events WHERE kind='submission_claimed'").fetchone()[0]
            emergency = json.loads(db.execute("SELECT value FROM gate_state WHERE key='emergency'").fetchone()[0])
            unknown = db.execute("SELECT 1 FROM gate_proposals WHERE state IN ('submitting','unknown') LIMIT 1").fetchone()
            if emergency or unknown:
                raise GatewayError('Execution stopped or an earlier order requires reconciliation.')
            if current_generation != snapshot_generation:
                raise GatewayError('Another order was submitted during account synchronization; refresh exposure before retrying.')
            if current['state'] != 'approved' or current['approved_by'] != session['session_id']:
                raise GatewayError('Proposal was cancelled, changed, or approved by a different session.')
            if current['expires'] <= now or now - current['approved_at'] > self.limits['approval_ttl']:
                raise GatewayError('Proposal or explicit approval expired.')
            # Include all reserved pending/submitted order risk in exposure.
            reserved = db.execute("SELECT order_json FROM gate_proposals WHERE state IN ('submitting','submitted') AND id!=?", (proposal_id,)).fetchall()
            # Reconciled positions are the authoritative exposure source. Filled
            # gateway records are history and not added a second time. Submitted
            # non-final orders require reconciliation before another submission.
            if reserved:
                raise GatewayError('Existing submitted order requires broker reconciliation.')
            db.execute("UPDATE gate_proposals SET state='submitting',updated=? WHERE id=?", (now, proposal_id))
            self._audit(db, 'submission_claimed', proposal_id, {'risk': assessment, 'client_id': proposal_id})
        outbound = {**current_order, 'client_id': proposal_id, 'idempotency_key': proposal_id}
        try:
            result = await broker.execute(outbound)
            if not isinstance(result, dict) or result.get('status') not in ('filled', 'submitted', 'rejected', 'unknown'):
                result = {'status': 'unknown', 'reason': 'Broker returned an unrecognized execution result.'}
            # A filled/submitted response without provider reference is uncertain.
            reference = result.get('broker_order_id') or result.get('order_id') or result.get('transaction_id')
            if result['status'] in ('filled', 'submitted') and not reference:
                result = {'status': 'unknown', 'reason': 'Broker confirmation reference missing.'}
            # Store only explicit safe result fields. Raw provider errors can
            # contain credentials or order request bodies.
            safe = {k: v for k, v in result.items() if k in {'status', 'broker_order_id', 'order_id', 'transaction_id', 'filled_units', 'filled_price', 'fees', 'realized_pnl', 'currency', 'timestamp', 'source'}}
            if result['status'] in ('rejected', 'unknown'):
                safe['reason'] = 'Broker rejected the order.' if result['status'] == 'rejected' else 'Broker outcome uncertain; reconciliation required.'
            _json(safe)
        except BaseException as exc:
            # Cancellation after durable claim is also ambiguous. Never auto
            # retry; preserve claim if process is killed before this write.
            safe = {'status': 'unknown', 'reason': 'Broker outcome uncertain; reconcile account/order history before further execution.'}
            if not isinstance(exc, Exception):
                with _connect(self.db_path) as db:
                    db.execute('BEGIN IMMEDIATE')
                    db.execute("UPDATE gate_proposals SET state='unknown',result_json=?,updated=? WHERE id=?", (_json(safe), time.time(), proposal_id))
                    self._audit(db, 'execution_unknown', proposal_id, safe)
                raise
        with _connect(self.db_path) as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('UPDATE gate_proposals SET state=?,result_json=?,updated=? WHERE id=?', (safe['status'], _json(safe), time.time(), proposal_id))
            self._audit(db, 'execution_' + safe['status'], proposal_id, safe)
        return self.get_proposal(proposal_id)
