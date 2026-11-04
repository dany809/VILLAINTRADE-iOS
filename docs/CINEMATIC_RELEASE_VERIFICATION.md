# Cinematic integrated release — verification boundaries

This release reconciles the supplied Intelligent Council/terminal source with verified repository main, then applies the reference video's visual language to the active desktop application. Exact source provenance and rollback hashes are in [CINEMATIC_BASELINE_VERIFICATION.md](CINEMATIC_BASELINE_VERIFICATION.md). The owner's Windows development directory and installed binary were not accessible; this is the newest reconciled **available** source, not a claim to have inspected that PC.

## Implemented scope

- Original generated dusk-penthouse backdrop, warm translucent glass, floating icon navigation, capsule shortcuts, compact metrics, real journal activity, colored research thesis cards and restrained motion across all eight workspaces. The backdrop is a new 1672×941 WebP (150,130 bytes); no reference-video pixels, frames, audio, creator branding or editing overlays are distributed.
- Unified Agents/War Room, original byte-identical V11 planetary renderer, one BUY / NO BUY / WAIT result, on-demand authenticated Why/evidence and actual stored discussions. Initial specialist assessments, objections, revisions, acknowledgements, memory and synthesis remain backend operations. Six roles do not imply six independent models or six independent sources of evidence.
- Advanced Plotly terminal, 21 periods, 40 studies (including retained prior VWAP/Fibonacci behavior), drawings, layout recovery, source attribution and explicit display/strategy candle boundaries. Stocks/CFDs are research/chart instruments; this does not extend the paper strategy's supported asset classes silently.
- Preserved explicit MT5 clock profiles with raw timestamps and versioned provenance. Market and history policies remain distinct. Account-bound reconnect preflight protects a current terminal session, stored history policy survives restart, and existing active-state/conflict checks remain authoritative.
- Responsive bottom navigation, keyboard controls, SVG icons, reduced-motion/fallback styling, phone inputs at 16px and privacy clearing on logout. The dedicated iPhone app's source behavior remains preserved; its repaired dependency lock passed the native simulator and arm64 device build in run `41377050777`.
- Compatible desktop/mobile dependency repairs, strict reference-media export exclusions and Windows sidecar process-exit verification.

The dashboard activity graph counts timestamps in the currently loaded journal snapshot, grouped by UTC day. It is not an equity curve, total historical count, simulated profit or provider observation. Unavailable accounts, quotes, research journals and AI responses remain unavailable. No demo account, generated conversation or fictional balance is added to the product.

## Source verification and artifact evidence

Local checks are recorded separately from native artifact checks. The release's `VERIFIED-ENGINEERING-REPORT.json`, `ENGINEERING-REPORT.md`, CI JUnit files and verification-evidence ZIP identify the exact source commit, backend build ID, installer checksum and native results. A successful earlier release is never substituted for current build evidence.

Local source-candidate results on 2 November 2026:

| Check | Result | Evidence type |
|---|---|---|
| Complete Python suite | 1,296 passed; 2 Windows-only skips; 6 subtests passed | Linux isolated fixtures; Windows ACL and process-handle tests deferred to native CI |
| Desktop unit suite | 45 passed | Node / real dependency compatibility fixtures |
| Mobile unit suite and production build | 85 passed; build passed | Existing mobile app plus repaired dependency graph |
| Terminal indicators | 50 passed | Deterministic measured indicator fixtures |
| Actual Linux Electron | 42 passed; zero renderer errors | Native development window under Xvfb, real isolated Python backend; not Windows installer evidence |
| Cinematic browser acceptance | Passed; zero page/console errors | Real Chromium/FastAPI, 320/390/768/1440 layouts, six rendered planets, compact verdict/evidence and actual logout; labelled isolated council fixtures |
| Independent visual/privacy review | 9 passed; zero page errors | Actual browser, six populated fixture thesis cards and both mobile layout repairs |
| Existing browser suites | 71 compound checks passed across six suites; zero page errors | Actual Chromium; final27/product7/Council workspace8/Council decision11/terminal offline9/terminal upgrade9 |
| Final delivery/export gates | 97 passed | Media exclusion, source provenance and release-gate regressions |
| Full desktop and mobile npm audits | Zero findings | Installed locked dependency graphs |
| Independent clock/reconnect review | 166 passed | Five independent failure probes plus relevant regression coverage |
| Protected source/function comparisons | 74 unchanged | Byte/function comparisons against verified main |
| Rollback checkpoint | Restored successfully into separate clean checkout | Actual Git bundle clone and tree verification |

