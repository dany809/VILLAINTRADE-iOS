/* Read-only, backend-sourced Solana research display. No signing, swapping or wallet usage. */
(() => {
  'use strict';
  const form = document.getElementById('vt-research-form');
  if (!form) return;
  const input = document.getElementById('vt-research-mint');
  const status = document.getElementById('vt-research-state');
  const out = document.getElementById('vt-research-results');
  const escape = (s) => String(s ?? '—').replace(/[&<>"']/g, c =>
    ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  function updateAgentPreview(agents, mint, observedAt) {
    // A supplemental analysis event. It is not a trading-status update.
    window.dispatchEvent(new CustomEvent('villaintrade:research-readonly', {detail:{agents,mint,observedAt}}));
  }
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const mint = input.value.trim();
    if (!/^[1-9A-HJ-NP-Za-km-z]{32,44}$/.test(mint)) {
      status.textContent = 'Invalid Solana mint address.';
      out.textContent = '';
      return;
    }
    status.textContent = 'Reading public Solana pair observations…';
    out.textContent = '';
    try {
      if (typeof window.api !== 'function') throw new Error('Backend API helper unavailable');
      const result = await window.api(`/solana/research/${encodeURIComponent(mint)}`);
      if (result?.mode !== 'READ_ONLY_RESEARCH' || result?.execution_allowed !== false ||
          result?.decision !== 'HOLD' || !Array.isArray(result.agents)) {
        throw new Error('Unsupported research response; refuse to render ambiguous trading state');
      }
      status.textContent = `READ ONLY · ${result.agents.length} agents · HOLD · No order generated`;
      out.innerHTML = `<div class="vt-research-meta">Source: ${escape(result.source)}<br>
        Observation fetched: ${escape(result.observed_at)} · Exchange tick verified: NO<br>
        Pair: ${escape(result.market?.pair)} · Spot reference: ${escape(result.market?.price_usd)} USD<br>
        ${escape(result.decision_reason)}</div>` +
        result.agents.map((a) => `<div class="vt-research-agent">
        <div class="vt-research-name">${escape(a.name)} <span>HOLD · ${escape(a.severity)}</span></div>
        <div>${escape(a.observation)}</div>
        <small>BLOCKERS: ${escape((a.blockers || []).join(' | '))}</small></div>`).join('');
      updateAgentPreview(result.agents, result.market?.mint, result.observed_at);
    } catch (error) {
      // Never show keys or entire upstream responses in the page.
      status.textContent = 'Research unavailable. Check backend and API connection.';
      out.textContent = 'No validated observations or execution signals available.';
    }
  });
})();
