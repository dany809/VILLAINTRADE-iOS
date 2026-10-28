# VILLAINTRADE 21 validation history

This records rejected candidates as well as passing checks. The published engineering report identifies the accepted source, exact native runs, artifact hashes and final counts. A passed source test is not evidence that an installer, broker account or model provider worked.

| Source / environment | Result and evidence |
|---|---|
| `3a8eb6f`, Windows [40735548815](https://github.com/dany809/VILLAINTRADE-iOS/actions/runs/40735548815) | Rejected: 922 backend tests passed, one native ACL inspector failed because Windows PowerShell inherited incompatible PowerShell 7 module paths. No installer accepted. The inspector selects its proper host/module environment; all ACL assertions remain. |
| `cbf7a42`, Windows [40738482227](https://github.com/dany809/VILLAINTRADE-iOS/actions/runs/40738482227) | Rejected: 931 backend tests passed with no skips, desktop 42, mobile 85, frozen SDK/backend and 18 native desktop checks passed; npm audits reported zero advisories. NSIS built, but installed shortcut discovery failed before installed-app/upgrade acceptance. Its installer is not a verified release. |
| `cbf7a42`, macOS [40738482555](https://github.com/dany809/VILLAINTRADE-iOS/actions/runs/40738482555) | Passed: actual simulator build, 5 XCTest methods with zero failures, unsigned arm64 iPhoneOS build. Downloaded IPA was checked for device architecture, version 21.0.0/build 21, hash, archive integrity and absence of signing material. No physical-device/signing claim. |
| `cbf7a42`, Linux | Full backend: 930 passed, one intentional actual-Windows ACL skip, 66.14 seconds. Source-export/upgrade-fixture/delivery rejection tests: 97 passed. No backend tests were disabled. |
| Product interface validation, Linux | Desktop unit 42; mobile unit 85 and production build; 35 Chromium flows covering real public Kraken quotes/candles plus controlled error cases; actual native Electron lifecycle checks. Logs distinguish real read-only provider observations from synthetic account/model fixtures. |
| Independent review | Auth/session/emergency/snapshot, broker ownership, paper accounting, upgrade preservation and release validation reviewed separately. Substantive findings received regressions and fixes. Delivery rejection suite: 80 passed. |

The earlier duplicate Windows push run was cancelled to avoid duplicating the PR build. It is not accepted evidence. The earlier iOS build at `3a8eb6f` also passed; the table uses the later identical-mobile-source run for precise provenance.

Native CI emits JUnit, frozen input/build manifests, SDK diagnostics, installed lifecycle/upgrade reports and npm audit JSON. Publication refuses unsuccessful native runs, skipped backend tests, source/payload mismatches, failed installed upgrade preservation or missing actual process-exit evidence. Private fixture databases, keys and protected sessions are never release artifacts.

Actual owner HFM, credentialed six-agent provider responses, Phantom permission approval, original private Research30 comparison, publisher/Apple signing and physical Windows/iPhone acceptance remain separate requirements. No real-money transactions or profitability inference are part of this validation.
