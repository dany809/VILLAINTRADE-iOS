# VILLAINTRADE MOBILE 21 — native iPhone application

The current project is `apps/mobile/ios/App/App.xcodeproj`, scheme **App**, marketing version **21.0.0**, build **21**. It bundles the dedicated touch interface through Capacitor7.6.9 and Swift Package Manager. The Windows V11 renderer remains separate. The shared backend API remains `/api/v1`.

The release verification report identifies the exact source commit, macOS workflow, simulator results and unsigned device artifact. An unsigned device IPA and simulator `.app` are different artifacts; neither is a signed installable release. The current mobile changes pass85 software tests and the production web build locally. The native configuration check passes8 structural/security checks; those checks alone do not establish native compilation. New native build evidence must come from the release's successful macOS run.

## Requirements and one build path

Use Node.js22, Python3, a supported full Xcode installation with an iOS Simulator runtime, and macOS. Select Xcode with `xcode-select` and accept its license. From the repository's `apps/mobile` directory:

```bash
bash scripts/ios-build.sh simulator
bash scripts/ios-build.sh test
```

These commands install exact npm lockfile versions, compile the mobile interface, run `cap sync ios`, check native configuration, resolve the committed SwiftPM version and compile/test the existing project. Do not run `cap add ios` over the customized project. CocoaPods is unnecessary. Generated `dist`, native `public` and native `capacitor.config.json` are recreated from source; they are not competing source versions.

The pinned Capacitor SwiftPM revision is `ac5dacb8f1f5abf4b8297b34cfc3860d3f9202df` (7.6.9). `Package.resolved` and both npm package locks belong in source control. CI must not silently select an unpinned native SDK.

Successful simulator output: `apps/mobile/build/DerivedData/Build/Products/Debug-iphonesimulator/App.app`. Native XCTest result: `apps/mobile/build/iOS-Native-Tests.xcresult`; an existing result is preserved before a new test run. The native suite validates origin policy, while web tests cover API/session behavior and actual mobile DOM controls using isolated fixtures. FaceID/Keychain acceptance on a physical phone is a separate check.

For interactive Xcode development:

```bash
npm ci
npm run ios:sync
npm run ios:open
```

## Secure connection and sessions

Configure an owner-controlled, authenticated private **HTTPS origin**; read [REMOTE_CONNECTION.md](ecosystem/REMOTE_CONNECTION.md). The phone cannot reach the Windows PC using `127.0.0.1`, `localhost` or another phone-loopback address. ATS stays enabled, redirects are refused, and malformed proxy HTML is reported as a routing error instead of a successful connection. Broker passwords, model-provider keys and wallet signing keys never belong in the mobile bundle.

Native sessions use an origin-bound, non-synchronizing iOS Keychain item, accessible only while this device is unlocked. Optional biometric protection is enforced by Keychain's `biometryCurrentSet` access-control flag; changing a JavaScript preference cannot bypass an existing protected item. If the user explicitly chooses device-only storage without biometrics, Unlock uses the noninteractive Keychain read. When biometric protection is requested but unavailable, saving fails visibly rather than silently downgrading protection. A change of enrolled biometrics can require password+authenticator login again.

The backend controls expiration and revocation. Rotation cannot restore a locked session; expired and out-of-order responses are discarded. Lock clears displayed private caches. Sign-out removes the local saved session even when disconnected and tells the user if server revocation could not be confirmed; revoke that session from desktop when needed. Browser preview keeps its token in memory only.

Native app lifecycle pauses network work in the background and resumes synchronization on return. An app-switcher privacy cover obscures financial data while inactive; it does not prevent user screenshots. Foreground market refresh uses bounded30-second polling; healthy WebSocket snapshots replace redundant state polling. Snapshot ordering and separate event replay cursors prevent stale state and missed event batches across reconnects.

## Supported scope

The phone displays shared broker accounts, source-attributed quotes/candles/charts, six agents, War Room conversations, original Research30 history/control, paper positions/results and separate historical/live performance. Paper values use backend contract-aware accounting; stale/unverified marks are labeled. Missing research metadata does not create dates, observations or apparent study progress.

The authoritative backend runs MT5, collectors, strategy evaluation, AI calls and the persistent paper ledger. The phone does not continue these processes if Windows is asleep, shut down or unreachable. Real-money order approval and broker credential administration remain controlled on the backend and are not silently enabled by mobile.

Foreground local notifications use the official Capacitor LocalNotifications plugin after permission is granted. Remote APNs delivery is outside this release's implemented scope. The unused push plugin, token-registration hooks and push entitlement were removed; no push capability is required to sign this version. No unnecessary background execution mode is declared.

## Signed device installation and TestFlight

You need your own valid Apple signing certificate/private key, matching provisioning profile, authorized team/bundle identifier, and registered device where that profile requires it. The default identifier is `com.villaintrade.mobile`. Signing material stays in an owner-controlled Keychain or CI secret facility, never in repository source, release archives or issue comments.

After configuring the authorized signing environment:

```bash
export APPLE_TEAM_ID=YOUR10CHARTEAM
export VILLAINTRADE_BUNDLE_ID=com.yourcompany.villaintrade
bash scripts/ios-build.sh archive
bash scripts/ios-build.sh export
```

The team ID is an identifier, not a password. Automatic profile updates require explicitly setting `ALLOW_PROVISIONING_UPDATES=1`; otherwise the script uses existing signing setup. Archive output is `apps/mobile/build/VILLAINTRADE.xcarchive`; successful export writes `apps/mobile/build/AppStoreExport`. Validate the archive in Xcode Organizer and upload through Organizer/Transporter with authorized App Store Connect access. TestFlight distribution also requires the owner's app record, compliance answers and any required review.

For direct device development, select your registered phone in Xcode and run the signed App target. For owner signing of the unsigned cloud IPA, follow [IPHONE_CLOUD_BUILD.md](IPHONE_CLOUD_BUILD.md). A simulator ZIP cannot be signed into a device application.

Before acceptance, verify physical-device installation, HTTPS login/renewal/logout, FaceID if selected, background/foreground reconnection, safe areas, keyboard/input focus and zoom, chart gestures and shared paper/account data. Record those separately from simulator/software tests. Real HFM/AI access, signing, physical-device interaction and longer forward paper observation remain external checks; compilation does not establish trading profitability.
