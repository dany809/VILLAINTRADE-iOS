"""Stage 11: local analysis workbench, never a trading or wallet-signing service.

The on/off switch starts or stops the pre-existing observational market monitor.
Per-agent dollar figures are **hypothetical research reference sizes**, not orders.
No wallet keys are accepted or persisted, no trades/signatures are ever generated.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import os
from pathlib import Path
import sqlite3

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, ConfigDict
from research.agents import AGENTS
from solana_monitor_routes import get_monitor
from solana_research_routes import authenticated

router = APIRouter(prefix='/solana/workbench', tags=['Solana analysis workbench'],
                   dependencies=[Depends(authenticated)])

DEFAULT_REFERENCE_USD = Decimal('5.00')
MAX_REFERENCE_USD = Decimal('1000.00')


class ReferenceSize(BaseModel):
    model_config = ConfigDict(extra='forbid')
    # Research-only scenario notional: no forwarding to trade or signing code.
    reference_usd: Decimal = Field(ge=Decimal('0.01'), le=MAX_REFERENCE_USD,
                                   max_digits=7, decimal_places=2)


class AutomationRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    enabled: bool


class WorkbenchStore:
    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path).expanduser().resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.execute('''CREATE TABLE IF NOT EXISTS agent_research_preferences
                (name TEXT PRIMARY KEY, reference_usd TEXT NOT NULL, updated_utc TEXT NOT NULL)''')

    def _db(self):
        return sqlite3.connect(str(self.db_path), timeout=8)

    def get_all(self):
        with self._db() as db:
            rows = dict(db.execute('SELECT name, reference_usd FROM agent_research_preferences').fetchall())
        # Strict serialization of values, no wallet/account fields.
        return [{'name': n, 'role': role,
                 'reference_usd': rows.get(n, str(DEFAULT_REFERENCE_USD)),
                 'meaning': 'hypothetical research only, not spend authority'}
                for n, role in AGENTS.items()]

    def update(self, name: str, value: Decimal):
        if name not in AGENTS:
            raise ValueError('Unknown agent')
        if not value.is_finite() or value < Decimal('0.01') or value > MAX_REFERENCE_USD:
            raise ValueError('Reference amount must be between $0.01 and $1,000.00')
        if value.as_tuple().exponent < -2:
            raise ValueError('Use at most two decimal places')
        with self._db() as db:
            db.execute('''INSERT INTO agent_research_preferences
                (name, reference_usd, updated_utc) VALUES (?,?,?)
                ON CONFLICT(name) DO UPDATE SET reference_usd=excluded.reference_usd,
                updated_utc=excluded.updated_utc''',
                (name, format(value, 'f'), datetime.now(timezone.utc).isoformat()))
        return {'name': name, 'reference_usd': format(value, 'f'),
                'execution_allowed': False, 'trade_submitted': False}


_store: WorkbenchStore | None = None

def get_store() -> WorkbenchStore:
    global _store
    if _store is None:
        default_path = Path(__file__).resolve().parent / 'solana_research.db'
        _store = WorkbenchStore(os.getenv('SOLANA_RESEARCH_DB_PATH', str(default_path)))
    return _store


def risk_flags(event: dict, now: datetime | None = None) -> dict:
    """Transparency flags on an observed pair, never actionable trade instructions.

    Pair creation time is provider-supplied and unverified. No inference about
    mint authority, holder concentration, safety, or execution costs is made.
    """
    now = now or datetime.now(timezone.utc)
    result = {'mint': event.get('mint'), 'observed_utc': event.get('recorded_utc'),
              'journal_id': event.get('id'), 'action': 'HOLD',
              'execution_allowed': False, 'flags': []}
    report = event.get('report')
    if event.get('outcome') != 'OBSERVED' or not isinstance(report, dict):
        result['flags'].append('SOURCE_UNAVAILABLE')
        return result
    agents = {a.get('name'): a for a in report.get('agents', []) if isinstance(a, dict)}
    def evidence(agent):
        obj = agents.get(agent, {}).get('evidence')
        return obj if isinstance(obj, dict) else {}
    delta = evidence('Delta')
    created = delta.get('pair_created_ms')
    if type(created) is int and created > 0:
        age_hours = (now.timestamp() * 1000 - created) / 3_600_000
        if 0 <= age_hours < 24:
            result['flags'].append('YOUNG_PAIR_PROVIDER_REPORTED_UNVERIFIED')
        elif age_hours < 0:
            result['flags'].append('PAIR_CREATION_IN_FUTURE')
    else:
        result['flags'].append('PAIR_AGE_UNKNOWN')
    try:
        liq = Decimal(str(evidence('Bravo').get('liquidity_usd')))
        if not liq.is_finite():
            raise ValueError
        if liq < Decimal('50000'):
            result['flags'].append('LOW_OBSERVED_LIQUIDITY')
    except (ValueError, TypeError, ArithmeticError):
        result['flags'].append('LIQUIDITY_UNKNOWN')
    try:
        change = Decimal(str(evidence('Alpha').get('change_h1_pct')))
        if not change.is_finite():
            raise ValueError
        if abs(change) >= Decimal('25'):
            result['flags'].append('LARGE_OBSERVED_HOURLY_MOVE')
    except (ValueError, TypeError, ArithmeticError):
        result['flags'].append('HOURLY_MOVE_UNKNOWN')
    result['flags'].extend(['TOKEN_AUTHORITIES_UNVERIFIED',
                            'LAST_MARKET_TICK_UNVERIFIED',
                            'NO_EXECUTABLE_JUPITER_QUOTE'])
    return result


def recent_alerts(monitor, limit=24):
    # Only latest event per public mint; always sourced from actual journal entries.
    events = monitor.store.history(limit=limit)
    seen = set()
    results = []
    for event in events:
        mint = event.get('mint')
        if mint in seen:
            continue
        seen.add(mint)
        results.append(risk_flags(event))
    return results


@router.get('/state')
def workbench_state(store: WorkbenchStore = Depends(get_store)):
    try:
        monitor = get_monitor()
        state = monitor.state()
        return {
            'mode': 'AUTOMATED_OBSERVATION_ONLY',
            'auto_monitor_enabled': state['monitor_running'],
            'live_trading_enabled': False,
            'live_toggle_available': False,
            'wallet_permissions': 'public address / balance only',
            'wallet_signing_supported': False,
            'order_submission_supported': False,
            'monitor_interval_seconds': state['interval_seconds'],
            'watchlist': state['watchlist'],
            'agents': store.get_all(),
            'observations': recent_alerts(monitor),
            'data_limitations': [
                'DEX Screener retrieval time is not a verified exchange tick timestamp',
                'Mint/freeze authority and holder concentrations not independently checked',
                'No Jupiter executable quote or transaction simulation',
            ],
        }
    except (sqlite3.Error, OSError, ValueError):
        raise HTTPException(503, 'Research workbench journal unavailable') from None


@router.post('/agents/{name}/reference')
def set_reference(name: str, request: ReferenceSize,
                  store: WorkbenchStore = Depends(get_store)):
    if name not in AGENTS:
        raise HTTPException(404, 'Unknown research agent')
    try:
        return store.update(name, request.reference_usd)
    except ValueError:
        raise HTTPException(422, 'Invalid research reference amount') from None
    except (sqlite3.Error, OSError):
        raise HTTPException(503, 'Research preferences storage unavailable') from None


@router.post('/automation')
async def set_automation(request: AutomationRequest):
    monitor = get_monitor()
    try:
        state = await (monitor.start() if request.enabled else monitor.stop())
    except ValueError:
        raise HTTPException(422, 'Add at least one public mint to the watchlist first') from None
    except (sqlite3.Error, OSError):
        raise HTTPException(503, 'Research monitor storage unavailable') from None
    return {'mode': 'AUTOMATED_OBSERVATION_ONLY',
            'auto_monitor_enabled': state['monitor_running'],
            'live_trading_enabled': False, 'execution_allowed': False}
