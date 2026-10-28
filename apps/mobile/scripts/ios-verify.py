"""Native project structure/security checks; never claims Swift compilation."""
from pathlib import Path
import json
import plistlib
import struct
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[3]
MOBILE = ROOT / "apps/mobile"
IOS = MOBILE / "ios/App"


def main():
    checks = []
    project = (IOS / "App.xcodeproj/project.pbxproj").read_text()
    info = plistlib.loads((IOS / "App/Info.plist").read_bytes())
    assert info["NSAppTransportSecurity"]["NSAllowsArbitraryLoads"] is False
    assert info["NSFaceIDUsageDescription"]
    assert not info.get("UIBackgroundModes"), "Research must not run in a suspended iOS process"
    checks.append("ATS requires TLS; Face ID purpose declared; no background-research mode")
    for name in ("BridgeViewController.swift", "VillainSecurePlugin.swift", "SessionOrigin.swift"):
        assert (IOS / "App" / name).is_file()
        assert name + " in Sources" in project
    bridge = (IOS / "App/BridgeViewController.swift").read_text()
    assert "registerPluginInstance(VillainSecurePlugin())" in bridge
    storyboard = ET.parse(IOS / "App/Base.lproj/Main.storyboard")
    assert any(x.attrib.get("customClass") == "BridgeViewController" for x in storyboard.iter("viewController"))
    checks.append("App-local Keychain bridge is in target sources and registered by the main storyboard controller")
    secure = (IOS / "App/VillainSecurePlugin.swift").read_text()
    for required in ("kSecAttrAccessibleWhenUnlockedThisDeviceOnly", "biometryCurrentSet", "kSecAttrSynchronizable", "interactionNotAllowed", "SessionOrigin.account(origin)"):
        assert required in secure
    assert "print(" not in secure and "NSLog(" not in secure
    checks.append("Keychain protection, non-syncing origin binding, biometric access control and no native secret logging configured")
    for method in ("configure", "saveSession", "loadSession", "clearSession", "biometricStatus", "unlock"):
        assert f'CAPPluginMethod(name: "{method}"' in secure
        assert f"func {method}(" in secure
    checks.append("All six secure-storage bridge methods are declared and implemented")
    for name in ("PrivacyInfo.xcprivacy", "App.entitlements"):
        plistlib.loads((IOS / "App" / name).read_bytes())
        assert name in project
    assert "aps-environment" not in plistlib.loads((IOS / "App/App.entitlements").read_bytes())
    checks.append("Privacy manifest is valid; unused remote-push capability is not requested")
    icon = (IOS / "App/Assets.xcassets/AppIcon.appiconset/AppIcon-512@2x.png").read_bytes()
    assert icon[:8] == b"\x89PNG\r\n\x1a\n"
    width, height, _, color = struct.unpack(">IIBB", icon[16:26])
    assert (width, height) == (1024, 1024) and color in (0, 2), "App Store icon must be opaque"
    ET.parse(IOS / "App/Base.lproj/LaunchScreen.storyboard")
    checks.append("Opaque 1024px native icon and branded launch screen supplied")
    lock = json.loads((IOS / "App.xcodeproj/project.xcworkspace/xcshareddata/swiftpm/Package.resolved").read_text())
    pin = lock["pins"][0]
    assert pin["state"] == {"version": "7.6.9", "revision": "ac5dacb8f1f5abf4b8297b34cfc3860d3f9202df"}
    assert 'exact: "7.6.9"' in (IOS / "CapApp-SPM/Package.swift").read_text()
    checks.append("SwiftPM Capacitor dependency is pinned to the verified official 7.6.9 tag/revision")
    scheme = ET.parse(IOS / "App.xcodeproj/xcshareddata/xcschemes/App.xcscheme")
    assert any(x.attrib.get("BlueprintName") == "AppTests" for x in scheme.iter("BuildableReference"))
    assert "SessionOriginTests.swift in Sources" in project
    checks.append("Shared Xcode scheme includes the native origin-policy XCTest target")
    report = {"type": "Linux structural and security configuration checks, not a native compile",
              "passed": len(checks), "checks": checks, "native_compile_verified": False,
              "native_biometric_keychain_tests_run": False, "signed_device_build": False,
              "apns_delivery_verified": False, "background_remote_alerts_in_release_scope": False,
              "external_requirements": ["macOS/Xcode for compilation and simulator XCTest", "Physical iPhone for Keychain/Face ID acceptance", "Valid Apple signing/provisioning for a device build"]}
    destination = ROOT / "docs/IOS_NATIVE_VERIFICATION.json"
    destination.write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
