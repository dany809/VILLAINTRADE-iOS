"""Opt-in, read-only Solana observation monitor with a separate SQLite journal.

Never imports a signer, sends transactions, requests wallet access, or creates
investment recommendations. The provider has no verified last-trade timestamp.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Awaitable, Callable

from research.agents import evaluate
from research.market_data import Evidence, MarketUnavailable
from solana_wallet_readonly import validate_solana_pubkey

MAX_WATCHES = 6
MONITOR_INTERVAL_SECONDS = 75


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class WatchStore:
    """Bounded watchlist and actual observations. Never touches trading database."""

    def __init__(self, path: str | Path):
        self.path = Path(path).expanduser().resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._db() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("""CREATE TABLE IF NOT EXISTS watchlist (
                mint TEXT PRIMARY KEY NOT NULL, added_utc TEXT NOT NULL)""")
            conn.execute("""CREATE TABLE IF NOT EXISTS observations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                mint TEXT NOT NULL,
                recorded_utc TEXT NOT NULL,
                outcome TEXT NOT NULL CHECK(outcome IN ('OBSERVED','UNAVAILABLE')),
                payload_json TEXT,
                error_reason TEXT)""")
            conn.execute("CREATE INDEX IF NOT EXISTS ix_observations_mint_id ON observations(mint, id DESC)")

    def _db(self):
        return sqlite3.connect(str(self.path), timeout=8)

    def watches(self) -> list[str]:
        with self._db() as conn:
            return [r[0] for r in conn.execute("SELECT mint FROM watchlist ORDER BY added_utc, mint").fetchall()]

    def add(self, mint: str) -> None:
        if not validate_solana_pubkey(mint):
            raise ValueError("Invalid public Solana mint address")
        with self._db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if conn.execute("SELECT 1 FROM watchlist WHERE mint=?", (mint,)).fetchone():
                return
            count = conn.execute("SELECT COUNT(*) FROM watchlist").fetchone()[0]
            if count >= MAX_WATCHES:
                raise OverflowError(f"Watchlist limited to {MAX_WATCHES} public mints")
            conn.execute("INSERT INTO watchlist (mint, added_utc) VALUES (?,?)", (mint, utc_now()))

    def remove(self, mint: str) -> None:
        if not validate_solana_pubkey(mint):
            raise ValueError("Invalid public Solana mint address")
        with self._db() as conn:
            conn.execute("DELETE FROM watchlist WHERE mint=?", (mint,))
        # Deliberately retain the historical observations for auditing.

    def record(self, mint: str, *, payload: dict | None = None, reason: str | None = None) -> int:
        if not validate_solana_pubkey(mint):
            raise ValueError("Invalid public Solana mint address")
        if (payload is None) == (reason is None):
            raise ValueError("Exactly one of payload or reason is required")
        if payload is not None:
            # This application only records unapproved HOLD research, never orders.
            if payload.get('decision') != 'HOLD' or payload.get('execution_allowed') is not False:
                raise ValueError("Unsafe research payload rejected")
            if len(payload.get('agents', [])) != 6:
                raise ValueError("Research must include six agent reports")
        with self._db() as conn:
            cur = conn.execute("""INSERT INTO observations
                (mint, recorded_utc, outcome, payload_json, error_reason)
                VALUES (?,?,?,?,?)""",
                (mint, utc_now(), 'OBSERVED' if payload is not None else 'UNAVAILABLE',
                 json.dumps(payload, separators=(',', ':'), ensure_ascii=True) if payload else None,
                 reason[:200] if reason else None))
            return cur.lastrowid

    def history(self, *, mint: str | None = None, limit: int = 10) -> list[dict]:
        if mint is not None and not validate_solana_pubkey(mint):
            raise ValueError("Invalid public Solana mint address")
        if not 1 <= limit <= 50:
            raise ValueError("History limit must be between 1 and 50")
        with self._db() as conn:
            if mint:
                rows = conn.execute("""SELECT id,mint,recorded_utc,outcome,payload_json,error_reason
                    FROM observations WHERE mint=? ORDER BY id DESC LIMIT ?""", (mint, limit))
            else:
                rows = conn.execute("""SELECT id,mint,recorded_utc,outcome,payload_json,error_reason
                    FROM observations ORDER BY id DESC LIMIT ?""", (limit,))
            return [{"id": r[0], "mint": r[1], "recorded_utc": r[2],
                     "outcome": r[3], "report": json.loads(r[4]) if r[4] else None,
                     "error": r[5]} for r in rows.fetchall()]


class WatchMonitor:
    """Background observation begins only after authenticated explicit start."""

    def __init__(self, store: WatchStore, fetch: Callable[[str], Awaitable[Evidence]],
                 interval_seconds: float = MONITOR_INTERVAL_SECONDS):
        if interval_seconds < 1:
            raise ValueError("Monitor interval too short")
        self.store = store
        self.fetch = fetch
        self.interval = interval_seconds
        self.task: asyncio.Task | None = None
        self.last_error: str | None = None

    def state(self) -> dict:
        return {"mode": "READ_ONLY_MONITOR", "execution_allowed": False,
                "monitor_running": bool(self.task and not self.task.done()),
                "interval_seconds": self.interval,
                "watchlist": self.store.watches(),
                "last_error": self.last_error,
                "recent": self.store.history(limit=8)}

    async def scan(self, mint: str) -> dict:
        if not validate_solana_pubkey(mint):
            raise ValueError("Invalid public Solana mint address")
        try:
            evidence = await self.fetch(mint)
            report = evaluate(evidence)
            event_id = self.store.record(mint, payload=report)
            self.last_error = None
            return {"id": event_id, "outcome": "OBSERVED", "report": report}
        except MarketUnavailable as exc:
            # Upstream details have already been reduced to safe diagnostic classes.
            safe_reason = str(exc)[:200]
            event_id = self.store.record(mint, reason=safe_reason)
            self.last_error = safe_reason
            return {"id": event_id, "outcome": "UNAVAILABLE", "error": safe_reason}

    async def _run(self):
        try:
            while True:
                for mint in self.store.watches():
                    try:
                        await self.scan(mint)
                    except asyncio.CancelledError:
                        raise
                    except (sqlite3.Error, OSError, ValueError, TypeError):
                        # Never record exception messages that might include disk paths or keys.
                        self.last_error = "Local research journal or report failed"
                await asyncio.sleep(self.interval)
        finally:
            self.task = None

    async def start(self) -> dict:
        if self.task and not self.task.done():
            return self.state()
        if not self.store.watches():
            raise ValueError("Add a public mint before starting the monitor")
        self.task = asyncio.create_task(self._run(), name='villaintrade-readonly-monitor')
        return self.state()

    async def stop(self) -> dict:
        task = self.task
        if task and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        self.task = None
        return self.state()
