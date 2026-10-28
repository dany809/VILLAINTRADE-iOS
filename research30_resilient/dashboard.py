"""Static HTML thesis board; sanitized data, zero browser scripts or trading actions."""
from __future__ import annotations
from datetime import datetime, timezone
from html import escape
import json
from pathlib import Path
import os
import tempfile
from research30.core import Study
from .service import latest_theses
from .outcomes import evaluate_sampled_outcomes


def render(study:Study, outfile:Path):
    s=study.summary()
    ranks=latest_theses(study.path)
    status_path=study.path.parent/'health.json'
    try: health=json.loads(status_path.read_text(encoding='utf-8'))
    except (OSError,ValueError): health={}
    thesis_outcomes=evaluate_sampled_outcomes(study.path)
    breakdown=[]
    for name,d in thesis_outcomes.items():
        breakdown.append(f'<tr><td>{escape(name)}</td>'
              +''.join(f'<td>{escape(str(d[h]["pair_matched"]))} pair matched / '
                        f'{escape(str(d[h]["samples_eligible"]))} tracked; '
                        f'{escape(str(d[h]["mean_raw_price_change_pct"]))}% mean raw change</td>'
                        for h in ('1h','24h'))+'</tr>')
    rows=[]
    for row in ranks:
        detail=row['detail']
        def safe(txt): return escape(str(txt))
        short=row['mint'][:7]+'…'+row['mint'][-6:]
        reasons='; '.join(detail.get('strengths',[])[:3]) or 'Evidence incomplete'
        risks='; '.join(detail.get('concerns',[])[:2]) or 'Unverified security and execution'
        lenses=', '.join(a['name']+': '+a['view'] for a in detail.get('agents',[]))
        rows.append(f'<tr><td title="{safe(row["mint"])}">{safe(short)}</td>'
                    f'<td><strong>{safe(row["stance"])}</strong></td><td>{int(row["score"])}/100</td>'
                    f'<td>{safe(row["scored_utc"])}</td><td>{safe(reasons)}</td>'
                    f'<td>{safe(risks)}</td><td>{safe(lenses)}</td></tr>')
    phase=str(health.get('state') or 'UNAVAILABLE')
    now=datetime.now(timezone.utc)
    try:
        t=datetime.fromisoformat(str(health.get('last_heartbeat_utc')))
        mins=round((now-t).total_seconds()/60,1)
    except (ValueError,TypeError): mins=None
    unhealthy=mins is None or mins>3
    observation=s.get('last_observation_utc') or 'none'
    metrics=[('Catalog',s['candidates_discovered']),('Priced',s['priced_candidates']),
             ('Quotes stored',s['price_observations']),('Recent ranked',len(ranks)),
             ('Feed errors (historic)',s['fetch_errors'])]
    cards=''.join(f'<div class="card"><b>{escape(str(v))}</b><small>{escape(k)}</small></div>' for k,v in metrics)
    html=f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>VILLAINTRADE / Meme Thesis Research30</title>
