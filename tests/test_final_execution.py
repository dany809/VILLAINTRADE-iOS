"""Mock-broker financial boundary tests. These never send a real transaction."""
import asyncio
from contextlib import closing
import copy
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from vtcore.execution import Gateway, GatewayError
from vtcore.security import Security, SecurityError, totp_code


class FakeBroker:
    def __init__(self, quote, account):
        self.tick = quote
        self.info = account
        self.open_positions = []
        self.calls = 0
        self.timeout = False
        self.result = {'status': 'filled', 'broker_order_id': 'TEST-ONLY-1', 'filled_units': 1000, 'filled_price': 1.1001, 'timestamp': quote['timestamp'], 'source': 'unit-test mock'}
        self.events = []

    async def quote(self, market, symbol):
        await asyncio.sleep(0)
        return copy.deepcopy(self.tick)

    async def account(self):
        return copy.deepcopy(self.info)

    async def positions(self):
        return copy.deepcopy(self.open_positions)

    async def execute(self, order, *, authorization_check=None):
        if authorization_check is not None and authorization_check() is not True:
            raise GatewayError('Mock authorization expired before its simulated send')
        self.calls += 1
        self.last_order = order
        await asyncio.sleep(0)
        if self.timeout:
            raise TimeoutError('unit-test simulated network outage')
        return copy.deepcopy(self.result)

    async def history(self):
        return copy.deepcopy(self.events)

    async def preflight(self, order):
        return {**{key: order[key] for key in ('costs_verified', 'expected_cost', 'margin_verified', 'margin_required', 'quote_currency')},
                'timestamp': self.tick['timestamp'], 'source': 'unit-test mock preflight'}


class GatewayTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'state.db'
        self.now = 1_800_000_000.0
        self.clock = patch('vtcore.security.time.time', side_effect=lambda: self.now)
        self.clock.start()
        self.security = Security(self.path)
        enrollment = self.security.setup('a long secure local admin password')
        session = self.security.login('a long secure local admin password')
        self.security.enable_totp(session['token'], totp_code(enrollment['secret'], int(self.now // 30)))
        self.now += 31
        self.token = self.security.login('a long secure local admin password', totp_code(enrollment['secret'], int(self.now // 30)))['token']
        self.gateway = Gateway(self.path, self.security)
        self.gateway.emergency_stop(self.token, False)
        self.order = {'broker': 'test-only', 'market': 'forex', 'symbol': 'EUR_USD', 'side': 'buy',
                      'units': 1000, 'entry': 1.1001, 'stop_loss': 1.09, 'take_profit': 1.12,
                      'quote_currency': 'USD', 'expected_cost': 1, 'costs_verified': True,
                      'margin_required': 50, 'margin_verified': True}
        self.quote = {'bid': 1.1, 'ask': 1.1001, 'symbol': 'EUR_USD', 'timestamp': self.now,
                      'source': 'unit-test mock quote', 'executable': True}
        self.account = {'account_id': 'TEST-ONLY', 'equity': 10000, 'balance': 10000,
                        'free_margin': 10000, 'currency': 'USD', 'timestamp': self.now,
                        'source': 'unit-test mock account', 'positions_verified': True, 'open_risk_amount': 0}
        self.decisions = [{'agent_id': i, 'approved': True, 'decision': 'approve', 'model_generated': True,
                           'evidence_keys': ['strategy', 'quote'], 'reason': 'test fixture only; no actual provider request'}
                          for i in range(1, 7)]
        self.broker = FakeBroker(self.quote, self.account)

    def tearDown(self):
        self.clock.stop()
        self.tmp.cleanup()

    def proposal(self, approve=True):
        proposal = self.gateway.create_proposal(self.order, self.decisions, self.quote, self.account)
        if approve:
            return self.gateway.approve(proposal['id'], self.token)
        return proposal

    def test_creates_deduplicated_persistent_proposal(self):
        p = self.proposal(False)
        q = Gateway(self.path, self.security).create_proposal(self.order, self.decisions, self.quote, self.account)
        self.assertEqual(p['id'], q['id'])
        self.assertEqual('pending', p['state'])
        self.assertEqual(1, len(self.gateway.list_proposals()))

    def test_six_unanimous_unique_approvals_required(self):
        for bad in (self.decisions[:-1], self.decisions + [self.decisions[0]],
                    self.decisions[:-1] + [self.decisions[0]],
                    self.decisions[:-1] + [{'agent_id': 6, 'approved': False}]):
            with self.assertRaises(GatewayError):
                self.gateway.create_proposal(self.order, bad, self.quote, self.account)

    async def test_no_user_approval_no_broker_submission(self):
        p = self.proposal(False)
        with self.assertRaises(GatewayError):
            await self.gateway.execute(p['id'], self.token, self.broker)
        self.assertEqual(0, self.broker.calls)

    async def test_confirmed_order_sent_once(self):
        p = self.proposal()
        result = await self.gateway.execute(p['id'], self.token, self.broker)
        self.assertEqual('filled', result['state'])
        self.assertEqual(p['id'], self.broker.last_order['client_id'])
        with self.assertRaises(GatewayError):
            await self.gateway.execute(p['id'], self.token, self.broker)
        self.assertEqual(1, self.broker.calls)
        self.assertTrue(self.gateway.verify_audit())

    async def test_concurrent_submission_claims_are_atomic(self):
        p = self.proposal()
        results = await asyncio.gather(self.gateway.execute(p['id'], self.token, self.broker),
                                       self.gateway.execute(p['id'], self.token, self.broker), return_exceptions=True)
        self.assertEqual(1, self.broker.calls)
        self.assertEqual(1, sum(isinstance(r, GatewayError) for r in results))

    async def test_different_orders_cannot_reuse_concurrent_exposure_snapshot(self):
        p = self.proposal()
        self.order['signal_id'] = 'second-test-signal'
        q = self.proposal()
        results = await asyncio.gather(self.gateway.execute(p['id'], self.token, self.broker),
                                       self.gateway.execute(q['id'], self.token, self.broker), return_exceptions=True)
        self.assertEqual(1, self.broker.calls)
        self.assertEqual(1, sum(isinstance(r, GatewayError) for r in results))

    async def test_restart_preserves_crash_between_claim_and_broker_result(self):
        p = self.proposal()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE gate_proposals SET state='submitting' WHERE id=?", (p['id'],))
        restarted = Gateway(self.path, Security(self.path))
        self.assertEqual(1, restarted.status()['unreconciled_orders'])
        with self.assertRaises(GatewayError):
            await restarted.execute(p['id'], self.token, self.broker)
        self.order['signal_id'] = 'after-test-crash'
        q = self.proposal()
        with self.assertRaises(GatewayError):
            await restarted.execute(q['id'], self.token, self.broker)
        self.assertEqual(0, self.broker.calls)

    async def test_network_outage_unknown_persists_and_never_retries(self):
        p = self.proposal()
        self.broker.timeout = True
        result = await self.gateway.execute(p['id'], self.token, self.broker)
        self.assertEqual('unknown', result['state'])
        restarted = Gateway(self.path, Security(self.path))
        self.assertEqual(1, restarted.status()['unreconciled_orders'])
        with self.assertRaises(GatewayError):
            await restarted.execute(p['id'], self.token, self.broker)
        self.assertEqual(1, self.broker.calls)

    async def test_unconfirmed_broker_success_is_unknown(self):
        p = self.proposal()
        self.broker.result = {'status': 'filled'}
        result = await self.gateway.execute(p['id'], self.token, self.broker)
        self.assertEqual('unknown', result['state'])

    async def test_reconciliation_requires_matching_provider_event(self):
        p = self.proposal()
        self.broker.timeout = True
        await self.gateway.execute(p['id'], self.token, self.broker)
        unresolved = await self.gateway.reconcile(p['id'], self.token, self.broker)
        self.assertEqual('unknown', unresolved['state'])
        self.broker.events = [{'client_id': p['id'], 'broker_order_id': 'TEST-ONLY-1', 'symbol': 'EUR_USD',
                               'side': 'buy', 'status': 'filled', 'filled_units': 1000, 'filled_price': 1.1001,
                               'timestamp': self.now, 'source': 'unit-test mock history'}]
        resolved = await self.gateway.reconcile(p['id'], self.token, self.broker)
        self.assertEqual('filled', resolved['state'])
        self.assertEqual(0, self.gateway.status()['unreconciled_orders'])
        self.assertEqual(1, self.broker.calls)

    async def test_reconciliation_never_assumes_absence_means_rejected(self):
        p = self.proposal()
        self.broker.timeout = True
        await self.gateway.execute(p['id'], self.token, self.broker)
        self.broker.events = [{'client_id': p['id'], 'broker_order_id': 'TEST-ONLY-1', 'symbol': 'EUR_USD',
                               'side': 'buy', 'status': 'filled', 'filled_units': 1000, 'filled_price': 1.1001,
                               'timestamp': self.now}]
        unresolved = await self.gateway.reconcile(p['id'], self.token, self.broker)
        self.assertEqual('unknown', unresolved['state'])

    def test_stale_future_and_nonfinite_quotes_rejected(self):
        for field, value in (('timestamp', self.now - 16), ('timestamp', self.now + 3), ('ask', float('nan')), ('bid', float('inf'))):
            tick = {**self.quote, field: value}
            with self.assertRaises((GatewayError, ValueError)):
                self.gateway.create_proposal(self.order, self.decisions, tick, self.account)

    def test_unverified_cost_margin_exposure_rejected(self):
        for field in ('costs_verified', 'margin_verified'):
            with self.assertRaises(GatewayError):
                self.gateway.create_proposal({**self.order, field: False}, self.decisions, self.quote, self.account)
        with self.assertRaises(GatewayError):
            self.gateway.create_proposal(self.order, self.decisions, self.quote, {**self.account, 'positions_verified': False})

    def test_trade_size_and_margin_boundaries(self):
        for changed in ({'units': -1}, {'units': True}, {'units': 1e9}, {'margin_required': 10001},
                        {'stop_loss': 1.2}, {'take_profit': 1.0}):
            with self.assertRaises(GatewayError):
                self.gateway.create_proposal({**self.order, **changed}, self.decisions, self.quote, self.account)

    def test_currency_conversion_requires_fresh_verified_quote(self):
        with self.assertRaises(GatewayError):
            self.gateway.create_proposal(self.order, self.decisions, self.quote, {**self.account, 'currency': 'EUR'})

    async def test_changed_account_or_price_blocks_order(self):
        p = self.proposal()
        self.broker.info['account_id'] = 'DIFFERENT'
        with self.assertRaises(GatewayError):
            await self.gateway.execute(p['id'], self.token, self.broker)
        self.broker.info['account_id'] = self.account['account_id']
        self.broker.tick['ask'] = 1.11
        with self.assertRaises(GatewayError):
            await self.gateway.execute(p['id'], self.token, self.broker)
        self.assertEqual(0, self.broker.calls)

    async def test_fresh_preflight_cannot_expand_approved_cost(self):
        p = self.proposal()
        async def expensive(order):
            return {'costs_verified': True, 'expected_cost': 100, 'margin_verified': True,
                    'margin_required': 50, 'quote_currency': 'USD', 'timestamp': self.now, 'source': 'unit-test mock preflight'}
        self.broker.preflight = expensive
        with self.assertRaisesRegex(GatewayError, 'increased'):
            await self.gateway.execute(p['id'], self.token, self.broker)
        self.assertEqual(0, self.broker.calls)

    async def test_unknown_open_position_risk_blocks_order(self):
        p = self.proposal()
        self.broker.open_positions = [{'symbol': 'GBP_USD', 'units': 10000}]
        with self.assertRaises(GatewayError):
            await self.gateway.execute(p['id'], self.token, self.broker)
        self.assertEqual(0, self.broker.calls)

    async def test_observed_daily_loss_persists_across_restart(self):
        p = self.proposal()
        self.broker.info['equity'] = 9500
        restarted = Gateway(self.path, Security(self.path))
        with self.assertRaisesRegex(GatewayError, 'daily equity loss'):
            await restarted.execute(p['id'], self.token, self.broker)
        self.assertEqual(0, self.broker.calls)

    async def test_observed_drawdown_limit_blocks_new_orders(self):
        p = self.proposal()
        self.broker.info['equity'] = 8500
        with self.assertRaisesRegex(GatewayError, 'drawdown'):
            await self.gateway.execute(p['id'], self.token, self.broker)
        self.assertEqual(0, self.broker.calls)

    async def test_emergency_stop_cancels_approved_order(self):
        p = self.proposal()
        self.gateway.emergency_stop(self.token)
        self.assertTrue(Gateway(self.path, self.security).status()['emergency_stop'])
        self.assertEqual('cancelled', self.gateway.get_proposal(p['id'])['state'])
        with self.assertRaises(GatewayError):
            await self.gateway.execute(p['id'], self.token, self.broker)
        self.assertEqual(0, self.broker.calls)

    async def test_expired_approval_blocks_order(self):
        p = self.proposal()
        self.now += 61
        self.broker.tick['timestamp'] = self.now
        self.broker.info['timestamp'] = self.now
        with self.assertRaisesRegex(GatewayError, 'expired'):
            await self.gateway.execute(p['id'], self.token, self.broker)

    def test_agent_analysis_staleness_is_independent_of_live_quote(self):
        for field in ('analysis_timestamp', 'strategy_timestamp'):
            with self.assertRaisesRegex(GatewayError, 'stale'):
                self.gateway.create_proposal({**self.order, field: self.now - 121}, self.decisions, self.quote, self.account)

    async def test_proposal_tampering_is_detected(self):
        p = self.proposal()
        with closing(sqlite3.connect(self.path)) as db, db:
            order = {**self.order, 'units': 2000}
            db.execute('UPDATE gate_proposals SET order_json=? WHERE id=?', (json.dumps(order), p['id']))
        with self.assertRaisesRegex(GatewayError, 'integrity'):
            await self.gateway.execute(p['id'], self.token, self.broker)

    async def test_audit_tampering_blocks_execution(self):
        p = self.proposal()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE gate_events SET kind='tampered' WHERE seq=1")
        self.assertFalse(self.gateway.verify_audit())
        with self.assertRaisesRegex(GatewayError, 'integrity'):
            await self.gateway.execute(p['id'], self.token, self.broker)
        self.assertEqual(0, self.broker.calls)


if __name__ == '__main__':
    unittest.main()
