"""Stage 15: offline, non-invasive, secret-free readiness summary.

This module does not execute trades, open sockets, read environment contents,
return paths, disclose wallet addresses, or mutate project/database state.
The parent FastAPI app MUST protect its route with authentication + 2FA.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from urllib.parse import quote


REQUIRED_UI = (
    'public/index.html',
    'public/assets/stage15_dashboard.css',
    'public/assets/stage15_dashboard.js',
    'public/assets/agent_command_center.js',
)
REQUIRED_RESEARCH = (
    'research/agents.py', 'research/market_data.py',
    'research/lessons.py', 'research/monitor.py',
)


def _db_probe(db_path: Path) -> tuple[str, str]:
    """Checks existing database in read-only mode; never creates or repairs it."""
    if not db_path.is_file():
        return ('attention', 'No local trade database detected; first startup may initialize it.')
    try:
        url = 'file:' + quote(str(db_path.resolve()), safe='/') + '?mode=ro'
        with sqlite3.connect(url, uri=True, timeout=1) as conn:
            check = conn.execute('PRAGMA quick_check').fetchone()
            tables = {row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name IN ('trades','daily_spending')"
            )}
        if check != ('ok',):
            return ('blocked', 'Database integrity check did not pass. No repair was attempted.')
        if not {'trades', 'daily_spending'}.issubset(tables):
            return ('attention', 'Database opened but expected trade tables are missing.')
        return ('ok', 'Local SQLite quick-check and expected trade tables passed.')
    except (OSError, sqlite3.Error, ValueError):
        return ('blocked', 'Database could not be validated in read-only mode.')


def build_report(
    *, root: Path, db_path: Path, auth_key_configured: bool,
    login_configured: bool, agent_names: list[str] | tuple[str, ...],
    mainnet_enabled: bool, groq_key_present: bool = False,
    zerox_key_present: bool = False,
) -> dict:
    root = Path(root)
    db_path = Path(db_path)
    result = []

    def add(identifier: str, title: str, state: str, detail: str):
        result.append({'id': identifier, 'title': title, 'state': state, 'detail': detail})

    add('login', 'Password + 2FA setup', 'ok' if login_configured else 'blocked',
        'Credential file detected; live authentication not re-tested.' if login_configured
        else 'Run setup_security.py before using the private dashboard.')
    add('api_access', 'Backend API authentication', 'ok' if auth_key_configured else 'blocked',
        'Access key configured; never included in diagnostics.' if auth_key_configured
        else 'Set a unique API_ACCESS_KEY locally. Authentication must stay enabled.')
    missing_ui = [name for name in REQUIRED_UI if not (root / name).is_file()]
    add('web_ui', 'Protected interface & orbit assets', 'ok' if not missing_ui else 'blocked',
        'UI files found; browser rendering not tested.' if not missing_ui
        else f'{len(missing_ui)} required interface asset(s) are missing.')
    db_state, db_detail = _db_probe(db_path)
    add('journal', 'Trade journal', db_state, db_detail)
    research_ok = all((root / path).is_file() for path in REQUIRED_RESEARCH)
    six_agents = set(agent_names) == {'Alpha', 'Bravo', 'Charlie', 'Delta', 'Echo', 'Foxtrot'}
    add('research', 'Six-agent research', 'ok' if research_ok and six_agents else 'blocked',
        'All six named research components are present; decisions not independently validated.'
        if research_ok and six_agents else 'Agent definitions or research modules incomplete.')
    devnet_ok = (root / 'devnet_lab.py').is_file()
    add('devnet', 'Devnet testing module', 'attention' if devnet_ok else 'blocked',
        'Module present; real RPC broadcast and on-chain receipt are NOT verified.'
        if devnet_ok else 'Devnet laboratory module missing.')
    strategies_ok = (root / 'strategy_validation.py').is_file()
    add('backtests', 'Historical research evaluator', 'attention' if strategies_ok else 'blocked',
        'Evaluator present; uploaded OHLCV authenticity and six-agent profitability not proven.'
        if strategies_ok else 'Historical evaluation code missing.')
    add('groq', 'Groq chat provider', 'attention',
        'Key present, external provider not tested.' if groq_key_present
        else 'Optional chat provider key not configured.')
    add('zerox', 'Base / 0x provider', 'attention',
        'Key present, external provider not tested.' if zerox_key_present
        else 'Optional Base swap provider not configured; not needed for Solana research.')
    add('execution', 'Real-money autonomous execution', 'blocked' if mainnet_enabled else 'ok',
        'Mainnet execution flag is ON — review immediately; Stage 15 is NOT validated for this.'
        if mainnet_enabled else 'Disabled. Stage 15 performs no real-money autonomous trades.')
    add('webgl', '3D orbit renderer', 'unknown',
        'Needs a WebGL2-capable browser for verification; static fallback available.')

    blockers = [row['id'] for row in result if row['state'] == 'blocked']
    return {
        'schema': 1,
        'stage': 15,
        'created_utc': datetime.now(timezone.utc).isoformat(),
        'scope': 'local_file_and_database_checks_only',
        'local_setup_status': 'needs_attention' if blockers else 'configured_not_end_to_end_verified',
        'checks': result,
        'blocking_checks': blockers,
        'verified_real_devnet_transaction': False,
        'mainnet_auto_trading_validated': False,
        'credentials_disclosed': False,
        'secrets_read': False,
        'external_network_requests': False,
        'next_steps': [
            'Run Stage 15 tests and Windows startup verification.',
            'Sign in with password + 2FA and review these diagnostic statuses.',
            'Independently verify a Devnet transaction receipt on Solana Explorer.',
            'Keep real-money automated execution disabled.',
        ],
    }