<style>:root{{color-scheme:dark}}*{{box-sizing:border-box}}body{{background:#070c16;color:#e8f4ff;font:14px/1.55 system-ui,Segoe UI,sans-serif;margin:0}}main{{max-width:1600px;margin:auto;padding:28px}}h1{{font-size:clamp(25px,4vw,40px);margin:8px 0 2px}}p{{color:#a9bed0}}.tag{{color:#69ceca;font-size:11px;letter-spacing:.2em}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:12px;margin:22px 0}}.card{{background:#101b2b;border:1px solid #243c4f;border-radius:13px;padding:17px}}.card b{{display:block;font-size:27px}}.card small{{color:#9bb6cb}}section{{background:#0e1826;border:1px solid #28405b;border-radius:15px;padding:17px;margin:16px 0}}.warning{{border-left:4px solid #d9a44b;padding:14px;background:#292416;color:#f1d7a0}}.status{{color:{'#ff8989' if unhealthy else '#77e9c7'}}}table{{border-collapse:collapse;width:100%;min-width:1000px}}th,td{{border-bottom:1px solid #254055;padding:12px;text-align:left;vertical-align:top}}th{{color:#91b2c6}}.scroller{{overflow:auto}}.pill{{display:inline-block;border:1px solid #35576b;border-radius:30px;padding:5px 10px;margin:4px}}</style></head><body><main>
<div class="tag">VILLAINTRADE · RESEARCH30 V19 / ORIGINAL STUDY PRESERVED</div><h1>Meme thesis laboratory</h1><p><span class="pill">READ-ONLY</span><span class="pill">SIX RULE-BASED LENSES</span><span class="pill">NO WALLET / NO ORDERS</span></p>
<div class="grid">{cards}</div><section><h2>Research health & continuity</h2><p class="status">Observer: {escape(phase)} · Heartbeat age: {escape(str(mins))} min</p><p>Research window: {escape(str(s['start_utc']))} → {escape(str(s['end_utc']))}</p><p>Last received quote: {escape(str(observation))} · Last completed scan: {escape(str(s.get('last_completed_scan_utc')))}</p><p>Most recent scan: {escape(str(health.get('last_attempt_utc','unknown')))} · Last successful quote scan: {escape(str(health.get('last_success_utc','unknown')))}</p><p>Latest error summary: {escape(str(health.get('source_errors',{})))} · Unrecovered historical collection gaps are NOT filled with synthetic observations.</p></section>
<section><h2>Opportunity ranking — research hypotheses only</h2><p>HIGH_INTEREST / BUILDING_THESIS / UNCONFIRMED / FADE_OR_AVOID reflect measurable participation and tentative meme narrative proxies. A high score is not a prediction that a token will rise.</p><div class="scroller"><table><thead><tr><th>Mint</th><th>Thesis stance</th><th>Score*</th><th>Sample UTC</th><th>Positive evidence</th><th>Concerns</th><th>Six lenses</th></tr></thead><tbody>{''.join(rows) if rows else '<tr><td colspan="7">No verified current pool quotes have been captured by the new observer.</td></tr>'}</tbody></table></div></section>
<div class="warning">*Score is an experimental ranking, NOT a backtested probability or guaranteed return. Provider data, promotional profiles, and buy/sell counts cannot verify organic cultural virality, holder concentration, mint/freeze controls, wash trading or executable fill prices. The original journal correctly stores execution decision HOLD; research stances may be bullish, neutral or bearish. Never turn an idea ranking into automatic real orders.</div>
<section><h2>Does our meme thesis show any edge? Sampled follow-ups</h2>
<p>First occurrence of each stance per mint, then only later pair-matched sampled quotes. Missing and pool-changed observations are NOT silently excluded from the sample count. No fees or execution fills are modeled.</p>
<div class="scroller"><table><thead><tr><th>First research stance</th><th>1-hour observed</th><th>24-hour observed</th></tr></thead><tbody>{''.join(breakdown) if breakdown else '<tr><td colspan="3">No valid follow-up pairs yet.</td></tr>'}</tbody></table></div></section>
<section><h2>Observed follow-ups (not trade PnL)</h2><p>1h: {escape(str(s['outcomes']['1h']))}</p><p>24h: {escape(str(s['outcomes']['24h']))}</p><p>Bias: Latest DexScreener profiles, boosts and community takeovers are promoted/selected lists, not a complete meme-coin launch population. Survival and promotional biases remain.</p></section></main></body></html>'''
    outfile=Path(outfile)
    outfile.parent.mkdir(parents=True,exist_ok=True)
    filename=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=outfile.parent,
             prefix='.vt-research19-',suffix='.tmp',delete=False) as f:
            f.write(html); f.flush(); os.fsync(f.fileno()); filename=Path(f.name)
        os.replace(filename,outfile)
    finally:
        if filename is not None: filename.unlink(missing_ok=True)
    return outfile
