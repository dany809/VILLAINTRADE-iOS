"""Authenticated War Room API. Research conversation only; no orders/wallet imports."""
from __future__ import annotations
import os
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, ConfigDict
from solana_research_routes import authenticated
from research.market_data import SOLANA_ADDRESS
from .engine import WarRoom, AGENT_INFO, ProviderError

router=APIRouter(prefix='/war-room',tags=['War Room - read only'],dependencies=[Depends(authenticated)])
_instance: WarRoom | None = None


def room_manager() -> WarRoom:
    global _instance
    if _instance is None:_instance=WarRoom()
    return _instance


class OpenRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    mint: str=Field(min_length=32,max_length=44)
    question: str=Field(default='',max_length=220)
    share_public_evidence_with_groq: bool = False


@router.get('/health')
def health():
    return {'mode':'READ_ONLY_RESEARCH', 'agents':list(AGENT_INFO),
            'provider_configured':bool(os.getenv('GROQ_API_KEY','').strip()),
            'network':'solana', 'model_calls_per_debate_max':12,
            'trades_enabled':False, 'model_outputs_are_unverified_opinions':True}


@router.get('/recent')
def recent():
    return {'rooms':room_manager().journal.recent(), 'read_only':True}


@router.post('/start',status_code=202)
async def start(data:OpenRequest):
    if not SOLANA_ADDRESS.fullmatch(data.mint):raise HTTPException(422,'Invalid public Solana mint')
    if not data.share_public_evidence_with_groq:raise HTTPException(422,'Explicit consent is required to send public research data to Groq')
    try:
        mid=room_manager().start(data.mint,data.question.strip(),
            api_key=os.getenv('GROQ_API_KEY','').strip(),
            model=os.getenv('GROQ_MODEL','openai/gpt-oss-120b').strip())
    except ProviderError as exc:
        mapping={'GROQ_NOT_CONFIGURED':503, 'ROOM_ALREADY_RUNNING':409, 'HOURLY_LIMIT':429, 'INVALID_MODEL_CONFIG':503}
        raise HTTPException(mapping.get(exc.code,503),exc.code) from None
    return {'id':mid,'state':'queued','mode':'READ_ONLY_RESEARCH','model_calls_max':12}


@router.get('/status/{room_id}')
def status(room_id:str):
    if len(room_id)!=32 or any(ch not in '0123456789abcdef' for ch in room_id):raise HTTPException(404,'Unknown room')
    result=room_manager().journal.room(room_id)
    if result is None:raise HTTPException(404,'Unknown room')
    return result


@router.post('/cancel/{room_id}',status_code=202)
async def cancel(room_id:str):
    if len(room_id)!=32 or any(ch not in '0123456789abcdef' for ch in room_id):raise HTTPException(404,'Unknown room')
    accepted=room_manager().stop(room_id)
    return {'cancel_requested':accepted, 'read_only':True}

# STAGE 20: optional interactive council and local Ollama inference.
# These routes remain under this router's existing authenticated dependency and
# the app-wide same-origin CSRF middleware. No order/execution modules imported.
from .stage20 import InteractiveCouncil, local_health as stage20_local_health, ROOM_ID_RE
from .engine import compact_snapshot, Journal, now_utc
import secrets
from contextlib import closing
import sqlite3
from datetime import datetime, timezone, timedelta

_stage20: InteractiveCouncil | None = None


def interactive_manager() -> InteractiveCouncil:
    global _stage20
    main_journal = room_manager().journal
    if _stage20 is None or _stage20.journal.path != main_journal.path:
        _stage20 = InteractiveCouncil(main_journal)
    return _stage20


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    agent: str = Field(min_length=1, max_length=12)
    message: str = Field(min_length=1, max_length=450)
    provider: str = Field(pattern=r'^(groq|local)$')
    share_public_evidence_with_groq: bool = False


@router.get('/stage20/health')
async def stage20_health():
    result = await stage20_local_health()
    return {**result, 'groq_configured': bool(os.getenv('GROQ_API_KEY', '').strip()),
            'available_agents': list(AGENT_INFO), 'chat_available': True,
            'mode': 'READ_ONLY_RESEARCH', 'trades_enabled': False,
            'automated_provider_retries': False}


