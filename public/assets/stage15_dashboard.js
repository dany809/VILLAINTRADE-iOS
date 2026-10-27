/* Stage 15 private dashboard. No simulated money, signatures, or trades. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const text = (id, value) => { const el=$(id); if (el) el.textContent=String(value); };
  const safeCount = value => Number.isSafeInteger(value) && value >= 0 ? value : null;
  function resetChart() {
    const svg = $('vt15ChartSvg');
    const placeholder = $('vt15ChartEmpty');
    if (svg) svg.hidden = true;
    if (placeholder) placeholder.hidden = false;
    text('vt15ChartRange', 'NO VERIFIED SERIES');
    $('vt15EquityChart')?.setAttribute('aria-label', 'Equity unavailable until transactions, fees and balances are reconciled');
  }
  function renderEquity(report) {
    resetChart();
    // Never extrapolate or invent a price/equity history from pending receipts.
    if (!report || report.mode !== 'REAL_DATA_ONLY' || report.status === 'INSUFFICIENT_VERIFIED_FILLS') return;
    const history = report.equity_history;
    if (!Array.isArray(history) || history.length < 2 || history.length > 10000) return;
    const amounts = history.map(point => {
      const value = point && typeof point === 'object' ? (point.equity_usd ?? point.equity) : null;
      if (value === null || value === '' || typeof value === 'boolean') return NaN;
      return Number(value);
    });
    if (amounts.some(value => !Number.isFinite(value) || value < 0)) return;
    const minimum = Math.min(...amounts), maximum = Math.max(...amounts);
    const spread = Math.max(maximum-minimum, Math.abs(maximum)*0.04, 0.01);
    const bottom = minimum-spread*.13, top=maximum+spread*.13;
    const points = amounts.map((value,index) => {
      const x = 16+index*(668/(amounts.length-1));
      const y = 194 - (value-bottom)/(top-bottom)*170;
      return [x,y];
    });
    const line = points.map(([x,y],i) => `${i?'L':'M'}${x.toFixed(2)},${y.toFixed(2)}`).join(' ');
    const fill = `${line} L684,220 L16,220 Z`;
    $('vt15EqLine')?.setAttribute('d',line);
    $('vt15EqArea')?.setAttribute('d',fill);
    $('vt15ChartSvg').hidden = false;
    $('vt15ChartEmpty').hidden = true;
    text('vt15ChartRange', `${amounts.length} VERIFIED POINTS`);
    $('vt15EquityChart').setAttribute('aria-label', `Verified equity history, ${amounts.length} points, from ${minimum.toFixed(2)} to ${maximum.toFixed(2)} USD`);
  }
  function renderPnL(report) {
    renderEquity(report);
    const total=safeCount(report?.transaction_attempts);
    const confirmed=safeCount(report?.recorded_confirmed_transactions);
    const statuses=report?.status_counts;
    const failed=safeCount(statuses && typeof statuses==='object' ? (statuses.failed ?? 0) : null);
    const pending=(total!==null && failed!==null && confirmed!==null && total>=failed+confirmed)
      ? total-failed-confirmed : null;
    text('vt15Failed',failed===null?'—':failed);
    text('vt15Pending',pending===null?'—':pending);
    const strip=$('vt15Distribution');
    if(strip) strip.hidden = !(total!==null && total>0 && pending!==null);
    if(strip && !strip.hidden) {
      $('vt15ConfirmedBar').style.flex = `${confirmed} 1 0`;
      $('vt15FailedBar').style.flex = `${failed} 1 0`;
      $('vt15PendingBar').style.flex = `${pending} 1 0`;
      strip.setAttribute('aria-label', `${confirmed} confirmed receipts; ${failed} recorded failures; ${pending} pending or other attempts.`);
    }
    const el=$('pnlNet');
    if (el) {
      const pnl=report?.net_pnl_usd;
      const val=pnl===null || pnl===undefined ? NaN : Number(pnl);
      el.dataset.direction=Number.isFinite(val) ? (val>0?'positive':val<0?'negative':'flat') : 'unavailable';
    }
  }
  function renderDiagnostics(data) {
    const panel=$('vt15DiagGrid');
    if (!panel) return;
    panel.replaceChildren();
    if (!data || data.stage!==15 || !Array.isArray(data.checks)) {
      text('vt15DiagSummary','Diagnostics unavailable. Sign in, then verify the backend is running.');
      return;
    }
    const blocked=data.checks.filter(item=>item?.state==='blocked').length;
    const attention=data.checks.filter(item=>item?.state==='attention'||item?.state==='unknown').length;
    text('vt15DiagSummary',`${data.checks.length} local checks · ${blocked} blocked · ${attention} unverified / attention · ${data.scope==='local_file_and_database_checks_only'?'No remote validation':'Check scope'}`);
    for (const item of data.checks.slice(0,24)) {
      if (!item || typeof item.title!=='string') continue;
      const card=document.createElement('div'); card.className='vt15-diag-card';
      const state=['ok','attention','blocked','unknown'].includes(item.state)?item.state:'unknown';
      card.dataset.state=state;
      const pill=document.createElement('span');pill.className='vt15-diag-state';pill.textContent=state==='ok'?'LOCAL OK':state;
      const name=document.createElement('div');name.className='vt15-diag-name';name.textContent=item.title;
      const detail=document.createElement('div');detail.className='vt15-diag-detail';detail.textContent=String(item.detail||'');
      card.append(pill,name,detail);panel.append(card);
    }
  }
  let pending=false;
  async function refreshDiagnostics(){
    if(pending) return;
    pending=true;
    const btn=$('vt15DiagRefresh');if(btn) btn.disabled=true;
    text('vt15DiagSummary','Checking the protected backend…');
    try {
      if(typeof window.api!=='function') throw Error('Backend unavailable');
      renderDiagnostics(await window.api('/system/stage15/diagnostics'));
    } catch(_) { renderDiagnostics(null); }
    finally { pending=false; if(btn) btn.disabled=false; }
  }
  window.stage15UI={renderPnL, refreshDiagnostics};
  document.addEventListener('DOMContentLoaded',() => {
    resetChart();
    $('vt15DiagRefresh')?.addEventListener('click',refreshDiagnostics);
    refreshDiagnostics();
  });
})();
