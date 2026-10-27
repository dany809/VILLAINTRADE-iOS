# VILLAINTRADE native desktop

This is the native shell for the newest integrated backend. Electron was selected because the complete existing Chromium/GPU interface, planetary agents and Plotly workstation can run unchanged while a managed Python sidecar handles accounts and Research30. The source-of-truth 19.2 archive remains backed up. There is no alternate mock trading backend.

## What a user installs

The Windows CI/build procedure produces `VILLAINTRADE-Setup.exe`. It installs a normal Start menu/desktop shortcut, native application window and the bundled backend. Python, PowerShell and a separate localhost browser are not required to launch the installed application. WebView2 is not required because Chromium is included. HFM/MT5 still requires the actual installed broker terminal and official Windows binding.

On first launch, use **Choose existing data folder** to select the directory containing `villaintrade.sqlite` and the matching `master.key`. Existing source is not copied or overwritten. Alternatively, explicitly choose a new private workspace and enroll a local password/authenticator. The original Research30 study remains at the saved/default journal path; selecting a new account workspace does not create a replacement research experiment. Stop the old application/observer before opening its database here.

**Desktop settings** in the native VILLAINTRADE menu controls the local port, notifications, close-to-tray and Windows login startup. The tray offers Open/Settings/Quit. Closing to the tray keeps the backend alive only when that option is enabled; Quit saves state and shuts it down. A local port collision is rejected rather than attaching to an unidentified service. Readiness checks compare a fresh sidecar nonce digest. Repeated crashes exhaust a bounded recovery budget and surface an actionable state.

The desktop keeps its full original agents, charts and workspaces. It uses normal native title-bar controls, maximize/fullscreen/zoom/keyboard editing, high-DPI Chromium rendering and saved multi-monitor placement. Offscreen positions recover when a monitor is removed. Background animation throttles when the window is hidden. The iPhone implementation does not replace any desktop artwork.

The installed Electron session has no Phantom extension. **Open wallet workspace in browser** opens only the verified loopback app URL in the user's browser; authenticate there and use the installed Phantom extension. The same backend receives the public-address connection. No wallet signing keys enter Electron or the AI prompts. This optional browser workflow is distinct from starting the desktop application.

## Security and storage

The renderer has context isolation and sandbox enabled, no Node integration, no webview attachment, no arbitrary popups or permissions. Native IPC accepts only the app's main frame and a narrow allowlist. Data-directory selection and OS settings are restricted to the native settings document. External links use a small official HTTPS host allowlist; the optional wallet action accepts no caller-supplied URL. Provider/account secrets remain in the backend vault; desktop settings contain no broker passwords or API keys. Session tokens are ephemeral browser-session values, never forwarded through notification IPC.

Startup backups, backend ownership, protected data permissions and parent-death recovery are handled by `backend_host.py`. Program updates/uninstall preserve user data and keys. The NSIS installer is per user and Windows packaging refuses a Linux sidecar or a mismatched build manifest.

Automatic updates are disabled unless the build has an explicit HTTPS feed, publisher and Windows code-signing identity. The updater does not download automatically or install on exit. An available update requires user confirmation, download/signature validation against the configured publisher, then another explicit install choice after graceful backend shutdown. Builds without those release credentials report the blocker and download nothing. Installer behavior, OS notifications, autostart and publisher-signature acceptance still need target Windows validation.

## Engineer build commands

Run these commands on **Windows x64** with Python 3.12 and Node 22 or later. No Apple credentials or broker keys belong in source/build configuration.

```powershell
python -m venv .venv-final
.\.venv-final\Scripts\python.exe -m pip install -r requirements-final.txt -r packaging\backend\requirements-build.txt
.\.venv-final\Scripts\python.exe scripts\build-backend.py
cd apps\desktop
npm ci
npm test
npm run build:win
```

Read the root Windows build workflow/documentation for the exact optional MT5 build dependency and code-signing secret names. Signing is an external release step, not a fabricated checked-in certificate. Set `VT_UPDATE_URL`, `VT_UPDATE_PUBLISHER` and `CSC_LINK`/`WIN_CSC_LINK` only in a trusted signing build if enabling automatic updates. The release publisher must match the Authenticode certificate; signing passwords remain CI secrets. The backend build manifest must be regenerated after any binary change.

For development, install the same dependencies, set `VT_PYTHON` to the intended Python executable and run `npm start`. The shell starts `backend_host.py` automatically. On Linux, `npm run build:linux` makes a native unpacked preview with the actual Linux sidecar; it does not produce a Windows installer. This environment built that Linux preview and ran the actual native app under dummy Xorg. A Windows installer cannot truthfully be produced here from the Linux Python binary.

## Verification

`npm test` exercises private settings, port collision, navigation/update boundaries, multi-monitor recovery, fresh/source-only notifications and real managed-process readiness/shutdown/crash behavior with an explicitly engineering-only child fixture. `node test/electron-smoke.cjs` launches actual Electron against an isolated actual Python backend. Its report is `docs/DESKTOP_NATIVE_E2E.json` at the repository root. It covers real password/2FA, the original six planets, nine workspaces, native settings and real backend shutdown. It never submits financial transactions.

On Linux the acceptance script needs an X server; this executor uses `DISPLAY=:91` with the installed dummy Xorg driver. The script supplies `--no-sandbox` only for the managed headless test executor. Production BrowserWindow sandbox remains enabled and the normal launch command does not add that switch. Windows compilation, NSIS installation/rollback, actual MT5 authentication, Windows login startup and native notification delivery remain externally unverified.
