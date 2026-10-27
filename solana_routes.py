"""Stage 16 legacy Solana *read-only compatibility* endpoints.

The user's earlier solana_routes source targets configurable mainnet RPC and
is deliberately NOT automatically enabled. These endpoints do not access a
signer or transmit transactions. Existing /solana/balance is served by the
original wallet reader and /solana/readiness by the original readiness module.
"""
from fastapi import APIRouter, Depends
from solana_research_routes import authenticated

router = APIRouter(prefix='/solana', tags=['Solana legacy read-only compatibility'],
                   dependencies=[Depends(authenticated)])

@router.get('/health')
def legacy_health():
    return {
        'status': 'compatibility_loaded',
        'mode': 'READ_ONLY',
        'network_verification': '/solana/readiness',
        'devnet_verification': '/devnet-lab/probe',
        'wallet_authority': False,
        'transaction_submission': False,
        'note': 'Legacy route presence does not validate blockchain connectivity.',
    }
