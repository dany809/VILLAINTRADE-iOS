# Build and download the iPhone application with Safari

Use the repository's current canonical release. The **iOS native build and tests** workflow (`.github/workflows/ios.yml`) contains both simulator/native tests and the **Build unsigned arm64 iPhone IPA for owner signing** job. A second competing device-build workflow is unnecessary.

The device job compiles the existing Xcode project for **arm64 iPhoneOS**, with signing disabled, validates the actual Mach-O executable and packages `Payload/App.app`. It never manufactures an IPA from source files or a simulator build. Version21.0.0/build21 includes the current mobile source; exact commit and SHA256 are recorded with the release artifact.

## Download a published release

1. Sign into the GitHub account that can access the private `dany809/VILLAINTRADE-iOS` repository using Safari.
2. Open the release URL provided with the engineering report, expand **Assets**, and tap **VILLAINTRADE-iOS-UNSIGNED.ipa**. The release also provides SHA256 checksums, source and verification evidence.
3. Save to **Files → Downloads**. If an embedded app browser cannot save it, open the same HTTPS URL in Safari while signed into GitHub. A private release can return404 when the browser lacks repository authorization.

These are actual GitHub files. An internal `/workspace/...` link is not an iPhone download method.

## Run a cloud build when needed

1. In Safari open repository **Actions → iOS native build and tests → Run workflow**. Select the exact current release branch or a reviewed commit-containing branch; do not rebuild an obsolete development branch. Safari's **Request Desktop Website** may expose the workflow controls more clearly.
2. GitHub Actions must be enabled and the account must have available macOS runner capacity. A queued/running job is not a successful build.
3. Require successful simulator, native XCTest and unsigned device jobs for that commit. Inspect logs on failure; no valid device artifact is claimed until its validation/upload step succeeds.
4. Download the artifact named **VILLAINTRADE-iPhone-UNSIGNED-IPA**. Extract the artifact ZIP in Files. It contains **VILLAINTRADE-iOS-UNSIGNED.ipa**, `.ipa.sha256` and `.ipa.json` metadata.
5. CI artifacts have the retention configured by the workflow (currently30 days). Published release assets persist separately and are preferable for installation/archive use.

The simulator artifact **VILLAINTRADE-iOS-simulator-and-test-results** is evidence/developer tooling, not an installable iPhone app. It also contains native test results; its existence is not physical-device verification.

## Owner signing and ESign

The delivered device IPA is **unsigned**. To install it, use your own legitimate valid signing certificate/private key and compatible provisioning profile in an authorized signing tool, such as ESign or Xcode. The profile must authorize the bundle identifier, entitlements and phone where device registration is required. An App Store-only profile cannot be assumed to allow direct sideloading. Expired/revoked certificates, mismatched identifiers or unregistered devices can prevent launch even when compilation succeeds.

Version21 does not request the unused Push Notifications entitlement. Native Keychain and optional biometric protections remain implemented; signing must preserve the intended app identity and supported entitlements. ESign does not itself confer Apple signing authorization. Device trust/developer settings depend on the selected signing method and iOS version.

Keep private signing material on your device or authorized build secret facility. The unsigned cloud job does not require it. Never upload signing keys, broker/model credentials, wallet seeds or provisioning profiles into project source, comments or release artifacts.

## Connect and verify

After installation configure the authoritative Windows backend's private authenticated **HTTPS origin**, following [REMOTE_CONNECTION.md](ecosystem/REMOTE_CONNECTION.md). Enroll the authenticator on desktop first. The iPhone does not run Python, MetaTrader5 or Research30 collection; it reports stale/offline state if the computer sleeps or disconnects.

Native macOS compilation, simulator XCTest, unsigned packaging, owner signing and physical-phone acceptance are separate evidence categories. Verify login/Keychain or FaceID, reconnect, keyboard/input zoom, charts, paper results, account provenance and logout on the actual phone. Background remote APNs delivery is outside the implemented scope; local foreground event alerts remain available. Neither the cloud build nor simulated results establish a profitable trading edge.
