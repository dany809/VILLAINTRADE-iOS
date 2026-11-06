#!/usr/bin/env python3
"""Package a compiled unsigned iPhoneOS app; never turns source/simulator code into an IPA."""
from __future__ import annotations

import argparse
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import plistlib
import re
import stat
import struct
import zipfile


MOBILE_ROOT = Path(__file__).resolve().parents[1]
CANONICAL_SCENE = MOBILE_ROOT.parents[1] / "public/assets/cinematic/penthouse-dusk.webp"


class WebEntries(HTMLParser):
    def __init__(self):
        super().__init__()
        self.styles = []
        self.scripts = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "link" and values.get("rel") == "stylesheet":
            self.styles.append(values.get("href", ""))
        if tag == "script" and values.get("type") == "module":
            self.scripts.append(values.get("src", ""))


def cinematic_bundle(app: Path, info: dict) -> dict:
    """Prove the native bundle contains the newly built mobile UI, not an old IPA.

    Source/build locations belong to this checkout. Merely renaming an older IPA
    or changing its version cannot satisfy the actual asset byte comparisons.
    """
    expected_version = json.loads((MOBILE_ROOT / "package.json").read_text())["version"]
    project = (MOBILE_ROOT / "ios/App/App.xcodeproj/project.pbxproj").read_text()
    builds = set(re.findall(r"CURRENT_PROJECT_VERSION\s*=\s*(\d+)\s*;", project))
    if (info.get("CFBundleShortVersionString") != expected_version or len(builds) != 1
            or str(info.get("CFBundleVersion")) != next(iter(builds))):
        raise ValueError("Native version/build does not match the current cinematic mobile source")
    web = app / "public"
    dist = MOBILE_ROOT / "dist"
    entry = dist / "index.html"
    if not entry.is_file() or not (web / "index.html").is_file():
        raise ValueError("Build and sync the current cinematic web bundle before packaging")
    expected = {}
    for source in sorted(dist.rglob("*")):
        if not source.is_file():
            continue
        relative = source.relative_to(dist)
        bundled = web / relative
        if source.is_symlink() or not bundled.is_file() or bundled.is_symlink():
            raise ValueError("Missing or unsafe cinematic web asset: " + relative.as_posix())
        data = source.read_bytes()
        if bundled.read_bytes() != data:
            raise ValueError("Native application contains stale web assets: " + relative.as_posix())
        expected[relative.as_posix()] = hashlib.sha256(data).hexdigest()
    scene = "cinematic/penthouse-dusk.webp"
    if scene not in expected or (web / scene).read_bytes() != CANONICAL_SCENE.read_bytes():
        raise ValueError("Cinematic scene is missing or differs from the canonical desktop scene")
    parsed = WebEntries()
    parsed.feed(entry.read_text(encoding="utf-8"))
    if not parsed.styles or not parsed.scripts:
        raise ValueError("Cinematic entry must load actual bundled styles and application code")
    def content(reference):
        # Vite emits local ./assets/ paths. Refuse external URLs and traversal.
        if (not reference or reference.startswith(("/", "\\")) or ":" in reference
                or "\\" in reference or ".." in Path(reference).parts):
            raise ValueError("Unsafe cinematic entry asset reference")
        relative = Path(reference).as_posix()
        if relative not in expected:
            raise ValueError("Cinematic entry references an unverified asset")
        return (web / relative).read_text(encoding="utf-8")
    css = "\n".join(content(value) for value in parsed.styles)
    js = "\n".join(content(value) for value in parsed.scripts)
    if "cinematic-mobile" not in css or "penthouse-dusk.webp" not in css or "cinematic-mobile" not in js:
        raise ValueError("The active bundled entry is not the cinematic mobile interface")
    return {"visual_edition": "cinematic-mobile-v1", "web_entry_sha256": expected["index.html"],
            "scene_sha256": expected[scene], "web_assets_sha256": expected,
            "native_bundle_matches_current_web_build": True}


