"""Verify the shipped Stock Mach-O and launch the signed bundle via Launch Services."""

import argparse
import json
from pathlib import Path
import plistlib
import re
import subprocess
import tempfile


LSREGISTER = (
    "/System/Library/Frameworks/CoreServices.framework/Frameworks/"
    "LaunchServices.framework/Support/lsregister"
)


def run(*arguments):
    return subprocess.check_output(arguments, text=True).strip()


def uuids(binary):
    found = re.findall(
        r"^UUID: (\S+) \(([^)]+)\)", run("xcrun", "dwarfdump", "--uuid", binary), re.M
    )
    return {architecture: uuid for uuid, architecture in found}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("engine", type=Path)
    parser.add_argument("--bundle-id", required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="rules-godot-launch-") as work:
        root = Path(work)
        staged = root / "archive"
        run("ditto", "-x", "-k", args.archive, staged)
        (app,) = staged.glob("*.app")
        contents = app / "Contents"
        info = plistlib.loads((contents / "Info.plist").read_bytes())
        if info["CFBundleIdentifier"] != args.bundle_id:
            raise SystemExit(f"unexpected Bundle ID {info['CFBundleIdentifier']}")
        binary = contents / "MacOS" / info["CFBundleExecutable"]
        if (contents / "Resources" / "engine.payload").exists():
            raise SystemExit("engine.payload is still bundled as a resource")
        subprocess.run(["codesign", "--verify", "--deep", "--strict", app], check=True)
        expected = uuids(args.engine)
        actual = uuids(binary)
        if not expected or actual != expected:
            raise SystemExit(
                f"engine slices or UUIDs differ: expected {expected}, got {actual}"
            )
        home = root / "home"
        home.mkdir()
        run(LSREGISTER, "-f", app)
        try:
            registrations = run(LSREGISTER, "-dump")
            identifiers = re.findall(r"^\s*identifier:\s*(\S+)\s*$", registrations, re.M)
            if args.bundle_id not in identifiers:
                raise SystemExit(f"Launch Services did not register {args.bundle_id}")
            subprocess.run(
                [
                    "open",
                    "-n",
                    "-j",
                    "-g",
                    "-W",
                    "-a",
                    app,
                    "--env",
                    f"HOME={home}",
                    "--env",
                    f"CFFIXED_USER_HOME={home}",
                    "--args",
                    "--headless",
                ],
                check=True,
                timeout=30,
            )
            (marker,) = home.rglob("startup.json")
            result = json.loads(marker.read_text())
            if result != {"greeting": "Hello", "length": 5}:
                raise SystemExit(f"unexpected Godot marker {result}")
            print(
                json.dumps(
                    {"bundle_id": args.bundle_id, "slices": actual, "marker": result},
                    sort_keys=True,
                )
            )
        finally:
            run(LSREGISTER, "-u", app)


if __name__ == "__main__":
    main()
