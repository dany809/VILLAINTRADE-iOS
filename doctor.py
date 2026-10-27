"""Offline, read-only Windows onboarding diagnostics. Never reads or prints secrets.

Run: py -3.12 doctor.py [--json]
Requires only the Python standard library. Does not start a server, modify files,
fetch from the internet, inspect wallets, or create accounts.
"""
from __future__ import annotations
import argparse
import importlib.metadata
import importlib.util
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
DEPENDENCIES = {
    'fastapi': 'fastapi', 'uvicorn': 'uvicorn', 'pydantic': 'pydantic',
    'httpx': 'httpx', 'python-dotenv': 'dotenv', 'web3': 'web3',
    'groq': 'groq', 'solders': 'solders', 'pytest': 'pytest',
}
ESSENTIAL_FILES = (
    'main.py', 'index.html', 'public/index.html', 'security_gate.py',
    'setup_security.py', 'devnet_lab.py', 'strategy_validation.py',
    'requirements-base.txt', 'requirements-devnet.txt', '.env.example',
    'stage15_diagnostics.py', 'assets/stage15_dashboard.css', 'assets/stage15_dashboard.js',
    'public/assets/stage15_dashboard.css', 'public/assets/stage15_dashboard.js',
    'assets/agent_command_center.css', 'assets/agent_command_center.js',
    'public/assets/agent_command_center.css', 'public/assets/agent_command_center.js',
    'solana_routes.py', 'solana_agents.py', 'solana_ai_engine.py',
    'solana_trade_coordinator.py',
)


def collect() -> dict:
    packages = {}
    for dist, mod in DEPENDENCIES.items():
        found = importlib.util.find_spec(mod) is not None
        version = None
        if found:
            try:
                version = importlib.metadata.version(dist)
            except importlib.metadata.PackageNotFoundError:
                version = 'installed (distribution version unavailable)'
        packages[dist] = {'installed': found, 'version': version}
    files = {name: (ROOT / name).is_file() for name in ESSENTIAL_FILES}
    py_ok = sys.version_info[:2] == (3, 12)
    # Do not read .env contents. Reveal no secrets, file paths to wallet files,
    # or credential values. Only report presence.
    credential_setup = (ROOT / '.security_auth.json').is_file()
    env_present = (ROOT / '.env').is_file()
    return {
        'check': 'VILLAINTRADE_STAGE17_OFFLINE_DOCTOR',
        'python': '.'.join(map(str, sys.version_info[:3])),
        'python_3_12_recommended': py_ok,
        'packages': packages,
        'project_files': files,
        'local_environment_file_present': env_present,
        'local_2fa_setup_present': credential_setup,
        'four_optional_legacy_solana_modules_bundled': all(
            (ROOT / (name + '.py')).is_file()
            for name in ('solana_routes', 'solana_agents', 'solana_ai_engine', 'solana_trade_coordinator')),
        'legacy_router_mode': 'READ_ONLY_COMPATIBILITY_NOT_ORIGINAL_EXECUTION',
        'mainnet_auto_trading_setup_performed': False,
        'network_requests_performed': False,
        'ready_for_fresh_local_setup': py_ok and all(files.values()) and all(
            p['installed'] for p in packages.values()),
        'notes': [
            'Installed package presence does not guarantee API/network compatibility.',
            'Four legacy-named routers are safe read-only compatibility replacements, NOT original trading services.',
            'User must configure local password/2FA and API keys independently.',
            'No live Devnet broadcast, Mainnet transaction or wallet operation tested.',
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description='Offline, read-only install check')
    parser.add_argument('--json', action='store_true', help='Print machine-readable redacted report')
    args = parser.parse_args()
    result = collect()
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print('VILLAINTRADE / Stage 17 — offline PC diagnostic')
        print('Python:', result['python'], '| recommended 3.12:', result['python_3_12_recommended'])
        print('Project files:', sum(result['project_files'].values()), '/', len(ESSENTIAL_FILES))
        print('Libraries installed:', sum(v['installed'] for v in result['packages'].values()), '/', len(DEPENDENCIES))
        missing = [k for k,v in result['packages'].items() if not v['installed']]
        if missing: print('Missing libraries:', ', '.join(missing))
        print('Local .env present:', result['local_environment_file_present'])
        print('Local password/2FA setup present:', result['local_2fa_setup_present'])
        print('Solana read-only compatibility modules present:', result['four_optional_legacy_solana_modules_bundled'])
        print('Ready for local first-time setup:', result['ready_for_fresh_local_setup'])
        print('No network requests, secret reads, transactions, or configuration changes occurred.')
    return 0 if result['ready_for_fresh_local_setup'] else 1


if __name__ == '__main__':
    sys.exit(main())
