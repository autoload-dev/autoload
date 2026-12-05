"""Write the Linux release tarball, preserving the staged product's modes."""

import gzip
import json
from pathlib import Path
import sys
import tarfile

from autoload_rules_godot_tools.native_symbols import verify_linux_executable


def archive(product, output, abi):
    if abi == "--debug-symbols":
        entries = json.loads((product / "manifest.json").read_bytes())["binaries"]
        missing = [entry["binary"] for entry in entries if entry["debug_file"] is None]
        if missing:
            print(
                f"No embedded DWARF in {', '.join(missing)}. Use an unstripped engine "
                "template built with debug_symbols=yes or link native libraries with -g and retain DWARF.",
                file=sys.stderr,
            )
        if len(missing) == len(entries):
            raise ValueError(
                "no packaged ELF contains embedded DWARF; no symbol archive was produced"
            )
    else:
        verify_linux_executable(product / "game", abi)
    with (
        open(output, "wb") as stream,
        gzip.GzipFile(
            fileobj=stream,
            filename="",
            mode="wb",
            mtime=0,
            compresslevel=1,
        ) as compressed,
        tarfile.open(fileobj=compressed, mode="w|", dereference=True) as tar,
    ):
        for path in sorted(product.rglob("*")):
            info = tar.gettarinfo(str(path), arcname=path.relative_to(product).as_posix())
            if not (info.isdir() or info.isfile()):
                raise ValueError(f"unexpected Linux product member: {path}")
            info.uid = info.gid = info.mtime = 0
            info.uname = info.gname = ""
            if info.isdir():
                tar.addfile(info)
            else:
                with path.open("rb") as member:
                    tar.addfile(info, member)


if __name__ == "__main__":
    try:
        archive(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
    except ValueError as error:
        sys.exit(f"Linux archive: {error}")
