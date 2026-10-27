"""Derive *research labels* from actual past observations; never invent prices.

Old Research30 stored six rule-based feature snapshots in JSON, even though its
immutable execution decision is HOLD. This module replays only information
available at each observation time to populate a distinct thesis ledger.
"""
from __future__ import annotations
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
import sqlite3
import time
from pathlib import Path
from research.market_data import Evidence, SOLANA_ADDRESS
from research30.core import iso,parse_time
from .service import ensure_tables,db_connect
from .thesis import assess


def safe_decimal(x):
    if x is None or isinstance(x,bool): return None
    try:
        v=Decimal(str(x))
        return v if v.is_finite() else None
    except (ValueError,TypeError,InvalidOperation): return None


def from_saved(mint, seen, price, liquidity, pair, dex, analysis):
    if not isinstance(analysis,dict): return None
    agents=analysis.get('agents')
    if not isinstance(agents,list): return None
    views={x.get('name'):x.get('evidence') or {} for x in agents if isinstance(x,dict)}
    alpha, charlie, echo, delta=(views.get(k,{}) for k in ('Alpha','Charlie','Echo','Delta'))
    if not all(isinstance(x,dict) for x in (alpha,charlie,echo,delta)):return None
    raw_price=safe_decimal(price)
    raw_liq=safe_decimal(liquidity)
    if raw_price is None or raw_price<=0 or raw_liq is None or raw_liq<0:return None
    return Evidence(mint=mint,pair=pair,dex=dex,observed_at=seen,
        source_url='SAVED_RESEARCH30_OBSERVATION',price_usd=raw_price,
        liquidity_usd=raw_liq,volume_h24_usd=safe_decimal(echo.get('volume_h24_usd')),
        volume_h1_usd=safe_decimal(alpha.get('volume_h1_usd')),
        change_h1_pct=safe_decimal(alpha.get('change_h1_pct')),
        change_h24_pct=safe_decimal(charlie.get('change_h24_pct')),
        buys_h1=alpha.get('buys_h1') if isinstance(alpha.get('buys_h1'),int) else None,
        sells_h1=alpha.get('sells_h1') if isinstance(alpha.get('sells_h1'),int) else None,
        pair_created_ms=delta.get('pair_created_ms') if isinstance(delta.get('pair_created_ms'),int) else None)


@contextmanager
def _replay_db(path,deadline=None):
    """An absent/deleted source is never recreated by replay."""
    wait=.25 if deadline is None else max(0,min(.25,deadline-time.monotonic()))
    db=sqlite3.connect(Path(path).resolve().as_uri()+'?mode=rw',uri=True,timeout=wait)
    try:
        db.execute('PRAGMA busy_timeout='+str(int(wait*1000)))
        with db:yield db
    finally:db.close()


