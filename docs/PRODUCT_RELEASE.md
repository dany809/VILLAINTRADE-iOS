# VILLAINTRADE 21 — preserved stabilization inventory

This inventory records the earlier stabilization work retained by the cinematic release. Its historical source/check counts are not current native-build certification. For the current reconciled source, redesign, verification and rollback, start with [CINEMATIC_RELEASE_VERIFICATION.md](CINEMATIC_RELEASE_VERIFICATION.md) and the exact artifact report published in Releases.

## Source of truth and architecture

This release continues `062883b70fdf8c98eb6d6ee1a06406e00ca3e78e`, the prior tested stabilization source. Remote branches, open PRs1–3, local worktrees and uploaded source were reconciled. No newer uncommitted Windows connector repair was found. Before changes,591 tracked source files were copied and individually SHA-256 verified in a recoverable checkpoint. Prior release assets and Git history remain available. The source/build IDs in each new artifact and the release report identify the actual tested version.

The owner's installed executable, selected data directory and terminal cannot be inspected from this cloud session: no physical Windows mount, VPN or owner credentials are available. A previous CI installer is evidence of that artifact only. In Desktop settings, inspect the selected workspace and embedded source/build ID to identify your actual installation.

| Active component | Responsibility |
|---|---|
| `apps/desktop/src/main.cjs` + supervisor | One Electron app and managed backend; native settings/tray, DPAPI, recovery |
| `resources/backend/villaintrade-backend.exe` | Frozen `backend_host.py`; workspace owner lock, backup, local API process |
| `final_app:app` + `vtcore/runtime.py` | Authenticated API, account monitoring, paper, agents and Research30 coordination |
| `public/final.html` + assets | Preserved V11 planets, War Room, Plotly, all markets, broker/wallet, strategy, security |
| `vtcore/brokers.py`/`market.py` | Official MT5 worker and supported broker/public provider adapters |
| `research30_resilient` + `vtcore/research19.py` | Original journal, collector ownership/checkpoints, observed research and uncertainty |
| `apps/mobile` | Dedicated Capacitor/iOS UI, Keychain; same backend via private HTTPS and `/api/v1` |
| `.github/workflows/windows.yml`, `ios.yml` | Native builds/tests; release publisher accepts verified artifacts only |

The normal installed path needs no manual Python server/browser. Desktop chooses the original workspace; a new default is Electron's per-user `backend-data`. `desktop-settings.json` records the selected path. `villaintrade.sqlite` and **matching `master.key`** must stay together. Research30 is a separately selected original journal; it is never silently replaced. The phone stores only an origin-bound session, not broker/model keys.

## Working inventory

| Workflow | Implementation and validation boundary |
|---|---|
| Startup/restart/update workspace | Managed process, exact frozen payload/build identity, occupied-port recovery, Unicode/space paths, backup and retained workspace; actual20.0.0→21.0.0 upgrade preserves authenticated DPAPI workspace, key, original rows and synthetic study; native Windows gates required before publication |
| Auth/remembered login | Opt-in DPAPI revocable device credential, server expiry/revocation, fresh password/2FA for sensitive changes; transaction races and stale responses covered |
| HFM/MT5 | Dedicated native worker, terminal selection, account pinning before/after operations, real read-only diagnostics, fees/history and native economics; real owner terminal acceptance pending |
| Markets | Provider source/cache/history timestamps, closed candles, stale/invalid failure states, exact broker instruments; public Kraken read-only browser evidence; owner Forex/Gold feed pending |
| Strategy/research | Existing measured multi-timeframe candle proxies; chronological replay, net entry economics and incomplete data rejection; no claim of true order-book flow or established edge |
| Paper lifecycle | Persistent deduped entry→mark→exit→net ledger; fixed costs, quote/provider chronology, units, current exposure and stale valuation gates; controlled fixtures explicitly simulated |
| Six roles/War Room | Distinct shared-evidence roles, genuine structured provider responses or honest abstention; quota/cooldown/response validation fixtures; credentialed six-role acceptance pending |
| Research30 | Original dates/history/checkpoints preserved; collector lease survives pending writes; event loop remains responsive; real owner journal comparison pending |
| Phantom | In-app read-only dialog + supported official extension approval handoff; public balances; owner approval/RPC comparison pending; no signing/seed collection |
| iPhone | HTTPS contract/session/Keychain, stale-response and replay protection, real DOM workflow fixtures, native build/XCTest gates; signing and physical-device acceptance pending |
| Execution | Production submission disabled, malformed/partial/ambiguous confirmations remain unresolved in isolated gateway tests; no real transactions |
| Alerts/updates | Foreground/local notifications and honest unavailable update status. Remote APNs, Windows Hello and publisher-signed automatic updates are not implemented capabilities |

## Root causes addressed in this release

