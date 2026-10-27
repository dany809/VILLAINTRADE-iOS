> Preserved backend foundation guide. For the current native desktop/iPhone release, start with README.md and ECOSYSTEM_REPORT.md.

# VILLAINTRADE 19.2 integrated desktop build

Start here for the current integrated runtime. Read `COMPLETION_REPORT.md` and `docs/REQUIREMENTS_MATRIX.md` for current coverage. The two original project ZIPs and SHA256 digests are in `backups/`. All original research, reports, strategy code and V11 artwork remain preserved.

This is an implemented and tested engineering build, **not a production-certified trading release**. Read `ENGINEERING_REPORT.md` for the exact verified coverage and deployment blockers. No account funds were used during development or testing.

## Windows installation

Install 64-bit Python 3.12, extract the entire ZIP to a writable local directory, and run PowerShell from that directory:

```powershell
powershell -ExecutionPolicy Bypass -File .\Install-Final.ps1
powershell -ExecutionPolicy Bypass -File .\Start-Final.ps1
```

For the optional official MT5 terminal binding, install with `Install-Final.ps1 -WithMT5` on supported Windows x64 Python. The broker terminal must also be installed. HFM accounts use their actual broker-assigned MT5 login/server; there is no invented HFM web API or generic MT4 REST connector.

Create a local password, save the authenticator enrollment privately, confirm its code, and sign in again using a new TOTP code. Configure the AI provider in Security and connect an authorized account in Wallet & Brokers. Activating the agents enables monitoring and research only. It does not approve any order.

Live execution starts disabled and emergency stop starts active. Execution requires complete verified broker economics, unanimous agent findings, fresh risk checks, a user-approved exact proposal and a 2FA session. See `docs/SECURITY_FINAL.md` and `docs/INTEGRATIONS.md` before changing execution configuration. Missing requirements remain blocking conditions.

## Local development

```bash
python -m venv .venv-final
.venv-final/bin/python -m pip install -r requirements-final.txt
.venv-final/bin/python -m uvicorn final_app:app --host 127.0.0.1 --port 8000
.venv-final/bin/python -m pytest -q tests/test_final_*.py
```

Optional preserved legacy regression dependencies are in `requirements-base.txt`. The archived legacy backend is not the primary server. Do not enable legacy signing paths to work around the new gateway.

Additional documentation: `docs/WINDOWS_FINAL.md`, `docs/ARCHITECTURE_FINAL.md`, `docs/STRATEGY.md`, `docs/BACKTEST.md`, `docs/AGENT_VALIDATION.md`, `docs/SOURCE_INVENTORY.md` and `docs/MERGE_REPORT.md`.

## Recovery

Stop the application before copying its runtime data directory. Preserve both the database and local master key; losing the key prevents credential decryption. Preserve any original Research30 journal separately. Reinstalling dependencies does not require replacing source customizations, runtime data or research. Unknown/submitting execution records must be reconciled against the original broker account and history; do not delete them to retry an order.

The included synthetic CSV and synthetic test fixtures are engineering inputs, never evidence of live execution or profitability. No backtest is shown as an actual trade.

## Existing customized Windows installation

Extract this ZIP into a separate update folder. Stop the existing backend, then run:

```powershell
.\Upgrade-Final.ps1 -ExistingPath 'C:\VILLAINTRADE\VILLAINTRADE_FINAL_COMPLETE' -CheckOnly
.\Upgrade-Final.ps1 -ExistingPath 'C:\VILLAINTRADE\VILLAINTRADE_FINAL_COMPLETE' -SideBySide
```

Use the new Start-Final path printed by staging. It reuses the existing venv/data directory while preserving old source. Native Windows and unknown later database schemas still require acceptance checks.

In Security, enter your own provider key locally, use **Load available models**, save the selection and run **Test saved AI connection**. In Wallet & Brokers, use **Check installed services** and **Attach signed-in MT5 terminal**. These controls do not create provider credentials or remote computer access.

For reported feed errors, open Markets, choose **Load broker instruments**, select an exact broker symbol, then **Check feed**. Historical research returns the same safe diagnostic codes rather than `BrokerError` alone.

Paper simulation is opt-in in Performance and starts disabled. Its funds/results are separate from real broker performance and historical backtests. Never run the old and staged servers concurrently against the same account/data directory.

## Continue the existing Research30 experiment

Research30 is integrated into this newest release, alongside the existing V11 agents, War Room, Plotly chart, Forex/Gold, broker hub, custom strategy, paper ledger and security. No external Stage18 installation is modified.

Stop the old standalone observer gracefully (Ctrl+C in its original window). Start this application and sign in. Open **Research30**, select the existing `C:\Users\user\AppData\Local\VILLAINTRADE\Research30\study.sqlite`, then use **Start / resume research**. The application verifies and backs up the journal before migration, preserves its original October 20–November 19 UTC window and records collection gaps. A missing or mismatched journal is refused, never replaced. Resume continues collection only while the app is running and the study window remains open.

Optional Windows preservation check before continuation:

```powershell
.\Install-Research30-Resilient.ps1
```

Read `docs/RESEARCH19_WINDOWS.md` and `docs/RESEARCH19_VERIFICATION.md`. The original journal was not uploaded here; its actual continuation requires local verification. The two public Research30 feed checks succeeded; model opinions require your configured provider. Unknown social/holder/smart-money evidence stays unknown. Research rankings and observed returns are not execution permission or realized profit. Real-money submission remains disabled.
