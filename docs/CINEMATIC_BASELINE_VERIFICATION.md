# Cinematic redesign: source baseline and preservation

This report identifies the sources available on 2 November 2026 and the controls used to preserve their behavior. It is not a claim that the owner's installed Windows application was inspected. Build and test results for the redesigned release belong to [CINEMATIC_RELEASE_VERIFICATION.md](CINEMATIC_RELEASE_VERIFICATION.md), associated with that release's exact commit and artifacts.

## Verified source identity

The newest independently built and tested repository source available when this task began was `99b0338e0fcfe3725ac1032554d5da69de5619a1`, merged into `main` as `c0d00fce47a59f9880f14549d037c3a6a9896673`. Those commits have the same Git tree: `c40dc22ec2ff57976f643a974655b4ee02e9debc`. The fetched repository had no open pull requests or newer remote Council/terminal revision.

The corresponding published release is `v21.0.0-99b0338`; backend build ID `e757ef9b5582119b2ed0928d`, source-tree SHA256 `e123a3aed23644bcfcabd968e2dad4b37b06c81dc1556502e6a7719ff6ae82fe`. Historical release evidence records 1,141 Windows backend tests, 42 desktop tests and 85 mobile tests passing, plus frozen SDK import, native-window, installed-application and upgrade checks. Those results apply only to the earlier artifact; they are not reused as passing results for new code.

The owner subsequently reported that EURUSD **Check feed** and the candle display worked on the PC. This is owner-reported acceptance of those workflows, not a fresh terminal query performed by this cloud session, nor proof of the installed binary's source identity.

The user-supplied Windows path `C:\Users\user\AppData\Local\VTBuild-79ee89734418\source\VILLAINTRADE` is not mounted here. The `79ee89734418` directory label cannot be equated with a Git commit. Its actual source, installed executable, package locks and private workspace cannot be certified without an export from that machine. No matching newer revision was found in the accessible repository. This limitation remains explicit rather than silently treating an older export as authoritative over the PC.

## Later reconstructed source supplied for this task

The uploaded `VILLAINTRADE-CODEX-AVAILABLE-SOURCE-AND-VIDEO.zip` has SHA256:

`25c313d15bff5d6ac0542ee32c354eabe056ec00bda20095e23c954f49fbf693`

Its `START-HERE.md` and `PROVENANCE.json` explicitly describe a reconstructed, source-only project—not a verified snapshot of the working PC. It combines the terminal upgrade, unified Council, Intelligent Council, deterministic paper-test repair and sidecar process-exit repair.

The embedded `SOURCE-COMMIT.txt` names `941ddb542e77360e7bb9a4d2cc5aaa4054a39fb8`, but that is a baseline identifier, not the identity of its modified contents. Actual comparison of its 439 source files with current main found:

| Comparison | Files |
|---|---:|
| Byte-identical | 382 |
| Different content | 27 |
| Present only in reconstructed source | 30 |
| Additional tracked files on main | 155 |

Most additional main files are prior reports or generated evidence, but the list also includes October30 clock/provenance code and tests. They must not be discarded as mere age-related clutter.

The supplied `FILES_SHA256.json` predates later overlays: 408 recorded hashes match, 16 differ and three listed legacy login assets are absent. These differences were traced to the reconstructed layers; the manifest is not accepted as a hash certificate for the final tree. The final source exporter must generate a fresh manifest from the new reviewed commit.

## Reconciled baseline decisions

Neither candidate alone satisfies the requested full feature set. Work is anchored on verified main and integrates the supplied later behavior with explicit conflict review:

