# VILLAINTRADE Mobile 21.0.3 — Cinematic, build 24

The 21.0.2 update removed the Home planet but left a separate decorative planet on the login screen. The user confirmed that the remaining planet appears before connecting. Version 21.0.3 removes that login artwork and its reserved space as well. Login and Home now contain no decorative planet, while all six specialist planets remain in Agents. The prior 21.0.2 release remains available for rollback.

The prior 21.0.0 IPA retained the original mobile appearance. This release changes the dedicated iPhone application itself, using the exact original dusk-interior artwork shared with the cinematic desktop. It includes glass panels, floating navigation, consistent SVG icons, colored research cards, touch-sized controls and the existing six planetary identities. Agents and War Room now share one workspace; previous War Room navigation remains a working alias.

The login and Security screens identify **Mobile 21.0.3 · Cinematic**. Re-signing the old IPA cannot produce this interface. The native packager rejects an old application version, mismatched build number, missing scene, stale web assets or a non-cinematic active entry point. Its JSON report records actual bundled asset hashes and `visual_edition: cinematic-mobile-v1`.

## Verification

- 87 mobile unit tests passed, including specialist conversation routing and unified council navigation.
- Production TypeScript/Vite build and dependency compatibility checks passed. Full npm audit reported zero vulnerabilities.
- 128 Python device-packaging and release-gate checks passed.
- Production Chromium acceptance checks that login, non-agent workspaces and logout contain no decorative planets, and verifies reduced motion on all six retained specialist planets. It uses explicitly synthetic API fixtures, real bundled Plotly rendering, phone/landscape widths, authenticated interactions, offline recovery, focused typing and logout privacy. Its report lists the exact checks and entry hash. Fixtures are not evidence of real provider connectivity.
- Native macOS simulator and arm64 iPhoneOS compilation must be reported separately from browser results. A newly compiled unsigned IPA requires valid owner signing before installation. Physical iPhone acceptance is not established by cloud tests.

No broker, strategy, Research30, paper accounting, backend authentication or desktop visual code is changed. Native Keychain and HTTPS policies remain enforced; live execution controls are unchanged. The scene is original project artwork, not the reference video. No private data, reference footage or signing credentials are included.

## Build and verify

```sh
cd apps/mobile
npm ci
npm test
npm run ios:sync
bash scripts/ios-build.sh simulator
bash scripts/ios-build.sh test
```

The last two commands require macOS/Xcode. `.github/workflows/ios.yml` separately compiles the actual arm64 iPhoneOS executable and runs `package-device-ipa.py`; it never packages a simulator as an IPA. For local browser acceptance, run `python tests/e2e_mobile_cinematic.py` from the repository with Playwright/Chromium installed, after building mobile assets. That same test accepts `--dist` pointing at the `public/` directory extracted from the new IPA.

GitHub Actions reported exhausted artifact storage during this release. The manual `iphone-cinematic-release.yml` workflow therefore runs web/security checks, simulator compilation, native XCTest and device compilation in one macOS job, then uploads the verified IPA, source and evidence directly to a private GitHub Release. It does not delete existing artifacts or weaken tests. Both supported macOS 15 runner pools can be selected; queue time and compilation success must be reported honestly. There is no new downloadable IPA until that workflow completes successfully.

## Install and rollback

Download the artifact from the successful run for this release and confirm its report says version **21.0.3**, build **24**, and **cinematic-mobile-v1**. Sign using your existing valid certificate and compatible provisioning profile; keep the same bundle identifier (`com.villaintrade.mobile`) and signing identity when updating to preserve the local app container where iOS permits. Do not delete the installed app just to update its appearance.

Open the app and confirm the scene and version label before connecting to your existing private HTTPS backend. The Windows backend remains authoritative; no database migration or new study is needed. Keep your existing endpoint and authenticator available if iOS requires a fresh login. Signing/device-registration issues must be resolved with the certificate/profile owner, never by sharing private keys or recovery phrases in this repository.

For rollback, retain the previous signed app and the same backend workspace. The immediate rollback checkpoint is the 21.0.2 source commit `3d4c5105e2d1afb94964acf922be4399ac378462`, preserved in Git, its immutable mobile release and a local engineering bundle created before this change. No owner data was accessed or reset.
