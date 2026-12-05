"""Check that repository provisioning covers the consuming Bazel modules."""

import argparse
import ast
import json
import sys
from pathlib import Path

from tools.setup.modules import bazelrc_options, declarations

SDK = "android_sdk_repository_extension.configure"
NDK = "android_ndk_repository_extension.configure"
PINS = "tools/android/sdk.json"


def sdk_requirements(source: str) -> dict[str, str | int]:
    calls = [call for call in declarations(source) if call.kind == SDK]
    if len(calls) != 1:
        raise ValueError(f"Expected one {SDK} declaration")
    return {
        keyword: ast.literal_eval(value)
        for keyword, value in calls[0].keywords.items()
        if keyword in ("api_level", "build_tools_version")
    }


def api_level(root: Path) -> str:
    """The Android API level the root module's MODULE.bazel configures for its SDK."""
    return str(sdk_requirements((root / "MODULE.bazel").read_text())["api_level"])


def _native_ndk_level(source: str) -> int:
    calls = [call for call in declarations(source) if call.kind == NDK]
    if len(calls) != 1:
        raise ValueError("expected one native Android NDK configure tag")
    value = ast.literal_eval(calls[0].keywords.get("api_level", ast.Constant(None)))
    if type(value) is not int:
        raise ValueError("native Android NDK configure needs a literal api_level")
    return value


def configuration_errors(root: Path) -> list[str]:
    provisioned = json.loads((root / PINS).read_text())
    source = (root / "MODULE.bazel").read_text()
    available = {
        "api_level": provisioned["api_levels"],
        "build_tools_version": [provisioned["build_tools"]],
    }
    errors = []

    def check(location: str, key: str, required: str | int | None) -> None:
        if str(required) not in available[key]:
            errors.append(
                f"{location}: Android {key} {required!r} is not provisioned by "
                f"{PINS} ({', '.join(available[key])})"
            )

    try:
        sdk = sdk_requirements(source)
        ndk = _native_ndk_level(source)
    except (SyntaxError, ValueError) as error:
        return [f"MODULE.bazel: {error}"]
    for key in available:
        check("MODULE.bazel", key, sdk.get(key))
    if ndk != provisioned["ndk_api_level"]:
        errors.append(
            f"MODULE.bazel: Android NDK api_level {ndk} differs from "
            f"{PINS} ({provisioned['ndk_api_level']})"
        )
    for location, option in sorted(set(bazelrc_options(root, "."))):
        for key in available:
            prefix = f"--@androidsdk//:{key}="
            if option.startswith(prefix):
                check(location, key, option[len(prefix) :])
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--api-level",
        action="store_true",
        help="print the API level the root module configures, and exit",
    )
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    if args.api_level:
        print(api_level(root))
        return 0
    errors = configuration_errors(root)
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print("Android SDK provisioning covers the consuming Bazel modules.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
