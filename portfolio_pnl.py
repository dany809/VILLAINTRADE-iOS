"""Conservative PnL/readiness summary of locally recorded Base transaction attempts.

Real PnL is NOT derivable from the historic schema: actual output fills,
fees, cost basis, and inventory are absent. All unavailable figures are None,
never 0. The endpoint intentionally cannot trade or sign anything.
"""
from collections import Counter


def summarize_trade_journal(rows):
    rows = list(rows)
    statuses = Counter(str(row.get('status') or 'unknown').lower() for row in rows)
    recorded_confirmed = sum(
        1 for row in rows
        if str(row.get('status') or '').lower() == 'confirmed'
        and row.get('tx_hash')
        and row.get('receipt_status') == 1
        and row.get('block_number') is not None
    )
    return {
        'mode': 'REAL_DATA_ONLY',
        'source': 'local_base_transaction_journal',
        'source_chain': 'Base / chain_id_8453',
        'solana_connected_to_accounting': False,
        'as_of': None,
        'currency': 'USD',
        'realized_pnl_usd': None,
        'unrealized_pnl_usd': None,
        'net_pnl_usd': None,
        'fees_usd': None,
        'slippage_usd': None,
        'equity_usd': None,
        'win_rate_pct': None,
        'profit_factor': None,
        'equity_history': [],
        'closed_positions': None,
        'open_positions': None,
        'transaction_attempts': len(rows),
        'recorded_confirmed_transactions': recorded_confirmed,
        'status_counts': dict(statuses),
        'status': 'INSUFFICIENT_VERIFIED_FILLS',
        'limitations': [
            'Recorded receipt confirmations do not establish actual buy/sell fills or net profit.',
            'Historical journal lacks verified output amounts, network fees, cost basis and inventory reconciliation.',
            'Solana Phantom history is not imported; this endpoint does not inspect wallet transactions.',
            'A real PnL figure requires reconciled confirmed fills, costs, holdings and price timestamps.'
        ],
    }
