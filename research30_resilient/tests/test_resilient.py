"""Offline regression tests. Never call provider, wallet or broker."""
import asyncio
from datetime import datetime,timedelta,timezone
from decimal import Decimal
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from research.market_data import Evidence
from research30.core import Study
from research30_resilient import thesis, feeds,service,cli,dashboard

NOW=datetime(2026,10,25,12,0,tzinfo=timezone.utc)
MINT='A'*32
PAIR='B'*32

def evidence(mint=MINT,when=None,change=12,buys=80,sells=30):
    return Evidence(mint=mint,pair=PAIR,dex='raydium',observed_at=(when or NOW).isoformat(),
                    source_url='FIXTURE_ONLY',price_usd=Decimal('.01'),liquidity_usd=Decimal('160000'),
                    volume_h24_usd=Decimal('190000'),volume_h1_usd=Decimal('65000'),
                    change_h1_pct=Decimal(str(change)),change_h24_pct=Decimal('15'),
                    buys_h1=buys,sells_h1=sells,pair_created_ms=None)

class TestThesis(unittest.TestCase):
    def test_bullish_research_without_order(self):
        result=thesis.assess(evidence(),{'description':'Internet dog meme','links':[{'url':'https://example.org'}], 'historic_samples':6})
        self.assertEqual(result['research_stance'],'HIGH_INTEREST')
        self.assertEqual(len(result['agents']),6)
        self.assertFalse(result['execution_allowed'])
        self.assertFalse(result['guaranteed_outcome'])
        self.assertEqual(result['agents'][3]['view'],'SECURITY_UNVERIFIED')
    def test_pump_does_not_equal_free_money(self):
        r=thesis.assess(evidence(change=400),{'historic_samples':4})
        self.assertNotEqual(r['research_stance'],'HIGH_INTEREST')
        self.assertIn('PUMP_RISK',str(r['agents']))
    def test_low_liquidity_is_risk_evidence_not_automatic_broken_thesis(self):
        e=evidence()
        from dataclasses import replace
        r=thesis.assess(replace(e,liquidity_usd=Decimal('1000')))
        self.assertNotEqual(r['classification'],'BROKEN THESIS')
        self.assertIn('Thin pool liquidity',str(r['concerns']))
    def test_missing_fields_not_treated_as_zero_risk(self):
        from dataclasses import replace
        e=replace(evidence(),volume_h1_usd=None,change_h1_pct=None,buys_h1=None,sells_h1=None)
        r=thesis.assess(e)
        self.assertNotEqual(r['research_stance'],'HIGH_INTEREST')
        self.assertGreater(len(r['unknowns']),3)

class FakeResponse:
    def __init__(self,data,code=200): self.data=data;self.status_code=code
    def raise_for_status(self): pass
    def json(self): return self.data

class FakeClient:
    def __init__(self, responses): self.responses=responses;self.calls=[]
    async def get(self,url,headers=None):
        self.calls.append(url)
        return self.responses.pop(0)

class TestFeeds(unittest.TestCase):
    def test_batch_25_addresses_and_no_unknown_quote_fabricated(self):
        pairs=[{'chainId':'solana','pairAddress':PAIR,'dexId':'raydium',
                'baseToken':{'address':MINT}, 'quoteToken':{'address':'C'*32},
                'liquidity':{'usd':80000},'priceUsd':'0.1'}]
        c=FakeClient([FakeResponse(pairs)])
        quotes,errs=asyncio.run(feeds.quote_batches(c,[MINT,'D'*32]))
        self.assertIn(MINT,quotes)
        self.assertEqual(errs['D'*32],'NO_VALID_PAIR')
        self.assertEqual(len(c.calls),1)
        self.assertIn('/tokens/v1/solana/',c.calls[0])
    def test_rate_limit_does_not_retry_remaining_batches(self):
        c=FakeClient([FakeResponse([],429)])
        quotes,errs=asyncio.run(feeds.quote_batches(c,[('A' if i==0 else 'B')*32 for i in range(2)],batch_size=1))
        self.assertEqual(len(c.calls),1)
        self.assertEqual(len(errs),2)
        self.assertFalse(quotes)
    def test_promoted_token_discovery_is_not_safety_proof(self):
        c=FakeClient([FakeResponse([{'chainId':'ethereum','tokenAddress':MINT},
                                    {'chainId':'solana','tokenAddress':MINT,'description':'DOG','links':[{'url':'x'}]}]),
                      FakeResponse([]),FakeResponse([])])
        found,errors=asyncio.run(feeds.discover(c))
        self.assertEqual(found[MINT]['source'],'latest_profile_listing')
        self.assertFalse(errors)
        self.assertEqual(len(c.calls),3)
    def test_skip_wrapped_sol(self):
        c=FakeClient([FakeResponse([{'chainId':'solana','tokenAddress':'So11111111111111111111111111111111111111112'}]),FakeResponse([]),FakeResponse([])])
        found,_=asyncio.run(feeds.discover(c))
        self.assertFalse(found)

