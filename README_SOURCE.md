> Historical source-transfer guide. For the current21.0.0 product, use [README.md](README.md) and [the release scope](docs/PRODUCT_RELEASE.md).

# VILLAINTRADE iOS source and Xcode project

This is a source-only subset of the existing VILLAINTRADE_DUAL_PLATFORM.zip release. Every included existing file is copied byte-for-byte. The original release ZIP has not been changed.

## Contents

- Native Xcode project: apps/mobile/ios/App/App.xcodeproj
- Swift Keychain/biometrics bridge, app lifecycle, launch screen and XCTest sources
- Mobile TypeScript interface, tests, exact npm lockfile and Capacitor configuration
- Required chart/branding assets, prebuilt web assets, shared API contract
- macOS CI workflow, build scripts, original verification reports and remote connection guide

## Build on a Mac

Requirements: full Xcode 16 or a compatible newer release with an iOS Simulator runtime, Node.js 22 or newer, npm and Python 3. Network access is needed to fetch locked npm and SwiftPM dependencies. Select full Xcode and accept its license first. Keep the archive's folder layout unchanged.

From the extracted VILLAINTRADE_IOS_SOURCE directory:

```bash
cd apps/mobile
bash scripts/ios-build.sh simulator
bash scripts/ios-build.sh test
```

To open the customized project interactively:

```bash
npm ci
npm run ios:sync
npm run ios:open
```

Do not run `cap add ios` over the supplied project. Run `cap sync ios` through the commands above so SwiftPM's local npm plugin paths resolve. Open apps/mobile/ios/App/App.xcodeproj using the shared App scheme.

## iPhone installation / TestFlight

No IPA is included. Native compilation, simulator XCTest, device testing, signing and TestFlight have not been verified in this Linux environment. The included native checks validate structure and configuration only.

For a physical iPhone or TestFlight, configure your own Apple signing team, owned bundle identifier, certificates/provisioning profiles and required entitlements in Xcode. See docs/IOS_NATIVE.md for the archive/export commands and exact signing steps. Never put signing keys or Apple account credentials into source files.

## Required backend

This iOS source subset does not contain the Python backend, Windows desktop application or a Research30 database. The app connects to your existing VILLAINTRADE backend using an explicitly configured authenticated HTTPS origin. Broker credentials, model API keys, wallet signing keys and account passwords are not bundled into this client.

Read docs/ecosystem/REMOTE_CONNECTION.md. A phone cannot reach the Windows backend through 127.0.0.1; configure private HTTPS remote access. When the backend PC is off/asleep/offline, the app reports unavailable or stale data. The authoritative account/AI/research services run on that backend.

## Provenance and integrity

Original release ZIP SHA256: 42fd3a2ceda860152b199ed47e66855d5a7ef4791fe988befd4788c2f7a338fa

SOURCE_MANIFEST.json lists every copied file and its SHA256. Report files describe previous release validation; copying the project does not constitute a fresh iOS build.
