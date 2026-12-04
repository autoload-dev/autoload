"""
Inspect the directory of a Godot 4.7.2+ PCK independently of the ruleset's writer.
"""

import io
import struct
from pathlib import Path
from typing import IO, Any

_MAGIC = 0x43504447


def _exact(source: IO[bytes], size: int) -> bytes:
    value = source.read(size)
    if len(value) != size:
        raise ValueError("truncated PCK directory")
    return value


def _read(source: IO[bytes], fmt: str) -> tuple[Any, ...]:
    return struct.unpack(fmt, _exact(source, struct.calcsize(fmt)))


def _read_directory(
    source: IO[bytes], artifact_size: int, *, validate_files: bool
) -> tuple[int, str, list[str]]:
    magic, version, major, minor, patch, flags = _read(source, "<6I")
    if (
        magic != _MAGIC
        or version != 4
        or major != 4
        or (major, minor, patch) < (4, 7, 2)
        or flags & 5
    ):
        raise ValueError(
            "expected an unencrypted standalone Godot 4.7.2+ PCK v4 without sparse storage"
        )
    (file_base,) = _read(source, "<Q")
    (directory,) = _read(source, "<Q")
    source.seek(directory)
    (count,) = _read(source, "<I")
    paths = []
    for _ in range(count):
        (length,) = _read(source, "<I")
        if length > artifact_size:
            raise ValueError("PCK path exceeds artifact length")
        path = _exact(source, length).rstrip(b"\0").decode("utf-8")
        offset, size = _read(source, "<QQ")
        _exact(source, 16)  # Per-file MD5, used by Godot at runtime.
        (file_flags,) = _read(source, "<I")
        if validate_files and file_flags & 1:
            raise ValueError("encrypted PCK files are unsupported by this inspector")
        if validate_files and file_base + offset + size > artifact_size:
            raise ValueError("PCK file exceeds artifact length: " + path)
        paths.append(path)
    return version, f"{major:d}.{minor:d}.{patch:d}", sorted(paths)


def pck_contents(data: bytes) -> dict[str, Any]:
    """Report a pack's versions and paths, checking each file's flags and bounds."""
    version, godot_version, paths = _read_directory(
        io.BytesIO(data), len(data), validate_files=True
    )
    return {
        "format_version": version,
        "godot_version": godot_version,
        "file_count": len(paths),
        "paths": paths,
    }


def pck_paths(path: Path) -> list[str]:
    """Stream just the directory of a PCK to list its resource paths."""
    with path.open("rb") as source:
        artifact_size = source.seek(0, io.SEEK_END)
        source.seek(0)
        _, _, paths = _read_directory(source, artifact_size, validate_files=False)
    return paths