class TestStudyCompatibility(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)/'study.sqlite'
        self.study=Study(self.path)
        self.study.start(datetime(2026,10,20,12,0,tzinfo=timezone.utc))
        self.study.add_token(MINT,now=datetime(2026,10,20,12,1,tzinfo=timezone.utc))
        service.ensure_tables(self.path)
    def tearDown(self):self.tmp.cleanup()
    def test_old_cohort_does_not_expire_after_27_hours(self):
        self.assertIn(MINT,service.pick_targets(self.path,now=NOW))
        self.assertNotIn(MINT,self.study.scan_targets(NOW))
    def test_preserves_original_dates_and_hold_column(self):
        meta=self.study.metadata()
        self.study.insert(evidence(when=NOW),now=NOW)
        service.record_thesis(self.path,MINT,evidence(when=NOW),NOW)
        self.assertEqual(self.study.metadata(),meta)
        self.assertEqual(self.study.observations()[-1]['analysis']['decision'],'HOLD')
        self.assertEqual(service.latest_theses(self.path)[0]['stance'],'BUILDING_THESIS')
        self.assertFalse(self.study.observations()[-1]['analysis']['execution_allowed'])
    def test_rotation_retry_bound(self):
        self.assertEqual(service.pick_targets(self.path,now=NOW),[MINT])
        with patch('research30_resilient.service.iso',return_value=NOW.isoformat()):
            service.record_attempts(self.path,{MINT:'NO_VALID_PAIR'})
        self.assertEqual(service.pick_targets(self.path,now=NOW+timedelta(minutes=5)),[])
        self.assertEqual(service.pick_targets(self.path,now=NOW+timedelta(minutes=16)),[MINT])
    def test_doctor_never_creates_nonexistent_study(self):
        p=Path(self.tmp.name)/'missing.sqlite'
        with self.assertRaises(RuntimeError): cli.study_existing(p)
        self.assertFalse(p.exists())
    def test_report_has_ranking_not_all_hold(self):
        self.study.insert(evidence(when=NOW),now=NOW)
        service.record_thesis(self.path,MINT,evidence(when=NOW),NOW)
        target=Path(self.tmp.name)/'report.html'
        dashboard.render(self.study,target)
        h=target.read_text()
        self.assertIn('BUILDING_THESIS',h)
        self.assertIn('SIX RULE-BASED',h)
        self.assertNotIn('<script',h)
        self.assertIn('READ-ONLY',h)
    def test_deterministic_online_scan_mock(self):
        class MockClient:
            async def __aenter__(self):return self
            async def __aexit__(self,*args): pass
        async def fake_disc(client,maximum=12): return {},{}
        async def fake_quotes(client,mints):return ({mint:evidence(mint=mint,when=datetime.now(timezone.utc)) for mint in mints},{})
        with patch('research30_resilient.service.client_factory',return_value=MockClient()),\
             patch('research30_resilient.service.discover',side_effect=fake_disc),\
             patch('research30_resilient.service.quote_batches',side_effect=fake_quotes):
            result=asyncio.run(service.scan_once(self.study))
        self.assertEqual(result['inserted'],1)
        self.assertEqual(len(service.latest_theses(self.path)),1)
        self.assertEqual(self.study.metadata()['start_utc'],'2026-10-20T12:00:00+00:00')

if __name__=='__main__':unittest.main()

class TestHistoricalReplay(unittest.TestCase):
    def test_saved_data_replayed_no_new_price_or_future_leak(self):
        from research30_resilient.historical import replay_saved_evidence
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'study.sqlite'
            s=Study(p)
            s.start(datetime(2026,10,20,12,0,tzinfo=timezone.utc))
            s.add_token(MINT,now=datetime(2026,10,20,12,1,tzinfo=timezone.utc))
            s.insert(evidence(when=NOW),now=NOW)
            before=s.health_check()
            a=replay_saved_evidence(p)
            after=s.health_check()
            self.assertEqual(a['added'],1)
            self.assertEqual(before,after)
            self.assertEqual(len(service.latest_theses(p)),1)
            self.assertEqual(replay_saved_evidence(p)['added'],0)
            self.assertIn('reconstructed_only_from_original_saved_snapshot',
                          service.latest_theses(p)[0]['detail']['derivation'])

class TestThesisOutcomes(unittest.TestCase):
    def test_first_signal_future_1h_matching_pool_only(self):
        from research30_resilient.outcomes import evaluate_sampled_outcomes
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'study.sqlite'
            s=Study(p);s.start(datetime(2026,10,20,12,0,tzinfo=timezone.utc))
            s.add_token(MINT,now=datetime(2026,10,20,12,1,tzinfo=timezone.utc))
            start=datetime(2026,10,21,12,0,tzinfo=timezone.utc)
            s.insert(evidence(when=start),now=start)
            service.ensure_tables(p)
            service.record_thesis(p,MINT,evidence(when=start),start)
            # A later quote +20% at one-hour horizon, same pool.
            from dataclasses import replace
            later=start+timedelta(hours=1)
            q=replace(evidence(when=later),price_usd=Decimal('.012'))
            s.insert(q,now=later)
            service.record_thesis(p,MINT,q,later)
            summary=evaluate_sampled_outcomes(p,asof=start+timedelta(hours=2))
            self.assertEqual(summary['BUILDING_THESIS']['1h']['pair_matched'],1)
            self.assertAlmostEqual(summary['BUILDING_THESIS']['1h']['mean_raw_price_change_pct'],20)
            self.assertEqual(summary['BUILDING_THESIS']['24h']['pair_matched'],0)
            self.assertEqual(summary['BUILDING_THESIS']['24h']['pending'],1)
