# Final stabilization verification — 28 October 2026

**Packaged engineering acceptance passed. Real-provider and physical-device acceptance remain pending. Real-money execution is disabled.**

## Source identity and deliverables

- Baseline: `9257bcf1a7685363966993b92b288867b493e2c9`, the newest iPhone-input development branch and uploaded runtime source.
- Tested Windows runtime: `3bb38979b3213430f6accdc2f721f0bcdf250974`.
- Windows: https://github.com/dany809/VILLAINTRADE-iOS/actions/runs/40711287859
- iOS: https://github.com/dany809/VILLAINTRADE-iOS/actions/runs/40711300650
- Review: https://github.com/dany809/VILLAINTRADE-iOS/pull/3
- The final source/delivery commit may add only documentation and delivery validation/publishing files after that runtime commit. Publication verifies every non-generated frozen source input against committed bytes and reproduces the generated mobile assets. Unreviewed runtime or desktop changes block publication.
- Private release assets: `VILLAINTRADE-FINAL-Setup.exe`, `VILLAINTRADE-FINAL-SOURCE.zip`, `VILLAINTRADE-iOS-UNSIGNED.ipa`, `VILLAINTRADE-VERIFICATION.zip`, engineering report, full changed-file list and `SHA256SUMS.txt`.
- The executable source/build ID and its verified payload hash manifest are embedded; source modifications cannot silently reuse an older frozen backend. Publisher signing status is recorded in the actual installer report and final release manifest.

## Executed checks

| Check | Result | Scope |
|---|---|---|
| Full final backend suite, Linux | 773 passed, zero failures/skips, 40.41s | Isolated software tests; one upstream Starlette/httpx deprecation warning |
| Clean exported final source backend suite | 773 passed, zero failures/skips, 42.98s | Fresh archive extraction; reused test dependency cache, no private state |
| Earlier clean source backend suite | 765 passed, zero failures/skips | Earlier runtime before seven review regressions and one dependency diagnostic regression |
| Windows full backend suite | 773 passed, zero failures/skips | Actual Windows CI; exact JUnit included |
| Original host backup suite, repeated by freeze | 15 passed | Full integrity/ACL/logical fingerprint checks retained |
| Desktop unit suite | 33 passed | Supervisor, source identity, secure storage boundaries and shell behavior |
| Mobile suite | 49 passed | Includes original input zoom regressions and safety-mode compatibility |
| Mobile production build | Passed on Linux, Windows and macOS | Locked dependencies, TypeScript and Vite |
| Complete npm audits, desktop and mobile | Zero advisories | Includes development dependencies; exact Windows reports included |
| Real Chromium desktop end-to-end | 28 interactions passed, zero page errors | Setup/TOTP, V11 worlds, navigation, War Room persistence, genuine public Kraken data, Plotly interactions, unavailable Forex, Phantom dialog, security controls and reachable 720px-height logout |
| Frozen Windows executable | Passed | Actual exe imports official MetaTrader5 5.0.6231 and NumPy; three starts, forced crash, same key, duplicate-writer rejection, nonce checks, parent-exit and verified backup |
| Native Windows Electron | Passed | Actual managed backend, six V11 worlds, nine workspaces, real backend crash recovery, source identity, sandbox and native controls |
| Windows remembered login | Passed | Real GUI opt-in, DPAPI encrypted file, actual app restart/restored monitoring session without 2FA authority, logout/revocation/removal |
| NSIS installer | Passed | Actual fresh install, installed frozen backend and app launch, reinstall preserving database/key/journal/preferences, uninstall preserving data |
| Native iOS simulator | Build passed; 5 XCTest methods passed | Actual macOS/Xcode runner, zero native failures |
| Native iPhone arm64 | Unsigned device build and validation passed | Real iPhoneOS Mach-O; no signing certificate/profile or physical install claimed |
| Release gate | 58 software validation tests passed | Explicitly synthetic rejection fixtures, not native build evidence |
| Source export | 9 tests passed; CRC and every included byte verified | Private runtime/signing files excluded; final ZIP checked against Git blobs |

## Failures found and repaired

The initial local test integration exposed invalid-timestamp persistence, provider model-picker interception, an in-flight disconnect deadlock and historical-manifest changes for three intentionally repaired AI modules. The modules remain changed for shared safe provider transport; their original checksum manifest is preserved and the current manifest still enforces exact source bytes. No existing unit-test assertions were removed. The Phantom browser test was updated to assert the new real dialog and explicit approval behavior, replacing the obsolete automatic-browser error expectation.

Independent review reproduced six paper-entry failures around audit corruption/unreconciled state and a device-enrollment race against session revocation. New regressions failed before repair and pass afterward. Existing simulated exits remain available during faults.

Windows run 40708218628 passed 765 source tests but failed actual frozen MT5 import; it was rejected. The SDK's native C API reached NumPy without a visible Python import; explicitly collecting the pinned native dependency repaired the frozen-only failure. Windows run 40709661822 then passed 773 source tests, frozen SDK/lifecycle checks and desktop unit/audit checks but exposed an unreachable logout control after app restart on a short display. A scrollable sidebar repaired the actual layout problem; the test was not forced to click an invisible control. The latest full Windows run above passed the entire installer pipeline. Superseded attempts were cancelled or failed and were not published as successful installers.

## External and physical acceptance

A live read-only Kraken probe and actual browser request returned SOL/USD pricing and completed candles. Kraken ticker has no exchange event timestamp: it remains unavailable rather than being replaced with fetch time. Forex/Gold correctly returned `BROKER_REQUIRED` in this cloud workspace. MT5 mock synchronization tests and frozen import success do not verify the owner's HFM terminal, account or market feed.

The owner's real Windows HFM attachment/polling/restart, six genuine AI responses using valid owner credentials/quota, official Phantom authorization and holdings comparison, actual Research30 database continuity on that PC, iPhone signing/installation/Keychain/biometrics/network/keyboard behavior, APNs delivery, publisher signing, Windows Hello, signed updates and failure-injected installer rollback are separate pending gates. Private credentials and actual user databases were unavailable, not requested or uploaded. **The application is not declared ready for unattended forward paper evaluation until the required owner/provider checks pass.**

No real financial transaction was submitted. No trading edge, positive expectancy or future profitability is established. See `PRODUCTION_STABILIZATION.md` for root causes, exact fixes and the minimal owner verification procedure; the release changed-file list records every modified path.
