"""Inspect a built AAB, install its selected APK splits, and run the Godot game."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import tempfile
import time
from xml.etree import ElementTree
from zipfile import ZipFile


PACKAGE = "org.example.rulesgodot.platform"
ASSET = "assets/assets.sparsepck"


def run(*arguments):
    return subprocess.run(arguments, check=True, text=True, stdout=subprocess.PIPE).stdout.strip()


def inspect_splits(files, abi, base_digest):
    native = set()
    packs = []
    for path in files:
        with ZipFile(path) as archive:
            native.update(name for name in archive.namelist() if name.startswith("lib/") and name.endswith(".so"))
            if ASSET in archive.namelist():
                packs.append(sha256(archive.read(ASSET)).hexdigest())
    if not {f"lib/{abi}/libgodot_android.so", f"lib/{abi}/liblab.so"} <= native:
        raise SystemExit(f"selected split is missing Godot JNI libraries: {sorted(native)}")
    if any(not entry.startswith(f"lib/{abi}/") for entry in native) or packs != [base_digest]:
        raise SystemExit(f"split contents do not match {abi} and the source PCK: {sorted(native)}, {packs}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--pack", type=Path, required=True)
    parser.add_argument("--android-home", type=Path, required=True)
    parser.add_argument("--bundletool", type=Path, required=True)
    parser.add_argument("--java", type=Path, required=True)
    parser.add_argument("--device", required=True)
    args = parser.parse_args()
    adb_tool = args.android_home / "platform-tools" / "adb"

    def adb(*v):
        return run(adb_tool, "-s", args.device, *v)

    def bundletool(*v):
        return run(args.java, "-jar", args.bundletool, *v)

    bundletool("validate", f"--bundle={args.bundle}")
    manifest = ElementTree.fromstring(bundletool("dump", "manifest", f"--bundle={args.bundle}", "--module=base"))
    schemes = {node.attrib.get("{http://schemas.android.com/apk/res/android}scheme") for node in manifest.iter("data")}
    if "org.example.rulesgodot.platform.login" not in schemes:
        raise SystemExit("SDK callback scheme is missing from the merged manifest")
    pck_digest = sha256(args.pack.read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        key = root / "probe.p12"
        run(args.java.with_name("keytool"), "-genkeypair", "-keystore", key, "-storetype", "PKCS12",
            "-alias", "probe", "-storepass", "probepass", "-keypass", "probepass",
            "-keyalg", "RSA", "-validity", "1", "-dname", "CN=Rules Godot Probe")
        apk_set = root / "probe.apks"
        bundletool(
            "build-apks", f"--bundle={args.bundle}", f"--output={apk_set}", f"--ks={key}",
            "--ks-key-alias=probe", "--ks-pass=pass:probepass", "--key-pass=pass:probepass",
        )
        device_spec = root / "device.json"
        bundletool("get-device-spec", f"--adb={adb_tool}", f"--device-id={args.device}", f"--output={device_spec}")
        measured = json.loads(device_spec.read_text())
        device_abi = measured["supportedAbis"][0]
        extracted = {}
        for abi in ("arm64-v8a", "x86_64"):
            spec = root / f"{abi}.json"
            spec.write_text(json.dumps({**measured, "supportedAbis": [abi]}))
            destination = root / abi
            bundletool("extract-apks", f"--apks={apk_set}", f"--device-spec={spec}", f"--output-dir={destination}")
            files = sorted(destination.glob("*.apk"))
            inspect_splits(files, abi, pck_digest)
            extracted[abi] = files
        if device_abi not in extracted:
            raise SystemExit(f"the booted emulator ABI {device_abi} is outside the tested product")

        subprocess.run([adb_tool, "-s", args.device, "uninstall", PACKAGE], capture_output=True)
        adb("install-multiple", *extracted[device_abi])
        installed = adb("shell", "pm", "path", PACKAGE).splitlines()
        if len(installed) != len(extracted[device_abi]) or len(installed) < 2:
            raise SystemExit(f"expected installed split APKs, got {installed}")
        adb("shell", "am", "start", "-n", PACKAGE + "/.Main")
        expected = {"os": "Android", "extension": True, "sdk_callback": True}
        for _ in range(60):
            try:
                pid = adb("shell", "pidof", PACKAGE)
            except subprocess.CalledProcessError:
                time.sleep(0.5)
                continue
            logs = adb("logcat", "-d", "--pid=" + pid)
            match = re.search(r"RULES_GODOT_PLATFORM (\{[^\n]+\})", logs)
            if match:
                result = json.loads(match[1])
                if result != expected:
                    raise SystemExit(f"expected {expected}, got {result}")
                print(json.dumps({**result, "abi": device_abi, "installed": installed}, sort_keys=True))
                return
            time.sleep(0.5)
        raise SystemExit("installed APK splits did not produce the Godot runtime marker")


if __name__ == "__main__":
    main()