Available local validation includes the complete Python suite, desktop/mobile unit suites, 50 indicator checks, mobile production build, full npm audits, actual Chromium/FastAPI navigation/authentication/market/Council tests, isolated failure fixtures, source-export tests and independent review. The report published with the actual release supplies final counts; intermediate local counts can change when additional regression coverage is added.

Native CI must pass before an installer is published: frozen backend startup/restart and native MT5 SDK import, real Electron window, secure remembered-session behavior, occupied-port recovery, actual NSIS install/reinstall/uninstall, and upgrade while preserving isolated database/key/history fixtures. iOS must build on macOS with native origin-policy tests and a separately verified arm64 iPhoneOS binary. An unsigned IPA still needs valid owner signing before installation.

Browser fixtures are clearly labeled engineering records. They exercise chart candles, compact verdicts, evidence expansion, objections, revisions, layout, privacy and error behavior; they are not evidence of successful real Groq/HFM/Phantom access. Research collector/schema, strategy/risk/security cores, native iPhone files and original V11 artwork are covered by the preservation report.

The broader browser run also verified a genuine public Kraken SOL/USD quote and five-minute candles through the backend and chart. That read-only public-data success does not establish HFM account, AI-provider or wallet connectivity. Three older browser scripts initially failed in the polling harness under strict CSP; their identical predicates now use callable functions instead of retry-time eval. Three hardcoded screenshot destinations were made portable. No assertion, timeout or production security policy was weakened. The native Windows build is rerun after these test-source repairs.

## Visual comparison and limits

The complete 9.7-second reference was inspected, including dashboard, chat and colored-project-card scenes. The actual application area is approximately a 16:9 crop within the vertical edited video. Large titles, code/editor fragments, social outro and creator marks are video editing, not application controls. Representative rendered desktop views were compared with those scenes and refined for glass blur, navigation placement, typography, icon rendering and responsive behavior.

The room is newly generated artwork rather than a pixel-identical licensed original. VILLAINTRADE's genuine controls and the required six original worlds replace unrelated reference content. This is a close visual recreation with documented functional adaptations, not a claim of pixel-for-pixel identity. Original camera footage and extracted comparison frames stay outside source and installer payloads.

## Interactive preview

The redesign is the actual application frontend served by the existing FastAPI backend and used by Electron. The local engineering preview was run against an isolated authenticated backend, with live execution disabled and no original Research30 journal connected. It supports real navigation, authentication, saved settings and provider-unavailable states; screenshots are review evidence only.

This cloud session has no authenticated public preview-forwarding capability configured. A loopback address in this cloud workspace is not a downloadable or remotely accessible user preview. Use the verified Windows installer for the complete native interactive experience, or run the source in a separate preview workspace:

```powershell
# From the extracted VILLAINTRADE source directory; Python 3.12 x64 is required.
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-final.txt
$env:VT_DATA_DIR = Join-Path $env:LOCALAPPDATA ('VILLAINTRADE-Cinematic-Preview-' + [guid]::NewGuid().ToString('N'))
$env:VT_PORT = '18921'
$env:VT_ENABLE_LIVE_EXECUTION = 'false'
$env:VT_AI_PROVIDER = 'ollama'
$env:VT_AI_MODEL = ''
$env:VT_RESEARCH30_DB_PATH = Join-Path $env:VT_DATA_DIR 'unconnected-original-study.sqlite'
.\.venv\Scripts\python.exe -m uvicorn final_app:app --host 127.0.0.1 --port 18921
```

Open `http://127.0.0.1:18921` on that same computer and establish a new preview-only password. Do not point this isolated preview at the live workspace or start a replacement research study. Stop with Ctrl+C. The normal installed application manages its backend automatically; these commands are optional source-preview instructions, not routine broker setup.

## Remaining external acceptance

- The owner's exact current Windows source/build identity and private data continuity cannot be inspected from this cloud session. Preserve the working installer and full private database/key pair before upgrading.
- The new frozen binary's HFM terminal attachment, provider-specific clock correctness, actual account/position/history values and physical-device restart require the owner's terminal. Unit fixtures and SDK import do not prove real account connectivity.
- Six successful real AI provider responses require the owner's supported model, valid credential and quota. No credential is present in the release or this session. Outages continue to produce honest abstention.
- Phantom consent/session return and real public balances need owner interaction. No wallet secrets or transaction signing is requested by this redesign.
- Signed iPhone installation, HTTPS/private-network access and physical keyboard/background behavior require owner signing and devices. MacOS simulator success is reported separately.
- Real-money execution stays disabled. A passing application test or simulated trade is not evidence of a profitable strategy.

