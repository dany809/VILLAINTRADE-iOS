"""Verified accounting arithmetic only. No market observations are simulated live."""
import time
import unittest

from vtcore.performance import compute_performance


class PerformanceTests(unittest.TestCase):
    def setUp(self):
        self.now = time.time()
        self.account = {'account_id': 'test-account', 'currency': 'USD', 'source': 'test-provider', 'timestamp': self.now}
        self.event = {'event_id': 'closed-1', 'account_id': 'test-account', 'currency': 'USD',
                      'source': 'test-provider', 'timestamp': self.now - 20,
                      'realized_pnl': 100, 'fees': 5, 'pnl_verified': True, 'costs_verified': True}

    def test_no_history_does_not_invent_zero_pnl(self):
        result = compute_performance([], self.account)
        self.assertIsNone(result['realized_net_pnl'])
        self.assertIsNone(result['drawdown'])

    def test_verified_actual_costs_subtracted(self):
        result = compute_performance([self.event], self.account)
        self.assertEqual(95, result['realized_net_pnl'])
        self.assertEqual('USD', result['currency'])

    def test_provider_already_net_is_not_charged_twice(self):
        event = {**self.event, 'realized_net_pnl': 91, 'net_pnl_verified': True, 'fees': 9}
        self.assertEqual(91, compute_performance([event], self.account)['realized_net_pnl'])

    def test_unknown_costs_do_not_become_zero(self):
        for change in ({'costs_verified': False}, {'fees': None}, {'fees': -1}, {'fees_currency': 'EUR'}):
            result = compute_performance([{**self.event, **change}], self.account)
            self.assertIsNone(result['realized_net_pnl'])

    def test_order_fills_and_commissions_do_not_imply_realized_profit(self):
        result = compute_performance([{'id': 'fill-1', 'price': 100, 'filled_units': 1,
                                       'commission': 1, 'timestamp': self.now, 'source': 'test-provider'}], self.account)
        self.assertIsNone(result['realized_net_pnl'])
        self.assertEqual(1, result['non_pnl_records_ignored'])

    def test_duplicate_event_record_is_counted_once(self):
        result = compute_performance([self.event, dict(self.event)], self.account)
        self.assertEqual(95, result['realized_net_pnl'])
        self.assertEqual(1, result['duplicate_records_ignored'])

    def test_duplicate_id_conflicting_values_block_total(self):
        result = compute_performance([self.event, {**self.event, 'realized_pnl': 1000}], self.account)
        self.assertIsNone(result['realized_net_pnl'])
        self.assertEqual(0, result['verified_realized_events'])

    def test_mixed_currencies_never_summed(self):
        second = {**self.event, 'event_id': 'closed-2', 'currency': 'EUR'}
        result = compute_performance([self.event, second])
        self.assertIsNone(result['realized_net_pnl'])
        self.assertEqual({'EUR': 95, 'USD': 95}, result['verified_net_pnl_by_currency'])

    def test_unverified_subset_is_labelled_and_total_unavailable(self):
        second = {**self.event, 'event_id': 'closed-2', 'costs_verified': False}
        result = compute_performance([self.event, second], self.account)
        self.assertIsNone(result['realized_net_pnl'])
        self.assertEqual({'USD': 95}, result['verified_net_pnl_by_currency'])

    def test_invalid_sources_timestamps_ids_and_numbers_rejected(self):
        for change in ({'source': ''}, {'event_id': ''}, {'timestamp': self.now + 30},
                       {'realized_pnl': float('nan')}, {'fees': float('inf')}, {'realized_pnl': True}):
            self.assertIsNone(compute_performance([{**self.event, **change}], self.account)['realized_net_pnl'])

    def test_other_account_never_aggregated(self):
        event = {**self.event, 'account_id': 'different-account'}
        self.assertIsNone(compute_performance([event], self.account)['realized_net_pnl'])

    def test_unrealized_requires_fresh_explicit_provider_verification(self):
        account = {**self.account, 'unrealized_pnl': 12, 'unrealized_pnl_verified': True}
        self.assertEqual(12, compute_performance([], account)['unrealized_pnl'])
        for change in ({'unrealized_pnl_verified': False}, {'stale': True}, {'timestamp': self.now - 31}):
            self.assertIsNone(compute_performance([], {**account, **change})['unrealized_pnl'])

    def curve(self):
        return {**self.account, 'equity_curve_verified': True, 'cashflows_verified': True, 'cashflows': [],
                'equity_curve': [{'timestamp': self.now - 300, 'equity': 100},
                                 {'timestamp': self.now - 200, 'equity': 120},
                                 {'timestamp': self.now - 100, 'equity': 90}]}

    def test_verified_equity_drawdown(self):
        result = compute_performance([], self.curve())
        self.assertAlmostEqual(.25, result['drawdown'])
        self.assertAlmostEqual(25, result['drawdown_pct'])

    def test_unknown_cashflows_prevent_drawdown_claim(self):
        result = compute_performance([], {**self.curve(), 'cashflows_verified': False})
        self.assertIsNone(result['drawdown'])

    def test_deposit_adjusted_unitized_drawdown(self):
        account = {**self.account, 'equity_curve_verified': True, 'cashflows_verified': True,
                   'equity_curve': [{'timestamp': self.now - 300, 'equity': 100},
                                    {'timestamp': self.now - 200, 'equity': 200},
                                    {'timestamp': self.now - 100, 'equity': 180}],
                   'cashflows': [{'timestamp': self.now - 200, 'amount': 100,
                                  'equity_before': 100, 'equity_before_verified': True}]}
        self.assertAlmostEqual(.10, compute_performance([], account)['drawdown'])

    def test_sparse_unknown_cashflow_valuation_blocks_drawdown(self):
        account = self.curve()
        account['cashflows'] = [{'timestamp': self.now - 250, 'amount': 10}]
        self.assertIsNone(compute_performance([], account)['drawdown'])


if __name__ == '__main__':
    unittest.main()
