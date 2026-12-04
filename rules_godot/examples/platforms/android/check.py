"""Inspect a built AAB, install its selected APK splits, and run the Godot game."""

import argparse
from functools import partial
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
JNI_MEMBER = re.compile(r"lib/.*\.so", re.DOTALL)
RUNTIME_MARKER = re.compile(r"RULES_GODOT_PLATFORM (\{[^\n]+\})")


def run(*arguments):
    return subprocess.run(
        arguments, check=True, text=True, stdout=subprocess.PIPE
    ).stdout.strip()


def inspect_splits(files, abi, base_digest):
    native = set()
    packs = []
    for path in files:
        with ZipFile(path) as archive:
            members = archive.namelist()
            native.update(filter(JNI_MEMBER.fullmatch, members))
            if ASSET in members:
                packs.append(sha256(archive.read(ASSET)).hexdigest())
    if not {f"lib/{abi}/libgodot_android.so", f"lib/{abi}/liblab.so"} <= native:
        raise SystemExit(
            f"selected split is missing Godot JNI libraries: {sorted(native)}"
        )
    if any(not entry.startswith(f"lib/{abi}/") for entry in native) or packs != [
        base_digest
    ]:
        raise SystemExit(
            f"split contents do not match {abi} and the source PCK: {sorted(native)}, {packs}"
        )


def validate_bundle(bundletool, bundle):
    bundletool("validate", f"--bundle={bundle}")
    manifest = ElementTree.fromstring(
        bundletool("dump", "manifest", f"--bundle={bundle}", "--module=base")
    )
    schemes = {
        node.attrib.get("{http://schemas.android.com/apk/res/android}scheme")
        for node in manifest.iter("data")
    }
    if "org.example.rulesgodot.platform.login" not in schemes:
        raise SystemExit("SDK callback scheme is missing from the merged manifest")


def build_apk_set(bundletool, java, bundle, root):
    key = root / "probe.p12"
    run(
        java.with_name("keytool"),
        "-genkeypair",
        "-keystore",
        key,
        "-storetype",
        "PKCS12",
        "-alias",
        "probe",
        "-storepass",
        "probepass",
        "-keypass",
        "probepass",
        "-keyalg",
        "RSA",
        "-validity",
        "1",
        "-dname",
        "CN=Rules Godot Probe",
    )
    apk_set = root / "probe.apks"
    bundletool(
        "build-apks",
        f"--bundle={bundle}",
        f"--output={apk_set}",
        f"--ks={key}",
        "--ks-key-alias=probe",
        "--ks-pass=pass:probepass",
        "--key-pass=pass:probepass",
    )
    return apk_set


def extract_splits(bundletool, apk_set, measured, pck_digest):
    root = apk_set.parent
    extracted = {}
    for abi in ("arm64-v8a", "x86_64"):
        spec = root / f"{abi}.json"
        spec.write_text(json.dumps({**measured, "supportedAbis": [abi]}))
        destination = root / abi
        bundletool(
            "extract-apks",
            f"--apks={apk_set}",
            f"--device-spec={spec}",
            f"--output-dir={destination}",
        )
        files = sorted(destination.glob("*.apk"))
        inspect_splits(files, abi, pck_digest)
        extracted[abi] = files
    return extracted


def read_runtime_marker(adb):
    try:
        pid = adb("shell", "pidof", PACKAGE)
    except subprocess.CalledProcessError:
        return None
    return RUNTIME_MARKER.search(adb("logcat", "-d", "--pid=" + pid))


def wait_for_runtime_marker(adb):
    for _ in range(60):
        match = read_runtime_marker(adb)
        if match:
            return json.loads(match[1])
        time.sleep(0.5)
    raise SystemExit("installed APK splits did not produce the Godot runtime marker")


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
    adb = partial(run, adb_tool, "-s", args.device)
    bundletool = partial(run, args.java, "-jar", args.bundletool)

    validate_bundle(bundletool, args.bundle)
    pck_digest = sha256(args.pack.read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        apk_set = build_apk_set(bundletool, args.java, args.bundle, root)
        device_spec = root / "device.json"
        bundletool(
            "get-device-spec",
            f"--adb={adb_tool}",
            f"--device-id={args.device}",
            f"--output={device_spec}",
        )
        measured = json.loads(device_spec.read_text())
        device_abi = measured["supportedAbis"][0]
        extracted = extract_splits(bundletool, apk_set, measured, pck_digest)
        if device_abi not in extracted:
            raise SystemExit(
                f"the booted emulator ABI {device_abi} is outside the tested product"
            )

        files = extracted[device_abi]
        subprocess.run(
            [adb_tool, "-s", args.device, "uninstall", PACKAGE], capture_output=True
        )
        adb("install-multiple", *files)
        installed = adb("shell", "pm", "path", PACKAGE).splitlines()
        if len(installed) != len(files) or len(installed) < 2:
            raise SystemExit(f"expected installed split APKs, got {installed}")
        adb("shell", "am", "start", "-n", PACKAGE + "/.Main")
        result = wait_for_runtime_marker(adb)
        expected = {"os": "Android", "extension": True, "sdk_callback": True}
        if result != expected:
            raise SystemExit(f"expected {expected}, got {result}")
        print(
            json.dumps(
                {**result, "abi": device_abi, "installed": installed}, sort_keys=True
            )
        )


if __name__ == "__main__":
    main()
