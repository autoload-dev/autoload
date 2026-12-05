"""Check the architecture and dynamic entry point of a GDExtension library."""

import struct
from pathlib import Path

import elf
import macho
import pe
from elf import elf_header as elf_header
from elf import (
    verify_linux_executable as verify_linux_executable,
)


def verify_library(path, platform, abi, symbol):
    formats = {
        "android": (elf.has_export, elf.ELF_ABIS),
        "linux": (elf.has_export, elf.ELF_ABIS),
        "macos": (macho.has_export, macho.MACH_ABIS),
        "windows": (pe.has_export, pe.PE_ABIS),
    }
    reader, architectures = formats[platform]
    if abi not in architectures:
        raise ValueError(f"{path}: unsupported {platform} GDExtension ABI {abi}")
    try:
        if not reader(Path(path).read_bytes(), abi, symbol.encode()):
            raise ValueError(f"missing dynamic entry symbol {symbol}")
    except (ValueError, IndexError, struct.error) as error:
        raise ValueError(f"{path}: {error}") from error
