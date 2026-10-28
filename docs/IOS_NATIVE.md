# VILLAINTRADE MOBILE — native iPhone project

The native project is `apps/mobile/ios/App/App.xcodeproj`, using the shared **App** scheme. It was generated with the official Capacitor 7.6.9 CLI and uses Swift Package Manager. The dedicated mobile web interface is bundled locally; this is not a desktop page scaled down inside a browser tab. The original Windows planetary renderer is unaffected.

## Current stabilization verification

GitHub macOS run [40708218556](https://github.com/dany809/VILLAINTRADE-iOS/actions/runs/40708218556) successfully built the updated simulator application, ran its native XCTest suite, and compiled and validated an unsigned arm64 iPhone IPA from source `9c03af4e5547d7f142801c38553dbe40aa6a03e3`. The 49 mobile web tests and production build passed. The sole mobile behavior change distinguishes a saved emergency intervention from the default execution lock; the iPhone input-focus CSS is byte-identical to the latest input-fix branch. Owner-controlled signing and physical-device installation, biometrics, push delivery and network acceptance remain unverified. Later backend-only repairs do not change this iOS source.

The original Linux-only verification notes below are historical context; the linked macOS evidence supersedes their statements that native builds/tests had not run.

## Delivered and verified scope

Delivered native components include the Xcode app/target, shared scheme, origin-policy XCTest target, AppDelegate, main/launch storyboards, opaque 1024px icon, privacy manifest, APNs entitlement, SwiftPM dependency pin, native secure-session plugin, build script and macOS CI workflow. Exact npm dependencies are locked in `apps/mobile/package-lock.json`; the Capacitor Swift package is pinned to official version 7.6.9 and tag revision `ac5dacb8f1f5abf4b8297b34cfc3860d3f9202df` in `Package.resolved`.

`python apps/mobile/scripts/ios-verify.py` passed eight Linux structure/security checks. The Xcode OpenStep project was parsed separately and its app/test targets and build phases were inspected. `bash -n` validated the build script. These are **not Swift compilation or native runtime tests**. This Linux environment has no `xcodebuild`, iOS SDK, simulator, Apple signing profile or device. No IPA, signed archive, simulator build, TestFlight upload or physical-device biometric/APNs acceptance is claimed. The native build script exits with a clear macOS/Xcode requirement instead of manufacturing an artifact.

## Secure native session storage

`VillainSecurePlugin.swift` implements `registerPlugin('VillainSecure')` and is explicitly registered by `BridgeViewController`, which is the main storyboard controller. It stores only opaque authenticated backend sessions. It does not accept or bundle broker passwords, wallet recovery keys or model API credentials.

Methods are:

| Method | Behavior |
|---|---|
| `configure({origin})` | Accepts a canonical HTTPS origin without credentials, path, query or fragment. Obvious phone-loopback addresses are refused. |
| `biometricStatus()` | Reports enrolled/available Face ID or Touch ID capability. |
| `saveSession({origin,token,expiresAt?,biometric?})` | Stores an origin-bound session in Keychain; expiry is bounded to at most eight hours and server expiry remains authoritative. |
| `loadSession({origin})` | Reads without prompting. A biometric-protected item returns `BIOMETRIC_REQUIRED` until explicitly unlocked. |
| `unlock({origin})` | Evaluates Face ID/Touch ID and uses that LAContext to retrieve the protected session. Cancellation is a failure, never an unlock. |
| `clearSession({origin})` | Removes that origin's saved session. Server logout/revocation is separate and remains required. |

Keychain uses `kSecAttrAccessibleWhenUnlockedThisDeviceOnly`, no iCloud synchronization, and a SHA256-derived origin account under a fixed app service. Optional biometric protection uses `biometryCurrentSet` in the Keychain access-control object itself, so changing a JavaScript flag cannot read an already protected item without OS authentication. Changing enrolled biometrics can invalidate the saved item; sign in again with the backend password and authenticator. Biometric unlock does not extend the server's absolute session life or substitute for trade authorization. The browser preview keeps tokens in memory rather than claiming native Keychain support.

An app-switcher privacy cover hides the interface when it becomes inactive. This does not prohibit user screenshots or provide a general screen-recording prevention guarantee. Native secure storage and biometric behavior still require physical-device testing.

## Network and backend requirements

Configure your own authenticated **HTTPS backend origin** in the mobile interface, such as a private Tailscale HTTPS name. `127.0.0.1` on the phone refers to the phone. No production ATS exception permits arbitrary HTTP; remote access must be explicitly enabled on the backend and served through the documented secure proxy. Read `docs/ecosystem/REMOTE_CONNECTION.md`.

The existing account, six agents, War Room, Research30 collector and paper ledger run on the authoritative backend. iOS does not run MT5 or the Research30 collector. It pauses network work when backgrounded and resynchronizes on foreground/reconnect. If the computer sleeps, shuts down or loses its network connection, the app reports unavailable/stale state; it cannot keep that computer collecting. A separate continuously running backend deployment is required for continuous operation.

## Build on macOS

Install Xcode 16 or a compatible newer Xcode, its iPhone Simulator runtime, and Node.js 22 or newer. Select the full Xcode installation using `xcode-select` and accept its license. Do not use only the command-line developer tools without the iOS SDK.

From `apps/mobile`:

```bash
bash scripts/ios-build.sh simulator
bash scripts/ios-build.sh test
```

The script runs `npm ci`, builds the current mobile interface, executes `cap sync ios`, performs structural checks, resolves only the pinned Swift dependency and invokes Xcode. Simulator mode produces `build/DerivedData/Build/Products/Debug-iphonesimulator/App.app` only if compilation succeeds. That `.app` is for an iOS Simulator and cannot be installed on a physical phone. Test mode selects an installed iPhone simulator (or accepts `VT_IOS_SIMULATOR_ID`) and runs the five native origin-policy XCTest methods in `AppTests`, writing `build/iOS-Native-Tests.xcresult`. Those five tests have **not been executed in this Linux environment**.

The shared scheme is checked in so CI does not depend on a developer's private Xcode settings. `.github/workflows/ios.yml` builds an unsigned simulator app and runs native XCTest on a macOS runner. The workflow has not been run from this workspace. It never treats a simulator artifact as an installable iPhone release.

For interactive development:

```bash
npm ci
npm run ios:sync
npm run ios:open
```

Do not rerun `cap add ios` over this customized native project. `cap sync ios` refreshes web assets and installed plugin references while retaining these native files. No CocoaPods installation is required for this SwiftPM project.

## Physical device signing and TestFlight

You need your own Apple Developer team and access to an appropriate App Store Connect app, an available bundle identifier, valid signing certificate/private key in your macOS Keychain, and a provisioning profile matching the app and Push Notifications entitlement. The default bundle ID is `com.villaintrade.mobile`; use an identifier owned by your team for distribution. Do not put Apple account credentials, certificate passwords, private signing keys or App Store Connect API private keys in this repository.

After configuring signing in Xcode, from `apps/mobile`:

```bash
export APPLE_TEAM_ID=YOUR10CHARTEAM
export VILLAINTRADE_BUNDLE_ID=com.yourcompany.villaintrade
bash scripts/ios-build.sh archive
bash scripts/ios-build.sh export
```

`APPLE_TEAM_ID` is a team identifier, not an Apple password. Automatic profile updates are off unless you explicitly set `ALLOW_PROVISIONING_UPDATES=1` while signed into an authorized Xcode account. Archive mode creates `build/VILLAINTRADE.xcarchive` only after a successful device build/signing operation; export mode uses your team to export for App Store Connect. Review/validate the archive in Xcode Organizer and upload with Organizer or Apple's Transporter using your own authorized account. Configure TestFlight internal testers, export-compliance/privacy declarations and any required beta review in App Store Connect. No upload was performed here.

For a direct development install, select your registered iPhone as the Xcode destination, choose your signing team and run the App target; the device must satisfy Apple's development signing/trust requirements. An unsigned ZIP or an arbitrary `.ipa` filename does not meet those requirements.

## Notifications and privacy acceptance

The official Capacitor Local Notifications and Push Notifications packages are included. Native AppDelegate forwards APNs registration/failure events, and Debug/Release entitlements use development/production APNs environments. Foreground source-event notifications and permission behavior are separate from server push delivery. Installing a plugin or receiving a device token is not proof of background remote notification delivery.

No APNs signing key, authenticated background push sender or Apple entitlement acceptance was available here. Remote APNs delivery remains externally unverified/unconfigured; it must be implemented/configured against the owner's authorized backend before background alerts can be promised. The research collector does not depend on the phone's notification permission or foreground process. No silent-push research execution or unnecessary background mode is declared.

The app declares no tracking/third-party analytics in its privacy manifest, and native plugins supply their required-reason manifests. Review the final deployment's actual data handling, backend retention and App Store Connect privacy answers before distribution; this configuration is not an Apple privacy approval or independent security certification.
