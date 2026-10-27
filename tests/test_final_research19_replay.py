"""Durable bounded retrospective replay; fixtures never contact any provider."""
from datetime import datetime,timedelta,timezone
import json,sqlite3
from unittest.mock import patch
from contextlib import contextmanager
import pytest
from research30.core import Study,iso
from research30_resilient import historical
from research30_resilient.service import ensure_tables
from research30_resilient.outcomes import evaluate_sampled_outcomes

START=datetime(2026,10,20,16,54,23,tzinfo=timezone.utc)
NOW=START+timedelta(hours=1)
MINT='A'*32
PAIR='B'*32
SNAPSHOT={'agents':[{'name':'Alpha','evidence':{'volume_h1_usd':'50000','change_h1_pct':'10','buys_h1':50,'sells_h1':20}},
 {'name':'Charlie','evidence':{'change_h24_pct':'15'}},{'name':'Echo','evidence':{'volume_h24_usd':'200000'}},{'name':'Delta','evidence':{}}]}


@contextmanager
def _db(path):
 db=sqlite3.connect(path)
 try:
  with db:yield db
 finally:db.close()


@pytest.fixture
def journal(tmp_path):
 path=tmp_path/'study.sqlite'
 study=Study(path);study.start(START);study.add_token(MINT,now=START+timedelta(minutes=1));ensure_tables(path)
 return path


