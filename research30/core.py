"""Read-only Solana research journal. No order creation, keys, or wallet access.

Market observations are unverified. Pair-consistent follow-ups are *sampled
quotes*, never trade executions or model-generated returns.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from contextlib import contextmanager
import math
from pathlib import Path
import sqlite3

from research.agents import evaluate
from research.market_data import Evidence, SOLANA_ADDRESS

UTC = timezone.utc
STUDY_DAYS = 30
MAX_CANDIDATES = 480       # bounded append-only study universe, NOT 480 per scan
MAX_NEW_PER_UTC_DAY = 8    # prospective admission only; existing cohort unchanged
MAX_SCAN_CANDIDATES = 40  # bounded public HTTP calls per 15-minute pass


def instant(t: datetime | None = None) -> datetime:
    t = t or datetime.now(UTC)
    if t.tzinfo is None:
        raise ValueError('UTC-aware timestamp required')
    return t.astimezone(UTC)


def iso(t: datetime | None = None) -> str:
    return instant(t).isoformat(timespec='seconds')


def parse_time(x: str) -> datetime:
    return instant(datetime.fromisoformat(x))


class Study:
    def __init__(self, filename: str | Path):
        self.path = Path(filename).expanduser().resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @contextmanager
    def _db(self):
        """Commit or roll back, AND close the handle (required on Windows).

        sqlite3.Connection.__exit__ only commits/rolls back; it does NOT close.
        Every Research30 access uses `with self._db() as db`, so this
        replacement fixes all journal reads and writes without changing SQL.
        """
        conn = sqlite3.connect(str(self.path), timeout=15)
        try:
            conn.execute('PRAGMA busy_timeout=15000')
            with conn:
                yield conn
        finally:
            conn.close()

    def _initialize(self):
        # No schema migration necessary: this is byte-compatible with the Stage 18 DB.
        with self._db() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute("""CREATE TABLE IF NOT EXISTS study (
                id INTEGER PRIMARY KEY CHECK(id=1), start_utc TEXT NOT NULL,
                end_utc TEXT NOT NULL, mode TEXT NOT NULL CHECK(mode='READ_ONLY'))""")
            db.execute("""CREATE TABLE IF NOT EXISTS tokens (
                mint TEXT PRIMARY KEY, first_seen_utc TEXT NOT NULL,
                discovery_source TEXT NOT NULL, is_profile_listing INTEGER NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS observations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                mint TEXT NOT NULL, seen_utc TEXT NOT NULL, bucket_utc TEXT NOT NULL,
                price_usd REAL NOT NULL CHECK(price_usd>0),
                liquidity_usd REAL NOT NULL CHECK(liquidity_usd>=0),
                pair TEXT NOT NULL, dex TEXT NOT NULL,
                decision TEXT NOT NULL CHECK(decision='HOLD'),
                analysis_json TEXT NOT NULL,
                UNIQUE(mint, bucket_utc))""")
            db.execute("""CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT, seen_utc TEXT NOT NULL,
                status TEXT NOT NULL, detail TEXT NOT NULL)""")
            db.execute('CREATE INDEX IF NOT EXISTS obs_mint_time ON observations(mint,seen_utc)')

    def start(self, now: datetime | None = None):
        now = instant(now)
        with self._db() as db:
            db.execute("INSERT OR IGNORE INTO study(id,start_utc,end_utc,mode) VALUES(1,?,?, 'READ_ONLY')",
                       (iso(now), iso(now + timedelta(days=STUDY_DAYS))))
        return self.metadata()

    def metadata(self):
        with self._db() as db:
            row = db.execute('SELECT start_utc,end_utc,mode FROM study WHERE id=1').fetchone()
        return {'start_utc': row[0], 'end_utc': row[1], 'mode': row[2]} if row else None

    def log(self, status: str, detail: str, now: datetime | None = None):
        with self._db() as db:
            db.execute('INSERT INTO events(seen_utc,status,detail) VALUES (?,?,?)',
                       (iso(now), status[:30], detail[:180]))

    def add_token(self, mint: str, *, source='manual', profile=False, now: datetime | None = None):
        if not SOLANA_ADDRESS.fullmatch(mint):
            raise ValueError('Invalid public Solana mint address')
        metadata = self.metadata()
        if not metadata:
            raise RuntimeError('Start the study before adding candidates')
        now = instant(now)
        # New cohorts without enough time for their 24h endpoint distort coverage.
        # Existing candidates continue to be sampled until the study ends.
        if now >= parse_time(metadata['end_utc']) - timedelta(hours=27):
            return False
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT 1 FROM tokens WHERE mint=?', (mint,)).fetchone():
                return False
            if db.execute('SELECT COUNT(*) FROM tokens').fetchone()[0] >= MAX_CANDIDATES:
                return False
            if profile:
                day = now.date().isoformat()
                count = db.execute("""SELECT COUNT(*) FROM tokens
                     WHERE is_profile_listing=1 AND substr(first_seen_utc,1,10)=?""", (day,)).fetchone()[0]
                if count >= MAX_NEW_PER_UTC_DAY:
                    return False
            db.execute('INSERT INTO tokens VALUES (?,?,?,?)',
                       (mint, iso(now), source[:40], int(bool(profile))))
            return True

    def tokens(self):
        with self._db() as db:
            return [r[0] for r in db.execute('SELECT mint FROM tokens ORDER BY first_seen_utc,mint')]

    def scan_targets(self, now: datetime | None = None, limit=MAX_SCAN_CANDIDATES):
        """Bound scanning costs while prioritizing future 1h/24h follow-ups.

        Unpriced candidates expire from scanning after 27h, but REMAIN in the
        denominator. Priced candidates expire at 27h after their first quote.
        No retroactive rewriting/selection of earliest sample occurs.
        """
        if not 1 <= limit <= MAX_SCAN_CANDIDATES:
            raise ValueError('Invalid scan bound')
        now = instant(now)
        with self._db() as db:
            rows = db.execute("""SELECT t.mint,t.first_seen_utc,MIN(o.seen_utc)
                FROM tokens t LEFT JOIN observations o ON t.mint=o.mint
                GROUP BY t.mint,t.first_seen_utc ORDER BY t.first_seen_utc,t.mint""").fetchall()
        chosen = []
        for mint, first_seen, first_quote in rows:
            anchor = parse_time(first_quote or first_seen)
            age = (now-anchor).total_seconds()/3600
            if age < -0.1 or age > 27:
                continue
            if first_quote is None:
                # Maintain limited retries for unpriced/possibly delisted tokens.
                priority = 2 if age < 2 else 5
            elif 23.7 <= age <= 27:
                priority = 0    # 24-hour follow-up window
            elif 0.85 <= age <= 1.75:
                priority = 1    # 1-hour follow-up window
            elif age < 1:
                priority = 3
            else:
                priority = 4    # sparse monitoring between horizons
            # Recency preference within each priority, without excluding old cohort.
            chosen.append((priority, first_seen, mint))
        chosen.sort()
        return [mint for _, _, mint in chosen[:limit]]

    def insert(self, evidence: Evidence, *, now: datetime | None = None):
        now = instant(now)
        m = self.metadata()
        if m is None:
            raise RuntimeError('Study not initialized')
        if now < parse_time(m['start_utc']) - timedelta(minutes=5) or now >= parse_time(m['end_utc']):
            raise RuntimeError('Observation outside active research window')
        observed = parse_time(evidence.observed_at)
        if abs((now - observed).total_seconds()) > 90:
            raise ValueError('Stale provider observation')
        if evidence.mint not in self.tokens():
            raise ValueError('Token not part of the study')
        price, liq = float(evidence.price_usd), float(evidence.liquidity_usd)
        if not math.isfinite(price) or price <= 0 or not math.isfinite(liq) or liq < 0:
            raise ValueError('Missing or invalid price / liquidity')
        if not isinstance(evidence.pair, str) or not SOLANA_ADDRESS.fullmatch(evidence.pair):
            raise ValueError('Invalid public pool address')
        report = evaluate(evidence, now=now)
        if report['decision'] != 'HOLD' or report['execution_allowed'] is not False or len(report['agents']) != 6:
            raise ValueError('Invalid research-only report')
        bucket = now.replace(minute=(now.minute//10)*10, second=0, microsecond=0)
        with self._db() as db:
            # Keep every original quote, including possible pair changes. Outcomes
            # compare *only* quotes against the token's original pool.
            baseline = db.execute('SELECT pair FROM observations WHERE mint=? ORDER BY seen_utc,id LIMIT 1',
                                  (evidence.mint,)).fetchone()
            cur = db.execute("""INSERT OR IGNORE INTO observations
                (mint,seen_utc,bucket_utc,price_usd,liquidity_usd,pair,dex,decision,analysis_json)
                VALUES(?,?,?,?,?,?,?,'HOLD',?)""",
                (evidence.mint, iso(now), iso(bucket), price, liq, evidence.pair,
                 evidence.dex, json.dumps(report, separators=(',', ':'))))
            if cur.rowcount and baseline and baseline[0] != evidence.pair:
                db.execute('INSERT INTO events(seen_utc,status,detail) VALUES (?,?,?)',
                           (iso(now), 'PAIR_CHANGED', evidence.mint + ': pool differs from baseline'))
            return bool(cur.rowcount)

    def observations(self, limit=5000):
        if not 1 <= limit <= 200000:
            raise ValueError('Invalid read limit')
        with self._db() as db:
            rows = db.execute("""SELECT mint,seen_utc,price_usd,liquidity_usd,pair,dex,analysis_json
              FROM observations ORDER BY seen_utc,id LIMIT ?""", (limit,)).fetchall()
        return [{'mint':r[0], 'observed_utc':r[1], 'price_usd':r[2],
                 'liquidity_usd':r[3], 'pair':r[4], 'dex':r[5],
                 'analysis':json.loads(r[6])} for r in rows]

    def price_points(self):
        with self._db() as db:
            rows = db.execute('SELECT mint,seen_utc,price_usd,pair FROM observations ORDER BY mint,seen_utc,id').fetchall()
        return [{'mint':r[0], 'observed_utc':r[1], 'price_usd':r[2], 'pair':r[3]} for r in rows]

    def latest_observations(self):
        with self._db() as db:
            rows = db.execute("""SELECT mint,seen_utc,price_usd,liquidity_usd,pair,dex,analysis_json
                FROM observations WHERE id IN
                (SELECT MAX(id) FROM observations GROUP BY mint)
                ORDER BY seen_utc DESC LIMIT 40""").fetchall()
        return [{'mint':r[0], 'observed_utc':r[1], 'price_usd':r[2],
                 'liquidity_usd':r[3], 'pair':r[4], 'dex':r[5],
                 'analysis':json.loads(r[6])} for r in rows]

    def outcomes(self, horizon_hours: int, now: datetime | None = None):
        if horizon_hours not in (1, 24):
            raise ValueError('Only 1h / 24h observational windows supported')
        as_of_explicit = now is not None
        now = instant(now)
        grouped = {}
        for row in self.price_points():
            grouped.setdefault(row['mint'], []).append(row)
        with self._db() as db:
            catalog = db.execute('SELECT mint,first_seen_utc FROM tokens ORDER BY first_seen_utc,mint').fetchall()
        result = []
        for mint, first_seen in catalog:
            bars = [r for r in grouped.get(mint, [])
                    if not as_of_explicit or parse_time(r["observed_utc"]) <= now]
            if not bars:
                result.append({'mint':mint, 'baseline_utc':None, 'baseline_price_usd':None,
                               'baseline_pair':None, 'outcome_utc':None,
                               'horizon_hours':horizon_hours, 'observed_price_change_pct':None,
                               'status':'never_priced'})
                continue
            first = bars[0]
            start = parse_time(first['observed_utc'])
            goal = start + timedelta(hours=horizon_hours)
            end = goal + timedelta(minutes=45 if horizon_hours == 1 else 180)
            window = [r for r in bars[1:] if goal <= parse_time(r['observed_utc']) <= end
                      and (not as_of_explicit or parse_time(r['observed_utc']) <= now)]
            eligible = next((r for r in window if r['pair'] == first['pair']), None)
            status = ('observed' if eligible else 'pending' if now <= end
                      else 'pair_changed' if window else 'missing_after_deadline')
            result.append({'mint':mint, 'baseline_utc':first['observed_utc'],
                           'baseline_price_usd':first['price_usd'], 'baseline_pair':first['pair'],
                           'outcome_utc':eligible['observed_utc'] if eligible else None,
                           'horizon_hours':horizon_hours, 'status':status,
                           'observed_price_change_pct':
                               round(100 * (eligible['price_usd'] / first['price_usd'] - 1), 5)
                               if eligible else None})
        return result

    def summary(self, now: datetime | None = None):
        now = instant(now)
        m = self.metadata()
        with self._db() as db:
            total_observations = db.execute('SELECT COUNT(*) FROM observations').fetchone()[0]
            event_count = db.execute('SELECT COUNT(*) FROM events').fetchone()[0]
            failed = db.execute("SELECT COUNT(*) FROM events WHERE status LIKE 'FETCH_%' OR status LIKE 'DISCOVERY_%'").fetchone()[0]
            population = db.execute('SELECT COUNT(*) FROM tokens').fetchone()[0]
            priced = db.execute('SELECT COUNT(DISTINCT mint) FROM observations').fetchone()[0]
            error_types = {r[0]:r[1] for r in db.execute("""SELECT status,COUNT(*) FROM events
                WHERE status LIKE 'FETCH_%' OR status LIKE 'DISCOVERY_%' GROUP BY status ORDER BY status""")}
            last_quote = db.execute('SELECT MAX(seen_utc) FROM observations').fetchone()[0]
            last_scan = db.execute("SELECT MAX(seen_utc) FROM events WHERE status='SCAN_OK'").fetchone()[0]
            switches = db.execute("SELECT COUNT(*) FROM events WHERE status='PAIR_CHANGED'").fetchone()[0]
        horizons = {}
        for h in (1, 24):
            outcome = self.outcomes(h, now=now)
            counts = {k:sum(r['status'] == k for r in outcome)
                      for k in ('observed', 'pending', 'missing_after_deadline', 'pair_changed', 'never_priced')}
            known = [r['observed_price_change_pct'] for r in outcome if r['status']=='observed']
            horizons[str(h)+'h'] = {
                'covered_tokens': counts['observed'],
                'pending_tokens': counts['pending'],
                'missing_followup_tokens': counts['missing_after_deadline'],  # old key retained, redefined
                'pair_changed_tokens': counts['pair_changed'],
                'never_priced_tokens': counts['never_priced'],
                'eligible_priced_tokens': population - counts['never_priced'],
                'total_candidates': population,
                'up_price_fraction_observed': round(sum(x > 0 for x in known) / len(known), 4) if known else None,
                'mean_observed_price_change_pct': round(sum(known) / len(known), 4) if known else None,
                'interpretation':'Third-party pair-matched quotes, not a trade result or net return.'}
        return {
            'project':'VILLAINTRADE / independent 30-day research',
            'mode':'READ_ONLY_OBSERVATIONAL', 'execution_enabled':False,
            'ai_model_calls':False, 'phantom_connected':False,
            'started':bool(m), 'start_utc':m['start_utc'] if m else None,
            'end_utc':m['end_utc'] if m else None,
            'days_elapsed':round(max(0,(now - parse_time(m['start_utc'])).total_seconds()/86400),2) if m else 0,
            'completed':bool(m and now >= parse_time(m['end_utc'])),
            'candidates_discovered':population, 'priced_candidates':priced,
            'never_priced_candidates':population-priced,
            'price_observations':total_observations,
            'fetch_errors':failed, 'error_categories':error_types,
            'logged_events':event_count, 'pair_switch_events':switches,
            'last_observation_utc':last_quote, 'last_completed_scan_utc':last_scan,
            'outcomes':horizons,
            'data_limits':['Token profiles are not a representative census of launches.',
                           'Observed quotes lack verified market trade timestamps.',
                           'Pair changes cannot establish 1h/24h price changes.',
                           'Missing prices and unavailable pools are not winners.',
                           'No order execution, agent alpha, or statistical trading edge is claimed.']}

    def health_check(self):
        with self._db() as db:
            integrity = db.execute('PRAGMA quick_check').fetchone()[0]
            study = db.execute('SELECT start_utc,end_utc FROM study WHERE id=1').fetchone()
            token_count = db.execute('SELECT COUNT(*) FROM tokens').fetchone()[0]
            observation_count = db.execute('SELECT COUNT(*) FROM observations').fetchone()[0]
        return {'database_integrity':integrity, 'study_start_utc':study[0] if study else None,
                'study_end_utc':study[1] if study else None,
                'candidates':token_count, 'observations':observation_count,
                'read_only_trading':True}
