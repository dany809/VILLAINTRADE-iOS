"""Stage 16 evidence-backed read-only API for the legacy AI Analysis form.

The original historical module is *not* validated for live trading. This
adapter combines the already-tested six specialist evidence interpreters and
returns a HOLD rather than inventing buys, sells, confidence, or permissions.
"""
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, ConfigDict
from research.agents import AGENTS, evaluate
from research.market_data import SOLANA_ADDRESS, MarketUnavailable
from solana_research_routes import authenticated, reader

router = APIRouter(prefix='/solana/ai', tags=['Solana evidence-only AI compatibility'],
                   dependencies=[Depends(authenticated)])

class AnalysisRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    token_address: str = Field(min_length=32, max_length=44)
    trade_amount_usd: Decimal = Field(gt=0, le=10000)

async def evidence_analysis(mint: str) -> dict:
    if not SOLANA_ADDRESS.fullmatch(mint):
        raise HTTPException(422, 'Invalid public Solana mint')
    try:
        market = await reader.fetch(mint)
    except MarketUnavailable:
        # Do not leak upstream errors, endpoint tokens, or raw provider responses.
        raise HTTPException(503, 'Evidence source unavailable; no analysis or trade authorized') from None
    report = evaluate(market)
    agents = [{
        'name': a['name'], 'agent': a['name'], 'role': a['role'],
        'decision': 'HOLD', 'confidence': None,
        'reasoning': a['observation'], 'evidence': a['evidence'],
        'blockers': a['blockers'], 'execution_approved': False,
    } for a in report['agents']]
    return {
        'mode': 'READ_ONLY_RESEARCH', 'network': 'solana',
        'market': report['market'], 'observed_at': report['observed_at'],
        'data_source': report['source'], 'verified_price_tick': False,
        'agents': agents,
        'consensus': {
            'decision': 'HOLD',
            'votes': {'BUY': 0, 'SELL': 0, 'HOLD': len(agents)},
            'successful_analyses': len(agents), 'specialist_count': len(AGENTS),
            'execution_authorized': False,
            'risk_check': {'passed': False, 'reasons': [report['decision_reason']]},
            'reasons': ['No independently verified execution-grade price tick or Jupiter swap quote.'],
        },
        'transaction_submitted': False,
    }

@router.get('/health')
def health():
    return {'status': 'compatibility_loaded', 'mode': 'READ_ONLY_RESEARCH',
            'model_inference_automatic': False, 'trade_execution_enabled': False}

@router.get('/agents')
def agent_list():
    return {'agents': [{'name': n, 'role': r} for n, r in AGENTS.items()],
            'mode': 'READ_ONLY_RESEARCH'}

@router.get('/status')
def status():
    return {'status': 'ready_for_public_observations', 'live_trading': False,
            'execution_approved': False}

@router.post('/analyze')
async def analyze(request: AnalysisRequest):
    # Amount is a research reference, NEVER passed to any wallet or signer.
    report = await evidence_analysis(request.token_address)
    report['reference_amount_usd'] = str(request.trade_amount_usd)
    report['reference_amount_is_hypothetical'] = True
    return report