- Global MT5 account state could change between account polling and positions/history reads. Account identity is checked around each native observation, and a timed-out/cancelled call cannot accumulate queued operations. Actual terminal fees/currency are retained; unavailable commissions stay unknown.
- Paper entry used the pre-consensus price, exit economics could change with configuration, old observations could overwrite newer marks, source changes could close another provider's position, and entry-price exposure understated a winning position. All are rejected or calculated from persisted verified observations. Old aliases cannot reopen already-consumed setups. The UI uses authoritative contract-aware PnL and marks stale valuations.
- Backtest entry gaps could violate configured net reward/risk. Chronological fills now revalidate costs and ratio; forced accounting fixtures specify their permissive criterion explicitly rather than weakening production defaults.
- Long commands delayed emergency engagement. Emergency engagement uses its own serialized path, tolerates stale mobile revisions, and retains authentication/idempotency. Reset remains privileged. Queued commands and slow snapshots recheck revoked authentication.
- Delayed chart/session/socket requests could replace current state after a market switch or logout. Both clients now reject superseded responses, validate response bodies and guard session/request lifetimes. Mobile foreground refresh and event replay preserve chronology; unavailable studies show no invented progress.
- Backup retention could delete the just-returned snapshot; Windows inherited/explicit broad grants could remain. Snapshot/key verification, retention ordering and exact protected ACLs preserve integrity/privacy. Native restart exercises found an actual TIME_WAIT port-binding issue, repaired without permitting a second listening backend.
- AI retry code ignored long provider cooldowns, implicit provider settings bypassed shared quotas, and Research30 SQLite operations blocked async progress. Shared scheduling and cancellation-safe worker operations repair those paths.

## Simplification and performance

Removed tracked historical ZIP/source backups, obsolete archive-transfer/baseline/export workflows, duplicate device-IPA workflow, and generated mobile bundle copies. Those bytes remain in Git/checkpoint/private prior releases. The current source ZIP rebuilds mobile assets through the locked build. `upgrade_final.py` may optionally use a historical reference archive: without it, the legacy in-place upgrader conservatively reports customized-file conflicts; ordinary native installation is the canonical path.

Removed the unused iOS PushNotifications dependency and remote-push entitlement; local notifications remain. Useful legacy modules and checksum fixtures are retained because imports/tests/research still reference them. No broad stage-name deletion was used. A single README and current native guides replace competing install advice.

Snapshot construction now performs one complete operational journal check instead of two, with no integrity cache. Broker/paper quote polling is once per instrument per cycle; consumed setups do not repeat six AI calls. Window geometry saves are bounded and shutdown/request lifetimes are controlled. In an isolated Linux1000-event fixture over20 snapshots, median state time changed from50.73ms to27.51ms; maximum60.46→29.96ms. Traced peak Python allocation219704→225837bytes. These are controlled local measurements, not owner-machine benchmarks. Native reports additionally record actual Windows startup, health latency, crash recovery and process memory.

The first version21 Windows suite completed with922 passed and one ACL-inspection failure: Windows PowerShell inherited incompatible PowerShell7 module paths and could not load Get-Acl. The inspector now selects the available host with its own module environment and retains every ACL/principal/byte assertion. Publication requires the repaired actual Windows test to pass. No installer from that failed run is accepted.

## Evaluation and recovery

1. Quit the existing app. Back up its selected database and matching encryption key as one protected workspace. Back up the separate Research30 journal. Keep the previous installer and source/build ID.
2. Install the release's checked installer and retain the selected workspace. Confirm version21.0.0/source/build identity in native settings. No key replacement, credential reset or new study is part of upgrade.
3. On your PC, attach the intended signed-in HFM terminal through native controls; compare read-only account, positions/history and symbols with MT5; repeat restart/polling and a temporary network disconnect.
4. Test the real provider with your privately configured key and require all six validated roles; test direct and council chat. Authorize Phantom public-address access in the official surface and compare balances. No funds are used for these checks.
5. Compare Research30 dates/counts/checkpoints before resume. Start supervised paper evaluation using documented spread/fees/slippage and supported instrument units. Unknown conversion/cost details remain explicit; engineering tests are not expectancy evidence.
6. Sign the actual unsigned iPhone device IPA using your own compatible certificate/profile. Connect through the private HTTPS guide while the host is awake. Confirm physical-device input/keyboard, biometrics, foreground/offline/reconnect and state synchronization.

For rollback, first keep a separate copy of the current workspace/journal. Quit fully, reinstall the prior verified application, and restore an entire matching DB/key backup only if necessary. Do not restore a partial database, overwrite a newer study unknowingly, delete a key, or run two writers. A damaged audit is shown as a fault and blocks new risk; no repair routine silently erases it.

The release report links the exact Windows/macOS runs and downloaded artifacts. Unit doubles, real public read-only data, actual native runner tests and physical owner-device checks are reported separately. Missing HFM/AI/wallet credentials, owner device access, signing identities and long forward observation cannot be replaced by passing tests. No positive trading expectancy has been established and real-money execution remains disabled.
