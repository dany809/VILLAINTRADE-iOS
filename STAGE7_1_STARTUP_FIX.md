# VILLAINTRADE Stage 7.1 — FastAPI startup fix

## Root cause
Stage 7 `main.py` assumed all entries in `app.routes` expose `.path` when deciding whether to register the read-only Solana wallet balance route. At least one entry in the user's runtime is `_IncludedRouter`, which does not have `.path`. This threw `AttributeError` during import and prevented Uvicorn from starting.

## Exact modification
Only one production line in `main.py` changed:

```diff
-if not any(route.path == "/solana/balance/{address}" for route in app.routes):
+if not any(getattr(route, "path", None) == "/solana/balance/{address}" for route in app.routes):
```

This skips route-like objects without a path without altering existing routes, authentication, agents, wallet signing, or trading logic. Three offline regression tests were added to detect reintroduction of the startup bug. The original Stage 7 ZIP is kept separately as a full pre-change backup.

## Windows instructions
1. Stop the server with Ctrl+C.
2. Make a timestamped backup of your current local main.py (and ideally the entire project folder) BEFORE changes.
3. Copy ONLY this package's `main.py` into your existing `VILLAINTRADE_SAFE_STAGE7` folder; do not overwrite your `.env`, local database, or other working files. Alternatively run Stage 7.1 as a separate directory and point the frontend to it.
4. From the folder containing `main.py`, launch:
   `py -3.12 -m uvicorn main:app --host 127.0.0.1 --port 8000`
5. Check `http://127.0.0.1:8000/openapi.json`; confirm `/auth/check` appears in the JSON.

## Expected warnings
Warnings such as `Optional Solana router unavailable: solana_routes` are **separate** from the crash. They mean the optional Solana source modules aren't installed in the active project directory; Stage 7.1 does not recreate them, and live Solana trading remains unavailable. Do not confuse successful backend startup with verified Solana execution.

## Security
No live execution or key changes were made. Keep `TRADING_ENABLED=false` in `.env`. Do not share `.env` or wallet/private key material.
