# Cinematic release dependency and packaging preservation

The reconstructed handoff retained the previous lockfiles but omitted subsequent Windows-local dependency repairs. Reconciliation preserved the same direct Electron 45.0.0, Electron Builder 26.18.0 and Capacitor 7.6.9 versions and repaired the specific vulnerable build-time graph. No broker, AI, authentication or trading behavior is changed by these dependency repairs.

## Dependency changes

- Desktop: pin transitive minimatch 11.0.1. `npm ci` runs the checked `scripts/vt-minimatch-compat.cjs` compatibility adapter for existing glob 7, ASAR, dir-compare and filelist consumers. It uses the real patched minimatch implementation, bridges legacy exports/matcher properties and normalizes Windows filelist pattern separators. It refuses unknown consumer versions or partial adapter state rather than guessing.
- Desktop tests exercise real ASAR packing/unpacking, sync/async directory filtering, eleven glob patterns, filelist inclusion/exclusion, and modern matcher behavior. Running the postinstall helper twice makes no second changes.
- Mobile: scoped Capacitor CLI override selects glob 14.0.2 with minimatch 11.0.1. `npm run test:dependencies` verifies real CommonJS imports, matching, sync/async globbing and rimraf behavior in a disposable fixture directory. Native mobile runtime, TypeScript behavior and Xcode signing settings are unchanged.
- Neither repair uses `npm audit fix --force`, renames a package, fakes a dependency version, or removes security gates. The compatibility adapter is build-tool maintenance debt; retire it when a supported consumer update can replace it with equivalent tested behavior.

Current installed dependency audits on 2026-11-02 reported zero vulnerabilities for both complete dependency graphs. Baseline audits reported 15 moderate desktop findings and 4 moderate mobile findings, rooted in GHSA-g3hv-75wg-m249 and GHSA-3g3m-2fjr-6pw4. Audit results are time-specific and do not certify application security.

## Preserved and strengthened build checks

- Retained the handoff sidecar acceptance fix: wait for the actual Windows backend process handle after its listener stops, before temporary data cleanup. Access failures, timeout and unexpected wait results fail the test. Production shutdown code is unchanged.
- Migrated its failure and actual-process tests into `tests/test_sidecar_process_exit.py`; the native WinAPI case runs on Windows and is explicitly skipped elsewhere.
- Retained the deterministic synthetic paper-observation test fix. Real market clocks are not changed by this fixture repair.
- Retained eight workspaces and unified Agents/War Room navigation in the Electron smoke while retaining dedicated market-clock and chart acceptance helpers.
- Added the terminal-indicator suite (now 50 cases after chart reconciliation) to Windows CI. Added mobile dependency compatibility/audit checks to macOS jobs. Compound Windows build steps now check each native-command exit code, so an earlier failed test cannot be hidden by a later successful command.
- Existing frozen build identity, native SDK import, installer upgrade, DPAPI/session, key/database and Research30 preservation gates remain required.

## Reference input exclusion

`packaging/release-input-policy.json` defines excluded video extensions and reference-input directories. The source exporter excludes those inputs. The backend freeze refuses media in its packaged asset roots. Desktop payload verification and the final release gate refuse even correctly hashed video/reference-frame entries. The policy itself contributes to the backend source fingerprint, so a changed policy requires a new freeze. Generated browser screenshots and JSON reports under `docs/` are excluded from source exports; written Markdown reports remain, with historical evidence labeled separately.

Original generated product imagery such as `public/assets/penthouse-dusk.webp` remains allowed. The user's reference video and extracted reference frames are design inputs outside the canonical project and must never be copied into it or its installer.

## Local verification

| Check | Result | Environment |
|---|---|---|
| Desktop clean locked install + idempotent adapter | Passed | Linux Node 24.19.0 |
| Complete desktop tests, including compatibility and media boundary |45 passed| Linux Node |
| Mobile clean locked install + dependency compatibility | Passed | Linux Node |
| Mobile unit tests |85 passed| Vitest |
| Mobile TypeScript/production build | Passed | Locked Vite build |
| Terminal indicator regressions |50 passed| Node |
| Complete backend suite (`tests`, `research30/tests`, `warroom/tests`, `research30_resilient/tests`) |1,283 passed; 2 native-Windows skips; 6 subtests passed| Linux Python 3.12 |
| Source export, media boundaries, process-exit and release-gate tests |116 passed; 1 native-Windows skip; 6 subtests passed| Linux Python 3.12 |
| Installed desktop dependency audit |0 findings| Full dependency graph |
| Installed mobile dependency audit |0 findings| Full dependency graph |

These are software/build-library tests and controlled fixtures. Native Windows packaging, actual installed-app acceptance and macOS/iOS compilation are separate CI gates; this document does not claim those runs have already succeeded. The mobile lock changes require a new iOS build under the existing source-compatibility rules. No owner credentials, actual HFM terminal, financial transaction or physical device was used here.
