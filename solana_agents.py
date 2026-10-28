"""Safe replacement for missing historical agent router.

Reads the current research/watchtower infrastructure; DOES NOT launch the old
agent's autonomous proposer or copy its unsecured source endpoints.
"""
from fastapi import APIRouter, Depends
from research.agents import AGENTS
from solana_research_routes import authenticated

router = APIRouter(prefix='/solana/agents', tags=['Solana legacy research compatibility'],
                   dependencies=[Depends(authenticated)])

@router.get('/health')
def health():
    return {'status': 'compatibility_loaded', 'mode': 'RESEARCH_ONLY',
            'execution_enabled': False, 'agents': len(AGENTS)}

@router.get('/status')
def status():
    # Import at request time. The monitor is the existing authoritative source.
    from solana_monitor_routes import get_monitor
    monitor = get_monitor().state()
    return {'mode': 'PUBLIC_OBSERVATION', 'live_trading': False,
            'monitor': monitor,
            'agents': [{'name': name, 'role': role, 'execution_enabled': False}
                       for name, role in AGENTS.items()]}

@router.get('/history')
def history():
    from solana_monitor_routes import get_monitor
    return {'mode': 'PUBLIC_OBSERVATION',
            'events': get_monitor().store.history(limit=20)}
