/* VILLAINTRADE · Stage 6 public-market watchtower.
 * Only authenticated read-only research APIs, no wallet access or trade controls.
 */
(() => {
  'use strict';
  const root = document.getElementById('vt-monitor');
  if (!root) return;
  const el = (id) => document.getElementById(id);
  const form = el('vt-monitor-form');
  const input = el('vt-monitor-mint');
  const watchlist = el('vt-monitor-watchlist');
  const history = el('vt-monitor-history');
  const badge = el('vt-monitor-badge');
  const status = el('vt-monitor-state');
  const startBtn = el('vt-monitor-start');
  const stopBtn = el('vt-monitor-stop');
  let lastEventId = null;
  let busy = false;

  const text = (tag, value, className) => {
    const node = document.createElement(tag);
    node.textContent = String(value ?? '—');
    if (className) node.className = className;
    return node;
  };
  const shorter = (mint) => `${mint.slice(0, 6)}…${mint.slice(-6)}`;
  const valid = (mint) => /^[1-9A-HJ-NP-Za-km-z]{32,44}$/.test(mint);
  async function request(path, options = {}) {
    if (typeof window.api !== 'function') throw new Error('Backend API helper unavailable');
    return window.api(path, options);
  }
  function setBusy(value) {
    busy = value;
    form.querySelector('button').disabled = value;
    startBtn.disabled = value;
    stopBtn.disabled = value;
  }
  function displayError(error) {
    // No upstream messages, tokens, or credentials are ever surfaced.
    const http = error?.httpStatus;
    const reason = String(error?.message || '');
    if (http === 401) {
      status.textContent = 'Wrong or missing API Access Key. Open Settings and enter the key from your local .env.';
      badge.textContent = 'AUTH KEY REJECTED';
    } else if (http === 503 && /auth|authentication|API_ACCESS_KEY|not configured/i.test(reason)) {
      status.textContent = 'Backend API key is not configured. Run setup_local_auth.py locally, restart FastAPI, then save the same key in Settings.';
      badge.textContent = 'AUTH NOT CONFIGURED';
    } else if (http === 404) {
      status.textContent = 'The active backend does not have the watchtower route. Launch the Stage 9 backend.';
      badge.textContent = 'BACKEND VERSION MISMATCH';
    } else {
      status.textContent = 'Monitor unavailable. Check the backend connection, the watchtower API, and local logs.';
      badge.textContent = 'MONITOR UNAVAILABLE';
    }
    badge.classList.remove('is-running');
  }
  function renderWatchlist(mints) {
    watchlist.replaceChildren();
    if (!mints.length) { watchlist.append(text('p', 'Add a token to begin.', 'muted')); return; }
    mints.forEach((mint) => {
      const row = text('div', '', 'vt-monitor-token');
      const addr = text('span', shorter(mint), 'vt-monitor-address');
      addr.title = mint;
      const buttons = text('div', '', 'vt-monitor-token-actions');
      const scan = text('button', 'SCAN NOW'); scan.type = 'button';
      scan.setAttribute('aria-label', 'Request public research observation for ' + mint);
      scan.addEventListener('click', () => action(`/solana/monitor/scan/${encodeURIComponent(mint)}`, {}, 'Scanning public market…'));
      const remove = text('button', 'REMOVE'); remove.type = 'button';
      remove.addEventListener('click', () => action('/solana/monitor/unwatch', {body:{mint}}, 'Removing from watchlist…'));
      buttons.append(scan, remove); row.append(addr, buttons); watchlist.append(row);
    });
  }
  function renderHistory(events) {
    history.replaceChildren();
    if (!events.length) { history.append(text('p', 'No recorded source observations yet.', 'muted')); return; }
    for (const event of events) {
      const success = event.outcome === 'OBSERVED' && event.report?.decision === 'HOLD' &&
          event.report?.execution_allowed === false;
      const item = text('div', '', 'vt-monitor-event' + (success ? '' : ' is-error'));
      item.append(text('strong', `${success ? 'OBSERVED / HOLD' : 'PROVIDER UNAVAILABLE'} · ${shorter(event.mint)}`));
      item.append(text('small', `${event.recorded_utc} · JOURNAL #${event.id}`));
      if (success) {
        item.append(text('div', `${event.report.agents?.length || 0} agent reports · no transaction generated`));
        item.append(text('small', 'Exchange tick timestamp NOT verified · Source retrieval only'));
      } else {
        item.append(text('div', 'No validated analysis available for this scan.'));
      }
      history.append(item);
    }
  }
  function updateState(data) {
    if (data?.mode !== 'READ_ONLY_MONITOR' || data.execution_allowed !== false ||
        !Array.isArray(data.watchlist) || !Array.isArray(data.recent)) throw new Error('Invalid monitor state');
    const running = data.monitor_running === true;
    badge.textContent = (running ? 'OBSERVING' : 'STOPPED') + ' · READ ONLY';
    badge.classList.toggle('is-running', running);
    status.textContent = `${data.watchlist.length} token(s) · ${data.interval_seconds}s interval · Execution disabled`;
    renderWatchlist(data.watchlist);
    renderHistory(data.recent);
    // The scene can pulse only for NEW actual recorded research. The first load
    // establishes a baseline, so historical reports never look like live activity.
    const newest = data.recent[0];
    if (lastEventId !== null && newest && newest.id > lastEventId &&
        newest.outcome === 'OBSERVED' && newest.report?.decision === 'HOLD' &&
        newest.report?.execution_allowed === false && newest.report?.agents?.length === 6) {
      window.dispatchEvent(new CustomEvent('villaintrade:research-readonly', {detail:{
        agents:newest.report.agents, mint:newest.mint,
        observedAt:newest.report.observed_at
      }}));
    }
    if (newest) lastEventId = Math.max(lastEventId || 0, newest.id);
  }
  async function refresh() {
    if (busy) return;
    try { updateState(await request('/solana/monitor/state')); }
    catch (error) { displayError(error); }
  }
  async function action(path, options = {}, message = 'Updating research monitor…') {
    if (busy) return;
    setBusy(true); status.textContent = message;
    try {
      await request(path, {method:'POST', ...options});
      updateState(await request('/solana/monitor/state'));
    } catch (error) { displayError(error); }
    finally { setBusy(false); }
  }
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const mint = input.value.trim();
    if (!valid(mint)) { status.textContent = 'Invalid public Solana mint address.'; return; }
    action('/solana/monitor/watch', {body:{mint}}, 'Adding public mint…');
  });
  startBtn.addEventListener('click', () => action('/solana/monitor/start', {}, 'Starting public observations…'));
  stopBtn.addEventListener('click', () => action('/solana/monitor/stop', {}, 'Stopping observations…'));
  el('vt-monitor-refresh').addEventListener('click', refresh);
  el('vt-monitor-settings').addEventListener('click', () => document.querySelector('.nav-btn[data-page="settings"]')?.click());
  window.addEventListener('villaintrade:auth-updated', refresh);
  refresh();
  setInterval(() => {
    if (document.getElementById('page-agents')?.classList.contains('active')) refresh();
  }, 15000);
})();