Upgrade and recovery: follow [CINEMATIC_ROLLBACK.md](CINEMATIC_ROLLBACK.md). Keep the entire private backend-data folder and separately configured original Research30 journal together with their encryption material. None belongs in a source archive, issue comment or release upload.

## Installed recovery follow-up — 4 November 2026

The first final-candidate Windows run, `41377050763` at `0b46311`, passed 1,298 backend tests plus 6 subtests (zero skips), desktop/mobile/indicator checks, audits, actual frozen SDK and lifecycle checks, the native Electron window and NSIS compilation. Its installed executable then failed the forced-crash recovery assertion. That installer was **not published as verified**; a successful compilation was not substituted for installed acceptance.

Review reproduced two supervisor defects independently: a temporary occupied port stopped recovery after one attempt, and the bind probe could retain a reconnecting client socket while waiting to close. The probe now closes accepted sockets immediately; automatic recovery retries only port-unavailable failures within the existing bounded crash budget. It never attaches to or terminates another service, and manual/initial occupied-port errors still fail immediately. Existing nonce/build identity and single-writer checks remain. Repeated operational process errors retain ownership of a still-live backend until its actual exit, and stale callbacks cannot demote a replacement process. The old failure log did not record the internal lifecycle state, so it cannot establish which exact path caused that run; new failed-smoke reports retain only non-secret readiness/PID/phase/build-verification fields.

The follow-up desktop suite passed 50/50 tests, and independent real-process/TCP review passed five adversarial probes. Native publication still requires a fresh successful full Windows run after these repairs, including actual installation, recovery, upgrade and data-preservation checks. The release artifact's generated engineering report is authoritative for that subsequent result. No timeout, meaningful assertion, CSP or security gate was weakened.

## Measured rendering

On 2 November, actual cloud headless Chromium with frontend assets at `0b46311` and a warm isolated development API took 1.807 seconds to show login in a fresh browser. Across 48 transitions through all eight workspaces, median navigation was 112 ms, p95 184 ms and maximum 246 ms, including Playwright and two animation frames. Post-GC counts remained 2,777 DOM nodes, 284 listeners and two canvases in all six cycles; heap grew approximately 243 KB and then plateaued. There were zero page errors or failed requests.

The existing Plotly bundle dominated cold resource bytes (4.84 MB); the new scene is 150 KB. Visible V11 animation sampled approximately 30 callbacks per second in cloud software rendering. These measurements do not claim physical-PC GPU/60 fps performance, frozen-backend startup timing or every final backend change loaded into the already-warm development API. Native startup and recovery measurements belong to the actual installer reports.

## Accepted native artifacts — 4 November 2026

Windows run `41857500390` passed at runtime commit `e307418cbdcb7358d632acd6cefc7b97ff7715e0`: 1,298 backend tests plus 6 subtests, 16 packaging regressions, 50 desktop, 85 mobile and 50 indicator tests. Actual native Electron passed 44 checks; the installed executable passed 45, including forced-crash recovery. NSIS clean installation, reinstall, uninstall and an actual 20.0.0-to-21.0.0 upgrade preserved isolated journal, Research30, encryption-key, preferences and remembered-session fixtures. The frozen 64-bit executable imported official MetaTrader5 5.0.6231. Both complete npm audits reported zero vulnerabilities. No real provider credentials or orders were used.

Successful iOS run `41377050777` at `0b46311` passed 85 web tests, 5 native tests, simulator compilation and arm64 iPhoneOS compilation. Its unsigned IPA is reused only after the existing strict gate verifies unchanged mobile, branding and shared Plotly sources through the release source. Replacement run `41857500225` was canceled before any build step because GitHub hosted macOS runners were unavailable; that run is not counted as successful. Owner signing and physical-device acceptance remain pending.

Publisher run `41861336883` correctly withheld publication when pytest 9.1.1's JUnit aggregate included six successful `unittest.subTest` results without corresponding testcase elements. The delivery-only repair corroborates those exact counts against the authenticated successful Windows job log. It still requires the minimum number of actual testcase elements, rejects failures/errors/skips and inconsistent totals, and never accepts an unexplained count difference. Runtime artifacts are unchanged. The published engineering report identifies the accepted publisher and final source commit separately from the tested runtime commit.
