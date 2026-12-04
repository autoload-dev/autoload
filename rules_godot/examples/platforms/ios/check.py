"""Install the built app in a booted simulator and verify its gameplay marker."""

import argparse
import json
import plistlib
from pathlib import Path
import subprocess
import tempfile
import time
from zipfile import ZipFile


PRIVACY_PATH = Path("Probe.bundle/PrivacyInfo.xcprivacy")
PRIVACY = {
    "NSPrivacyTracking": False,
    "NSPrivacyTrackingDomains": [],
    "NSPrivacyCollectedDataTypes": [],
    "NSPrivacyAccessedAPITypes": [],
}

PACKAGE = "org.example.rulesgodot.platform"


def sim(*args, check=True):
    return subprocess.run(
        ["xcrun", "simctl", *args],
        check=check,
        text=True,
        capture_output=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--device", required=True)
    parser.add_argument("--package", default=PACKAGE)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as work, ZipFile(args.archive) as archive:
        archive.extractall(work)
        apps = list((Path(work) / "Payload").glob("*.app"))
        if len(apps) != 1:
            raise SystemExit(f"expected a single iOS bundle, got {apps}")
        app = apps[0]
        if (
            app / "Probe.bundle" / "marker.txt"
        ).read_text().strip() != "transitive-extension-resource":
            raise SystemExit("extension resource bundle is missing from the iOS product")
        privacy = (app / PRIVACY_PATH).read_bytes()
        if plistlib.loads(privacy) != PRIVACY:
            raise SystemExit("unexpected extension PrivacyInfo.xcprivacy in the IPA")
        if not (app / "base.pck").is_file():
            raise SystemExit("base.pck is missing from the iOS product")
        info = plistlib.loads((app / "Info.plist").read_bytes())
        schemes = {
            scheme
            for kind in info["CFBundleURLTypes"]
            for scheme in kind["CFBundleURLSchemes"]
        }
        if args.package not in schemes:
            raise SystemExit(
                f"callback scheme {args.package} is not registered: {schemes}"
            )
        executable = app / app.stem
        executable.chmod(0o755)
        sim("uninstall", args.device, args.package, check=False)
        sim("install", args.device, app)
        try:
            installed = Path(
                sim("get_app_container", args.device, args.package, "app").stdout.strip()
            )
            if (installed / PRIVACY_PATH).read_bytes() != privacy:
                raise SystemExit(
                    "installed extension PrivacyInfo.xcprivacy differs from the IPA"
                )
            sim("launch", args.device, args.package)
            container = Path(
                sim("get_app_container", args.device, args.package, "data").stdout.strip()
            )
            expected = {"os": "iOS", "extension": True}
            for _ in range(60):
                for marker in container.rglob("platform.json"):
                    try:
                        result = json.loads(marker.read_text())
                    except json.JSONDecodeError:
                        continue
                    if result != expected:
                        raise SystemExit(f"expected {expected}, got {result}")
                    checks = {
                        **result,
                        "transitive_bundle_resource": True,
                        "transitive_privacy_manifest": True,
                        "url_scheme": args.package,
                    }
                    print(json.dumps(checks, sort_keys=True))
                    return
                time.sleep(0.5)
            raise SystemExit("fresh Godot marker was never written")
        finally:
            sim("terminate", args.device, args.package, check=False)


if __name__ == "__main__":
    main()
