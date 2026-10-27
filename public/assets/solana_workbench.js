/* Stage11: authenticated analytical automation. Never signs or broadcasts. */
(() => {
  'use strict';
  const root = document.getElementById('vt-workbench');
  if (!root) return;
  const status = document.getElementById('wb-status');
  const chip = document.getElementById('wb-chip');
  const agentsGrid = document.getElementById('wb-agent-grid');
  const radar = document.getElementById('wb-radar');
  const walletReview = document.getElementById('wb-wallet-review');
  const start = document.getElementById('wb-start');
  const stop = document.getElementById('wb-stop');
  const refresh = document.getElementById('wb-refresh');
  let busy = false;
  const el = (tag, value, cls) => {
    const node = document.createElement(tag);
    node.textContent = String(value ?? '');
    if (cls) node.className = cls;
    return node;
  };
  function notify(value) { status.textContent = String(value); }
  function controls(value) { busy=value; start.disabled=value; stop.disabled=value; refresh.disabled=value; }
  async function request(path, options = {}) {
    if (typeof window.api !== 'function') throw new Error('API unavailable');
    return window.api('/solana/workbench'+path, options);
  }
  function render(data) {
    if (!data || data.mode !== 'AUTOMATED_OBSERVATION_ONLY' || data.live_trading_enabled !== false ||
        data.wallet_signing_supported !== false || !Array.isArray(data.agents) || !Array.isArray(data.observations))
      throw new Error('Unexpected workbench response');
    chip.textContent = data.auto_monitor_enabled ? 'AUTO RESEARCH · ON' : 'AUTO RESEARCH · OFF';
    chip.classList.toggle('wb-on', !!data.auto_monitor_enabled);
    agentsGrid.replaceChildren();
    data.agents.forEach(a => {
      const card = el('div', '', 'wb-agent');
      card.append(el('strong', a.name), el('small', a.role));
      const label = el('label', 'Hypothetical USD reference (no orders)');
      const row = el('div', '', 'wb-field');
      const input = document.createElement('input');
      input.type='number'; input.min='0.01'; input.max='1000'; input.step='0.01';
      input.value=String(a.reference_usd); input.setAttribute('aria-label', `${a.name} hypothetical USD reference`);
      const button = el('button', 'Save', 'btn btn-small'); button.type='button';
      button.addEventListener('click', async () => {
        const value=Number(input.value);
        if (!Number.isFinite(value) || value<0.01 || value>1000 || Math.round(value*100)!==value*100) {
          notify('Enter a hypothetical amount between $0.01 and $1,000.00 with two decimals.'); return;
        }
        button.disabled=true;
        try {
          await request(`/agents/${encodeURIComponent(a.name)}/reference`, {method:'POST',body:{reference_usd:input.value}});
          notify(`${a.name}: research reference saved. No trade or permission was created.`);
        } catch(_){notify('Could not save research reference. Check authenticated backend connection.');}
        finally {button.disabled=false;}
      });
      row.append(input, button); card.append(label,row); agentsGrid.append(card);
    });
    radar.replaceChildren();
    if (!data.observations.length) {
      radar.append(el('p', 'No verified source observations recorded. Add public mint addresses in the Watchtower below.', 'muted'));
    } else {
      data.observations.forEach(o => {
        const row=el('div','', 'wb-alert');
        row.append(el('strong', `${String(o.mint).slice(0,7)}…${String(o.mint).slice(-5)} · HOLD / NO TRADE`));
        row.append(el('small', `${o.observed_utc} · ${o.flags.join(' · ') || 'No additional flags'}`));
        radar.append(row);
      });
    }
    notify(`${data.watchlist.length} watched mint(s) · ${data.monitor_interval_seconds}s interval · Live trading OFF · Wallet signing OFF`);
  }
  async function load() {
    if (busy || document.hidden) return;
    try { render(await request('/state')); }
    catch(_) {chip.textContent='BACKEND UNAVAILABLE';notify('Workbench unavailable; check Backend Connection and API_ACCESS_KEY in Settings.');}
  }
  async function toggle(enabled) {
    if (busy) return;
    controls(true);
    try {
      await request('/automation', {method:'POST',body:{enabled}});
      render(await request('/state'));
    } catch (_) {
      notify('Could not change automated observation. Add at least one token in the Watchtower and check backend authorization.');
    } finally {controls(false);}
  }
  start.addEventListener('click', () => toggle(true));
  stop.addEventListener('click', () => toggle(false));
  refresh.addEventListener('click', load);
  window.addEventListener('villaintrade:auth-updated', load);
  window.addEventListener('villaintrade:wallet-review', event => {
    if (!walletReview) return;
    walletReview.textContent = event.detail?.enabled === true
      ? 'Phantom agent review: ON for this tab. Reports may be viewed, but trades remain blocked. Approving any actual transaction would require a separate Phantom confirmation.'
      : 'Phantom agent review: OFF. No automatic wallet action is permitted.';
  });
  load();
  setInterval(()=>{
    if(document.getElementById('page-agents')?.classList.contains('active')) load();
  }, 20000);
})();
