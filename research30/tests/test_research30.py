"""Tests do not contact financial APIs or wallet providers."""
from datetime import datetime,timedelta,timezone
from decimal import Decimal
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from research.market_data import Evidence
from research30.core import Study
from research30.collector import latest_profiles
from research30.dashboard import build

MINT='So11111111111111111111111111111111111111112'
PAIR='EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v'
BASE=datetime(2026,10,20,10,0,tzinfo=timezone.utc)


def fake_evidence(t, price=1, mint=MINT):
    return Evidence(mint=mint,pair=PAIR,dex='synthetic-fixture',observed_at=t.isoformat(),
        source_url='SYNTHETIC_TEST_ONLY',price_usd=Decimal(str(price)),
        liquidity_usd=Decimal('100000'),volume_h24_usd=Decimal('120000'),
        volume_h1_usd=Decimal('20000'),change_h1_pct=Decimal('2'),
        change_h24_pct=Decimal('-1'),buys_h1=10,sells_h1=4,pair_created_ms=None)

class StudyTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.db=Study(Path(self.tmp.name)/'study.sqlite')
        self.db.start(BASE)
        self.db.add_token(MINT,now=BASE)
    def tearDown(self):
        self.tmp.cleanup()
    def test_inserts_immutable_hold_six_agent_reports(self):
        self.assertTrue(self.db.insert(fake_evidence(BASE),now=BASE))
        self.assertFalse(self.db.insert(fake_evidence(BASE+timedelta(minutes=2),9),now=BASE+timedelta(minutes=2)))
        obs=self.db.observations()
        self.assertEqual(len(obs),1)
        self.assertEqual(obs[0]['analysis']['decision'],'HOLD')
        self.assertFalse(obs[0]['analysis']['execution_allowed'])
        self.assertEqual(len(obs[0]['analysis']['agents']),6)
    def test_later_data_only_and_missing_outcomes_explicit(self):
        self.db.insert(fake_evidence(BASE,1),now=BASE)
        self.db.insert(fake_evidence(BASE+timedelta(minutes=50),3),now=BASE+timedelta(minutes=50))
        self.assertIsNone(self.db.outcomes(1)[0]['observed_price_change_pct'])
        self.db.insert(fake_evidence(BASE+timedelta(hours=1),1.2),now=BASE+timedelta(hours=1))
        self.assertAlmostEqual(self.db.outcomes(1)[0]['observed_price_change_pct'],20)
        self.assertIsNone(self.db.outcomes(24)[0]['observed_price_change_pct'])
        self.db.insert(fake_evidence(BASE+timedelta(hours=24),.8),now=BASE+timedelta(hours=24))
        self.assertAlmostEqual(self.db.outcomes(24)[0]['observed_price_change_pct'],-20)
        self.assertEqual(self.db.summary(BASE+timedelta(hours=25))['outcomes']['24h']['covered_tokens'],1)
    def test_invalid_stale_future_and_end_of_study_rejected(self):
        with self.assertRaises(ValueError): self.db.add_token('invalid')
        with self.assertRaises(ValueError): self.db.insert(fake_evidence(BASE-timedelta(hours=5)),now=BASE)
        with self.assertRaises(RuntimeError): self.db.insert(fake_evidence(BASE+timedelta(days=30)),now=BASE+timedelta(days=30))
    def test_dashboard_is_static_read_only(self):
        self.db.insert(fake_evidence(BASE),now=BASE)
        p=build(self.db,Path(self.tmp.name)/'report.html')
        html=p.read_text()
        self.assertIn('READ ONLY',html)
        self.assertIn('HOLD',html)
        self.assertNotIn('<script',html)
    def test_persists_restart(self):
        self.db.insert(fake_evidence(BASE),now=BASE)
        restarted=Study(self.db.path)
        self.assertEqual(len(restarted.observations()),1)
        self.assertEqual(restarted.metadata()['start_utc'],self.db.metadata()['start_utc'])
    def test_empty_outcomes_not_misrepresented(self):
        s=self.db.summary(BASE)
        self.assertIsNone(s['outcomes']['1h']['up_price_fraction_observed'])
        self.assertEqual(s['price_observations'],0)
    def test_does_not_import_wallet_or_orders(self):
        root=Path(__file__).resolve().parents[1]
        for name in ['core.py','collector.py','dashboard.py','cli.py']:
            text=(root/name).read_text()
            self.assertNotIn('sendTransaction',text)
            self.assertNotIn('private_key',text)
            self.assertNotIn('create_order',text)

if __name__=='__main__': unittest.main()

class CollectorContractTests(unittest.TestCase):
    def test_profiles_skip_non_solana_and_invalid_addresses(self):
        class MockResponse:
            def raise_for_status(self): pass
            def json(self): return [
                {'chainId':'ethereum','tokenAddress':MINT},
                {'chainId':'solana','tokenAddress':'INVALID'},
                {'chainId':'solana','tokenAddress':MINT},
                {'chainId':'solana','tokenAddress':MINT}]
        class MockClient:
            async def __aenter__(self): return self
            async def __aexit__(self,*args): pass
            async def get(self,*args,**kwargs): return MockResponse()
        with patch('research30.collector.httpx.AsyncClient',return_value=MockClient()):
            import asyncio
            self.assertEqual(asyncio.run(latest_profiles()),[MINT])

    def test_scan_uses_existing_hold_agents_and_local_db(self):
        import asyncio
        from research30.collector import scan_once
        with tempfile.TemporaryDirectory() as folder:
            db=Study(Path(folder)/'scan.sqlite')
            db.start()
            class Reader:
                def __init__(self,**kwargs): pass
                async def fetch(self,mint):
                    return fake_evidence(datetime.now(timezone.utc),.25,mint)
            with patch('research30.collector.latest_profiles',return_value=[MINT]),patch('research30.collector.SolanaMarketReader',Reader):
                stats=asyncio.run(scan_once(db,discover=True))
            self.assertEqual(stats['inserted'],1)
            self.assertEqual(db.observations()[0]['analysis']['decision'],'HOLD')
            self.assertEqual(len(db.observations()[0]['analysis']['agents']),6)
