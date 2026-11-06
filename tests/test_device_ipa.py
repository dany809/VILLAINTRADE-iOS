"""Packaging boundary tests use explicit synthetic binaries, never claim a native compile."""
from pathlib import Path
import importlib.util
import hashlib
import json
import shutil
from unittest.mock import patch
import plistlib
import struct
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("device_ipa", ROOT / "apps/mobile/scripts/package-device-ipa.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class DeviceIPATests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.app = self.root / "App.app"
        self.app.mkdir()
        self.info = {"CFBundlePackageType": "APPL", "DTPlatformName": "iphoneos", "CFBundleSupportedPlatforms": ["iPhoneOS"], "CFBundleExecutable": "App", "CFBundleIdentifier": "com.villaintrade.mobile", "CFBundleVersion": "22", "CFBundleShortVersionString": "21.0.1"}
        self.write_info()
        self.binary(2)
        self.out = self.root / "VILLAINTRADE-Unsigned.ipa"
        # Explicit synthetic current-source web fixtures; these tests do not
        # represent native compilation or a screenshot of a real account.
        self.mobile = self.root / "mobile"
        self.dist = self.mobile / "dist"
        (self.dist / "assets").mkdir(parents=True)
        (self.dist / "cinematic").mkdir()
        (self.mobile / "package.json").write_text(json.dumps({"version": "21.0.1"}))
        project = self.mobile / "ios/App/App.xcodeproj/project.pbxproj"
        project.parent.mkdir(parents=True)
        project.write_text("CURRENT_PROJECT_VERSION = 22;")
        (self.dist / "index.html").write_text('<link rel="stylesheet" href="./assets/ui.css"><script type="module" src="./assets/app.js"></script>')
        (self.dist / "assets/ui.css").write_text('.cinematic-mobile{background:url(/cinematic/penthouse-dusk.webp)}')
        (self.dist / "assets/app.js").write_text('document.body.classList.add("cinematic-mobile");')
        self.scene = self.root / "canonical-scene.webp"
        self.scene.write_bytes(b"EXPLICIT_SYNTHETIC_SCENE_FIXTURE")
        shutil.copy2(self.scene, self.dist / "cinematic/penthouse-dusk.webp")
        shutil.copytree(self.dist, self.app / "public")
        source_patch = patch.object(mod, "MOBILE_ROOT", self.mobile)
        scene_patch = patch.object(mod, "CANONICAL_SCENE", self.scene)
        source_patch.start(); scene_patch.start()
        self.addCleanup(source_patch.stop); self.addCleanup(scene_patch.stop)

    def write_info(self):
        (self.app / "Info.plist").write_bytes(plistlib.dumps(self.info))

    def binary(self, platform):
        (self.app / "App").write_bytes(struct.pack("<IiiIIIII", 0xFEEDFACF, 0x0100000C, 0, 2, 1, 24, 0, 0) + struct.pack("<IIIIII", 0x32, 24, platform, 0, 0, 0))
        (self.app / "App").chmod(0o755)

    def test_fixture_payload_layout_and_explicit_unsigned_metadata(self):
        report = mod.package(self.app, self.out)
        self.assertFalse(report["signed"])
        self.assertFalse(report["ready_to_install_without_signing"])
        with zipfile.ZipFile(self.out) as z:
            self.assertIn("Payload/App.app/App", z.namelist())
            self.assertIn("Payload/App.app/Info.plist", z.namelist())
        self.assertTrue(self.out.with_suffix(".ipa.sha256").exists())
        self.assertEqual(report["visual_edition"], "cinematic-mobile-v1")
        self.assertTrue(report["native_bundle_matches_current_web_build"])
        self.assertEqual(report["scene_sha256"], hashlib.sha256(self.scene.read_bytes()).hexdigest())
        self.assertEqual(report["web_entry_sha256"], hashlib.sha256((self.dist / "index.html").read_bytes()).hexdigest())

    def test_reject_simulator_property_list(self):
        self.info["DTPlatformName"] = "iphonesimulator"
        self.write_info()
        with self.assertRaises(ValueError):
            mod.package(self.app, self.out)

    def test_reject_arm64_simulator_macho_even_with_device_plist(self):
        self.binary(7)
        with self.assertRaises(ValueError):
            mod.package(self.app, self.out)

    def test_reject_non_executable_or_source(self):
        (self.app / "App").write_text("not a compiled application")
        with self.assertRaises(ValueError):
            mod.package(self.app, self.out)

    def test_reject_embedded_signing_material(self):
        for name in ["embedded.mobileprovision", "private.p12", "MASTER.KEY"]:
            p = self.app / name
            p.write_text("test fixture only")
            with self.assertRaises(ValueError):
                mod.package(self.app, self.out)
            p.unlink()

    def test_reject_external_symlink(self):
        outside = self.root / "secret.txt"
        outside.write_text("test fixture only")
        (self.app / "escape").symlink_to(outside)
        with self.assertRaises(ValueError):
            mod.package(self.app, self.out)

    def test_refuse_overwrite(self):
        self.out.write_text("keep existing artifact")
        with self.assertRaises(ValueError):
            mod.package(self.app, self.out)
        self.assertEqual(self.out.read_text(), "keep existing artifact")

    def test_reject_old_native_version_even_with_current_web_bundle(self):
        self.info["CFBundleShortVersionString"] = "21.0.0"
        self.write_info()
        with self.assertRaisesRegex(ValueError, "Native version/build"):
            mod.package(self.app, self.out)
        self.assertFalse(self.out.exists())

    def test_reject_wrong_native_build(self):
        self.info["CFBundleVersion"] = "21"
        self.write_info()
        with self.assertRaisesRegex(ValueError, "Native version/build"):
            mod.package(self.app, self.out)

    def test_reject_missing_or_changed_bundled_scene(self):
        scene = self.app / "public/cinematic/penthouse-dusk.webp"
        scene.unlink()
        with self.assertRaisesRegex(ValueError, "Missing or unsafe"):
            mod.package(self.app, self.out)
        scene.write_bytes(b"OLD_SCENE_FIXTURE")
        with self.assertRaisesRegex(ValueError, "stale web assets"):
            mod.package(self.app, self.out)

    def test_reject_stale_entry_css_or_javascript(self):
        for name in ["index.html", "assets/ui.css", "assets/app.js"]:
            bundled = self.app / "public" / name
            original = bundled.read_bytes()
            bundled.write_bytes(b"OLD_MOBILE_INTERFACE_FIXTURE")
            with self.assertRaisesRegex(ValueError, "stale web assets"):
                mod.package(self.app, self.out)
            bundled.write_bytes(original)

    def test_reject_scene_that_differs_from_current_desktop_art(self):
        self.scene.write_bytes(b"NEW_CANONICAL_SCENE_FIXTURE")
        with self.assertRaisesRegex(ValueError, "canonical desktop scene"):
            mod.package(self.app, self.out)

    def test_matching_web_assets_without_active_cinematic_styles_are_rejected(self):
        for base in [self.dist, self.app / "public"]:
            (base / "assets/ui.css").write_text("body{background:black}")
        with self.assertRaisesRegex(ValueError, "not the cinematic"):
            mod.package(self.app, self.out)

    def test_reject_external_and_unverified_entry_assets(self):
        for reference in ["https://example.invalid/app.js", "../app.js", "./missing.js"]:
            html = '<link rel="stylesheet" href="./assets/ui.css"><script type="module" src="'+reference+'"></script>'
            for base in [self.dist, self.app / "public"]:
                (base / "index.html").write_text(html)
            with self.assertRaises(ValueError):
                mod.package(self.app, self.out)

    def test_refuse_unresolved_bundle_identity(self):
        self.info["CFBundleIdentifier"] = "$(PRODUCT_BUNDLE_IDENTIFIER)"
        self.write_info()
        with self.assertRaises(ValueError):
            mod.package(self.app, self.out)


if __name__ == "__main__":
    unittest.main()
