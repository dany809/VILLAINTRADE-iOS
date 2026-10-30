# HFM market-clock and chart repair — 2026-10-30

## Evidence and scope

Starting source: `2fca4ea05e4c3f1584ef4eb3a8ae383d43794baf` (main, including the previous MT5 diagnostic repair). This change addresses the reported EURUSD tick/bar clock discrepancy and chart viewport recovery. It does not establish live HFM acceptance or strategy profitability.

The supplied quote had raw timestamp `1793368297.343` and receipt timestamp `1793361097.178032`: a difference of `7200.164968013763` seconds. The first rejected 5-minute candle was `1793361300`, 202.818 seconds ahead. Candle validation stops at the first invalid row; its smaller difference does not establish a different broker offset. Windows time synchronization has **not yet been confirmed by the owner**.

MetaQuotes documents Python ticks/bars as UTC. HFM documents server time as GMT+2 in winter and GMT+3 in summer, changing on the last Sundays of March and October. Those facts and the supplied diagnostic suggest a server-wall-time encoding discrepancy; they do not prove the terminal's epoch interpretation. No automatic offset inference is implemented.

Sources:
- https://www.mql5.com/en/docs/python_metatrader5/mt5copyratesrange_py
- https://www.hfm.com/int/en/trading-instruments/trading-hours

## Implemented behavior

- **UTC remains the default.** Existing installations are not silently converted.
- Wallet & Brokers offers **MT5 market timestamp interpretation** for both credential connection and **Attach signed-in MT5**. The opt-in **HFM server time (GMT+2 / GMT+3)** profile is for a feed confirmed to encode that clock after Windows time is checked.
- Quote and candle normalization retains `provider_timestamp_raw`, `timestamp_basis`, `timestamp_policy`, and `timestamp_offset_seconds`. The existing timestamp field contains interpreted UTC. The UI labels this as user configured, not independently verified.
- Existing future-time, stale-quote, OHLC, chronology, closed-candle and numeric checks remain active. No receipt-time substitution, synthetic prices/candles, or relaxed tolerance is used.
- The seasonal calendar is deterministic. HFM's cited page does not establish the exact switch hour; **the entire last Sunday of March and October is rejected** under this profile. Historical requests spanning those dates can fail rather than silently omit or guess bars.
- New historical research reports retain the selected basis, policy, offset set and a digest of the raw/interpreted timestamp pairs. Shared agent research summaries retain that provenance. Existing report data and normalized OHLCV digests are not rewritten.
- Deal history, history query bounds, account receipt times and recorded historical rows are unchanged. A market-clock selection is not evidence about deal-history encoding. Any independent history error must still be investigated.
- The selected profile survives restart/disconnect. Switching is blocked while monitoring, open paper positions or unresolved submissions could mix timestamp interpretations. Existing paper fills retain their provenance; incompatible marks/closures fail. No prior records are rewritten.
- Rejected connection-policy changes preserve pending proposals and do not initialize the MT5 SDK. Successful connection still invalidates proposals tied to the previous account context.
- Chart **Reset view** restores the visible data range without changing chart type, indicators or drawings. Stored zoom ranges wholly outside current data or malformed ranges are discarded. The bundled Plotly renderer already supports candlesticks; the test now checks real visible SVG candle bodies.

## Owner verification and upgrade

1. In Windows **Settings → Time & language → Date & time**, enable **Set time automatically**, click **Sync now**, and verify success. Time zone display alone is not proof that the UTC clock is correct.
2. With the existing build, retry EURUSD → **Check feed** using the default UTC interpretation. If the error disappears, keep UTC.
3. Install the new verified Windows artifact over the existing application after quitting it. Keep the current workspace: `C:\Users\user\AppData\Roaming\VILLAINTRADE\backend-data`. Do not create a new workspace or delete the database, encryption key or Research30 files. Before manual backup, quit the application and copy the **entire** backend-data folder to a private backup location; never upload it.
4. If the synchronized PC still receives the same HFM server-clock offset, stop monitoring. In **Wallet & Brokers**, choose **HFM server time (GMT+2 / GMT+3)**, retain/select the intended terminal, and use **Attach signed-in MT5** or the existing credential connection. Sensitive connection changes still require fresh authenticated authorization and existing 2FA. Resolve any policy-change block under the old interpretation; do not edit the ledger to bypass it.
5. In **Markets → Forex**, select the exact EURUSD broker symbol, `5m`, then **Load verified market** and **Check feed**. Both quote and candle checks must succeed with actual current observations. Inspect the retained raw and interpreted UTC fields. A normal market closure can still result in stale/unavailable quotes.
6. Set **Chart type → Candles**, then **Reset view**. A Line selection intentionally draws a line. A rejected candle response has no candles to render.
7. Restart VILLAINTRADE and confirm the selected profile, account connection and feed results persist. Compare displayed prices and UTC times with the intended terminal. Do not enable live trading.

If synchronization fails, or current tick/bar evidence does not match the chosen interpretation, keep the failure visible and provide only the sanitized Check feed result. Never move the Windows clock to match the broker or widen freshness limits.

## Verification boundaries

Automated tests use isolated, explicitly simulated SDK/provider fixtures; they include the exact supplied epoch values and native NumPy structured arrays. Browser and native smoke checks use controlled candle fixtures, not live HFM observations. Windows CI must build and test the actual frozen executable, Electron window and installer before publication; its immutable JUnit/acceptance artifacts are the authority for counts and build identity.

The owner's Windows time, actual terminal feed, account history and physical-device chart behavior remain pending. The iPhone source and signing status are unchanged. Live execution remains locked. This repair does not authorize orders or prove a profitable strategy.

## Local verification before Windows packaging

| Check | Result | Evidence type |
|---|---|---|
| Complete backend suite, first run | 1,126 passed; 1 Windows-only skip | Before additive research-provenance correction |
| Complete backend suite, final run | 1,140 passed; 1 Windows-only skip | Linux, isolated fixtures; one existing Starlette deprecation warning |
| Desktop shell regression suite | 42 passed | Node software tests |
| Release verification rejection rules | 82 passed | Python release-gate tests |
| New market-clock and chart controls | 13 passed; no page errors | Actual Chromium/FastAPI; intercepted provider fixtures |
| Existing product browser regressions | 7 passed; no page errors | Actual Chromium/FastAPI; isolated workspace |
| JavaScript syntax and diff whitespace | Passed | Static checks |
| Independent review | Completed; substantive findings repaired and rechecked | Runtime/paper/provenance review, malformed drawings and research-reset preservation |

No test was disabled or weakened. The Linux skip is the platform-specific Windows ACL assertion; Windows CI runs it. Native Windows counts, installer checksums, source commit and backend build identity are recorded in the release's immutable verification evidence after CI. Physical owner acceptance remains pending regardless of those software results.
