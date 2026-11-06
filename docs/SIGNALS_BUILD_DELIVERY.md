# Signals feed and diagnostics repair 21.1.1

This release repairs MT5 missing/invalid-observation diagnostics and separates
candidate-specific data gaps or rejections from scanner-wide failures. Grouped
diagnostics retain readable reasons, counts and expandable exact records. It
preserves the existing Signals workspace and all-seven approval requirement; it
does not invent market observations or claim the owner's feed has been verified.

The rollback point is `bd100feb18a0009bbbbd71b559d3b2c50273ffe5` and branch
`backup/pre-signal-feed-bd100fe`. Its existing 21.1.0 releases remain unchanged.

The Windows package, backend identity, mobile package and Xcode marketing version
are 21.1.1. The iPhone native build number is 26. A release tag also contains the
exact source commit prefix; the full commit is recorded in its verification JSON.
Do not combine a Windows installer and iPhone build from different commits.

The canonical native delivery paths are `.github/workflows/windows.yml` and
`.github/workflows/ios.yml`. Both require an explicitly dispatched
`publish_verified_release=true` run before creating a private prerelease. Both
create a draft first and expose it only after all required files have uploaded.
Neither accepts a failed or skipped required test as a successful release. These
paths use GitHub Releases directly because Actions artifact storage can be full;
native build and acceptance checks remain mandatory.

## Exact workflow commands

Only after committing and reviewing the intended source, push its branch and
dispatch both workflows at that branch. Replace `REVIEWED_BRANCH` with that
branch; do not move it while the builds run.

```sh
gh workflow run windows.yml --repo dany809/VILLAINTRADE-iOS --ref REVIEWED_BRANCH -f publish_verified_release=true
gh workflow run ios.yml --repo dany809/VILLAINTRADE-iOS --ref REVIEWED_BRANCH -f publish_verified_release=true -f runner=macos-15-intel
```

The Windows run retains the complete backend and desktop/mobile unit suites,
dependency audits, actual frozen backend/MT5 SDK import, Electron acceptance,
installer launch/reinstall and immutable 20.0.0 to 21.1.1 upgrade acceptance.
Its native development window and installed window must both exercise all prior
UI checks, the Signals workspace and the signal chart overlay. Controlled
provider/model fixtures exercise failures; they are not real HFM or AI evidence.

The iOS publication run executes the release rejection suite, mobile dependency
checks, a full zero-vulnerability audit and mobile unit tests. It then compiles
the actual simulator application, runs the native origin-policy XCTest suite,
compiles an unsigned arm64 iPhoneOS application and verifies both native bundles
contain the current web assets. Missing XCTest counters, failed/skipped tests,
wrong Mach-O platforms, different asset bytes or a changed source checkout stop
publication. Every compiled device/simulator file, including frameworks and
native resources, is compared with the actual IPA/ZIP export. Private files,
unexpected export files and symlinks are rejected. The two normal iOS CI jobs remain available when publication is
not selected.

Failed publication runs retain their command output in the GitHub Actions job
logs. They do not attempt an artifact upload while storage quota is exhausted;
a failed native run therefore may not provide a downloadable `.xcresult` bundle.
Successful publication includes the native test summary and build-log hashes.

The combined `publish-final-stabilization.yml` workflow remains compatible for
successful normal runs whose Actions artifacts are available. It derives its
version from both packages and verified native artifacts, enforces the current
Signals UI acceptance requirements and uploads a draft before publication. Use
the direct native workflows above while Actions artifact storage is unavailable.

## Artifacts and evidence

Successful Windows publication creates `windows-21.1.1-SHA7` with the installer,
clean complete source ZIP, Windows verification ZIP/JSON, release notes and
SHA-256 manifest. Successful iOS publication creates `ios-21.1.1-SHA7` with:

- `VILLAINTRADE-iOS-UNSIGNED.ipa` and its binary/asset verification JSON.
- `VILLAINTRADE-iOS-Simulator.zip`, for Xcode Simulator only.
- `VILLAINTRADE-IOS-VERIFICATION.zip` and `IOS-VERIFICATION.json` containing
  actual test counts, exact native input hashes and native build-log hashes.
- `IOS-RELEASE.md` and `SHA256SUMS.txt`.

An unsigned IPA is not ready to install. Sign it only with an appropriate valid
owner-controlled certificate and provisioning profile. No Apple signing identity
is stored in this repository. Signing changes the IPA checksum; keep the original
unsigned build separately. Native simulator origin-policy tests do not establish
physical-device Face ID, Keychain or remote-network acceptance.

No successful native run is implied by this document. Check the actual run and
its corresponding verification report. The local assembler tests use explicitly
synthetic binaries and reports to test rejection behavior; they do not prove
Windows or iOS compilation.

## Installation and rollback

Before upgrading, close VILLAINTRADE and keep a protected complete backup of the
selected backend workspace, its matching encryption key, preferences and the
original Research30 journal. Install over the existing application and retain
its workspace path. Never run two writable backends on the same workspace.

The phone connects to that same awake backend over the configured private,
authenticated HTTPS connection. Signals uses backend collection and research;
the phone does not run MT5 or the scanner. Verify a seven-approval signal and its
exact instrument/timeframe using View on chart. This control does not place an
order. Real providers must still be checked with the owner's account and data.

For rollback, preserve the current workspace before installing a prior verified
application. Do not overwrite newer study records or substitute a different
encryption key. If data restoration is required, restore only a complete matching
database/key snapshot while preserving the newer copy for recovery.