@router.post('/stage20/chat/{room_id}')
async def stage20_chat(room_id: str, payload: ChatRequest):
    if not ROOM_ID_RE.fullmatch(room_id):
        raise HTTPException(404, 'Unknown room')
    try:
        return await interactive_manager().ask(
            room_id=room_id, agent=payload.agent, question=payload.message,
            provider=payload.provider,
            share_with_groq=payload.share_public_evidence_with_groq,
            groq_key=os.getenv('GROQ_API_KEY', '').strip(),
            groq_model=os.getenv('GROQ_MODEL', 'openai/gpt-oss-120b').strip())
    except ValueError as exc:
        # Fixed validation errors only, never echo confidential input.
        raise HTTPException(422, str(exc)) from None
    except ProviderError as exc:
        status_code = 429 if exc.code in ('GROQ_RATE_LIMIT','CHAT_TURN_LIMIT','CHAT_ALREADY_RUNNING') else 503
        raise HTTPException(status_code, exc.public()) from None


@router.get('/stage20/history/{room_id}')
def stage20_history(room_id: str):
    if not ROOM_ID_RE.fullmatch(room_id):
        raise HTTPException(404, 'Unknown room')
    if room_manager().journal.room(room_id) is None:
        raise HTTPException(404, 'Unknown room')
    return {'posts': interactive_manager().history(room_id), 'read_only': True}


class LocalOpenRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    mint: str = Field(min_length=32, max_length=44)
    question: str = Field(default='', max_length=220)


@router.post('/stage20/open-local', status_code=202)
async def stage20_open_local(payload: LocalOpenRequest):
    """Build a real public snapshot without consuming any Groq request.

    Creating a token snapshot still needs Internet. Previously saved rooms can be
    discussed locally offline; no automated provider fetching is attempted.
    """
    if not SOLANA_ADDRESS.fullmatch(payload.mint):
        raise HTTPException(422, 'Invalid public Solana mint')
    manager = room_manager()
    # Separate small limiter protects the external public market-data endpoint.
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    with closing(sqlite3.connect(manager.journal.path, timeout=10)) as con:
        count = con.execute("SELECT COUNT(*) FROM rooms WHERE created>=? AND source='LOCAL_PUBLIC_SNAPSHOT'", (cutoff,)).fetchone()[0]
    if count >= 12:
        raise HTTPException(429, 'LOCAL_SNAPSHOT_HOURLY_LIMIT')
    try:
        from solana_research_routes import reader
        from research.agents import evaluate
        market = await reader.fetch(payload.mint)
        report = evaluate(market)
        snapshot = compact_snapshot(report)
    except Exception:
        raise HTTPException(503, 'MARKET_SOURCE_UNAVAILABLE') from None
    room_id = secrets.token_hex(16)
    manager.journal.create(room_id, payload.mint, payload.question.strip())
    manager.journal.update(room_id, state='complete', snapshot=snapshot,
                           source='LOCAL_PUBLIC_SNAPSHOT', model_calls=0)
    return {'id': room_id, 'state': 'complete', 'provider_calls': 0,
            'read_only': True, 'message': 'Public snapshot saved; choose an agent to ask.'}

# STAGE 21: historical offline strategy lab. Authenticated; no external data
# fetch, LLM calls, live orders, wallet access or persistent portfolio state.
from .stage21 import analyze_csv as stage21_analyze_csv, MAX_CSV_CHARS

class HistoricalLabRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    csv_text: str = Field(min_length=1, max_length=MAX_CSV_CHARS)
    source_label: str = Field(pattern=r'^(user_supplied_unverified|synthetic_demo)$')

@router.post('/stage21/analyze')
def stage21_analyze(payload: HistoricalLabRequest):
    try:
        return stage21_analyze_csv(payload.csv_text, source_label=payload.source_label)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None

# STAGE 22: detached integrity report. Same authenticated + CSRF-guarded router.
from .stage22 import integrity_report as stage22_integrity_report

@router.post('/stage22/integrity')
def stage22_integrity(payload: HistoricalLabRequest):
    try:
        return stage22_integrity_report(payload.csv_text, source_label=payload.source_label)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
