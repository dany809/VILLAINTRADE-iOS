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
                try:
                    if not isinstance(json.loads(row['payload']), dict): return False
                    expected = self.security.sign(_json([row['timestamp'], row['kind'], row['proposal_id'], row['payload'], previous]))
                    if row['previous_hash'] != previous or not hmac.compare_digest(row['hash'], expected):
                        return False
                except (TypeError, ValueError, OverflowError):
                    return False
                previous = row['hash']
        return True

    @staticmethod
    def _emergency_value(db):
        row = db.execute("SELECT value FROM gate_state WHERE key='emergency'").fetchone()
        try:
            value = json.loads(row[0]) if row else None
            if not isinstance(value, bool): raise ValueError()
        except (TypeError, ValueError):
            raise GatewayError('Saved emergency state is unreadable. Execution remains blocked; inspect or restore a verified backup.') from None
        return value

    @staticmethod
    def _proposal_data_valid(db):
        # SQLite validates stored JSON without exporting raw malformed content.
        # Shape checks distinguish actual orders from syntactically valid nulls
        # and strings; the original journal bytes are never rewritten here.
        fields = {'order_json':'object','account_json':'object','quote_json':'object',
                  'decisions_json':'array','result_json':'object'}
        checks = []
        for field, expected in fields.items():
            mismatch = f"CASE WHEN json_valid({field}) THEN json_type({field}) ELSE 'invalid' END != '{expected}'"
            checks.append(f'({field} IS NOT NULL AND ({mismatch}))' if field == 'result_json' else f'({mismatch})')
        return db.execute('SELECT 1 FROM gate_proposals WHERE ' + ' OR '.join(checks) + ' LIMIT 1').fetchone() is None

    def status(self):
        with _connect(self.db_path) as db:
            try:
                enabled = self._emergency_value(db)
                emergency_valid = True
            except GatewayError:
                enabled, emergency_valid = True, False
            proposals_valid = self._proposal_data_valid(db)
            pending = db.execute("SELECT count(*) FROM gate_proposals WHERE state IN ('pending','approved')").fetchone()[0]
            unknown = db.execute("SELECT count(*) FROM gate_proposals WHERE state IN ('submitting','submitted','unknown')").fetchone()[0]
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
                'system_fault': not integrity or bool(unknown) or not emergency_valid or not proposals_valid,
                'emergency_state_valid': emergency_valid, 'proposal_data_valid': proposals_valid,
                'audit_integrity': integrity, 'limits': self.limits.copy()}

    def emergency_stop(self, token, enabled=True):
        # Any authenticated user may stop immediately; resuming requires 2FA.
        session = self.security.verify(token, require_2fa=not enabled, require_fresh=not enabled)
        if not isinstance(enabled, bool):
            raise GatewayError('Emergency state must be boolean.')
        with _connect(self.db_path) as db:
            db.execute('BEGIN IMMEDIATE')
            session = self.security._verify_in(db, token, require_2fa=not enabled, require_fresh=not enabled)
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
        if not self.verify_audit():
            raise GatewayError('Execution audit integrity check failed.')
        # Canonical JSON rejects NaNs and detaches caller-owned mutable objects.
        order = json.loads(_json(order))
        decisions = json.loads(_json(agent_decisions))
        assessment = self._risk(order, quote, account)
        now = time.time()
        immutable = _json([order, decisions, quote, account])
        fingerprint = hashlib.sha256(_json([self._account_identity(account), order]).encode()).hexdigest()
        legacy_fingerprint = hashlib.sha256(_json(order).encode()).hexdigest()
        # MT5 comments have a 31-character limit. A 30-character client ID
        # survives intact and still carries 176 bits of cryptographic entropy.
        pid = secrets.token_urlsafe(22)
        with _connect(self.db_path) as db:
            db.execute('BEGIN IMMEDIATE')
            if self._emergency_value(db):
                raise GatewayError('Emergency stop is active; resume before preparing orders.')
            existing = db.execute('SELECT * FROM gate_proposals WHERE fingerprint IN (?,?) ORDER BY fingerprint=? DESC',
                                  (fingerprint, legacy_fingerprint, fingerprint)).fetchall()
            for prior in existing:
                # Older databases used an order-only fingerprint. Reuse such a
                # record only under its verified original account scope; never
                # reset/rewrite existing proposals to perform this upgrade.
                _, _, _, prior_account = self._validated_proposal(prior)
                if self._account_identity(prior_account) == self._account_identity(account):
                    return self.get_proposal(prior['id'])
            db.execute('INSERT INTO gate_proposals(id,fingerprint,created,expires,order_json,decisions_json,quote_json,account_json,integrity,state,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                       (pid, fingerprint, now, now + self.limits['proposal_ttl'], _json(order), _json(decisions), _json(quote), _json(account), self.security.sign(immutable), 'pending', now))
            self._audit(db, 'proposal_created', pid, {'risk': assessment, 'account_fingerprint': hashlib.sha256(_json(self._account_identity(account)).encode()).hexdigest()})
        return self.get_proposal(pid)

    @staticmethod
    def _parse(row):
        result = dict(row)
        try:
            for key in ('order_json', 'decisions_json', 'quote_json', 'account_json', 'result_json'):
                raw = result.pop(key)
                value = json.loads(raw) if raw is not None else None
                expected = list if key == 'decisions_json' else dict
                if not isinstance(value, expected) and not (key == 'result_json' and value is None):
                    raise ValueError()
                result[key.removesuffix('_json')] = value
        except (TypeError, ValueError):
            return {'id': row['id'], 'created': row['created'], 'state': 'integrity_error',
                    'order': {}, 'result': None, 'data_unavailable': True,
                    'reason': 'Stored proposal data is unreadable. No order outcome was inferred; restore or inspect a verified backup.'}
        result.pop('integrity', None)
        result.pop('approved_by', None)
        return result

    def _validated_proposal(self, row):
        try:
            order, decisions, quote, account = [json.loads(row[key]) for key in
                ('order_json', 'decisions_json', 'quote_json', 'account_json')]
            if not all(isinstance(item, dict) for item in (order, quote, account)) or not isinstance(decisions, list):
                raise ValueError()
            immutable = _json([order, decisions, quote, account])
            if not hmac.compare_digest(row['integrity'], self.security.sign(immutable)):
                raise ValueError()
        except (TypeError, ValueError, OverflowError):
            raise GatewayError('Proposal integrity check failed; original data was preserved.') from None
        return order, decisions, quote, account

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
        session = self.security.verify(token, require_2fa=True, require_fresh=True)
        now = time.time()
        with _connect(self.db_path) as db:
            db.execute('BEGIN IMMEDIATE')
            session = self.security._verify_in(db, token, require_2fa=True, require_fresh=True)
            if self._emergency_value(db):
                raise GatewayError('Emergency stop is active.')
            row = db.execute('SELECT * FROM gate_proposals WHERE id=?', (proposal_id,)).fetchone()
            if not row or row['state'] not in ('pending', 'approved') or row['expires'] <= now:
                raise GatewayError('Proposal is expired or no longer approvable.')
            self._validated_proposal(row)
            if not self._proposal_data_valid(db):
                raise GatewayError('Stored proposal data is unreadable; resolve the system fault before authorization.')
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
        events = []
        for row in rows:
            item = dict(row)
            try:
                payload = json.loads(item['payload'])
                if not isinstance(payload, dict): raise ValueError()
                item['payload'] = payload
            except (TypeError, ValueError):
                item['kind'] = 'execution_payload_unavailable'
                item['payload'] = {'integrity_error': True, 'message': 'Stored audit payload is unreadable; original bytes were preserved.'}
            events.append(item)
        return events

    @staticmethod
    def _account_identity(account):
        # Account numbers are not globally unique across providers/currencies.
        return (account.get('source'), str(account.get('account_id')), account.get('currency'))

    def _confirmation(self, result, order, proposal_id, earliest, account=None):
        """Validate provider confirmations before they can finalize submission.

        A partial fill remains submitted until provider reconciliation proves
        the whole outcome. Missing/bad facts remain unknown, never retried.
        """
        if not isinstance(result, dict) or result.get('status') not in ('filled', 'submitted', 'rejected', 'cancelled', 'unknown'):
            raise GatewayError('Provider confirmation is unavailable.')
        status = result['status']
        if status == 'unknown': return dict(result)
        if not isinstance(result.get('source'), str) or not result['source'].strip():
            raise GatewayError('Provider confirmation source is missing.')
        stamp = _number(result.get('timestamp'), 'Provider confirmation time', positive=True)
        if stamp < earliest - 2 or stamp > time.time() + 2:
            raise GatewayError('Provider confirmation time is invalid.')
        if result.get('client_id') is not None and result['client_id'] != proposal_id:
            raise GatewayError('Provider confirmation belongs to another request.')
        allowed_symbols = {order['symbol']}
        if order.get('provider_symbol'): allowed_symbols.add(order['provider_symbol'])
        if result.get('symbol') is not None and result['symbol'] not in allowed_symbols:
            raise GatewayError('Provider confirmation belongs to another instrument.')
        if result.get('side') is not None and result['side'] != order['side']:
            raise GatewayError('Provider confirmation direction differs from the request.')
        if account:
            if result.get('account_id') is not None and str(result['account_id']) != str(account.get('account_id')):
                raise GatewayError('Provider confirmation belongs to another account.')
            if result.get('currency') is not None and result['currency'] != account.get('currency'):
                raise GatewayError('Provider confirmation account currency differs from the request.')
        if status in ('filled', 'submitted'):
            reference = result.get('broker_order_id') or result.get('order_id') or result.get('transaction_id')
            if isinstance(reference, bool) or not isinstance(reference, (str, int)) or not str(reference).strip() or str(reference) in ('0', 'None'):
                raise GatewayError('Provider confirmation reference is missing.')
        normalized = dict(result)
        if status == 'filled':
            filled = _number(result.get('filled_units', result.get('units')), 'Verified fill units', positive=True)
            price = _number(result.get('filled_price'), 'Verified fill price', positive=True)
            requested = _number(order.get('units', order.get('size')), 'Requested units', positive=True)
            if filled > requested * 1.00000001:
                raise GatewayError('Provider fill exceeds the requested quantity.')
            normalized.update(filled_units=filled, filled_price=price)
            if filled < requested * (1 - 1e-8):
                normalized.update(status='submitted', partial_fill=True)
        return normalized

    def _aggregate_fills(self, events, order, proposal_id, earliest, account, previous=None):
        """Aggregate uniquely identified provider deals, never cumulative views.

        Mixed statuses, conflicting IDs, unknown account scope or currencies,
        and overfills remain unresolved. Unknown fees/PnL stay unknown.
        """
        if not events or len(events) > 5000:
            raise GatewayError('Provider fill set is unavailable or exceeds reconciliation bounds.')
        unique, scope = {}, None
        for event in events:
            if event.get('status') != 'filled':
                raise GatewayError('Mixed provider outcomes require further reconciliation.')
            event_id = event.get('event_id')
            if isinstance(event_id, bool) or not isinstance(event_id, (str, int)) or not str(event_id).strip() or len(str(event_id)) > 256:
                raise GatewayError('Unique provider deal identifiers are required to aggregate fills.')
            if not event.get('account_id') or str(event['account_id']) != str(account.get('account_id')):
                raise GatewayError('Provider fill account scope is unavailable.')
            normalized = self._confirmation(event, order, proposal_id, earliest, account)
            reference = event.get('broker_order_id') or event.get('order_id') or event.get('transaction_id')
            current_scope = (str(reference), str(event['account_id']), event.get('symbol'),
                             event.get('side'), event.get('source'))
            if scope is not None and current_scope != scope:
                raise GatewayError('Provider deals disagree on order or account scope.')
            scope = current_scope
            # Bind immutable deal facts, including costs, while excluding
            # retrieval/window metadata that legitimately changes on polling.
            immutable_fields = ('event_id', 'broker_order_id', 'order_id', 'transaction_id',
                'client_id', 'symbol', 'side', 'account_id', 'source', 'timestamp',
                'filled_units', 'units', 'filled_price', 'fees', 'fees_currency', 'currency',
                'commission', 'swap', 'fee', 'realized_pnl', 'realized_net_pnl',
                'costs_verified', 'net_pnl_verified', 'pnl_verified')
            fact = _json({key:event.get(key) for key in immutable_fields})
            key = str(event_id)
            if key in unique and unique[key][0] != fact:
                raise GatewayError('Conflicting provider facts share a deal identifier.')
            unique[key] = (fact, normalized)
        hashes = {key:hashlib.sha256(record[0].encode()).hexdigest() for key,record in unique.items()}
        if previous and previous.get('fill_event_hashes') is not None:
            prior = previous['fill_event_hashes']
            if not isinstance(prior, dict) or any(hashes.get(key) != value for key,value in prior.items()):
                raise GatewayError('Previously verified provider deal facts are missing or changed.')
        rows = [record[1] for record in unique.values()]
        units = math.fsum(row['filled_units'] for row in rows)
        _number(units, 'Aggregated fill units', positive=True)
        requested = _number(order.get('units', order.get('size')), 'Requested units', positive=True)
        if units > requested * 1.00000001:
            raise GatewayError('Aggregated fills exceed the requested quantity.')
        # Divide before summing to avoid overflow in price * units products.
        price = math.fsum(row['filled_price'] * (row['filled_units'] / units) for row in rows)
        _number(price, 'Aggregated fill price', positive=True)
        fees = None
        if all(row.get('fees') is not None and row.get('currency') == account['currency'] for row in rows):
            fees = math.fsum(_number(row['fees'], 'Reported fill fees', nonnegative=True) for row in rows)
            _number(fees, 'Aggregated fees', nonnegative=True)
        aggregate = {'status':'filled', 'broker_order_id':scope[0], 'client_id':proposal_id,
            'symbol':scope[2], 'side':scope[3], 'account_id':scope[1], 'source':scope[4],
            'timestamp':max(row['timestamp'] for row in rows), 'filled_units':units,
            'filled_price':price, 'fill_event_ids':sorted(unique), 'fill_event_hashes':hashes, 'fees':fees,
            'currency':account['currency']}
        return self._confirmation(aggregate, order, proposal_id, earliest, account)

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
        order, decisions, quote, original_account = self._validated_proposal(row)
        account = await broker.account()
        self._fresh(account, self.limits['max_account_age'], 'Account')
        if self._account_identity(account) != self._account_identity(original_account):
            raise GatewayError('Connected broker account changed after order submission.')
        history = await broker.history()
        if not isinstance(history, list):
            raise GatewayError('Provider order history is unavailable.')
        try:
            recorded = json.loads(row['result_json']) if row['result_json'] else {}
            if not isinstance(recorded, dict): raise ValueError()
        except (TypeError, ValueError):
            raise GatewayError('Recorded provider confirmation is unreadable; no outcome was inferred.') from None
        known_reference = recorded.get('broker_order_id') or recorded.get('order_id') or recorded.get('transaction_id')
        matched = []
        for event in history:
            if not isinstance(event, dict) or event.get('client_id') != proposal_id:
                continue
            if event.get('symbol') not in {order['symbol'], order.get('provider_symbol', order['symbol'])} or event.get('side') != order['side']:
                continue
            if not event.get('source') or event.get('status') not in ('filled', 'rejected', 'cancelled'):
                continue
            reference = event.get('broker_order_id') or event.get('order_id') or event.get('transaction_id')
            if not reference or (known_reference is not None and str(reference) != str(known_reference)):
                continue
            try:
                self._confirmation(event, order, proposal_id, row['created'], original_account)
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
        try:
            if len(history) > 5000:
                raise GatewayError('Provider history exceeds bounded reconciliation coverage.')
            if recorded.get('provider_conflict'):
                confirmations = recorded.get('confirmations', [])
                references = {str(item.get('broker_order_id') or item.get('order_id') or item.get('transaction_id'))
                              for item in confirmations if isinstance(item, dict) and item.get('status') == 'filled'}
                if (not matched or any(item.get('status') != 'filled' for item in matched)
                        or any(str(item.get('broker_order_id') or item.get('order_id') or item.get('transaction_id')) not in references for item in matched)
                        or len(references) != 1):
                    raise GatewayError('A reported fill cannot be negated by a conflicting cancellation or missing history.')
            single_terminal_without_fill = (len(matched) == 1 and matched[0].get('status') != 'filled'
                                            and not recorded.get('partial_fill') and not recorded.get('fill_event_hashes'))
            single_cumulative_fill = (len(matched) == 1 and matched[0].get('status') == 'filled'
                                      and matched[0].get('event_id') is None and not recorded.get('fill_event_hashes'))
            if single_terminal_without_fill or single_cumulative_fill:
                event = self._confirmation(matched[0], order, proposal_id, row['created'], original_account)
            elif matched:
                event = self._aggregate_fills(matched, order, proposal_id, row['created'], original_account, recorded)
            else:
                raise GatewayError('No matching provider facts.')
        except (GatewayError, ValueError, TypeError, OverflowError):
            with _connect(self.db_path) as db:
                db.execute('BEGIN IMMEDIATE')
                self._audit(db, 'reconciliation_unresolved', proposal_id, {'matching_events': len(matched)})
            return {**self.get_proposal(proposal_id), 'reconciliation': 'unresolved; provider facts do not uniquely confirm the order outcome'}
        safe = {k: v for k, v in event.items() if k in {'status', 'broker_order_id', 'order_id', 'transaction_id', 'filled_units', 'filled_price', 'partial_fill', 'fill_event_ids', 'fill_event_hashes', 'fees', 'realized_pnl', 'currency', 'timestamp', 'source'}}
        _json(safe)
        self.security.verify(token, require_2fa=True)
        with _connect(self.db_path) as db:
            db.execute('BEGIN IMMEDIATE')
            self.security._verify_in(db, token, require_2fa=True)
            self._fresh(account, self.limits['max_account_age'], 'Account')
            changed = db.execute("UPDATE gate_proposals SET state=?,result_json=?,updated=? WHERE id=? AND state IN ('submitting','submitted','unknown')", (safe['status'], _json(safe), time.time(), proposal_id)).rowcount
            if not changed:
                raise GatewayError('Order state changed during reconciliation.')
            self._audit(db, 'reconciled_' + safe['status'], proposal_id, safe)
        return self.get_proposal(proposal_id)

    def _finish_submission(self, db, proposal_id, safe):
        """Keep authoritative reconciliation through late network completion.

        A contradictory terminal success/failure is an unresolved exposure
        incident, never silently resolved by whichever callback finishes last.
        """
        current = db.execute('SELECT state,result_json FROM gate_proposals WHERE id=?', (proposal_id,)).fetchone()
        if current and current['state'] == 'submitting':
            db.execute('UPDATE gate_proposals SET state=?,result_json=?,updated=? WHERE id=?',
                       (safe['status'], _json(safe), time.time(), proposal_id))
            self._audit(db, 'execution_' + safe['status'], proposal_id, safe)
            return
        terminal = {'filled', 'rejected', 'cancelled'}
        previous = None
        try:
            previous = json.loads(current['result_json']) if current and current['result_json'] else None
        except (TypeError, ValueError):
            pass  # Corrupt original bytes remain untouched and status flags them.
        conflict = bool(current and current['state'] in terminal and safe['status'] in terminal
                        and current['state'] != safe['status'])
        if current and current['state'] == safe['status'] == 'filled' and isinstance(previous, dict):
            reference = lambda value: str(value.get('broker_order_id') or value.get('order_id') or value.get('transaction_id'))
            try:
                conflict = reference(previous) != reference(safe) or any(
                    not math.isclose(_number(previous.get(key), key, positive=True),
                                     _number(safe.get(key), key, positive=True), rel_tol=1e-10)
                    for key in ('filled_units', 'filled_price'))
            except GatewayError:
                conflict = True
        if conflict and isinstance(previous, dict):
            evidence = {'status':'unknown', 'provider_conflict':True,
                        'reason':'Conflicting terminal provider outcomes require reconciliation; no resubmission is permitted.',
                        'confirmations':[previous, safe]}
            db.execute("UPDATE gate_proposals SET state='unknown',result_json=?,updated=? WHERE id=?",
                       (_json(evidence), time.time(), proposal_id))
            self._audit(db, 'conflicting_provider_outcomes', proposal_id, evidence)
        else:
            self._audit(db, 'late_submission_response_preserved_reconciliation', proposal_id, {'response_status':safe['status']})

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
        order, decisions, original_quote, original_account = self._validated_proposal(row)
        self._decisions(decisions)
        # Fresh read-only broker calls happen before the durable submission claim.
        # Any failure here leaves the proposal approved without sending an order.
        quote = await broker.quote(order['market'], order['symbol'])
        account = await broker.account()
        positions = await broker.positions()
        if self._account_identity(account) != self._account_identity(original_account):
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
            self.security._verify_in(db, token, require_2fa=True)
            # A queue/SQLite wait must not turn old evidence into a fresh claim.
            self._fresh(quote, self.limits['max_price_age'], 'Quote')
            self._fresh(account, self.limits['max_account_age'], 'Account')
            self._fresh(fresh_economics, self.limits['max_price_age'], 'Trade economics')
            now = time.time()
            current = db.execute('SELECT * FROM gate_proposals WHERE id=?', (proposal_id,)).fetchone()
            if not self._proposal_data_valid(db):
                raise GatewayError('Stored proposal data is unreadable; execution remains blocked.')
            current_generation = db.execute("SELECT COALESCE(MAX(seq),0) FROM gate_events WHERE kind='submission_claimed'").fetchone()[0]
            emergency = self._emergency_value(db)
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
            result = self._confirmation(result, order, proposal_id, now, original_account)
            # Store only explicit safe result fields. Raw provider errors can
            # contain credentials or order request bodies.
            safe = {k: v for k, v in result.items() if k in {'status', 'broker_order_id', 'order_id', 'transaction_id', 'filled_units', 'filled_price', 'partial_fill', 'fill_event_ids', 'fill_event_hashes', 'fees', 'realized_pnl', 'currency', 'timestamp', 'source'}}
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
                    self._finish_submission(db, proposal_id, safe)
                raise
        with _connect(self.db_path) as db:
            db.execute('BEGIN IMMEDIATE')
            self._finish_submission(db, proposal_id, safe)
        return self.get_proposal(proposal_id)