def replay_saved_evidence(path,limit=100000,*,batch_size=256,max_seconds=10):
    """Resume append-ID replay without rewriting any source row or old thesis.

    The caller owns the study's shared collector lease. Each bounded transaction
    commits its processed-ID ledger, derived labels and cursor together. Invalid
    and already-classified rows advance the cursor, so they cannot starve tails.
    IDs, not timestamps, select work: later backdated imports are still visited.
    Causal sample counts include only prior processed valid snapshots whose
    evidence timestamp is at or before the current observation.

    `limit` is a per-call row budget. The time budget bounds batch work, not a
    guarantee that every size of journal completes in one call. Call again when
    complete=False; remaining counts rows in this call's fixed source-ID window.
    New rows beyond source_high_water_id are deliberately left for the next call.
    SQLite statements receive a deadline progress handler and a 250ms busy bound.
    """
    if isinstance(limit,bool) or not isinstance(limit,int) or not 1<=limit<=1000000:
        raise ValueError('Replay limit must be an integer from 1 to 1000000')
    if isinstance(batch_size,bool) or not isinstance(batch_size,int) or not 1<=batch_size<=1000:
        raise ValueError('Replay batch_size must be an integer from 1 to 1000')
    if isinstance(max_seconds,bool) or not isinstance(max_seconds,(int,float)) or not 0<max_seconds<=60:
        raise ValueError('Replay max_seconds must be finite and between 0 and 60')
    began=time.monotonic();deadline=began+max_seconds
    with _replay_db(path,deadline) as db:
        # Validate before adding replay tables, and do not inherit the service
        # helper's20second busy wait on an externally locked journal.
        names={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {'study','tokens','observations','events'}<=names:
            raise ValueError('Replay requires the existing Research30 journal; original source was not initialized or reset.')
        window=db.execute('SELECT start_utc,end_utc FROM study WHERE id=1').fetchone()
        if not window:raise ValueError('Replay requires the existing initialized study; no countdown was created.')
        window_start,window_end=(parse_time(value).timestamp() for value in window)
        replay_asof=datetime.now(timezone.utc).timestamp()
        db.set_progress_handler(lambda:int(time.monotonic()>=deadline),1000)
        db.executescript('''
        CREATE TABLE IF NOT EXISTS research19_theses(
          mint TEXT NOT NULL,bucket_utc TEXT NOT NULL,scored_utc TEXT NOT NULL,
          pair TEXT NOT NULL,stance TEXT NOT NULL,score INTEGER NOT NULL,
          content_json TEXT NOT NULL,PRIMARY KEY(mint,bucket_utc));
        CREATE TABLE IF NOT EXISTS research19_replay_seen(
          observation_id INTEGER PRIMARY KEY,mint TEXT NOT NULL,
          seen_epoch REAL,valid INTEGER NOT NULL,status TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS research19_replay_history
          ON research19_replay_seen(mint,valid,seen_epoch,observation_id);
        CREATE TABLE IF NOT EXISTS research19_replay_checkpoint(
          id INTEGER PRIMARY KEY CHECK(id=1),cursor_id INTEGER NOT NULL,
          processed_total INTEGER NOT NULL,added_total INTEGER NOT NULL,
          skipped_total INTEGER NOT NULL,updated_utc TEXT NOT NULL);
        ''')
        source_end=db.execute('SELECT max(id) FROM observations').fetchone()[0] or 0
        checkpoint=db.execute('SELECT cursor_id FROM research19_replay_checkpoint WHERE id=1').fetchone()
        cursor=checkpoint[0] if checkpoint else 0
        if cursor>source_end:
            raise ValueError('Replay source IDs decreased; restore a matching journal/checkpoint backup. Original study was not reset.')
    processed=added=skipped=already=invalid=batches=0
    timed_out=False
    while processed<limit and cursor<source_end:
        if time.monotonic()>=deadline:timed_out=True;break
        local_processed=local_added=local_skipped=local_already=local_invalid=0
        local_cursor=cursor
        try:
            with _replay_db(path,deadline) as db:
                db.set_progress_handler(lambda:int(time.monotonic()>=deadline),1000)
                db.execute('BEGIN IMMEDIATE')
                current=db.execute('SELECT cursor_id FROM research19_replay_checkpoint WHERE id=1').fetchone()
                local_cursor=current[0] if current else 0
                rows=db.execute('''SELECT id,mint,seen_utc,bucket_utc,price_usd,
                    liquidity_usd,pair,dex,analysis_json FROM observations
                    WHERE id>? AND id<=? ORDER BY id LIMIT ?''',
                    (local_cursor,source_end,min(batch_size,limit-processed))).fetchall()
                for identifier,mint,seen,bucket,price,liq,pair,dex,raw in rows:
                    if time.monotonic()>=deadline:timed_out=True;break
                    evidence=None;epoch=None;existing=None
                    try:
                        epoch=parse_time(seen).timestamp()
                        if not window_start<=epoch<window_end or epoch>replay_asof+90:
                            raise ValueError('Original observation timestamp is outside observed study history')
                        if not SOLANA_ADDRESS.fullmatch(mint) or not SOLANA_ADDRESS.fullmatch(pair):
                            raise ValueError('Invalid original public address')
                        evidence=from_saved(mint,seen,price,liq,pair,dex,json.loads(raw))
                    except (ValueError,TypeError,KeyError,OverflowError):pass
                    valid=evidence is not None
                    db.execute('INSERT OR IGNORE INTO research19_replay_seen VALUES(?,?,?,?,?)',
                        (identifier,mint,epoch,int(valid),'VALID_SAVED_SNAPSHOT' if valid else 'INVALID_SAVED_SNAPSHOT'))
                    if valid:
                        samples=db.execute('''SELECT count(*) FROM research19_replay_seen
                            WHERE mint=? AND valid=1 AND seen_epoch<=? AND observation_id<=?''',
                            (mint,epoch,identifier)).fetchone()[0]
                        existing=db.execute('SELECT 1 FROM research19_theses WHERE mint=? AND bucket_utc=?',(mint,bucket)).fetchone()
                        if existing:local_already+=1
                        else:
                            stance=assess(evidence,{'historic_samples':samples})
                            stance.update(derivation='reconstructed_only_from_original_saved_snapshot',retrospective=True,
                                reconstructed_at_utc=iso(),observation_id=identifier,baseline_price_usd=price,
                                evidence_observed_utc=seen,pair=pair,mint=mint)
                            row=db.execute('''INSERT OR IGNORE INTO research19_theses(
                                mint,bucket_utc,scored_utc,pair,stance,score,content_json)
                                VALUES(?,?,?,?,?,?,?)''',(mint,bucket,seen,pair,stance['research_stance'],
                                stance['score'],json.dumps(stance,separators=(',',':'),allow_nan=False)))
                            local_added+=row.rowcount
                    else:local_invalid+=1
                    local_processed+=1;local_skipped+=int(not valid or existing is not None)
                    local_cursor=identifier
                # Commit complete processed rows even when the deadline ended
                # between rows. Never advance past an uncommitted observation.
                db.set_progress_handler(None,0)
                if local_processed:
                    db.execute('''INSERT INTO research19_replay_checkpoint VALUES(1,?,?,?,?,?)
                        ON CONFLICT(id) DO UPDATE SET cursor_id=excluded.cursor_id,
                        processed_total=processed_total+excluded.processed_total,
                        added_total=added_total+excluded.added_total,
                        skipped_total=skipped_total+excluded.skipped_total,
                        updated_utc=excluded.updated_utc''',
                        (local_cursor,local_processed,local_added,local_skipped,iso()))
            cursor=local_cursor
            processed+=local_processed;added+=local_added;skipped+=local_skipped
            already+=local_already;invalid+=local_invalid;batches+=1
            if not rows or not local_processed:break
        except sqlite3.OperationalError as exc:
            if time.monotonic()>=deadline and 'interrupt' in str(exc).lower():
                timed_out=True;break
            raise
    with _replay_db(path) as db:
        checkpoint=db.execute('SELECT cursor_id FROM research19_replay_checkpoint WHERE id=1').fetchone()
        cursor=checkpoint[0] if checkpoint else 0
        remaining=db.execute('SELECT count(*) FROM observations WHERE id>? AND id<=?',(cursor,source_end)).fetchone()[0]
        deferred=db.execute('SELECT count(*) FROM observations WHERE id>?',(source_end,)).fetchone()[0]
    return {'added':added,'skipped':skipped,'processed':processed,'already_classified':already,
        'invalid_snapshots':invalid,'cursor':cursor,'source_high_water_id':source_end,
        'remaining':remaining+deferred,'complete':remaining+deferred==0,'batches':batches,
        'deadline_reached':timed_out,'row_budget_reached':processed>=limit and bool(remaining),
        'original_observations_unchanged':True,'reconstruction_is_prospective':False}
