"""Local authenticated endpoint to evaluate user-supplied historical candles only."""
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
import hmac
from strategy_validation import StrategyDataError, walk_forward
from structure_replay import replay_structure

router = APIRouter(prefix='/strategy-lab',tags=['Historical strategy verification'])

class EvaluationRequest(BaseModel):
    candles: list[dict] = Field(min_length=160, max_length=5000)
    source_label: str = Field(default='User supplied historical bars', min_length=1,max_length=70)

def local_auth(request: Request, x_api_key: str | None = Header(default=None)):
    from main import API_ACCESS_KEY
    if not request.client or request.client.host not in ('127.0.0.1', '::1'):
        raise HTTPException(403,'Local-PC research only')
    if not API_ACCESS_KEY or API_ACCESS_KEY.startswith('REPLACE_WITH_'):
        raise HTTPException(503,'API access key is not configured')
    if not x_api_key or not hmac.compare_digest(API_ACCESS_KEY,x_api_key):
        raise HTTPException(401,'Authentication required')

@router.post('/evaluate', dependencies=[Depends(local_auth)])
def evaluate_historical(request: EvaluationRequest):
    try:
        return walk_forward(request.candles,request.source_label)
    except StrategyDataError as exc:
        raise HTTPException(422,str(exc)) from None


class StructureReplayRequest(BaseModel):
    higher_candles: list[dict] = Field(min_length=160, max_length=5000)
    lower_candles: list[dict] = Field(min_length=160, max_length=5000)

@router.post('/structure-replay', dependencies=[Depends(local_auth)])
def historical_structure_replay(request: StructureReplayRequest):
    from sandbox_control import sandbox_is_enabled
    if not sandbox_is_enabled():
        raise HTTPException(409, 'Historical sandbox is OFF. Enable it in Account before starting a replay.')
    try:
        return replay_structure(request.higher_candles, request.lower_candles)
    except StrategyDataError as exc:
        raise HTTPException(422, str(exc)) from None
