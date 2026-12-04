"""Validate the base PCK shipped with a configured mobile runtime."""

from hashlib import sha256
from pathlib import Path
import shutil
import struct
import sys

from autoload_rules_godot_tools.pack import read_inventory


def check_descriptors(inventory, bindings):
    metadata = read_inventory(inventory)
    if "against" in metadata:
        raise ValueError(f"{inventory}: a mobile game requires a base PCK")
    packed = {
        entry["path"]: entry["sha256"]
        for entry in metadata["entries"]
        if entry["path"].endswith(".gdextension")
    }
    if packed.keys() != bindings.keys():
        raise ValueError(
            f"{inventory}: packed GDExtension descriptors differ from runtime bindings "
            f"(missing {sorted(packed.keys() - bindings.keys())}, "
            f"extra {sorted(bindings.keys() - packed.keys())})"
        )
    for path, descriptor in bindings.items():
        if sha256(Path(descriptor).read_bytes()).hexdigest() != packed[path]:
            raise ValueError(
                f"{path}: binding descriptor {descriptor} differs from the packed bytes. "
                "Use the same descriptor for content and the binding."
            )


def stage(pack, inventory, output):
    metadata = read_inventory(inventory)
    if "against" in metadata:
        raise ValueError(f"{inventory}: a mobile game requires a base PCK")
    digest = sha256()
    with Path(pack).open("rb") as source:
        header = source.read(24)
        if len(header) != 24 or header[:4] != b"GDPC":
            raise ValueError(f"{pack}: invalid PCK header")
        if struct.unpack_from("<I", header, 20)[0] & 4:
            raise ValueError(f"{pack}: use a standalone PCK without external payloads")
        digest.update(header)
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    if metadata["pck_sha256"] != digest.hexdigest():
        raise ValueError(f"{pack}: PCK does not match {inventory}")
    shutil.copyfile(pack, output)


if __name__ == "__main__":
    try:
        stage(*sys.argv[1:])
    except (OSError, ValueError, KeyError) as error:
        sys.exit(f"Godot mobile pack: {error}")
