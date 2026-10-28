"""Research30 collection extension without replacing the original journal schema.

The prior code retired every candidate after 27h. After a multi-day interruption
that can yield zero scan targets forever. This layer samples old candidates again
and records a separate scored thesis, while all original `decision=HOLD`
observations and old study dates remain intact.
"""
from __future__ import annotations
import asyncio
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Any
from research30.core import Study, iso, parse_time, instant
from .feeds import discover, quote_batches, client_factory
from .thesis import assess


class StoppedResearch(RuntimeError): pass


@contextmanager
def db_connect(path):
    db=sqlite3.connect(Path(path).resolve().as_uri()+'?mode=rw',uri=True,timeout=20)
    try:
        db.execute('PRAGMA busy_timeout=20000')
        with db:
            yield db
    finally:
        db.close()


def ensure_tables(path):
    with db_connect(path) as db:
        db.execute('''CREATE TABLE IF NOT EXISTS research19_profiles (
           mint TEXT PRIMARY KEY, source TEXT NOT NULL, description TEXT NOT NULL,
           links_json TEXT NOT NULL, first_metadata_utc TEXT NOT NULL)''')
        db.execute('''CREATE TABLE IF NOT EXISTS research19_attempts (
           mint TEXT PRIMARY KEY, last_attempt_utc TEXT NOT NULL,
           last_status TEXT NOT NULL)''')
        db.execute('''CREATE TABLE IF NOT EXISTS research19_theses (
           mint TEXT NOT NULL, bucket_utc TEXT NOT NULL,
           scored_utc TEXT NOT NULL, pair TEXT NOT NULL, stance TEXT NOT NULL,
           score INTEGER NOT NULL, content_json TEXT NOT NULL,
           PRIMARY KEY(mint,bucket_utc))''')
        db.execute('CREATE INDEX IF NOT EXISTS research19_thesis_rank ON research19_theses(stance,score DESC)')


def get_profile(path,mint):
    with db_connect(path) as db:
        row=db.execute('SELECT source,description,links_json FROM research19_profiles WHERE mint=?',(mint,)).fetchone()
        count=db.execute('SELECT COUNT(*) FROM observations WHERE mint=?',(mint,)).fetchone()[0]
    if not row: return {'historic_samples':count}
    try: links=json.loads(row[2])
    except (TypeError, ValueError): links=[]
    return {'source':row[0],'description':row[1],'links':links,'historic_samples':count}


def pick_targets(path, now=None, limit=40):
    """Age-aware, rotating scan priority; old cohort never disappears permanently.

    Prioritizes 1h/24h follow-ups but rotates long-lived tokens based on last
    *attempt* so missing quotes do not crowd the universe forever.
    """
    now=instant(now)
    with db_connect(path) as db:
        rows=db.execute('''SELECT t.mint,t.first_seen_utc,MIN(o.seen_utc),MAX(o.seen_utc),
              a.last_attempt_utc FROM tokens t
              LEFT JOIN observations o ON o.mint=t.mint
              LEFT JOIN research19_attempts a ON a.mint=t.mint
              GROUP BY t.mint,t.first_seen_utc,a.last_attempt_utc''').fetchall()
    ranked=[]
    for mint,first_seen,first_quote,last_quote,last_try in rows:
        anchor=parse_time(first_quote or first_seen)
        age_h=(now-anchor).total_seconds()/3600
        if age_h < -1: continue
        since_try=(now-parse_time(last_try)).total_seconds()/60 if last_try else 1e8
        # At most once per 10 minutes even if caller runs scan-once repeatedly.
        if since_try < 10: continue
        if first_quote and 23.5<=age_h<=27: prio=0
        elif first_quote and 0.8<=age_h<=2: prio=1
        elif age_h<2: prio=2
        elif first_quote and 160<=age_h<=190: prio=3
        elif first_quote: prio=4
        else: prio=5
        # Old tokens still rotate in if too many high-interest new listings.
        ranked.append((prio,-since_try,first_seen,mint))
    ranked.sort()
    # Reserve sample budget for never-priced cohorts; high-volume priced tokens
    # must not hide failed/delisted launches and inflate survivorship bias.
    priced, unpriced = [], []
    first_quotes = {r[0]:bool(r[2]) for r in rows}
    for item in ranked:
        (priced if first_quotes[item[3]] else unpriced).append(item)
    reserved_unpriced = min(8, len(unpriced), limit)
    chosen = priced[:max(0,limit-reserved_unpriced)] + unpriced[:reserved_unpriced]
    if len(chosen)<limit:
        chosen.extend(priced[len(chosen)-reserved_unpriced:][:limit-len(chosen)])
    if len(chosen)<limit:
        chosen.extend(unpriced[reserved_unpriced:reserved_unpriced+(limit-len(chosen))])
    chosen.sort()
    return [r[3] for r in chosen[:limit]]


