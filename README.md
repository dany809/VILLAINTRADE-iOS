# VILLAINTRADE-iOS
Native iPhone project and mobile source from the existing VILLAINTRADE release. The application source is preserved; build/export tooling is separate.

- [Build and signing instructions](docs/IOS_NATIVE.md)
- [Source package guide](README_SOURCE.md)
- [Private HTTPS backend connection](docs/ecosystem/REMOTE_CONNECTION.md)
- Xcode project: `apps/mobile/ios/App/App.xcodeproj`

The iOS app requires your authoritative VILLAINTRADE backend. It does not run MT5 or the research collector on the phone. No broker credentials, API keys or signing material belong in this repository. Native signing/device acceptance and provider connectivity must be verified separately.

The original complete release ZIP is intended for the private Releases section, not the Git tree.

For a cloud-built device IPA and iPhone download instructions, read [IPHONE_CLOUD_BUILD.md](docs/IPHONE_CLOUD_BUILD.md). The manual workflow exports an unsigned device IPA; ESign still needs your compatible valid certificate and provisioning profile.

The cloud device build has now succeeded: [actual build run](https://github.com/dany809/VILLAINTRADE-iOS/actions/runs/40321512846). See [verification and outstanding limitations](docs/GITHUB_EXPORT_VERIFICATION.json). The IPA is unsigned; no physical-device installation is claimed.