| Capability | Preservation boundary |
|---|---|
| Intelligent Council | Keep `council.py`, `council_protocol.py`, `council_research.py` and their agent/runtime integration. Six independent initial role assessments, targeted questions/objections, evidence-bound revisions, acknowledgements, synthesis and persistent messages remain actual backend behavior. Distinct roles are not six separately trained models. |
| Unified Agents / War Room | Keep the single Agents workspace with the War Room nested inside it, compatible IDs/routing, compact verdict and authenticated expandable Why. Do not reintroduce separate navigation pages or fabricated conversations. |
| Research and Groq | Keep structured-output validation, bounded request/token/time budgets, role/asset/account-scoped historical memory, research routing and honest provider failures. Live Groq authentication is a separate external integration check. |
| Advanced terminal chart | Preserve the supplied terminal's menus, drawings, studies, watchlist, data window, exports, native MT5 handoff and chart controls. Reconcile older viewport and timestamp-label fixes with that newer implementation instead of restoring the old simple chart. |
| MT5 clocks | Keep both previously named policy contracts explicit. The repository's immutable market-only interpretation and the supplied terminal's per-account market/history settings have different names and semantics. Do not silently reinterpret stored selections, old paper fills or history. Preserve raw timestamps, guarded changes and failure states. |
| Paper integrity | The reconstructed `paper.py` is identical to the earlier `941ddb5` version. Retain October30 paper timestamp provenance and mixed-policy protections from main while integrating later callers. |
| Research30 | Preserve original study dates, tables, observations, collector checkpoints, backup verification and original-table fingerprints. The supplied status addition exposes expected start/end dates; it does not restart the study. |
| Market coverage | Preserve Forex, Gold and crypto plus the supplied stocks market-data/catalog/chart extension. Data-view support does not imply that every stock has strategy/execution support. |
| Windows repairs | Preserve the supplied deterministic test and actual process-exit verification improvements. The supplied reconstructed tree did not contain the later dependency repair scripts' lockfile changes. Current compatibility repairs, locked dependency changes and bounded process-exit checks are documented in [CINEMATIC_DEPENDENCY_AND_PACKAGING.md](CINEMATIC_DEPENDENCY_AND_PACKAGING.md); old repair scripts are not reapplied. |
| iPhone and remote access | Preserve native Keychain/session handling, input zoom fix, HTTPS/private remote contracts and existing feature source. Dependency-lock repairs require their own checks; source equality alone does not certify a rebuilt or reused IPA. |
| Security and execution | Keep authentication, 2FA, encryption, risk authority, emergency semantics and the release's real-money execution lock. A visual redesign or AI recommendation grants no order permission. |

The exact protected-file hashes and latest source comparison are in [CINEMATIC_PRESERVATION_CHECK.md](CINEMATIC_PRESERVATION_CHECK.md). The post-integration check covers 74 protected files/functions: original visual/security/risk/strategy/persistence/remote modules, Research30 collectors and continuity routines, and native/mobile feature code. All 74 are unchanged at the recorded check. Runtime, broker, Council, chart/controller and presentation changes are intentionally outside this byte-equality claim and require behavioral tests. The comparison checks code, not the owner's unavailable databases or physical-device behavior; dependency-lock repairs have separate verification.

The original Research30 start/end constants remain `2026-10-20T16:54:23Z` and `2026-11-19T16:54:23Z`. Preserving those constants, the collectors and migration/fingerprint routines does not certify the contents or collection health of the unavailable private study. No user database, key, preferences or broker account state was opened or migrated here.

## Recoverable checkpoints

Before source integration, the engineering workspace preserved:

| Checkpoint | SHA256 |
|---|---|
| Complete Git-history bundle `repository-before.bundle` | `0095aa9a2a23d306bc40b91eb664246256d6f1e6dcf938c990568c60acd8141e` |
| Verified main source archive `verified-main-c0d00fc.tar.gz` | `e90684da2763165274552df524e8cfac71aed55c4210810434cf20514ee19c5f` |
| Original uploaded handoff ZIP | `25c313d15bff5d6ac0542ee32c354eabe056ec00bda20095e23c954f49fbf693` |

The Git bundle passed `git bundle verify` and contains complete history. A separate test clone restored the explicit `c0d00fc` anchor with the expected tree and clean status. The bundle's local `main` is older, so restoration must use the explicit anchor. These are private engineering rollback checkpoints, not user runtime-data backups. The original upload and extracted candidate remain separate from the active project; neither has been overwritten. The active working branch is `redesign/cinematic-unified-20261102`.

## Installation and rollback boundary

See [CINEMATIC_ROLLBACK.md](CINEMATIC_ROLLBACK.md) for the exact source restoration commands, checkpoint locations and private-data verification procedure.

1. Before changing the installed application, fully quit VILLAINTRADE, including its tray process. Privately copy the **entire** existing `C:\Users\user\AppData\Roaming\VILLAINTRADE\backend-data` folder and the configured original Research30 journal directory if stored elsewhere. Keep the encryption key with its corresponding database and encrypted credentials. Do not upload these copies.
2. Retain the installer and source that actually work on the PC. The older verified Git release is a recovery reference, not proof that it includes every later local Council/terminal fix.
3. Install only an artifact with successful native packaging/acceptance evidence. Reuse the same Windows account and data directory. Do not uninstall/reset setup, delete locks manually, create a replacement research study or overwrite a private workspace with source-export contents.
4. To roll back application code, quit the app and use the retained known-working installer. Keep current private data intact; do not replace it automatically with an older backup. If a schema incompatibility is reported, stop and preserve both copies rather than resetting or merging databases manually.
5. For engineering source rollback, restore the Git bundle or source archive into a **separate directory**, then reapply only verified later overlays. A source rollback does not restore the user's installed binary or change private data.

The final ZIP is source-only. It must exclude the reference video, reference-input directories, credentials, API keys, signing material, authentication tokens, private settings, live databases and their WAL/SHM files. The separately attached reference video is an inspection input only and must not be copied into the project, installer or source archive. New source hashes, commit identity, actual native build results and remaining external checks belong in the final release report.
