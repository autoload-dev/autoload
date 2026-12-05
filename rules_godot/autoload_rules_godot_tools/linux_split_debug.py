"""Split embedded DWARF from the ELF files in a staged Linux release."""

import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys


_DWARF_INFO = {b".debug_info", b".zdebug_info"}


def elf_sections(path):
    """Return nonempty section names for a linked ELF, or None for other files."""
    with path.open("rb") as stream:
        header = stream.read(64)
        if not header.startswith(b"\x7fELF"):
            return None
        endian = {1: "<", 2: ">"}[header[5]]
        (kind,) = struct.unpack_from(endian + "H", header, 16)
        if kind not in (2, 3):  # ET_EXEC or ET_DYN
            return None
        wide = {1: False, 2: True}[header[4]]
        (table,) = struct.unpack_from(
            endian + ("Q" if wide else "I"), header, 40 if wide else 32
        )
        if not table:
            return set()
        stride, count, names = struct.unpack_from(
            endian + "HHH", header, 58 if wide else 46
        )
        layout = struct.Struct(endian + ("IIQQQQIIQQ" if wide else "IIIIIIIIII"))
        size = stream.seek(0, 2)

        def section(index):
            stream.seek(table + stride * index)
            return layout.unpack(stream.read(layout.size))

        zero = section(0)
        count = count or zero[5]
        names = zero[6] if names == 0xFFFF else names
        if stride < layout.size or table + count * stride > size or names >= count:
            raise ValueError("invalid ELF section table")
        if not names:
            return set()
        _, _, _, _, start, length, *_ = section(names)
        if start + length > size:
            raise ValueError("invalid ELF section name table")
        stream.seek(start)
        strings = stream.read(length)
        if not strings:
            return set()
        sections = set()
        for index in range(1, count):
            name, _, _, _, _, length, *_ = section(index)
            if length:
                end = strings.index(b"\0", name)
                sections.add(strings[name:end])
        return sections


def split(objcopy, stage, release, symbols):
    entries = []
    for source in sorted(stage.rglob("*")):
        relative = source.relative_to(stage)
        target = release / relative
        if source.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            sections = elf_sections(source)
        except (ValueError, KeyError, IndexError, struct.error) as error:
            raise ValueError(f"{relative}: malformed ELF: {error}") from error
        debug_path = None
        if sections and sections & _DWARF_INFO:
            debug_path = (
                Path("files") / relative.parent / ".debug" / (relative.name + ".debug")
            )
            debug = symbols / debug_path
            debug.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run([objcopy, "--only-keep-debug", source, debug], check=True)
            if not (_DWARF_INFO & (elf_sections(debug) or set())):
                raise ValueError(
                    f"{relative}: objcopy produced a debug file without DWARF"
                )
            debug.chmod(0o644)
            subprocess.run(
                [
                    objcopy,
                    "--strip-debug",
                    "--remove-section=.gnu_debuglink",
                    f"--add-gnu-debuglink={debug}",
                    source,
                    target,
                ],
                check=True,
            )
            target.chmod(source.stat().st_mode & 0o777)
        else:
            shutil.copy2(source, target)
        if sections is not None:
            with target.open("rb") as binary:
                sha256 = hashlib.file_digest(binary, "sha256").hexdigest()
            entries.append(
                dict(
                    binary=relative.as_posix(),
                    sha256=sha256,
                    debug_file=debug_path.as_posix() if debug_path else None,
                )
            )
    symbols.mkdir(parents=True, exist_ok=True)
    (symbols / "manifest.json").write_text(
        json.dumps({"schema": 1, "binaries": entries}, indent=2) + "\n"
    )


if __name__ == "__main__":
    try:
        split(sys.argv[1], *map(Path, sys.argv[2:]))
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"Linux split debug: {error}")
