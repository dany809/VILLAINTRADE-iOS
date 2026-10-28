# Desktop R1 — release record

## Implemented

- Desktop navigation and visual hierarchy unified in a warm graphite/copper theme.
- Original v11 Canvas planet renderer extracted from VILLAINTRADE_SOVEREIGN_V11_AGENTS_SINGLE_FILE.html and integrated locally. No iframe, CDN, or fabricated activity feed. Six agent controls map to existing Alpha–Foxtrot identities and documented backend roles.
- New authenticated Research30 endpoint reads one consistent SQLite snapshot in `mode=ro` with query-only protection. It reuses existing outcome definitions and never initializes a database or restarts a study. Missing, unstarted, stale and completed states are distinct.
- Groq status refreshes when provider settings change and when entering War Room. The optional local-model probe no longer delays the initial cloud-provider status.
- Missing numbers render as unavailable instead of silently becoming zero.
- Added the missing pytest-asyncio dependency to the supplied test environment.
- Added PowerShell setup/start/verification and an optional configuration importer that refuses overwrites, snapshots journals, rolls back incomplete target installs, and leaves original files unchanged.

## Verification performed

- 267 Python tests passed, including the inherited suite and six new journal/import tests. One dependency deprecation warning remains.
- 17 JavaScript scripts passed Node syntax checks.
- Actual local backend with password/TOTP session, CSRF and CSP enabled: automated Chromium checks passed at 1600×1000.
- Fifteen navigation destinations switched correctly. V11 renderer initialized; agent selection and workstation navigation worked. Research30 fixture summary loaded. CSV text remained intact across research/validation navigation. No uncaught JavaScript errors, CSP console errors, or horizontal page overflow in that pass.
- Overview and agent screens visually inspected. Browser tests used an isolated temporary test account and journal; no user data or credentials were packaged.
- The existing backend source checksum manifest now records the explicit main.py router addition; it is a current-release integrity check, not a claim that main.py was unchanged. Other execution modules were not modified.

## Not verified / not implemented

Windows PowerShell execution, your PC's provider configuration, live Groq response quality, live network data, Phantom extension behavior, real funds, and actual Devnet transactions were not tested here. Tests used offline fixtures or isolated local data. This is not a zero-bug guarantee.

Mainnet execution remains disabled. No new autonomous trading strategy, automatic swaps, broker connection, verified real-money PnL engine, or persistent automated paper-trading scheduler is included. Existing historical research and browser-local paper controls retain their original limitations. The 30-day collector remains a separate process; the Observatory reads its output.
