/* VILLAINTRADE Stage 5 · Phantom PUBLIC address connection only.
 * Absolutely no signMessage, signTransaction, swap, transfer or token approvals.
 */
(() => {
    'use strict';

    const $ = id => document.getElementById(id);
    const status = $('phantomStatus');
    const addressDisplay = $('phantomAddress');
    const balanceDisplay = $('phantomBalance');
    const connectButton = $('phantomConnect');
    const refreshButton = $('phantomRefresh');
    const disconnectButton = $('phantomDisconnect');
    const diagnostics = $('phantomDiagnostics');
    if (![status, addressDisplay, balanceDisplay, connectButton,
          refreshButton, disconnectButton, diagnostics].every(Boolean)) {
        console.warn('Phantom wallet controls absent; skipping wallet UI.');
        return;
    }

    let provider = null;
    let address = null;
    let busy = false;
    let generation = 0;
    const pubkeyPattern = /^[1-9A-HJ-NP-Za-km-z]{32,44}$/;

    function message(text, kind = 'info') {
        status.textContent = text;
        status.style.color = kind === 'error' ? '#ff8396' : '';
    }
    function setButtons() {
        connectButton.disabled = busy || !!address;
        refreshButton.disabled = busy || !address;
        disconnectButton.disabled = busy || !address;
    }
    function apiBase() {
        // Match the existing dashboard Settings key (not the stale apiBaseUrl/apiUrl keys).
        let configured = '';
        try { configured = localStorage.getItem('villaintrade_api_url') || ''; } catch (_) {}
        return (configured || 'http://127.0.0.1:8000').trim().replace(/\/+$/, '');
    }
    function candidateProvider() {
        const primary = window.phantom?.solana;
        const legacy = window.solana;
        if (primary?.isPhantom && typeof primary.connect === 'function') return primary;
        if (legacy?.isPhantom && typeof legacy.connect === 'function') return legacy;
        return null;
    }
    function environmentDiagnostics() {
        const protocol = window.location.protocol;
        const host = window.location.hostname;
        if (protocol === 'file:') {
            return 'This page is open as file://. Run a local HTTP server and open http://127.0.0.1:5500/index.html in the same browser profile as Phantom.';
        }
        if (protocol === 'http:' && !['localhost', '127.0.0.1'].includes(host)) {
            return 'Phantom requires a secure webpage (HTTPS) or local development at localhost / 127.0.0.1.';
        }
        if (!window.isSecureContext) {
            return 'This browser context is not secure. Use HTTPS or localhost.';
        }
        return 'No Phantom Solana provider detected. Ensure the Phantom extension is installed, enabled for this site, and active in this browser profile, then reload the page. Embedded browsers may not support extensions.';
    }
    function showDiagnostics() {
        const installed = !!candidateProvider();
        diagnostics.textContent = `Page: ${window.location.protocol}//${window.location.host || 'local file'} · Secure: ${window.isSecureContext ? 'yes' : 'no'} · Phantom extension: ${installed ? 'detected' : 'not detected'}`;
    }
    function reset(reason = 'Wallet disconnected.') {
        generation++;
        address = null;
        addressDisplay.textContent = 'Not connected';
        balanceDisplay.textContent = '—';
        message(reason);
        setButtons();
        showDiagnostics();
    }
    function acceptPublicAddress(value) {
        const text = value?.toString?.() || '';
        if (!pubkeyPattern.test(text)) throw new Error('Phantom returned an invalid Solana public address.');
        address = text;
        addressDisplay.textContent = text;
        balanceDisplay.textContent = '—';
        setButtons();
        message('Phantom connected (public address only). Loading public balance…');
        void refreshBalance();
    }

    async function refreshBalance() {
        if (!address) return;
        const lookupAddress = address;
        const currentGeneration = ++generation;
        balanceDisplay.textContent = 'Loading…';
        message('Phantom connected. Checking read-only Solana balance…');
        try {
            const response = await fetch(
                `${apiBase()}/solana/balance/${encodeURIComponent(lookupAddress)}`,
                { method: 'GET', cache: 'no-store', signal: AbortSignal.timeout(12000) }
            );
            const payload = await response.json().catch(() => ({}));
            if (!response.ok) {
                const details = typeof payload.detail === 'string' ? payload.detail : `HTTP ${response.status}`;
                throw new Error(details);
            }
            const value = payload.balance_sol ?? payload.sol ?? payload.balance;
            if (typeof value !== 'string' && typeof value !== 'number') {
                throw new Error('Unsupported response format from /solana/balance/{address}.');
            }
            const balance = Number(value);
            if (!Number.isFinite(balance) || balance < 0) throw new Error('Invalid public balance.');
            if (currentGeneration !== generation || lookupAddress !== address) return;
            balanceDisplay.textContent = `${balance.toLocaleString(undefined, { maximumFractionDigits: 9 })} SOL`;
            message('Connected · Public Solana balance · Read-only (no signing).');
        } catch (error) {
            if (currentGeneration !== generation || lookupAddress !== address) return;
            balanceDisplay.textContent = 'Unavailable';
            const failure = error?.name === 'TimeoutError' ? 'Backend/RPC request timed out.' : String(error?.message || 'Network error');
            message(`Phantom is connected, but the balance could not be read: ${failure}. Check the backend URL in Settings and verify /solana/balance is available.`, 'error');
        }
    }

    function onAccountChanged(key) {
        if (!key) { reset('Phantom disconnected or account removed.'); return; }
        try { acceptPublicAddress(key); }
        catch (error) { reset(String(error.message)); }
    }
    function onDisconnect() { reset('Phantom disconnected.'); }
    function unsubscribeEvents() {
        if (provider && typeof provider.removeListener === 'function') {
            provider.removeListener('accountChanged', onAccountChanged);
            provider.removeListener('disconnect', onDisconnect);
        }
    }
    function subscribeEvents() {
        if (typeof provider?.on === 'function') {
            provider.on('accountChanged', onAccountChanged);
            provider.on('disconnect', onDisconnect);
        }
    }

    async function connectPhantom() {
        if (busy || address) return;
        provider = candidateProvider();
        showDiagnostics();
        if (!provider) { message(environmentDiagnostics(), 'error'); return; }
        busy = true;
        setButtons();
        message('Please approve the public-address connection in Phantom…');
        try {
            // Only requests the public key; never asks for signing or transaction access.
            const result = await provider.connect();
            const key = result?.publicKey || provider.publicKey;
            if (!key) throw new Error('Phantom did not return a public Solana address.');
            unsubscribeEvents();
            acceptPublicAddress(key);
            subscribeEvents();
        } catch (error) {
            const text = error?.code === 4001 ? 'Connection was declined in Phantom.' : String(error?.message || 'Connection failed');
            reset(text);
            message(text, 'error');
        } finally {
            busy = false;
            setButtons();
        }
    }

    async function disconnectPhantom() {
        if (busy) return;
        busy = true;
        setButtons();
        unsubscribeEvents();
        try { await provider?.disconnect?.(); }
        catch (error) { console.warn('Phantom disconnect error:', error?.name || 'Error'); }
        finally { busy = false; reset('Disconnected from Phantom.'); }
    }

    connectButton.addEventListener('click', connectPhantom);
    refreshButton.addEventListener('click', refreshBalance);
    disconnectButton.addEventListener('click', disconnectPhantom);
    window.addEventListener('focus', showDiagnostics);
    setButtons();
    showDiagnostics();
})();
