#!/usr/bin/env bash
set -euo pipefail
vt_mode="${1:-simulator}"
vt_mobile_dir="$(cd "$(dirname "$0")/.." && pwd)"
cd "$vt_mobile_dir"
if [[ "$(uname -s)" != "Darwin" ]]; then
  printf '%s\n' 'iOS compilation requires macOS and Xcode. No IPA or simulator build was produced.' >&2
  exit 2
fi
command -v xcodebuild >/dev/null || { printf '%s\n' 'Install Xcode, select it with xcode-select, and accept its license first.' >&2; exit 2; }
command -v npm >/dev/null || { printf '%s\n' 'Install Node.js 22 or newer and npm first.' >&2; exit 2; }
case "$vt_mode" in simulator|test|archive|export) ;; *) printf '%s\n' 'Usage: bash scripts/ios-build.sh [simulator|test|archive|export]' >&2; exit 2;; esac
if [[ "$vt_mode" != "export" ]]; then
  npm ci
  npm run ios:sync
  python3 scripts/ios-verify.py
  xcodebuild -resolvePackageDependencies -project ios/App/App.xcodeproj -scheme App -onlyUsePackageVersionsFromResolvedFile
fi
vt_derived="$vt_mobile_dir/build/DerivedData"
case "$vt_mode" in
  simulator)
    xcodebuild -project ios/App/App.xcodeproj -scheme App -onlyUsePackageVersionsFromResolvedFile -configuration Debug \
      -sdk iphonesimulator -destination 'generic/platform=iOS Simulator' \
      -derivedDataPath "$vt_derived" CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO build
    printf '%s\n' "Simulator-only app: $vt_derived/Build/Products/Debug-iphonesimulator/App.app"
    ;;
  test)
    vt_simulator_id="${VT_IOS_SIMULATOR_ID:-}"
    if [[ -z "$vt_simulator_id" ]]; then
      vt_simulator_id="$(xcrun simctl list devices available --json | python3 -c 'import json,sys; d=json.load(sys.stdin); found=[x["udid"] for items in d["devices"].values() for x in items if x.get("isAvailable") and x.get("name", "").startswith("iPhone")]; print(found[0] if found else "")')"
    fi
    [[ -n "$vt_simulator_id" ]] || { printf '%s\n' 'Install an iPhone Simulator runtime in Xcode, then rerun.' >&2; exit 2; }
    if [[ -e "$vt_mobile_dir/build/iOS-Native-Tests.xcresult" ]]; then
      vt_previous="$(mktemp -d "$vt_mobile_dir/build/native-tests-previous-XXXXXX")"
      mv "$vt_mobile_dir/build/iOS-Native-Tests.xcresult" "$vt_previous/"
    fi
    xcodebuild -project ios/App/App.xcodeproj -scheme App -onlyUsePackageVersionsFromResolvedFile -configuration Debug \
      -destination "platform=iOS Simulator,id=$vt_simulator_id" -derivedDataPath "$vt_derived" \
      -resultBundlePath "$vt_mobile_dir/build/iOS-Native-Tests.xcresult" \
      CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO test
    ;;
  archive)
    : "${APPLE_TEAM_ID:?Set APPLE_TEAM_ID to your existing Apple Developer team ID.}"
    [[ "$APPLE_TEAM_ID" =~ ^[A-Z0-9]{10}$ ]] || { printf '%s\n' 'APPLE_TEAM_ID must be a ten-character team identifier.' >&2; exit 2; }
    vt_bundle="${VILLAINTRADE_BUNDLE_ID:-com.villaintrade.mobile}"
    vt_provision=()
    if [[ "${ALLOW_PROVISIONING_UPDATES:-0}" == "1" ]]; then vt_provision=(-allowProvisioningUpdates); fi
    xcodebuild -project ios/App/App.xcodeproj -scheme App -onlyUsePackageVersionsFromResolvedFile -configuration Release \
      -destination 'generic/platform=iOS' -archivePath "$vt_mobile_dir/build/VILLAINTRADE.xcarchive" \
      "DEVELOPMENT_TEAM=$APPLE_TEAM_ID" "PRODUCT_BUNDLE_IDENTIFIER=$vt_bundle" \
      "${vt_provision[@]}" archive
    printf '%s\n' 'A signed archive is usable only if Xcode completed signing with your valid profile/certificate. Review its Organizer validation before distribution.'
    ;;
  export)
    : "${APPLE_TEAM_ID:?Set APPLE_TEAM_ID to the team that signed the archive.}"
    [[ -d build/VILLAINTRADE.xcarchive ]] || { printf '%s\n' 'No signed archive exists. Run archive mode with your valid signing setup first.' >&2; exit 2; }
    mkdir -p build
    python3 - <<'PY'
import os,plistlib
from pathlib import Path
options={'method':'app-store-connect','signingStyle':'automatic','teamID':os.environ['APPLE_TEAM_ID'],'uploadSymbols':True,'manageAppVersionAndBuildNumber':False}
Path('build/ExportOptions.plist').write_bytes(plistlib.dumps(options))
PY
    xcodebuild -exportArchive -archivePath "$vt_mobile_dir/build/VILLAINTRADE.xcarchive" \
      -exportOptionsPlist "$vt_mobile_dir/build/ExportOptions.plist" -exportPath "$vt_mobile_dir/build/AppStoreExport"
    printf '%s\n' 'Export completed. Upload with Xcode Organizer or Transporter using your own App Store Connect access.'
    ;;
esac
