"""Static research report. No JavaScript, wallet calls, or trading actions."""
from __future__ import annotations
from html import escape
import os
from pathlib import Path
import tempfile
from .core import Study


def build(study: Study, outfile: str | Path):
    s = study.summary()
    snapshots = study.latest_observations()
    lines = []
    for row in snapshots:
        mint = row['mint']
        agents = row['analysis']['agents']
        descriptions = ' | '.join(x['name']+': '+x['severity'] for x in agents)
        lines.append(f'<tr><td title="{escape(mint)}">{escape(mint[:8])}…{escape(mint[-6:])}</td>'
                     f'<td>{escape(row["observed_utc"])}</td><td>${row["price_usd"]:.9g}</td>'
                     f'<td>${row["liquidity_usd"]:,.0f}</td><td>HOLD</td><td>{escape(descriptions)}</td></tr>')
    metrics = ''.join(f'<div class="metric"><b>{escape(str(v))}</b><span>{escape(k.replace("_", " "))}</span></div>'
                      for k,v in [('candidates_discovered',s['candidates_discovered']),
                                  ('priced_candidates',s['priced_candidates']),
                                  ('price_observations',s['price_observations']),
                                  ('fetch_errors',s['fetch_errors']),
                                  ('days_elapsed',s['days_elapsed'])])
    outcome_lines=[]
    for horizon, d in s['outcomes'].items():
        coverage=(f"{d['covered_tokens']} observed · {d['pending_tokens']} pending · "
                  f"{d['missing_followup_tokens']} past-deadline missing · "
                  f"{d['pair_changed_tokens']} pair-changed · "
                  f"{d['never_priced_tokens']} never priced")
        change = ('No pair-matched follow-up samples' if d['mean_observed_price_change_pct'] is None else
                  f"{d['mean_observed_price_change_pct']}% mean raw pair-matched price change")
        outcome_lines.append(f'<div class="outcome"><b>{escape(horizon)}</b><span>{escape(coverage)}</span><span>{escape(change)}</span></div>')
    error_lines = ''.join(f'<li>{escape(k)}: {int(v)}</li>' for k,v in s['error_categories'].items())
    html=f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>VILLAINTRADE / 30-day research</title><style>
:root{{color-scheme:dark}}*{{box-sizing:border-box}}body{{margin:0;background:#070e1a;color:#e6efff;font-family:Inter,Segoe UI,Arial,sans-serif}}
main{{max-width:1200px;margin:0 auto;padding:32px 18px}}h1{{font-size:clamp(26px,4vw,40px);margin:12px 0}}h2{{font-size:18px}}p{{color:#94a7c2;line-height:1.55}}
.tag{{font-size:12px;color:#6cc4ff;letter-spacing:.17em;font-weight:700}}.pill{{display:inline-block;border:1px solid #465a72;border-radius:30px;padding:8px 12px;color:#cde7ff;font-size:12px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin:24px 0}}
.metric,.outcome,.panel{{background:#101b2b;border:1px solid #203349;border-radius:16px;padding:19px}}.metric b{{display:block;font-size:29px;margin-bottom:8px;color:#e7f5ff}}
.metric span,.outcome span{{display:block;font-size:12px;color:#94a7c2;margin-top:8px}}.outcomes{{display:grid;grid-template-columns:1fr 1fr;gap:12px}}
.table{{overflow:auto}}table{{border-collapse:collapse;width:100%;min-width:780px;font-size:12px}}th,td{{padding:14px 12px;text-align:left;border-bottom:1px solid #1e3044;vertical-align:top}}th{{color:#89a6c9}}td:last-child{{min-width:260px}}
.notice{{margin:24px 0;border-left:3px solid #d5a346;background:#1b1b1a;padding:15px;line-height:1.5;color:#d8c69a}}
@media(max-width:650px){{.outcomes{{grid-template-columns:1fr}}}}
</style></head><body><main><div class="tag">VILLAINTRADE / RESEARCH30 · DATA QUALITY PATCH</div>
<h1>30-day market observatory</h1><p><span class="pill">READ ONLY · NO TRADES</span> <span class="pill">SIX RULE-BASED RESEARCH LENSES</span></p>
<div class="grid">{metrics}</div><section class="panel"><h2>Study window</h2><p>Start: {escape(str(s['start_utc']))} · End: {escape(str(s['end_utc']))}</p>
<p>Completion: {escape(str(s['completed']))} · Last completed scan: {escape(str(s['last_completed_scan_utc']))} · Last collected quote: {escape(str(s['last_observation_utc']))}</p>
<p>Source: public DEX Screener token profiles and pools. Third-party response time is NOT a verified trade tick.</p>
<p>Pair-switch events observed: {int(s['pair_switch_events'])} (pair-changed samples are never compared against another pool).</p></section>
<h2>1-hour and 24-hour follow-up observations</h2><div class="outcomes">{''.join(outcome_lines)}</div>
<div class="notice">Missing means AFTER the follow-up deadline; pending means not yet due. Tokens with no initial price stay in coverage denominator. Pair changes are not price returns. No live trades, AI model win rates, or financial profits are measured.</div>
<h2>External data errors</h2><div class="panel"><ul>{error_lines or '<li>No classified external-data errors recorded</li>'}</ul></div>
<h2>Latest research records</h2><div class="panel table"><table><thead><tr><th>Public mint</th><th>Last observation UTC</th><th>Provider price</th><th>Liquidity</th><th>Decision</th><th>Six research assessments</th></tr></thead>
<tbody>{''.join(lines) if lines else '<tr><td colspan="6">No observations available yet.</td></tr>'}</tbody></table></div>
<p>Market candidate profiles are a biased sample, NOT all new meme coins. Research30 does not connect to Phantom, AI model providers, transaction routing, or VILLAINTRADE's original dashboard.</p>
</main></body></html>'''
    out=Path(outfile)
    out.parent.mkdir(parents=True, exist_ok=True)
    # A reader never sees a partially written HTML report.
    tmp_path=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',prefix='.research30-',suffix='.tmp',
                                         dir=out.parent,delete=False) as tmp:
            tmp.write(html)
            tmp.flush()
            os.fsync(tmp.fileno())
            tmp_path=Path(tmp.name)
        os.replace(tmp_path,out)
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
    return out
