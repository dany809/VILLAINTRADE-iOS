"""Review-consent UI regression checks, no unattended wallet signing."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_session_scoped_phantom_review_is_off_by_default():
    html = (ROOT/'index.html').read_text(encoding='utf-8')
    assert 'id="phantomReviewToggle" type="checkbox" disabled' in html
    assert 'id="phantomReviewBadge"' in html
    assert 'id="phantomReviewOpenAgents" disabled' in html
    assert 'let reviewEnabled = false;' in html
    assert 'reviewToggle.checked = connected && reviewEnabled;' in html
    assert 'reviewEnabled = false;' in html.split('function resetConnection(text)',1)[1]
    assert 'if (nextAddress !== publicAddress)' in html
    assert "handlerProvider?.on?.('disconnect'" in html
    assert "handlerProvider?.on?.('accountChanged'" in html


def test_wallet_consent_is_not_signature_authority():
    html = (ROOT/'index.html').read_text(encoding='utf-8')
    js = (ROOT/'assets/solana_workbench.js').read_text(encoding='utf-8')
    assert 'DOES NOT authorize automated spending' in html
    assert 'No signing or automatic spending is enabled.' in html
    assert "'villaintrade:wallet-review'" in html
    assert "'villaintrade:wallet-review'" in js
    assert 'walletReview.textContent' in js
    # The newly added consent block must never invoke Phantom's signer.
    new = html.split('const reviewToggle = get("phantomReviewToggle")', 1)[1].split('function getWalletApiBase()',1)[0]
    assert 'signAndSendTransaction' not in new
    assert 'signTransaction' not in new
    assert 'sendRawTransaction' not in new


def test_stage11_frontend_keeps_orbit_pnl_and_public_snapshot():
    html = (ROOT/'index.html').read_text(encoding='utf-8')
    assert html == (ROOT/'public/index.html').read_text(encoding='utf-8')
    assert (ROOT/'assets/solana_workbench.js').read_bytes() == (ROOT/'public/assets/solana_workbench.js').read_bytes()
    assert 'id="portfolioPnl"' in html
    assert 'id="pnlRealized"' in html
    assert 'Meet your <span>six agents.</span>' in html
    assert 'BTC Reference Price' not in html
    assert 'Coinbase' not in html