def append(path,count=1,*,when=NOW,raw=None,price=.01,mint=MINT):
 ids=[]
 with _db(path) as db:
  db.execute('INSERT OR IGNORE INTO tokens VALUES(?,?,?,?)',(mint,iso(START+timedelta(minutes=1)),'FIXTURE',0))
  for i in range(count):
   stamp=when+timedelta(minutes=10*i);bucket=stamp.replace(minute=stamp.minute//10*10,second=0,microsecond=0)
   cursor=db.execute("INSERT INTO observations(mint,seen_utc,bucket_utc,price_usd,liquidity_usd,pair,dex,decision,analysis_json) VALUES(?,?,?,?,?,?,?,'HOLD',?)",
    (mint,iso(stamp),iso(bucket),price,100000,PAIR,'FIXTURE',raw if raw is not None else json.dumps(SNAPSHOT)))
   ids.append(cursor.lastrowid)
 return ids


def original_rows(path):
 with _db(path) as db:
  return {table:db.execute('SELECT * FROM '+table+' ORDER BY rowid').fetchall() for table in ('study','tokens','observations','events')}


def thesis_content(path):
 with _db(path) as db:return [json.loads(r[0]) for r in db.execute('SELECT content_json FROM research19_theses ORDER BY scored_utc')]


def checkpoint(path):
 with _db(path) as db:return db.execute('SELECT cursor_id FROM research19_replay_checkpoint WHERE id=1').fetchone()


def test_small_row_budget_resumes_entire_tail_across_restarts(journal):
 append(journal,5);before=original_rows(journal)
 first=historical.replay_saved_evidence(journal,limit=2,batch_size=1)
 assert first['processed']==2 and first['remaining']==3 and not first['complete'] and first['cursor']==2
 second=historical.replay_saved_evidence(journal,limit=2)
 assert second['added']==2 and second['remaining']==1 and second['cursor']==4
 third=historical.replay_saved_evidence(journal,limit=2)
 assert third['added']==1 and third['complete'] and third['remaining']==0 and third['cursor']==5
 assert len(thesis_content(journal))==5 and original_rows(journal)==before


def test_preclassified_prefix_does_not_starve_unclassified_tail(journal):
 append(journal,3)
 with _db(journal) as db:
  row=db.execute('SELECT mint,bucket_utc,seen_utc,pair FROM observations WHERE id=1').fetchone()
  db.execute('INSERT INTO research19_theses VALUES(?,?,?,?,?,?,?)',(row[0],row[1],row[2],row[3],'HIGH_INTEREST',99,'{"keep":"EXACT ORIGINAL BYTES"}'))
 first=historical.replay_saved_evidence(journal,limit=1)
 assert first['added']==0 and first['already_classified']==1 and first['cursor']==1
 second=historical.replay_saved_evidence(journal,limit=2)
 assert second['added']==2 and second['complete']
 with _db(journal) as db:
  assert db.execute('SELECT content_json FROM research19_theses WHERE score=99').fetchone()[0]=='{"keep":"EXACT ORIGINAL BYTES"}'


def test_corrupt_prefix_advances_durably_without_false_samples(journal):
 append(journal,2,raw='not JSON')
 append(journal,1,when=NOW+timedelta(minutes=20))
 first=historical.replay_saved_evidence(journal,limit=2)
 assert first['invalid_snapshots']==2 and first['cursor']==2 and first['remaining']==1
 second=historical.replay_saved_evidence(journal,limit=1)
 assert second['added']==1 and thesis_content(journal)[0]['features']['sample_count']==1
 assert historical.replay_saved_evidence(journal)['processed']==0


def test_causal_count_excludes_later_timestamp_already_processed(journal):
 append(journal,when=NOW+timedelta(hours=5))
 append(journal,when=NOW)
 historical.replay_saved_evidence(journal,batch_size=1)
 records=thesis_content(journal)
 assert [r['features']['sample_count'] for r in records]==[1,1]


def test_late_backdated_higher_id_is_processed_and_existing_label_unchanged(journal):
 append(journal,when=NOW+timedelta(hours=1))
 historical.replay_saved_evidence(journal)
 before=thesis_content(journal)
 append(journal,when=NOW)
 result=historical.replay_saved_evidence(journal)
 assert result['added']==1 and result['cursor']==2 and result['complete']
 after=thesis_content(journal)
 assert after[0]['evidence_observed_utc']==iso(NOW) and after[0]['features']['sample_count']==1
 assert after[1]==before[0]


def test_causal_counts_survive_batch_and_process_boundaries(journal):
 append(journal,5)
 historical.replay_saved_evidence(journal,limit=2,batch_size=1)
 historical.replay_saved_evidence(journal,limit=3,batch_size=2)
 assert [r['features']['sample_count'] for r in thesis_content(journal)]==[1,2,3,4,5]


def test_atomic_batch_rollback_does_not_advance_cursor_or_ledger(journal):
 append(journal,3);before=original_rows(journal);real=historical.assess;calls=[]
 def fail_second(*args,**kwargs):
  calls.append(1)
  if len(calls)==2:raise RuntimeError('Injected interruption before batch commit')
  return real(*args,**kwargs)
 with patch.object(historical,'assess',side_effect=fail_second):
  with pytest.raises(RuntimeError):historical.replay_saved_evidence(journal,batch_size=3)
 assert checkpoint(journal) is None and thesis_content(journal)==[]
 with _db(journal) as db:assert db.execute('SELECT count(*) FROM research19_replay_seen').fetchone()[0]==0
 assert original_rows(journal)==before
 assert historical.replay_saved_evidence(journal)['added']==3


def test_deadline_midbatch_commits_only_complete_rows_and_resumes(journal):
 append(journal,3);clock=[0.0];real=historical.assess
 def assess_and_advance(*args,**kwargs):
  value=real(*args,**kwargs);clock[0]+=2;return value
 with patch.object(historical.time,'monotonic',side_effect=lambda:clock[0]),patch.object(historical,'assess',side_effect=assess_and_advance):
  first=historical.replay_saved_evidence(journal,max_seconds=1,batch_size=3)
 assert first['processed']==1 and first['cursor']==1 and first['remaining']==2 and first['deadline_reached']
 assert historical.replay_saved_evidence(journal)['added']==2


def test_old_source_snapshot_never_becomes_prospective_success(journal):
 append(journal,when=NOW);append(journal,when=NOW+timedelta(hours=1),price=.02)
 historical.replay_saved_evidence(journal)
 records=thesis_content(journal)
 assert all(r['retrospective'] and r['reconstructed_at_utc'] and r['observation_id'] for r in records)
 outcome=evaluate_sampled_outcomes(journal,asof=NOW+timedelta(days=1))
 assert all(h['pair_matched']==0 and h['positive_fraction'] is None for row in outcome.values() for h in row.values())


def test_no_missing_journal_creation(tmp_path):
 path=tmp_path/'absent.sqlite'
 with pytest.raises(sqlite3.OperationalError):historical.replay_saved_evidence(path)
 assert not path.exists()


def test_source_deletion_below_checkpoint_refuses_implicit_reset(journal):
 append(journal,2);historical.replay_saved_evidence(journal)
 with _db(journal) as db:db.execute('DELETE FROM observations WHERE id=2')
 with pytest.raises(ValueError,match='source IDs decreased'):historical.replay_saved_evidence(journal)
 assert checkpoint(journal)[0]==2


@pytest.mark.parametrize('options',[{'limit':0},{'limit':True},{'batch_size':0},{'batch_size':1001},{'max_seconds':0},{'max_seconds':float('nan')},{'max_seconds':float('inf')}])
def test_invalid_resource_bounds_rejected(journal,options):
 with pytest.raises(ValueError):historical.replay_saved_evidence(journal,**options)


def test_replay_locked_journal_has_bounded_wait_and_never_resets_source(journal):
 import time
 append(journal);before=original_rows(journal)
 lock=sqlite3.connect(journal);lock.execute('PRAGMA journal_mode=DELETE');lock.execute('BEGIN EXCLUSIVE')
 started=time.monotonic()
 try:
  with pytest.raises(sqlite3.OperationalError):historical.replay_saved_evidence(journal,max_seconds=.03)
 finally:lock.rollback();lock.close()
 assert time.monotonic()-started<2
 assert original_rows(journal)==before
