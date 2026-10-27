# Windows installation and recovery

Extract `VILLAINTRADE_FINAL_COMPLETE.zip` completely into a writable local folder, such as `C:\VILLAINTRADE`. Keep the supplied `backups` directory. Install 64-bit Python 3.12 with the Windows `py` launcher. A browser supporting the Phantom extension is required for wallet connectivity; a broker-provided Windows MetaTrader 5 terminal is required for MT5.

In PowerShell from the extracted folder:

```powershell
powershell -ExecutionPolicy Bypass -File .\Install-Final.ps1
powershell -ExecutionPolicy Bypass -File .\Start-Final.ps1
```

The installer creates a dedicated `.venv-final`, installs the integrated requirements, checks compilation, and runs the final automated tests. `-WithMT5` additionally installs MetaQuotes' official Windows Python package. `-SkipTests` skips engineering tests explicitly; use it only if you will run diagnostics separately. The legacy project's virtual environment and original archives are not changed.

The server listens only on `127.0.0.1:8000`. If another application uses that port, run `Start-Final.ps1 -Port 8010`. Browser launch may occur before the backend is ready; refresh the page after the server has initialized. `-NoBrowser` prevents automatic browser opening. The application uses an actual local FastAPI process with a desktop browser interface; an independently signed native Windows installer is not included.

Create a local administrator password of at least 15 characters. Add the displayed TOTP enrollment secret to your authenticator, confirm a code in Security, then sign in again with your password and code. An authenticated two-factor session is required to approve an execution. Broker credentials and AI provider keys are entered through the authenticated UI and stored in its encrypted local vault. Do not put real keys in the supplied example files or upload your populated configuration.

Under **Security**, select a supported AI provider and a model available to your account. Under **Wallet & Brokers**, connect OANDA v20 or a locally installed MT5 terminal using the exact broker-assigned server. HFM is available only through a compatible supported MT5 terminal/account; no undocumented HFM web API is assumed. MT4 requires an independently verified bridge and is not enabled by this build. Phantom connects through its browser extension; the application reads the public address and balance and does not receive recovery phrases or unrestricted signing keys.

Select Crypto, Forex, or Gold and load a provider-supported symbol. Wrapped SOL is selected by default for Solana; OANDA symbols use `EUR_USD` and `XAU_USD` where supported by the connected account. Market availability, account permissions, and timestamps are checked by the backend. Unavailable or stale feeds display errors rather than fictional prices. Activate the council from Command Center after configuring your market. One broker connection is shared with all six agents.

Monitoring prepares proposals and never authorizes unrestricted spending. Approving a specific proposal requests that exact order through the execution gateway. A six-agent approval, valid strategy and economics, fresh market/account data, risk limits, two-factor session, and an enabled compatible broker are all required. Production use remains subject to the engineering report and unverified live integration limitations. No financial transaction is needed for installation or diagnosis.

## Diagnostics

```powershell
powershell -ExecutionPolicy Bypass -File .\Diagnose-Final.ps1
powershell -ExecutionPolicy Bypass -File .\Diagnose-Final.ps1 -RunTests
powershell -ExecutionPolicy Bypass -File .\Configure-Final.ps1
```

Diagnostics checks the virtual environment, dependency conflicts, optional MT5 installation, backend health, and optional tests. It does not submit orders. Dependency installation needs internet access. Resolve antivirus restrictions, disk permissions, failed package downloads, or an incorrect Python version, then rerun the installer. The Linux engineering environment does not validate Windows PowerShell, MT5 terminal authentication, or Windows file permissions; these require local verification.

## Persistence, backup, and recovery

`data-final` is the default persistent data directory (overridable with `VT_DATA_DIR`). Stop the server before taking a consistent folder backup, and copy the **whole directory**, including the SQLite database and encryption secret. Losing the encryption secret prevents credential decryption. The installer restricts this data folder to the installing Windows user and SYSTEM using Windows ACLs. If you override VT_DATA_DIR, apply equivalent restrictions to that directory. Use encrypted disk storage. Never place it on a public share or in source control. The first backend startup initializes its schema; subsequent starts recover its journal.

Restart with `Start-Final.ps1` after an interruption. An ambiguous broker submission must be reconciled with the broker; do not manually resubmit it to test recovery. Use Emergency Stop to block new submissions during investigation. Resetting the stop allows future approved proposals and does not itself approve any order. Existing broker positions are not automatically liquidated by Emergency Stop.

Original archive copies and their SHA256 hashes are under `backups`. Original research and reports remain in the merged package. The original V11 source is retained unchanged in the backup archives; `/legacy` reports its preserved location. The primary integrated UI runs at `/`. The preserved V11 renderer is reused unchanged for the six worlds. Older reports describe their original release and must not be read as verification of this integrated build.
