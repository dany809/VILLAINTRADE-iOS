# VILLAINTRADE 21.2.0

One Windows desktop application and native iPhone client share the authoritative Python backend. Markets, Council, Strategy Lab and Signals carry the same instrument and timeframe. Active paper controls are retired; archived history, Research30, settings and encrypted accounts remain intact. Strategy profitability has not been established.

Read the [21.2.0 connected workspace scope, verification boundaries and recovery guide](docs/LIVE_WORKSPACE_RELEASE.md) first. A desktop live grant requires fresh password/2FA, server-bound readiness and explicit consent for at most one order attempt within five minutes. Stop prevents new submissions without liquidating positions. The phone can observe and Stop, but cannot Start or order. **MT5/OANDA live Start currently remains blocked by unverified account-specific costs; MT5 Market/Exchange execution modes are also unsupported for bounded-price submission.** Monitoring and research do not authorize trading.

## Install and use

Download the matching Windows installer from this private repository's current release. Quit VILLAINTRADE before upgrading. Back up the selected workspace **including its matching master.key**, and separately protect the original Research30 journal. Install through the normal setup and launch the desktop shortcut. Select the existing workspace; never create a replacement to work around a missing encryption key.

Desktop settings show the actual selected data directory, backend port and embedded source/build identifier. The app starts and supervises its own backend. An existing workspace keeps its database, credentials and study history. New workspaces live under Electron's per-user application directory in `backend-data`; the selected path is recorded in `desktop-settings.json`. No private runtime data belongs in Git or release files.

For HFM, open the intended official MT5 terminal under the same Windows user, then use Wallet & Brokers → Browse terminal → Attach signed-in terminal → Read-only diagnostics. Review terminal/account source, timestamps, positions and history. Market Watch instruments are provider-specific. No source test proves your own terminal works: compare the installed app with MT5 on your PC.

Configure the AI provider privately in Security and run Test AI Provider. The six roles share evidence and infrastructure; they are not six independent sources of market truth. Missing model access produces abstention. Phantom monitoring uses an in-app dialog with explicit official-extension authorization when required; wallet secrets are never requested.

Open **Signals** on desktop or **More → Signals** on iPhone. Signal Scout discovers measurable setups across the available connected markets. Publication requires the Scout and all six existing council members to approve the same evidence, followed by a fresh risk check. **View on chart** opens the exact instrument and timeframe with protected entry, stop and target levels. Signals are live-account research records with execution disabled; they do not themselves authorize orders. Missing broker economics, stale data or dissent withhold eligibility. Start Scout explicitly to run continuous scanning on the backend.

## Current documentation

- [Current connected workspace, live boundaries and native delivery](docs/LIVE_WORKSPACE_RELEASE.md)
- [Historical Signal Scout design and evidence contract](docs/SIGNALS.md)
- [Historical 21.1.1: MT5 tick availability and scoped scanner diagnostics](docs/SIGNALS_FEED_REPAIR.md)
- [Historical 21.1.1 native builds, artifacts and rollback](docs/SIGNALS_BUILD_DELIVERY.md)
- [Previous cinematic release verification and interactive preview](docs/CINEMATIC_RELEASE_VERIFICATION.md)
- [Reconciled source identity and preserved improvements](docs/CINEMATIC_BASELINE_VERIFICATION.md)
- [Cinematic upgrade and rollback](docs/CINEMATIC_ROLLBACK.md)

- [Preserved stabilization architecture and historical verification inventory](docs/PRODUCT_RELEASE.md)
- [Private iPhone connection](docs/ecosystem/REMOTE_CONNECTION.md)
- [Native iPhone build and signing](docs/IOS_NATIVE.md)
- [Historical paper evaluation and upgrade recovery reference](docs/PRODUCT_RELEASE.md#evaluation-and-recovery)

Historical stage reports describe their dated builds and are not installation instructions for this release. The source checkpoint and prior release remain available in Git/private Releases. Build artifacts and reports identify exact commits and SHA-256 values; use that identity rather than a reused filename.

## Reproducible builds and tests

Windows x64 requires Python3.12, Node22, and the supported MT5 terminal for actual HFM use. From this source checkout:

```powershell
.\scripts\Build-Windows.ps1
```

The build installs pinned Python dependencies and official MT5 SDK, builds locked mobile assets, freezes the backend, runs regressions and packages `apps/desktop/dist/VILLAINTRADE-FINAL-Setup.exe`. The Windows CI additionally installs, launches, reinstalls and uninstalls that actual artifact using disposable data. An unsigned installer is identified explicitly; publisher signing requires the owner's certificate.

```bash
python -m pip install -r requirements-final.txt
python -m pytest -q tests research30/tests warroom/tests research30_resilient/tests
cd apps/mobile
npm ci
npm test
npm run build
bash scripts/ios-build.sh simulator
bash scripts/ios-build.sh test
```

Run the last two commands on macOS/Xcode. The device workflow builds an actual unsigned arm64 IPA; installation needs your valid certificate/provisioning profile. Simulator success does not establish physical-device acceptance. Never commit signing material.

The authoritative entry point is `backend_host.py` → `final_app:app`. `main.py` and stage compatibility modules remain for tested historical research/compatibility paths; they are not a competing installed startup. Research collection runs only in the backend, and stops while its Windows host sleeps or is off.
