# Build and retrieve the iPhone IPA using Safari

The native app's functionality is unchanged. The additional **iOS unsigned device IPA** workflow compiles the existing Xcode project on a GitHub-hosted macOS runner, with signing disabled. It targets **arm64 iPhoneOS**, not an iOS Simulator. It does not require or download signing certificates or broker/model credentials. The original simulator workflow remains available separately.

## Run and download on an iPhone

1. Sign into the GitHub account that can access this private repository using Safari. Open the repository's **Actions** tab. If necessary use Safari's **Request Desktop Website** so the Actions controls and artifacts are visible.
2. Select **iOS unsigned device IPA**, choose **Run workflow**, and run the default branch. GitHub Actions must be enabled and the account must have available macOS runner minutes or billing authorization. This workflow does not change your billing settings.
3. Open that run. A queued/running job is not a successful build. If it fails, inspect its build evidence and logs; no IPA is claimed until the artifact step succeeds.
4. After success, under **Artifacts**, tap **VILLAINTRADE-iPhone-Unsigned-IPA** and download the artifact ZIP. Access requires the authenticated GitHub account; this is a real GitHub download, not an internal workspace link.
5. Save the ZIP in **Files → Downloads**, tap it to extract, and locate **VILLAINTRADE-Unsigned.ipa**. The same artifact includes the IPA's SHA256 and JSON build metadata. Artifacts expire after 14 days; download them before then or rerun the workflow.

## ESign and physical-device installation

The output is explicitly **unsigned**. Naming a ZIP `.ipa` does not make it installable. The packaging tool checks the compiled app's property list and main executable's arm64/iPhoneOS Mach-O platform before packaging `Payload/App.app`.

You still need your own legitimate, valid signing certificate/private key and a compatible provisioning profile. The profile must authorize the app's bundle identifier and required entitlements, and the iPhone must be registered where that profile requires it. Use the same identifier and entitlements when signing in ESign. An App Store distribution profile cannot be assumed to permit direct device installation. Expired/revoked certificates, mismatched identifiers or profiles, unsupported entitlements, or unregistered devices can prevent installation or launch.

Do not add signing keys, `.p12`/`.p8` files, certificate passwords, provisioning profiles, Apple account credentials, broker passwords, wallet keys, or AI provider secrets to Git, GitHub comments, artifacts, or this chat. For phone-side signing, keep the authorized signing material on your device; this workflow never needs it. ESign itself does not supply valid Apple signing authorization. Installation may require the trust/developer settings applicable to your chosen signing method and iOS version.

The app declares Push Notifications capability; the signing profile and effective entitlements need to match. Background APNs delivery still needs an authorized backend sender and was not verified by generating an IPA. Do not silently remove security controls or claim notification delivery is verified to make a signature pass.

## Backend connection

The iPhone does not run Python, MetaTrader 5, or Research30 collection. Enter the authenticated **HTTPS** address of the existing VILLAINTRADE backend after configuring private remote access. Read [REMOTE_CONNECTION.md](ecosystem/REMOTE_CONNECTION.md). `127.0.0.1` on the iPhone refers to the iPhone. When the backend PC is off, asleep, or disconnected, the client shows unavailable/stale state and cannot keep research collecting.

## Verification limits

Unit tests for the packaging guardrails are run before the native build. A successful macOS workflow proves compilation and packaging for the recorded commit; it does not prove physical-iPhone installation, Keychain/Face ID behavior, live broker connectivity, APNs delivery, trading profitability, or Apple App Store approval. Those require separate verification. Source ZIPs and the original dual-platform ZIP remain unchanged by these additional CI files.
