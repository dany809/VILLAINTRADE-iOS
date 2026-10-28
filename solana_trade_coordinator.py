"""Non-executing legacy coordinator compatibility facade.

The original coordinator imported a swap submission adapter and has not
passed a full signing/security audit. Do not wire it in for Stage 16.
"""
from fastapi import APIRouter, Depends
from solana_research_routes import authenticated
from solana_ai_engine import AnalysisRequest, evidence_analysis

router = APIRouter(prefix='/solana/coordinator', tags=['Solana coordinator safe compatibility'],
                   dependencies=[Depends(authenticated)])

@router.get('/health')
def health():
    return {'status': 'compatibility_loaded', 'mode': 'PROPOSAL_REVIEW_ONLY',
            'signing_enabled': False, 'wallet_authority': False,
            'order_submission': False, 'mainnet_enabled': False}

@router.post('/analyze')
async def analyze(request: AnalysisRequest):
    report = await evidence_analysis(request.token_address)
    return {'decision': 'HOLD', 'analysis': report,
            'execution_enabled': False, 'signing_enabled': False,
            'wallet_authorized': False, 'transaction_submitted': False}
