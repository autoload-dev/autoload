"""Verify the shipped Godot engine, pack and symbol sidecar in Lichtpost's AAB."""

import argparse
import zipfile
from pathlib import Path

from tools.artifact_tests.native_symbols import elf_build_id, elf_sections

_RELEASE_ABIS = ("arm64-v8a", "x86_64")


def verify_engine(library: str, delivered_elf: bytes, stock_elf: bytes) -> None:
    delivered = elf_sections(delivered_elf)
    stock = elf_sections(stock_elf)
    build_id = elf_build_id(delivered)
    if not build_id or build_id != elf_build_id(stock):
        raise ValueError(f"{library}: delivered ELF and pinned AAR build IDs differ")
    if {".symtab", ".debug_info"} & (delivered.keys() | stock.keys()):
        raise ValueError(f"{library}: review the stock symbol sidecar contract")
    print(f"{library}: GNU build ID {build_id}")


def verify_bundle(bundle: zipfile.ZipFile, stock: zipfile.ZipFile, pack: bytes) -> None:
    if bundle.read("base/assets/assets.sparsepck") != pack:
        raise ValueError("The Android bundle does not contain Lichtpost's PCK")
    delivered_abis = {
        name.split("/")[2]
        for name in bundle.namelist()
        if name.startswith("base/lib/") and name.endswith("/libgodot_android.so")
    }
    if delivered_abis != set(_RELEASE_ABIS):
        raise ValueError(
            f"Unexpected Godot engine architectures: {sorted(delivered_abis)}"
        )
    for abi in _RELEASE_ABIS:
        library = f"{abi}/libgodot_android.so"
        verify_engine(
            library, bundle.read(f"base/lib/{library}"), stock.read(f"jni/{library}")
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("engine", type=Path)
    parser.add_argument("pack", type=Path)
    parser.add_argument("symbols", type=Path)
    args = parser.parse_args()
    with zipfile.ZipFile(args.bundle) as bundle, zipfile.ZipFile(args.engine) as stock:
        verify_bundle(bundle, stock, args.pack.read_bytes())
    with zipfile.ZipFile(args.symbols) as symbols:
        if symbols.namelist():
            raise ValueError("This stock-only release has no native debug symbols")


if __name__ == "__main__":
    main()
