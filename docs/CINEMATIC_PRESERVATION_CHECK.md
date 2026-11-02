# Cinematic preservation source check

Baseline: `c0d00fce47a59f9880f14549d037c3a6a9896673`. This is a read-only worktree comparison, not certification of a new installer or the owner’s physical PC.

Checked at: `2026-11-02T02:11:32.758840+00:00`. Git HEAD at comparison: `c0d00fce47a59f9880f14549d037c3a6a9896673`; uncommitted integrated worktree contents are included. The release commit is recorded separately in [CINEMATIC_RELEASE_VERIFICATION.md](CINEMATIC_RELEASE_VERIFICATION.md).

Protected source/function comparisons: **74**. Unchanged: **74**.

Original Research30 study dates (`2026-10-20T16:54:23Z` to `2026-11-19T16:54:23Z`), schema modules, pre-migration backup routines and original-table fingerprint routines are included. No private runtime database or credential was accessed. Dependency locks are audited separately; identical feature source does not certify a changed dependency graph.

| Protected file or function | Result | Baseline SHA256 |
|---|---|---|
| `apps/mobile/ios/.gitignore` | Identical | `2b7132a9943d2622e51e656897ca5162f56b121b40b423dedce1fbc699dba88a` |
| `apps/mobile/ios/App/App.xcodeproj/project.pbxproj` | Identical | `d78abc216e18b80f468b20cdad0c3db6c077988786b2b6ed25afe236d7b31aa6` |
| `apps/mobile/ios/App/App.xcodeproj/project.xcworkspace/contents.xcworkspacedata` | Identical | `d6149a9e0b2a55db374fba8625bf521e274d7b9426a0045ce35e7ac195883bf8` |
| `apps/mobile/ios/App/App.xcodeproj/project.xcworkspace/xcshareddata/IDEWorkspaceChecks.plist` | Identical | `dfa0f9bb85b95ccba9c6811adadf8cb407fb5d52088e89db83ebc308ec448542` |
| `apps/mobile/ios/App/App.xcodeproj/xcshareddata/xcschemes/App.xcscheme` | Identical | `d8a8ae19b268452d609a77c9d5fa0b7257cfe29135ca751be19269d9dae7b711` |
| `apps/mobile/ios/App/App/App.entitlements` | Identical | `55a9c3dbd2e3925788619684eace456de8fcbdd4e0afb681237cdcff36d6bda9` |
| `apps/mobile/ios/App/App/AppDelegate.swift` | Identical | `d38b28d5ef919353d81e0366c4d006eb5f302d495bbbf18d8aeeb446834a980a` |
| `apps/mobile/ios/App/App/Assets.xcassets/AppIcon.appiconset/AppIcon-512@2x.png` | Identical | `9906d089d723e1174d1b01e0368989dfce466db8d598d7bb7e2f300713e52614` |
| `apps/mobile/ios/App/App/Assets.xcassets/AppIcon.appiconset/Contents.json` | Identical | `5c09bec6eede599b14fa9e4c44b03e7febebc930615a0cd70f02981c09dfe48a` |
| `apps/mobile/ios/App/App/Assets.xcassets/Contents.json` | Identical | `972ec1fd42325872438eb085ac29e94f51c10788ec18ec5549439950866c541d` |
| `apps/mobile/ios/App/App/Assets.xcassets/LaunchMark.imageset/Contents.json` | Identical | `51f2b0bc709081ae7132190c9915c43b997a2badc0c315697cca676b04688e41` |
| `apps/mobile/ios/App/App/Assets.xcassets/LaunchMark.imageset/LaunchMark.png` | Identical | `9906d089d723e1174d1b01e0368989dfce466db8d598d7bb7e2f300713e52614` |
| `apps/mobile/ios/App/App/Assets.xcassets/Splash.imageset/Contents.json` | Identical | `041481917eb249533ac6dd63d283bc6190b2d0642a93deda11b2ed0f6f7b605a` |
| `apps/mobile/ios/App/App/Assets.xcassets/Splash.imageset/splash-2732x2732-1.png` | Identical | `1b5002b74a5500e697298ced06ca2811ac33f2771f236f3c720ff23243890530` |
| `apps/mobile/ios/App/App/Assets.xcassets/Splash.imageset/splash-2732x2732-2.png` | Identical | `1b5002b74a5500e697298ced06ca2811ac33f2771f236f3c720ff23243890530` |
| `apps/mobile/ios/App/App/Assets.xcassets/Splash.imageset/splash-2732x2732.png` | Identical | `1b5002b74a5500e697298ced06ca2811ac33f2771f236f3c720ff23243890530` |
| `apps/mobile/ios/App/App/Base.lproj/LaunchScreen.storyboard` | Identical | `9d98ef3d72c8a6949bb92fed0024c1aa98b71a4e779b36aacfbd848cb2726383` |
| `apps/mobile/ios/App/App/Base.lproj/Main.storyboard` | Identical | `c97a263ae64402b9a7c16916ef53defd1960eaa5928e7824e6de09d6d37050bd` |
| `apps/mobile/ios/App/App/BridgeViewController.swift` | Identical | `a2697495e8596defdf2f83f5edc1130bbeaa0fc7ae2f48d581699958863bfd69` |
| `apps/mobile/ios/App/App/Info.plist` | Identical | `55491f2692d46e359621fa51aeceb33ef84d5353c81e23bc1f70f584f04b6a95` |
| `apps/mobile/ios/App/App/PrivacyInfo.xcprivacy` | Identical | `6ae61890ed9548b952eb7421258aa85bbc8746ac4fa0e20469e88f0e199b8574` |
| `apps/mobile/ios/App/App/SessionOrigin.swift` | Identical | `8b5f99b0cde7f8652073b267c0620993ba1b8776be8f132e63caa84c8d3afda1` |
| `apps/mobile/ios/App/App/VillainSecurePlugin.swift` | Identical | `0dbfd045fe17695fe774bb3d96730e41cb8d3cfb4d414ce790962d0672d37f2a` |
| `apps/mobile/ios/App/App/config.xml` | Identical | `e9dcda493e663c5c4db9e3cb3bd968477a6e90aa8840bcbba40d72ed54b767ce` |
| `apps/mobile/ios/App/AppTests/SessionOriginTests.swift` | Identical | `5c1816818c1d13125d72ee2dd2a58050d837eace47f24b9115432cfe197f8e03` |
| `apps/mobile/ios/App/CapApp-SPM/.gitignore` | Identical | `4b958e2b4dd57319aadef2551153c74b9cb5ffe9f89d6e3e491122a94913f016` |
| `apps/mobile/ios/App/CapApp-SPM/Package.swift` | Identical | `310aabc2d111031adf75d65e845a9ec3b7169bc8f68585fc1c1558ab6c8c42dd` |
| `apps/mobile/ios/App/CapApp-SPM/README.md` | Identical | `57b818dc59b59e0a00887c6cca7ab2917dd056ee29b58dee314831b13fcd4f9f` |
| `apps/mobile/ios/App/CapApp-SPM/Sources/CapApp-SPM/CapApp-SPM.swift` | Identical | `70bf9dafddc35e3877dfb133a996f5be7ccd1e132897a98fdbf4869ff605ece9` |
| `apps/mobile/ios/capacitor-cordova-ios-plugins/CordovaPluginsResources.podspec` | Identical | `6ace787f88f8c8da88526ed2ecdf0b9bd659cdb64f56bd5e73a684e0d26b7e06` |
| `apps/mobile/ios/capacitor-cordova-ios-plugins/resources/.gitkeep` | Identical | `01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b` |
| `apps/mobile/ios/capacitor-cordova-ios-plugins/sources/.gitkeep` | Identical | `01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b` |
| `apps/mobile/ios/debug.xcconfig` | Identical | `4838938a72b913b99cfda54a43bbe73f05893071dc6e3702b0adc44794b64272` |
| `apps/mobile/src/api.ts` | Identical | `55a1f2d173b0f1a7f325d2a1972d851797b6ad2a7b49719e0588f32da42fc5cd` |
| `apps/mobile/src/execution-mode.ts` | Identical | `c3f827e0e43c5afbee6d353cb1963fc6635fba7067d62bb753313c1ce5a15f78` |
| `apps/mobile/src/indicators.ts` | Identical | `3f91fc1fb58cf958132fee7b504dbddf61bdb5329f9d2aed071cb5ceb8a8dfc8` |
| `apps/mobile/src/latest-request.ts` | Identical | `cbaab8e80191239594fe80aed2dec118162d93800cd35d49fe2b0fb4adb79d0a` |
| `apps/mobile/src/main.ts` | Identical | `db9c60c0d4c82619648ba986d3341a29c02743dab5e87b14a52c8480b5e32164` |
| `apps/mobile/src/native.ts` | Identical | `2b807065961f3fed3859eaf37d18c4b3cafd9bc231c23fc41d1cd828b85a17ee` |
| `apps/mobile/src/provenance.ts` | Identical | `9999c9a8e3400d389b138f6743c7fdf982b74afbce7f82c30a95cd92c3f2fab4` |
| `apps/mobile/src/style.css` | Identical | `ae16da79e0620602b6bb2fafdf053964004be32fff434a187a9433d71d1204d8` |
| `backend_host.py` | Identical | `40772b7e813dfc0e8f660f8af484c66f0d1976084c15dfaa0f49dbf8ea7fb077` |
| `public/assets/plotly-vt.bundle.min.js` | Identical | `6ceddd4bac82a64f5a2b8814a4d10bb4288379262f1989caee3148e7c3509c72` |
| `public/assets/v11-worlds.js` | Identical | `9579303d2c60f9a721f6bd1b7cd4fc8f6d7e572655cabe9be6cf00903dc119d8` |
| `research30/__init__.py` | Identical | `9f5cae835d21183225d9c432fa695604ed17ab8a8a46b62ed29c535bd55c59ff` |
| `research30/cli.py` | Identical | `661bf3ec96570ebf7c74a8ee2580b79f1668c1b0a149c0cc99e439ed434240cf` |
| `research30/collector.py` | Identical | `4ce42a7df4ffab63130c29ecc96b1434b4ccb601fdfe4a1484ef10801537451b` |
| `research30/core.py` | Identical | `db9fdba33a9be4075aa7496aef3ba3b097180465e18f97f25da2f99b00018fee` |
| `research30/dashboard.py` | Identical | `1fe922476c6cec1236bd76af0ccd333dcc1b15d596cfe3bd18fc5fd68508620a` |
| `research30/maintenance.py` | Identical | `e76ca9e70a31dcad99389e8cc742e152b93fecec29e1a7e242f3ff343e924103` |
| `research30_resilient/__init__.py` | Identical | `c2a3600580f580e48b74ed8bd04665e6064a53e85946fde751be5271b4831bdd` |
| `research30_resilient/cli.py` | Identical | `8825de855940bd24f02a4b2c0c4ee6437fe3ca292ea30164526fceb9329424a3` |
| `research30_resilient/dashboard.py` | Identical | `5b3bf53c648bd3d932a29c1bf8022bbc8eb81aca48b98535413b699131d134a1` |
| `research30_resilient/feeds.py` | Identical | `b62dc6380039f30a21593682c31c2ca8558201195cd6efe67ae4a13723400f7d` |
| `research30_resilient/historical.py` | Identical | `0cb51e3dee2abc74424ba656b44a8da369c6e969e8a69d091d46bde3ad28bfb1` |
| `research30_resilient/outcomes.py` | Identical | `e3aea261a235fb85857e656a31dc1a4a0c1172fd8770baebb5f90b485f866b1a` |
| `research30_resilient/service.py` | Identical | `28d8b764d4c14d5d05296a6034afe2d0113796aa2842d08ce08ef21d27e04139` |
| `research30_resilient/thesis.py` | Identical | `cd9fc9dbcc0e1f5e25d04e6354b9906c661cd85fc635b942060c8d08a9a9aac3` |
| `scripts/Configure-Remote.ps1` | Identical | `9f78741c24f419948cfd1baf828367d1de46a9075ca510c70ea817a8bea8ddf0` |
| `vtcore/backtest.py` | Identical | `d5c53580050b39ee876cd2f7a07e46d9ab93a0f805b5d03d98d330f6b2efe518` |
| `vtcore/ecosystem.py` | Identical | `7ae7483a8430cc400a62f525324375428b70d49529f3bd5ff7cb4e9e4d6522f2` |
| `vtcore/execution.py` | Identical | `e33cc23466064afe32d24d207572b0a76b84c7f62f25d965c9a5b118faac17fc` |
| `vtcore/migrations.py` | Identical | `437dfa6e0bb75e03623ff17282bc0530b7d7e9e71ca49776a83b01c5ad8e0504` |
| `vtcore/security.py` | Identical | `78ad9ea33bcc45b901007a6305f1515600530722cdff37125700cd14ac28344c` |
| `vtcore/store.py` | Identical | `3c7a7aa6e2e620ebc6fccd7c442888be975683b5461b28fc2b9593eb0717fa83` |
| `vtcore/strategy.py` | Identical | `9e985bf37ac2886994b1e97728a68ffef3e07030485c7103590de7bd58636b7b` |
| `vtcore/wallet.py` | Identical | `53e2e3dcddb7cac32cebdd3f4e182edb3617b9e3d8c27e18f466fc8701901ad7` |
| `vtcore/research19.py::verify_existing` | Identical | `61acd94840286bbefbf2da9a0244feadb0f07e1c9b8af7d7109fbc3e30720475` |
| `vtcore/research19.py::original_fingerprint` | Identical | `5a7911c87a3a4fe22bbf541107a14f8718ff1fe89e00d4651c542f1b33b4b4d0` |
| `vtcore/research19.py::bounded_backup` | Identical | `100a79f39dbe7071c05661f3dcf77180cb0ea622467867987049f2e79fb45f80` |
| `vtcore/research19.py::ExistingStudy` | Identical | `fc47dfaede077138d8dab72d60f48d44f1945c19ec12660fab5b7d1ef3b94369` |
| `vtcore/research19.py::backup_and_migrate` | Identical | `b771d53f0ea14769380c409691e45465f28880cf504607386318509732b365b9` |
| `vtcore/research19.py::START` | Identical | `c967a0bad9545ee92acec15cba9b536cbdba3801c9d832c7dbd1a368dcf9541e` |
| `vtcore/research19.py::END` | Identical | `dab714340601f94c393aee68be456a2059028c3dea9c892c3b87bbf49dd6c8e7` |

This evidence covers source preservation only. It does not include intentionally reconciled runtime, broker, Council, chart/controller and presentation modules; those require behavioral tests. Full regression, packaged application, real-provider and physical-device results are reported separately in [CINEMATIC_RELEASE_VERIFICATION.md](CINEMATIC_RELEASE_VERIFICATION.md). Existing collector/account state is not present in this checkout and is not included in release archives.
