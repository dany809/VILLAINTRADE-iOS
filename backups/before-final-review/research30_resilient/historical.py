"""Derive *research labels* from actual past observations; never invent prices.

Old Research30 stored six rule-based feature snapshots in JSON, even though its
immutable execution decision is HOLD. This module replays only information
available at each observation time to populate a distinct thesis ledger.
"""
from __future__ import annotations
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
import sqlite3
from research.market_data import Evidence
from research30.core import iso,parse_time
from .service import ensure_tables,db_connect
from .thesis import assess


def safe_decimal(x):
    if x is None: return None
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
    if raw_price is None or raw_price<=0 or raw_liq is None:return None
    return Evidence(mint=mint,pair=pair,dex=dex,observed_at=seen,
        source_url='SAVED_RESEARCH30_OBSERVATION',price_usd=raw_price,
        liquidity_usd=raw_liq,volume_h24_usd=safe_decimal(echo.get('volume_h24_usd')),
        volume_h1_usd=safe_decimal(alpha.get('volume_h1_usd')),
        change_h1_pct=safe_decimal(alpha.get('change_h1_pct')),
        change_h24_pct=safe_decimal(charlie.get('change_h24_pct')),
        buys_h1=alpha.get('buys_h1') if isinstance(alpha.get('buys_h1'),int) else None,
        sells_h1=alpha.get('sells_h1') if isinstance(alpha.get('sells_h1'),int) else None,
        pair_created_ms=delta.get('pair_created_ms') if isinstance(delta.get('pair_created_ms'),int) else None)


def replay_saved_evidence(path,limit=100000):
    """Re-score immutable historical evidence with no later features or data."""
    ensure_tables(path)
    with db_connect(path) as db:
        existing=db.execute('SELECT COUNT(*) FROM research19_theses').fetchone()[0]
        source=list(db.execute('''SELECT mint,seen_utc,bucket_utc,price_usd,liquidity_usd,
            pair,dex,analysis_json FROM observations ORDER BY seen_utc,id LIMIT ?''',(limit,)))
    counters=Counter()
    added=0; skipped=0
    # Execute in a single transaction to keep historical replay consistent.
    with db_connect(path) as db:
        for mint,seen,bucket,price,liq,pair,dex,raw in source:
            try:
                record=json.loads(raw)
                e=from_saved(mint,seen,price,liq,pair,dex,record)
                if e is None: skipped+=1;continue
                counters[mint]+=1
                stance=assess(e,{'historic_samples':counters[mint]})
                stance['derivation']='reconstructed_only_from_original_saved_snapshot'
                row=db.execute('''INSERT OR IGNORE INTO research19_theses(
                   mint,bucket_utc,scored_utc,pair,stance,score,content_json)
                   VALUES(?,?,?,?,?,?,?)''',
                   (mint,bucket,seen,pair,stance['research_stance'],stance['score'],
                    json.dumps(stance,separators=(',',':'))))
                added+=row.rowcount
            except (ValueError,TypeError,KeyError):skipped+=1
    return {'added':added,'skipped':skipped,'original_observations_unchanged':True}
