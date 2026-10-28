"""Auditable, non-ML research lessons from observations already recorded.

A repeated data-quality failure is not evidence of a price prediction.
The only authorized decision remains HOLD. Never auto-promote to BUY.
"""
from collections import Counter


def summarize_observations(events: list[dict]) -> dict:
    count = Counter()
    per_mint = {}
    for item in events:
        mint = item.get('mint')
        if not isinstance(mint, str):
            continue
        if item.get('outcome') != 'OBSERVED':
            reason = 'PROVIDER_UNAVAILABLE'
        else:
            report = item.get('report') or {}
            if report.get('decision') != 'HOLD' or report.get('execution_allowed') is not False:
                reason = 'UNTRUSTED_REPORT'
            else:
                reasons = [str(a.get('severity') or 'UNKNOWN') for a in report.get('agents', []) if isinstance(a, dict)]
                reason = 'SECURITY_UNVERIFIED' if 'SECURITY_UNVERIFIED' in reasons else 'REVIEW_REQUIRED'
        count[(mint, reason)] += 1
        per_mint[mint] = per_mint.get(mint, 0) + 1
    cases = [{'mint': mint, 'reason': reason, 'observations': n,
              'rule': 'HOLD_AND_REQUIRE_NEW_VERIFIED_EVIDENCE',
              'repeat_problem': n > 1}
             for (mint, reason), n in sorted(count.items())]
    return {'mode': 'EVIDENCE_AND_RECURRENT_FAILURE_REVIEW',
            'cases': cases, 'unique_mints': len(per_mint),
            'note': 'Not AI training or proof that an identical mistake can never recur.'}