def device_executable(path: Path) -> None:
    """Require a modern arm64 executable with an iOS-device Mach-O platform load command."""
    with path.open("rb") as stream:
        header = stream.read(32)
        if len(header) != 32 or header[:4] != b"\xcf\xfa\xed\xfe":
            raise ValueError("Expected the compiled thin arm64 Mach-O executable, not source or a simulator artifact")
        _, cpu, _, filetype, count, command_bytes, _, _ = struct.unpack("<IiiIIIII", header)
        if cpu != 0x0100000C or filetype != 2 or not 0 < count < 4096 or not 8 <= command_bytes <= 4_194_304:
            raise ValueError("Executable is not a supported arm64 iPhone application")
        commands = stream.read(command_bytes)
    if len(commands) != command_bytes:
        raise ValueError("Truncated executable load commands")
    offset = 0
    platforms = []
    for _ in range(count):
        if offset + 8 > len(commands):
            raise ValueError("Invalid Mach-O load command table")
        command, size = struct.unpack_from("<II", commands, offset)
        if size < 8 or offset + size > len(commands):
            raise ValueError("Invalid Mach-O load command size")
        if command == 0x32:  # LC_BUILD_VERSION
            if size < 24:
                raise ValueError("Invalid Mach-O build-version command")
            platforms.append(struct.unpack_from("<I", commands, offset + 8)[0])
        offset += size
    if platforms != [2]:  # PLATFORM_IOS; ARM64 simulator is PLATFORM_IOSSIMULATOR (7).
        raise ValueError("Executable must target the iOS device platform; simulator/macOS binaries are refused")


def package(app: Path, output: Path) -> dict:
    app = app.resolve(strict=True)
    output = output.resolve()
    if not app.is_dir() or app.suffix != ".app":
        raise ValueError("Provide an existing compiled .app directory")
    if output.suffix.lower() != ".ipa" or output.exists():
        raise ValueError("Output must be a new .ipa file; an existing artifact will never be overwritten")
    if app == output.parent or app in output.parents:
        raise ValueError("Write the IPA outside the application bundle")
    info = plistlib.loads((app / "Info.plist").read_bytes())
    if info.get("CFBundlePackageType") != "APPL" or info.get("DTPlatformName") != "iphoneos":
        raise ValueError("Only a compiled iPhoneOS application can be packaged")
    if info.get("CFBundleSupportedPlatforms") != ["iPhoneOS"]:
        raise ValueError("Simulator applications are not installable on an iPhone")
    executable = info.get("CFBundleExecutable", "")
    if not executable or Path(executable).name != executable or "$" in executable:
        raise ValueError("Missing or unresolved application executable")
    identifier = info.get("CFBundleIdentifier", "")
    if not identifier or "$" in identifier:
        raise ValueError("Missing or unresolved application bundle identifier")
    device_executable(app / executable)
    if (app / "_CodeSignature").exists():
        raise ValueError("This tool exports an unsigned app; the supplied main app already has a signature")
    forbidden = {".p8", ".p12", ".pfx", ".pem", ".key", ".cer", ".cert", ".mobileprovision", ".provisionprofile"}
    files = sorted(app.rglob("*"))
    for path in files:
        if path.suffix.lower() in forbidden or path.name.lower() in {"master.key", ".env", "remote-access.json"}:
            raise ValueError(f"Signing material or sensitive local data must not be bundled: {path.relative_to(app)}")
        if path.is_symlink():
            target = path.resolve(strict=True)
            if target != app and app not in target.parents:
                raise ValueError(f"Application symlink points outside the bundle: {path.relative_to(app)}")
    visual = cinematic_bundle(app, info)
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for path in files:
                name = "Payload/" + app.name + "/" + path.relative_to(app).as_posix()
                if path.is_symlink():
                    entry = zipfile.ZipInfo(name)
                    entry.create_system = 3
                    entry.external_attr = (stat.S_IFLNK | 0o777) << 16
                    archive.writestr(entry, path.readlink().as_posix())
                elif path.is_file():
                    archive.write(path, name)
                elif path.is_dir() and not any(path.iterdir()):
                    archive.writestr(name + "/", b"")
        with zipfile.ZipFile(output) as archive:
            if archive.testzip() is not None:
                raise ValueError("IPA ZIP integrity verification failed")
            assert "Payload/" + app.name + "/Info.plist" in archive.namelist()
        with output.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
    except BaseException:
        output.unlink(missing_ok=True)
        raise
    report = {
        "artifact": output.name,
        **visual,
        "bundle_id": identifier,
        "app_version": info.get("CFBundleShortVersionString"),
        "build_number": info.get("CFBundleVersion"),
        "platform": "iPhoneOS device",
        "architecture": "arm64",
        "sha256": digest,
        "bytes": output.stat().st_size,
        "signed": False,
        "ready_to_install_without_signing": False,
        "requires": ["Compatible valid signing certificate and provisioning profile", "Device registration where required by that profile", "Matching bundle identifier and entitlements", "Physical-iPhone acceptance testing", "Configured authenticated HTTPS VILLAINTRADE backend"],
    }
    output.with_suffix(".ipa.sha256").write_text(f"{digest}  {output.name}\n")
    output.with_suffix(".ipa.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(json.dumps(package(args.app, args.output), indent=2))


if __name__ == "__main__":
    main()
