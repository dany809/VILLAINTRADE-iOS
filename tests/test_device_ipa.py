"""Packaging boundary tests use explicit synthetic binaries, never claim a native compile."""
from pathlib import Path
import importlib.util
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
        self.info = {"CFBundlePackageType": "APPL", "DTPlatformName": "iphoneos", "CFBundleSupportedPlatforms": ["iPhoneOS"], "CFBundleExecutable": "App", "CFBundleIdentifier": "com.villaintrade.mobile", "CFBundleVersion": "1"}
        self.write_info()
        self.binary(2)
        self.out = self.root / "VILLAINTRADE-Unsigned.ipa"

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

    def test_refuse_unresolved_bundle_identity(self):
        self.info["CFBundleIdentifier"] = "$(PRODUCT_BUNDLE_IDENTIFIER)"
        self.write_info()
        with self.assertRaises(ValueError):
            mod.package(self.app, self.out)


if __name__ == "__main__":
    unittest.main()
