"""Validate the static iOS descriptor before the native app link."""

import argparse
import json
from pathlib import Path
import sys

from autoload_rules_godot_tools.bindings import destination, native_features
from autoload_rules_godot_tools.mobile_pack import check_descriptors


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--platform", required=True)
    parser.add_argument("--abi", required=True)
    parser.add_argument("--variant", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--simulate", action="store_true")
    parser.add_argument("--capability", action="append", default=[])
    parser.add_argument("--version-file", type=Path)
    parser.add_argument("--inventory", type=Path)
    parser.add_argument("--pack-context")
    parser.add_argument("--binding", action="append", default=[])
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    version = args.version or None
    if args.version_file:
        version = json.loads(args.version_file.read_text())["version"]
    tags = native_features(
        args.platform, args.abi, args.variant, args.capability, simulator=args.simulate
    )
    bindings = list(
        zip(args.binding[0::3], args.binding[1::3], args.binding[2::3], strict=True)
    )
    if args.inventory:
        try:
            check_descriptors(
                args.inventory, {path: descriptor for descriptor, path, _ in bindings}
            )
        except ValueError as error:
            raise ValueError(f"{args.pack_context}: {error}") from error
    for descriptor, path, symbol in bindings:
        spec = {
            "descriptor": descriptor,
            "path": path,
            "entry_symbol": symbol,
            "mode": "static",
            "version": version,
        }
        library = destination(spec, tags)
        if not library.endswith((".a", ".xcframework")):
            raise ValueError(
                f"{path}: iOS static selector must name an archive or XCFramework, got {library}"
            )
    args.output.touch()


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError) as error:
        sys.exit(f"Godot Apple link: {error}")
