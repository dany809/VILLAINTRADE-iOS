# Source merge and preservation report

Desktop R1 is the primary baseline because it contains the preferred V11 six-agent canvas/world design and the read-only Research30 Observatory. Stage24 is the second supplied baseline; no Stage25 was available.

## Original preservation

- Both ZIPs are retained in `backups/` with their archive SHA256 manifest.
- `docs/ORIGINAL_SOURCE_SHA256.json` records every original file checksum.
- No original account/research database was included; nothing was reset, fabricated or migrated in place.
- Every unique Stage24 file was carried into the merged application, including its offline historical market desks, startup helpers and tests.

## Conflicting files resolved

| Path | Resolution and reason |
|---|---|
| `main.py` | Keep Desktop R1. Its only difference is the additional authenticated `desktop_routes` router. Removing it would lose Research30 journal integration. New final runtime is isolated in its own entry point. |
| `index.html`, `public/index.html` | Keep Desktop R1's exact original V11 world section, Observatory, null-aware financial formatters and provider/page events. Selectively add Stage24's three historical research containers, Forex/Gold navigation, market page metadata, CSS and JavaScript references. Mirrors remain identical. |
| `assets/warroom.js`, `public/assets/warroom.js` | Keep Desktop R1's refreshed provider status handlers; Stage24 instead loses these handlers. |
| `requirements-base.txt` | Keep Desktop R1 superset, which includes required `pytest-asyncio` missing in Stage24. Final runtime dependencies are specified separately. |
| `tests/test_stage23_unified_workspace.py` | Keep Desktop R1 version; it validates the additional Desktop router checksum against the corresponding manifest. |
| `STAGE23_BACKEND_HASHES.txt` | Keep Desktop R1 original manifest because the preserved original backend is Desktop R1. This is historical provenance, not the checksum of newly added final runtime. |

## Historical feature boundaries

The supplied legacy browser includes clearly labeled paper/sandbox research and synthetic-data fixture buttons. They are preserved for source/research compatibility and are not the final primary product mode. They must never be represented as live transactions or returns. The Stage24 offline EMA one-bar holdout is not the nine-step custom strategy and cannot establish profitability. The final primary interface uses live-account adapters, explicit trade approvals, and separately labeled historical research.

The original legacy backend permanently disables Base live execution. Preservation of that guard is intentional: the new approval gateway must not silently activate old direct signing paths. Legacy private-key, RPC and Devnet source compatibility does not verify a production broker connection.

## Verification evidence

`docs/legacy-tests.txt` records the preserved test run and its exact outcome. New runtime tests are recorded separately by the final build report. No real order is submitted for engineering validation.
