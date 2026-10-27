"""Offline tests for Stage 11 orbital UI and honest PnL unavailable state."""
from pathlib import Path
from portfolio_pnl import summarize_trade_journal
ROOT=Path(__file__).resolve().parents[1]


def test_empty_journal_does_not_fabricate_zero_profit():
    report=summarize_trade_journal([])
    assert report['transaction_attempts']==0
    assert report['recorded_confirmed_transactions']==0
    for field in ('realized_pnl_usd','unrealized_pnl_usd','net_pnl_usd','fees_usd','slippage_usd','win_rate_pct'):
        assert report[field] is None
    assert report['equity_history']==[]


def test_confirmed_not_mistaken_for_profit_or_verified_wallet():
    rows=[dict(status='confirmed',tx_hash='0xabc',receipt_status=1,block_number=123),
          dict(status='confirmed',tx_hash=None,receipt_status=None,block_number=None),
          dict(status='failed',tx_hash='0xdef',receipt_status=0,block_number=124)]
    report=summarize_trade_journal(rows)
    assert report['recorded_confirmed_transactions']==1
    assert report['transaction_attempts']==3
    assert report['net_pnl_usd'] is None
    assert report['solana_connected_to_accounting'] is False


def test_six_separate_stars_no_planetary_orbit_and_no_btc_poll():
    html=(ROOT/'index.html').read_text(encoding='utf-8')
    js=(ROOT/'assets/agent_command_center.js').read_text(encoding='utf-8')
    assert "Meet your <span>six agents.</span>" in html
    assert "THE AI <strong>ORBIT</strong>" not in html
    assert "vt17-agent-grid" in html
    assert 'function robot(' not in js
    assert 'vt3d-crew-face' not in html
    assert 'const facets=[]' in js and 'function render(canvas,index,t)' in js
    assert 'BTC Reference Price' not in html
    assert 'api.coinbase.com/v2/prices/BTC-USD/spot' not in html
    assert 'loadBTCPrice' not in html
    assert 'id="portfolioPnl"' in html
    assert "api('/portfolio/pnl')" in html
    assert 'app' not in (ROOT/'portfolio_pnl.py').read_text(encoding='utf-8')


def test_only_base_ledger_records_and_no_signer():
    main=(ROOT/'main.py').read_text(encoding='utf-8')
    assert '@app.get("/portfolio/pnl")' in main
    assert 'Depends(verify_api_key)' in main
    assert 'SELECT status, tx_hash, receipt_status, block_number' in main
    assert '/swap/execute' not in (ROOT/'portfolio_pnl.py').read_text(encoding='utf-8')
