"""Independent, read-only Solana Devnet confirmation audit.

Only reads an existing journal and fixed official DEVNET RPC. No keys, signer,
transactions, transfers, or Jupiter integration. It does not trust the journal
as evidence: it compares each recorded signature to a verified chain receipt.
"""
from __future__ import annotations
import json
from pathlib import Path
import re
import sqlite3
from typing import Any
from urllib.parse import quote

from devnet_lab import DEVNET_GENESIS, RpcAdapter, DevnetSafetyError, verify_devnet_self_check_receipt

_BASE58 = re.compile(r'^[1-9A-HJ-NP-Za-km-z]+$')


def _valid_public(value: Any, low: int, high: int) -> bool:
    return isinstance(value, str) and low <= len(value) <= high and bool(_BASE58.fullmatch(value))


def recorded_checks(path: str | Path, limit: int = 3) -> list[dict]:
    """No database file creation, database updates, or secret reads."""
    path = Path(path)
    if not path.is_file():
        return []
    if not isinstance(limit, int) or not 1 <= limit <= 3:
        raise ValueError('Invalid audit limit')
    db_uri = path.resolve().as_uri() + '?mode=ro'
    with sqlite3.connect(db_uri, uri=True, timeout=5) as conn:
        rows = conn.execute('''SELECT signature,detail_json FROM devnet_runs
            WHERE event='CONFIRMED' ORDER BY id DESC LIMIT ?''', (limit,)).fetchall()
    result=[]
    for sig, raw in rows:
        try:
            details=json.loads(raw)
        except (TypeError, ValueError):
            details={}
        wallet=details.get('wallet_address') if isinstance(details, dict) else None
        result.append({'signature':sig, 'wallet_address':wallet})
    return result


async def audit_verified_journal(path: str | Path, rpc: RpcAdapter | None = None) -> dict:
    records = recorded_checks(path)
    if not records:
        return {'status':'NO_RECORDED_CONFIRMED_CHECKS', 'network':'solana-devnet',
                'checked':0,'verified':0,'results':[], 'signing':False,'broadcast':False}
    rpc = rpc or RpcAdapter()
    # No RPC other than preapproved read methods. Do not infer cluster from URL alone.
    try:
        genesis=await rpc.call('getGenesisHash')
    except Exception:
        return {'status':'RPC_UNAVAILABLE', 'network':'solana-devnet',
                'checked':0, 'verified':0, 'results':[], 'signing':False,'broadcast':False}
    if genesis != DEVNET_GENESIS:
        return {'status':'WRONG_CLUSTER', 'network':'unverified',
                'checked':0, 'verified':0, 'results':[], 'signing':False,'broadcast':False}

    results=[]
    seen=set()
    for record in records:
        sig=record['signature']; wallet=record['wallet_address']
        row={'signature':sig if _valid_public(sig, 80, 90) else None,
             'verified':False, 'reason':'UNVERIFIED'}
        if not _valid_public(sig, 80, 90) or sig in seen:
            row['reason']='INVALID_OR_DUPLICATE_SIGNATURE'
        elif not _valid_public(wallet, 32, 44):
            row['reason']='WALLET_NOT_RECORDED_IN_LEGACY_JOURNAL'
        else:
            try:
                status=await rpc.call('getSignatureStatuses', [[sig],{'searchTransactionHistory':True}])
                item=status['value'][0]
                if not isinstance(item,dict) or item.get('err') is not None or item.get('confirmationStatus') not in ('confirmed','finalized'):
                    row['reason']='NOT_CONFIRMED_ON_CHAIN'
                else:
                    receipt=await rpc.call('getTransaction',[sig,{
                        'encoding':'json','commitment':'confirmed','maxSupportedTransactionVersion':0}])
                    verified=verify_devnet_self_check_receipt(receipt,wallet,sig)
                    row.update({'verified':True,'reason':'ON_CHAIN_RECEIPT_VERIFIED',
                                'slot':verified['slot'],'fee_lamports':verified['fee_lamports']})
            except (DevnetSafetyError, TypeError, KeyError, IndexError, ValueError):
                row['reason']='RECEIPT_UNAVAILABLE_OR_MISMATCH'
            except Exception:
                row['reason']='RPC_UNAVAILABLE'
        results.append(row)
        if isinstance(sig,str):seen.add(sig)
    count=sum(row['verified'] is True for row in results)
    return {'status':'ALL_VERIFIED' if count==len(results) else 'PARTIALLY_VERIFIED_OR_UNVERIFIED',
            'network':'solana-devnet','checked':len(results),'verified':count,
            'results':results,'signing':False,'broadcast':False}
