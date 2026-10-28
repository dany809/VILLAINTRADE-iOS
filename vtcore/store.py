"""Durable snapshots, research memory and a chained operational journal."""
import hashlib
import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path


def encode(value):
    return json.dumps(value, allow_nan=False, separators=(",", ":"), sort_keys=True)


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.db() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS final_state(key TEXT PRIMARY KEY,value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS final_journal(id INTEGER PRIMARY KEY AUTOINCREMENT,
                  timestamp REAL NOT NULL,kind TEXT NOT NULL,payload TEXT NOT NULL,
                  previous_hash TEXT NOT NULL,hash TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS final_research(id INTEGER PRIMARY KEY AUTOINCREMENT,
                  timestamp REAL NOT NULL,market TEXT,symbol TEXT,report TEXT NOT NULL);
            """)

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=15000")
        try:
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def get(self, key, default=None):
        with self.db() as db:
            row = db.execute("SELECT value FROM final_state WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def set(self, key, value):
        with self.db() as db:
            db.execute("INSERT INTO final_state VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, encode(value)))

    def event(self, kind, payload):
        payload = encode(payload)
        timestamp = time.time()
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT hash FROM final_journal ORDER BY id DESC LIMIT 1").fetchone()
            previous = row[0] if row else "0" * 64
            digest = hashlib.sha256(encode([timestamp, kind, payload, previous]).encode()).hexdigest()
            db.execute("INSERT INTO final_journal(timestamp,kind,payload,previous_hash,hash) VALUES (?,?,?,?,?)", (timestamp, kind, payload, previous, digest))

    @staticmethod
    def decode_event(row, *, kind_field="kind", invalid_kind="journal_payload_unavailable"):
        """Readable failure sentinel, without editing or validating damaged bytes.

        The immutable original row remains available to integrity verification.
        Desktop, mobile replay and notifications must agree on this representation.
        """
        item=dict(row)
        try:
            item["payload"]=json.loads(row["payload"])
        except (ValueError,TypeError):
            item.update(payload={"error":"Stored audit payload is invalid. Inspect integrity diagnostics and restore a verified backup."},payload_valid=False)
            item[kind_field]=invalid_kind
        return item

    def events(self, limit=100):
        with self.db() as db:
            rows=db.execute("SELECT * FROM final_journal ORDER BY id DESC LIMIT ?",(min(limit,1000),)).fetchall()
        return [self.decode_event(row) for row in reversed(rows)]

    def remember(self, market, symbol, report):
        with self.db() as db:
            db.execute("INSERT INTO final_research(timestamp,market,symbol,report) VALUES (?,?,?,?)", (time.time(), market, symbol, encode(report)))

    def memories(self, market, symbol, limit=5):
        with self.db() as db:
            rows = db.execute("SELECT timestamp,report FROM final_research WHERE market=? AND symbol=? ORDER BY id DESC LIMIT ?", (market, symbol, limit)).fetchall()
        return [{"timestamp": r[0], "report": json.loads(r[1])} for r in rows]

    def verify_journal(self):
        previous = "0" * 64
        with self.db() as db:
            for row in db.execute("SELECT * FROM final_journal ORDER BY id"):
                digest = hashlib.sha256(encode([row["timestamp"], row["kind"], row["payload"], previous]).encode()).hexdigest()
                if row["previous_hash"] != previous or row["hash"] != digest:
                    return False
                previous = digest
        return True
