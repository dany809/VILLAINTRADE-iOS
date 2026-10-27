"""Authenticated opt-in read-only monitor; never signs or submits an order."""
from __future__ import annotations

import os
from pathlib import Path
import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from solana_research_routes import authenticated, reader
from research.monitor import WatchMonitor, WatchStore

router = APIRouter(prefix='/solana/monitor', tags=['Solana observation monitor'],
                   dependencies=[Depends(authenticated)])
_monitor: WatchMonitor | None = None


def get_monitor() -> WatchMonitor:
    global _monitor
    if _monitor is None:
        default = Path(__file__).resolve().parent / 'solana_research.db'
        path = os.getenv('SOLANA_RESEARCH_DB_PATH', str(default))
        _monitor = WatchMonitor(WatchStore(path), reader.fetch)
    return _monitor


class WatchRequest(BaseModel):
    mint: str


def storage_error(exc: Exception) -> HTTPException:
    return HTTPException(503, 'Read-only research journal unavailable')


@router.get('/state')
async def monitor_state(monitor: WatchMonitor = Depends(get_monitor)):
    try:
        return monitor.state()
    except (sqlite3.Error, OSError, ValueError) as exc:
        raise storage_error(exc) from None


@router.post('/watch')
async def watch_add(req: WatchRequest, monitor: WatchMonitor = Depends(get_monitor)):
    try:
        monitor.store.add(req.mint)
        return monitor.state()
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    except OverflowError as exc:
        raise HTTPException(409, str(exc)) from None
    except (sqlite3.Error, OSError) as exc:
        raise storage_error(exc) from None


@router.post('/unwatch')
async def watch_unwatch(req: WatchRequest, monitor: WatchMonitor = Depends(get_monitor)):
    return await watch_remove(req.mint, monitor)


@router.delete('/watch/{mint}')
async def watch_remove(mint: str, monitor: WatchMonitor = Depends(get_monitor)):
    try:
        monitor.store.remove(mint)
        return monitor.state()
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    except (sqlite3.Error, OSError) as exc:
        raise storage_error(exc) from None


@router.post('/start')
async def watch_start(monitor: WatchMonitor = Depends(get_monitor)):
    try:
        return await monitor.start()
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    except (sqlite3.Error, OSError) as exc:
        raise storage_error(exc) from None


@router.post('/stop')
async def watch_stop(monitor: WatchMonitor = Depends(get_monitor)):
    try:
        return await monitor.stop()
    except (sqlite3.Error, OSError) as exc:
        raise storage_error(exc) from None


@router.post('/scan/{mint}')
async def watch_scan(mint: str, monitor: WatchMonitor = Depends(get_monitor)):
    try:
        return await monitor.scan(mint)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    except (sqlite3.Error, OSError) as exc:
        raise storage_error(exc) from None


@router.get('/history')
async def watch_history(mint: str | None = None, limit: int = Query(10, ge=1, le=50),
                        monitor: WatchMonitor = Depends(get_monitor)):
    try:
        return {'mode': 'READ_ONLY_MONITOR', 'execution_allowed': False,
                'events': monitor.store.history(mint=mint, limit=limit)}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    except (sqlite3.Error, OSError) as exc:
        raise storage_error(exc) from None
