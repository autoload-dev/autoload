"""A public-protocol test driver with a separate PCK writer for a small project."""

import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess

from python.runfiles import runfiles


_REQUIRED = {
    "engine-build": "abi artifacts compiler modules options platform profile scons simulator source variant version_file",
    "inspect": "binary capabilities output version",
    "import": "api bindings config editor entries manifest manifests owner plugins profile requires roots tree version version_file",
    "export-pack": "api bindings editor entries extra_inputs inventory manifests owner pck plugins preset presets profile requires version version_file",
    "pack": "against entries inventory manifests pck profile requires",
    "stage": "binary bindings data directory downloads executable inventory pck tags",
}
_FIXTURE_PATHS = {
    "res://project.godot",
    "res://main.tscn",
    "res://main.gd",
    "res://driver-proof.txt",
}


def _fixture_files(request):
    files = {
        item["path"]: (Path(item["file"]).read_bytes(), item["owner"])
        for item in request["entries"]
    }
    if files.keys() != _FIXTURE_PATHS or len(request["entries"]) != len(files):
        raise ValueError(
            "the alternate encoder accepts exactly the four declared fixture paths"
        )
    if request["manifests"]:
        raise ValueError("the alternate encoder fixture has no asset trees")
    if (
        request["against"]
        or request["requires"]
        or request["profile"]
        != {
            "script_mode": "text",
            "feature_tags": [],
            "texture_formats": [],
        }
    ):
        raise ValueError("the alternate encoder fixture needs the portable base profile")
    files["res://.godot/uid_cache.bin"] = (bytes(4), "driver_fixture")
    files["res://.godot/global_script_class_cache.cfg"] = (b"list=[]\n", "driver_fixture")
    return files


def _encode_fixture(request):
    files = _fixture_files(request)
    payload_base = 128
    payloads = bytearray()
    directory = bytearray(struct.pack("<I", len(files)))
    inventory = []
    for path in sorted(files, reverse=True):
        data, owner = files[path]
        padded_name = path[6:].encode()
        padded_name = padded_name.ljust((len(padded_name) + 3) & ~3, b"\0")
        directory.extend(struct.pack("<I", len(padded_name)))
        directory.extend(padded_name)
        directory.extend(
            struct.pack(
                "<QQ16sI", len(payloads), len(data), hashlib.md5(data).digest(), 0
            )
        )
        payloads.extend(data)
        payloads.extend(bytes((-len(payloads)) % 16))
        inventory.append(
            {
                "path": path,
                "size": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
                "owners": [owner],
            }
        )

    # Godot's standalone v4 header locates the payload base and trailing index.
    header = struct.pack(
        "<4s5I2Q", b"GDPC", 4, 4, 7, 2, 2, payload_base, payload_base + len(payloads)
    )
    pack = header.ljust(payload_base, b"\0") + payloads + directory
    Path(request["pck"]).write_bytes(pack)
    Path(request["inventory"]).write_text(
        json.dumps(
            {
                "schema": 1,
                "fixture_driver": "independent-v1",
                "profile": request["profile"],
                "requires": [],
                "uids": {},
                "global_classes": {},
                "entries": sorted(inventory, key=lambda row: row["path"]),
                "references": [
                    {
                        "source": "res://main.tscn",
                        "path": "res://main.gd",
                        "kind": "static",
                    },
                    {
                        "source": "res://project.godot",
                        "path": "res://main.tscn",
                        "kind": "static",
                    },
                ],
                "pck_sha256": hashlib.sha256(pack).hexdigest(),
            }
        )
        + "\n",
        encoding="utf-8",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=_REQUIRED)
    parser.add_argument("--request", required=True, type=Path)
    args = parser.parse_args()
    request = json.loads(args.request.read_bytes())

    missing = set(_REQUIRED[args.operation].split()) - request.keys()
    if request.get("schema") != 1 or missing:
        raise ValueError(
            f"{args.operation}: incompatible request schema or missing fields {sorted(missing)}"
        )
    if args.operation == "pack" and any(
        item["path"] == "res://driver-proof.txt" for item in request["entries"]
    ):
        _encode_fixture(request)
        return
    print(f"alternate protocol v1 validated {args.operation}", flush=True)
    reference = runfiles.Create().Rlocation("_main/autoload_rules_godot_tools/driver")
    subprocess.run([reference, args.operation, "--request", args.request], check=True)


if __name__ == "__main__":
    main()
