"""Local, deliberately non-executing historical-sandbox on/off preference.

No transaction, wallet, signing, swap, or autonomous paper-order path exists here.
This gate does not loosen any live-trading or network restrictions.
"""
from __future__ import annotations

from threading import RLock
from fastapi import APIRouter, Depends
from pydantic import BaseModel, StrictBool
from strategy_validation_routes import local_auth

router = APIRouter(prefix='/sandbox', tags=['Historical sandbox mode'])
_guard = RLock()
_enabled = False


class ToggleRequest(BaseModel):
    enabled: StrictBool


def sandbox_is_enabled() -> bool:
    with _guard:
        return _enabled


def _snapshot():
    return {
        'historical_sandbox_enabled': _enabled,
        'mainnet_execution_enabled': False,
        'wallet_signing_enabled': False,
        'auto_orders_enabled': False,
        'mode': 'HISTORICAL_RESEARCH_ONLY',
        'paper_orders_implemented': False,
    }


@router.get('/status', dependencies=[Depends(local_auth)])
def status():
    with _guard:
        return _snapshot()


@router.post('/toggle', dependencies=[Depends(local_auth)])
def toggle(data: ToggleRequest):
    global _enabled
    with _guard:
        _enabled = data.enabled
        return _snapshot()
