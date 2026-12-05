"""Extract the pinned stock Linux x86_64 Godot template."""

import argparse
from hashlib import file_digest
from pathlib import Path
import shutil
from zipfile import ZipFile


TEMPLATE_ARCHIVE_SHA256 = (
    "f298490b8d44d934be425a5a65a51bf15f422428b229a06a6e11d9ffea248011"
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    with args.archive.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != TEMPLATE_ARCHIVE_SHA256:
            raise SystemExit("use the pinned Godot 4.7.2 stock export templates archive")
    directory = Path(__file__).parent / "inputs"
    directory.mkdir(exist_ok=True)
    with ZipFile(args.archive) as source:
        for abi, name in [("x86_64", "godot"), ("arm64", "godot_arm64")]:
            output = directory / name
            with (
                source.open("templates/linux_release." + abi) as template,
                output.open("wb") as target,
            ):
                shutil.copyfileobj(template, target)
            output.chmod(0o755)


if __name__ == "__main__":
    main()
