"""Regression checks for Research30 add-on; all provider input is synthetic."""
from __future__ import annotations
import asyncio
from contextlib import closing
from datetime import datetime,timedelta,timezone
from decimal import Decimal
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from research.market_data import Evidence, MarketUnavailable
from research30 import core, collector, cli, dashboard, maintenance

BASE=datetime(2026,10,20,10,0,tzinfo=timezone.utc)
MINT='So11111111111111111111111111111111111111112'
PAIR_A='EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v'
PAIR_B='11111111111111111111111111111111'


def quote(at,price=1,pair=PAIR_A,mint=MINT):
    return Evidence(mint=mint,pair=pair,dex='synthetic',observed_at=at.isoformat(),
        source_url='SYNTHETIC_TEST_ONLY',price_usd=Decimal(str(price)),liquidity_usd=Decimal(100000),
        volume_h24_usd=Decimal(5000),volume_h1_usd=Decimal(500),change_h1_pct=Decimal(1),
        change_h24_pct=Decimal(1),buys_h1=1,sells_h1=1,pair_created_ms=None)


class PatchTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)
        self.study=core.Study(self.root/'old.sqlite')
        self.study.start(BASE)
        self.study.add_token(MINT,now=BASE)

    def tearDown(self):
        self.tmp.cleanup()

    def test_all_study_connections_closed_after_each_operation(self):
        """Windows requires actual close; __exit__ alone is insufficient."""
        actual_connect = sqlite3.connect
        connections = []
        class Tracked(sqlite3.Connection):
            was_closed = False
            def close(self):
                self.was_closed = True
                super().close()
        def instrument(*args, **kwargs):
            kwargs['factory'] = Tracked
            conn = actual_connect(*args, **kwargs)
            connections.append(conn)
            return conn
        with patch.object(core.sqlite3, 'connect', side_effect=instrument):
            research = core.Study(self.root/'handle-check.sqlite')
            research.start(BASE)
            research.add_token(MINT, now=BASE)
            research.insert(quote(BASE), now=BASE)
            research.summary(BASE+timedelta(minutes=5))
            research.health_check()
        self.assertGreaterEqual(len(connections), 5)
        self.assertTrue(all(c.was_closed for c in connections))
        # A Windows delete/rename of the closed DB cannot be blocked by our handles.
        renamed = self.root/'renamed.sqlite'
        (self.root/'handle-check.sqlite').rename(renamed)
        self.assertTrue(renamed.exists())

    def test_failed_write_rolls_back_and_closes(self):
        before=self.study.metadata()
        with self.assertRaises(sqlite3.IntegrityError):
            with self.study._db() as db:
                db.execute("UPDATE study SET mode='FORBIDDEN' WHERE id=1")
        self.assertEqual(self.study.metadata(),before)

    def test_new_deadline_status_is_pending_not_missing(self):
        self.study.insert(quote(BASE),now=BASE)
        s=self.study.summary(BASE+timedelta(minutes=1))
        self.assertEqual(s['outcomes']['1h']['pending_tokens'],1)
        self.assertEqual(s['outcomes']['1h']['missing_followup_tokens'],0)
        self.assertEqual(s['outcomes']['24h']['pending_tokens'],1)
        self.assertEqual(s['outcomes']['24h']['missing_followup_tokens'],0)

    def test_mature_missing_after_grace_window(self):
        self.study.insert(quote(BASE),now=BASE)
        s=self.study.summary(BASE+timedelta(hours=28))
        self.assertEqual(s['outcomes']['1h']['missing_followup_tokens'],1)
        self.assertEqual(s['outcomes']['24h']['missing_followup_tokens'],1)
        self.assertEqual(s['outcomes']['1h']['pending_tokens'],0)

    def test_pair_switch_is_not_computed_as_900_percent_gain(self):
        self.study.insert(quote(BASE,1),now=BASE)
        t=BASE+timedelta(hours=1)
        self.study.insert(quote(t,10,PAIR_B),now=t)
        result=self.study.outcomes(1,now=t+timedelta(hours=1))[0]
        self.assertIsNone(result['observed_price_change_pct'])
        self.assertEqual(result['status'],'pair_changed')
        self.assertEqual(self.study.summary(t+timedelta(hours=1))['pair_switch_events'],1)

    def test_back_to_original_pair_in_window_is_eligible(self):
        self.study.insert(quote(BASE,1),now=BASE)
        t=BASE+timedelta(hours=1)
        self.study.insert(quote(t,10,PAIR_B),now=t)
        later=t+timedelta(minutes=15)
        self.study.insert(quote(later,1.1,PAIR_A),now=later)
        result=self.study.outcomes(1,now=BASE+timedelta(hours=3))[0]
        self.assertEqual(result['status'],'observed')
        self.assertAlmostEqual(result['observed_price_change_pct'],10)

    def test_unpriced_in_denominator(self):
        s=self.study.summary(BASE+timedelta(hours=4))
        self.assertEqual(s['candidates_discovered'],1)
        self.assertEqual(s['never_priced_candidates'],1)
        self.assertEqual(s['outcomes']['1h']['never_priced_tokens'],1)
        self.assertEqual(s['outcomes']['1h']['total_candidates'],1)

    def test_candidate_admission_expands_but_daily_bounded(self):
        # Valid deterministic Base58-looking public addresses for synthetic tests.
        chars='ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz123456789'
        results=[]
        for i in range(18):
            mint=(chars[i]*32)
            results.append(self.study.add_token(mint,profile=True,now=BASE))
        self.assertEqual(sum(results),core.MAX_NEW_PER_UTC_DAY)
        later=BASE+timedelta(days=1)
        self.assertTrue(self.study.add_token(chars[18]*32,profile=True,now=later))
        self.assertEqual(self.study.metadata()['start_utc'],core.iso(BASE))

    def test_scan_targets_expire_but_catalog_is_preserved(self):
        self.study.insert(quote(BASE),now=BASE)
        self.assertIn(MINT,self.study.scan_targets(BASE+timedelta(hours=24)))
        self.assertNotIn(MINT,self.study.scan_targets(BASE+timedelta(hours=29)))
        self.assertIn(MINT,self.study.tokens())
        self.assertEqual(len(self.study.price_points()),1)

    def test_classified_source_errors(self):
        self.assertEqual(collector.categorize(MarketUnavailable('Market source rate limited'),'FETCH'),'FETCH_RATE_LIMIT')
        self.assertEqual(collector.categorize(MarketUnavailable('No valid base pair'),'FETCH'),'FETCH_NO_PAIR')
        self.assertEqual(collector.categorize(ValueError('malformed payload'),'DISCOVERY'),'DISCOVERY_INVALID')

    def test_atomic_report_write_leaves_no_temps(self):
        self.study.insert(quote(BASE),now=BASE)
        p=dashboard.build(self.study,self.root/'report.html')
        self.assertIn('pending',p.read_text().lower())
        self.assertEqual(list(self.root.glob('.research30-*')),[])
        dashboard.build(self.study,p)
        self.assertIn('pair-matched',p.read_text())

    def test_migration_study_dates_rows_preserved(self):
        self.study.insert(quote(BASE),now=BASE)
        self.study.log('SCAN_OK','test only',now=BASE)
        target=self.root/'LocalAppData'/'study.sqlite'
        answer=maintenance.copy_offline(self.study.path,target)
        self.assertEqual(answer['action'],'copied_and_verified')
        self.assertEqual(maintenance.inspect(self.study.path),maintenance.inspect(target))
        self.assertEqual(maintenance.copy_offline(self.study.path,target)['action'],'already_identical')
        self.assertEqual(core.Study(target).metadata(),self.study.metadata())
        # Original SQLite file and observations remain intact for rollback.
        self.assertEqual(len(self.study.observations()),1)

    def test_equal_row_counts_but_different_contents_does_not_overwrite(self):
        target=self.root/'LocalAppData'/'study.sqlite'
        maintenance.copy_offline(self.study.path,target)
        # Same row count but a changed discovery source must fail comparison.
        with closing(sqlite3.connect(str(target))) as db:
            with db:
                db.execute("UPDATE tokens SET discovery_source='CONFLICT'")
        with self.assertRaises(RuntimeError):
            maintenance.copy_offline(self.study.path,target)

    def test_future_quotes_not_visible_at_earlier_as_of_time(self):
        self.study.insert(quote(BASE),now=BASE)
        t=BASE+timedelta(hours=1)
        self.study.insert(quote(t,10),now=t)
        result=self.study.outcomes(1,now=BASE+timedelta(minutes=10))[0]
        self.assertEqual(result['status'],'pending')
        self.assertIsNone(result['observed_price_change_pct'])

    def test_migration_conflict_does_not_overwrite(self):
        target=self.root/'LocalAppData'/'study.sqlite'
        maintenance.copy_offline(self.study.path,target)
        self.study.insert(quote(BASE),now=BASE)
        with self.assertRaises(RuntimeError):
            maintenance.copy_offline(self.study.path,target)
        self.assertEqual(maintenance.inspect(target)['observations'],0)

    def test_doctor_does_not_accept_empty_or_missing_study(self):
        blank=self.root/'blank.sqlite'
        result=cli.main(['--db',str(blank),'doctor'])
        self.assertNotEqual(result,0)
        self.assertFalse(blank.exists())
        with closing(sqlite3.connect(str(blank))):
            pass
        result=cli.main(['--db',str(blank),'doctor'])
        self.assertNotEqual(result,0)

    def test_explicit_as_of_excludes_future_baseline(self):
        t=BASE+timedelta(hours=1)
        self.study.insert(quote(t),now=t)
        r=self.study.outcomes(1,now=BASE+timedelta(minutes=5))[0]
        self.assertEqual(r['status'],'never_priced')
        self.assertIsNone(r['baseline_utc'])

    def test_migration_closes_connections_before_replacing_snapshot(self):
        # SQLite Connection.__exit__ does NOT close. Windows may refuse
        # os.replace() on a destination still held open by SQLite.
        actual_connect=sqlite3.connect
        actual_replace=maintenance.os.replace
        connections=[]
        class Tracked(sqlite3.Connection):
            was_closed=False
            def close(self):
                self.was_closed=True
                return super().close()
        def tracked_connect(*args,**kwargs):
            kwargs['factory']=Tracked
            conn=actual_connect(*args,**kwargs)
            connections.append(conn)
            return conn
        def checked_replace(src,dst):
            self.assertTrue(connections)
            self.assertTrue(all(c.was_closed for c in connections),
                            'Temp/source SQLite handles still open during Windows rename')
            return actual_replace(src,dst)
        with patch.object(maintenance.sqlite3,'connect',side_effect=tracked_connect),\
             patch.object(maintenance.os,'replace',side_effect=checked_replace):
            maintenance.copy_offline(self.study.path,self.root/'new.sqlite')
        self.assertGreaterEqual(len(connections),3)

    def test_no_concurrent_collector_on_same_db(self):
        with cli._single_run_lock(self.study.path):
            with self.assertRaises(RuntimeError):
                with cli._single_run_lock(self.study.path):
                    pass

    def test_health_json_atomic_and_contains_no_keys(self):
        p=self.root/'health.json'
        cli.atomic_json(p,{'state':'RUNNING','execution_enabled':False})
        data=json.loads(p.read_text())
        self.assertFalse(data['execution_enabled'])
        self.assertEqual(list(self.root.glob('.health-*')),[])

    def test_scan_limited_to_selected_cohort(self):
        self.study.insert(quote(BASE),now=BASE)
        class Reader:
            def __init__(self,**kwargs): pass
            async def fetch(self,mint):
                return quote(BASE+timedelta(hours=1),1.01,mint=mint)
        with patch('research30.collector.latest_profiles',return_value=[]),\
             patch('research30.collector.SolanaMarketReader',Reader):
            # scan_once uses actual now - patch targets to avoid synthetic timestamps.
            with patch.object(self.study,'scan_targets',return_value=[MINT]):
                stats=asyncio.run(collector.scan_once(self.study,discover=True))
        self.assertEqual(stats['candidates'],1)
        self.assertEqual(stats['catalog_total'],1)

    def test_outcome_is_observed_data_not_trade_profit(self):
        self.study.insert(quote(BASE),now=BASE)
        self.study.insert(quote(BASE+timedelta(hours=1),1.1),now=BASE+timedelta(hours=1))
        s=self.study.summary(BASE+timedelta(hours=2))
        self.assertEqual(s['outcomes']['1h']['covered_tokens'],1)
        self.assertFalse(s['execution_enabled'])
        self.assertFalse(s['ai_model_calls'])
        self.assertFalse(s['phantom_connected'])


if __name__=='__main__':
    unittest.main()