def record_attempts(path, statuses):
    stamp=iso()
    with db_connect(path) as db:
        for mint,status in statuses.items():
            db.execute('''INSERT INTO research19_attempts(mint,last_attempt_utc,last_status)
                          VALUES(?,?,?) ON CONFLICT(mint) DO UPDATE SET
                          last_attempt_utc=excluded.last_attempt_utc,last_status=excluded.last_status''',
                       (mint,stamp,status[:40]))


def record_thesis(path,mint,evidence,now):
    """Anchor every thesis to the exact quote already persisted in this bucket."""
    from .historical import from_saved
    bucket=now.replace(minute=(now.minute//10)*10,second=0,microsecond=0)
    with db_connect(path) as db:
        old=db.execute('SELECT content_json FROM research19_theses WHERE mint=? AND bucket_utc=?',(mint,iso(bucket))).fetchone()
        if old:return json.loads(old[0])
        row=db.execute('SELECT id,seen_utc,price_usd,liquidity_usd,pair,dex,analysis_json FROM observations WHERE mint=? AND bucket_utc=?',(mint,iso(bucket))).fetchone()
        if not row:raise ValueError('A thesis requires an actual saved observation')
        count=db.execute('SELECT count(*) FROM observations WHERE mint=? AND seen_utc<=?',(mint,row[1])).fetchone()[0]
        profile=db.execute('SELECT source,description,links_json FROM research19_profiles WHERE mint=? AND first_metadata_utc<=?',(mint,row[1])).fetchone()
    saved=from_saved(mint,row[1],row[2],row[3],row[4],row[5],json.loads(row[6]))
    if saved is None:raise ValueError('Saved snapshot does not contain sufficient finite evidence')
    p={'historic_samples':count}
    if profile:p.update(source=profile[0],description=profile[1],links=json.loads(profile[2]))
    thesis=assess(saved,p)
    thesis.update(observation_id=row[0],baseline_price_usd=row[2],evidence_observed_utc=row[1],pair=row[4],mint=mint,
                  derivation='persisted_live_snapshot' if abs((parse_time(row[1])-now).total_seconds())<1 else 'reconstructed_only_from_original_saved_snapshot')
    with db_connect(path) as db:
        db.execute('INSERT OR IGNORE INTO research19_theses(mint,bucket_utc,scored_utc,pair,stance,score,content_json) VALUES(?,?,?,?,?,?,?)',
                   (mint,iso(bucket),iso(now),row[4],thesis['research_stance'],thesis['score'],json.dumps(thesis,separators=(',',':'),ensure_ascii=False)))
    return thesis


def latest_theses(path,limit=100):
    with db_connect(path) as db:
        exists=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='research19_theses'").fetchone()
        if not exists: return []
        rows=db.execute('''SELECT t.mint,t.scored_utc,t.stance,t.score,t.content_json
            FROM research19_theses t JOIN
            (SELECT mint,MAX(bucket_utc) AS last_bucket FROM research19_theses GROUP BY mint) r
            ON t.mint=r.mint AND t.bucket_utc=r.last_bucket
            ORDER BY t.score DESC,t.scored_utc DESC LIMIT ?''',(limit,)).fetchall()
    return [{'mint':r[0],'scored_utc':r[1],'stance':r[2],'score':r[3],
             'detail':json.loads(r[4])} for r in rows]


async def _database_work(function, *args, **kwargs):
    """Keep SQLite waits off the API loop without releasing a writing lease early.

    Cancelling to_thread alone does not stop its worker. A collector cancellation
    waits for the bounded SQLite operation to finish before releasing ownership.
    Repeated cancellation cannot let a second collector overlap a pending write.
    """
    task=asyncio.create_task(asyncio.to_thread(function,*args,**kwargs))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        while not task.done():
            try:await asyncio.shield(task)
            except asyncio.CancelledError:continue
            except Exception:break
        # Retrieve any worker exception without replacing the requested cancellation.
        if task.done() and not task.cancelled():task.exception()
        raise


def _prepare_scan(study,now):
    meta=study.metadata()
    if not meta:raise RuntimeError('Study not initialized; original study must be preserved')
    if now>=parse_time(meta['end_utc']):raise StoppedResearch('Research window already ended')
    if now<parse_time(meta['start_utc']):raise RuntimeError('Study start date is in future')
    ensure_tables(study.path)


def _admit_and_select(study,profiles,now):
    discovered=0
    for mint,p in profiles.items():
        # Admission is append-only; preserve the original experiment clock.
        if study.add_token(mint,source=p['source'],profile=True,now=now):discovered+=1
        with db_connect(study.path) as db:
            if db.execute('SELECT 1 FROM tokens WHERE mint=?',(mint,)).fetchone():
                db.execute("""INSERT OR IGNORE INTO research19_profiles
                    (mint,source,description,links_json,first_metadata_utc) VALUES(?,?,?,?,?)""",
                    (mint,p['source'],p['description'],json.dumps(p['links']),iso(now)))
    return discovered,pick_targets(study.path,now=now,limit=40),len(study.tokens())


def _save_scan(study,targets,quotes,errors,discovery_errors,discovered,catalog_total):
    statuses={}
    stats={'candidates':len(targets),'new_candidates':discovered,
           'catalog_total':catalog_total,'inserted':0,'duplicate':0,
           'missing':0,'thesis_high_interest':0,'thesis_building':0,
           'source_errors':dict(Counter(errors.values())),'discovery_errors':discovery_errors,
           'request_policy':'bounded retries; max2 fallback mints; do not interpret this as exact call accounting'}
    for mint in targets:
        if mint not in quotes:
            stats['missing']+=1
            statuses[mint]=errors.get(mint,'NO_VALID_PAIR')
            continue
        e=quotes[mint]
        try:
            stamp=instant()
            added=study.insert(e,now=stamp)
            stance=record_thesis(study.path,mint,e,stamp)
            stats['inserted' if added else 'duplicate']+=1
            if stance['research_stance']=='HIGH_INTEREST':stats['thesis_high_interest']+=1
            elif stance['research_stance']=='BUILDING_THESIS':stats['thesis_building']+=1
            statuses[mint]='QUOTE_OK'
        except (ValueError,RuntimeError,sqlite3.Error) as exc:
            if isinstance(exc,sqlite3.Error):raise
            stats['missing']+=1
            statuses[mint]=type(exc).__name__
    record_attempts(study.path,statuses)
    if stats['source_errors']:
        study.log('RESEARCH19_FEED','Quote failures: '+json.dumps(stats['source_errors'],sort_keys=True))
    if stats['discovery_errors']:
        study.log('RESEARCH19_DISC','Profile feed problems: '+json.dumps(stats['discovery_errors'],sort_keys=True))
    study.log('SCAN_OK',f"Resilient research: {stats['inserted']} added, {stats['duplicate']} duplicates, {stats['missing']} unavailable")
    return stats


async def _scan_once_owned(study:Study,now=None):
    now=instant(now)
    await _database_work(_prepare_scan,study,now)
    async with client_factory() as client:
        profiles,discovery_errors=await discover(client,maximum=60)
        discovered,targets,catalog_total=await _database_work(_admit_and_select,study,profiles,now)
        blocked=next((v for v in discovery_errors.values() if v in ('RATE_LIMIT','ACCESS_REJECTED')),None)
        if blocked:quotes,errors={},{m:blocked for m in targets}
        else:quotes,errors=await quote_batches(client,targets)
    return await _database_work(_save_scan,study,targets,quotes,errors,discovery_errors,discovered,catalog_total)


def _verify_owner(path,owner):
    with db_connect(path) as db:
        row=db.execute("SELECT value FROM research19_runtime WHERE key='checkpoint'").fetchone()
    if not row or json.loads(row[0]).get('owner')!=owner:raise RuntimeError('Research collector ownership does not match')


async def scan_once(study:Study,now=None,*,owner=None):
    from research30.cli import _single_run_lock
    if owner is None:
        with _single_run_lock(study.path):return await _scan_once_owned(study,now)
    await _database_work(_verify_owner,study.path,owner)
    return await _scan_once_owned(study,now)
