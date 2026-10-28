# VILLAINTRADE Stage 12 — Security Upgrade Report

## Observed risks in the preceding local stage

- The unprotected static UI launcher at port 5500 did not require login; the app previously relied mainly on a backend API access key.
- Earlier frontend code could keep an API access key in browser session storage and configured API URL in local storage.
- Historical CORS configuration permitted an `Origin: null` browser context; now removed.
- The older HTTP LAN static preview was not adequate for safely exposing API-based controls or secrets.
- No password/TOTP session was required for every API endpoint, including diagnostic endpoints.

## Implemented

- Single-origin, loopback-only guarded web application at `http://127.0.0.1:8000/login`.
- Password verifier and TOTP seed stored exclusively in `.security_auth.json` generated *locally*, omitted from the distribution and .gitignored.
- A randomized API access key is initialized locally if it is not already set. It is not returned to the UI.
- SecurityGate ASGI middleware guards every HTTP endpoint, OpenAPI docs, static assets, and special provider-setting endpoints before reaching their handlers.
- Session management: 48-byte random bearer cookie, hashed server-side lookup, HttpOnly, SameSite Strict, inactivity/absolute expiration, logout revocation.
- TOTP 30-second authenticator validation, +/- 1 time step for drift, replay detection within a process, and password PBKDF2 hash.
- Login throttle: 5 failures within 10 min; generic bad-login errors.
- CSRF: required same-origin Origin plus session-bound `X-VT-CSRF` for unsafe methods.
- Security headers including a script-hash CSP (no unsafe-inline JS), no framing, no sniffing, no-store; no websocket access.
- Old 5500 frontend entrypoint no longer serves private files; insecure `--lan` mode exits. API still binds only to loopback.
- Research UI, Phantom read-only connection, planets, PnL and previous Devnet limited lab are retained in `public/index.html`; `index.html` is kept as a compatibility copy but is only authenticated when accessed via secure `/ui/index.html`.

## Explicitly NOT implemented or validated

- HTTPS, reverse-proxy security, mobile remote sign-in, hardware-backed passkeys, password-reset flow.
- Enterprise-grade penetration testing, independent code review, malware-resistant key management.
- Complete runtime integration tests with installed `web3` (package absent in the builder environment).
- Rendering or wallet extension functionality with the browser on the user’s Windows installation.
- Jupiter mainnet swap execution, unrestricted real-money signing, or deployment security on an internet-facing server.

## Verification

- Automated security middleware/login test suite covers deny-by-default, wrong passwords/codes, login rate limit, OTP replay, CSRF, origin validation, logout, and remote request rejection.
- Full local regression suite: 113 tests passed, with prior obsolete tests updated to verify secure launcher and server-only key handling.
- Python compile test and Node syntax checks of HTML inline JavaScript passed.

As a result this is a stronger local design, **not** a verified claim of unhackable or production-ready security.
