"""Validate ELF library symbols and Linux executable entry points."""

import struct
from pathlib import Path

from autoload_rules_godot_tools.binary_data import bounded, cstring

ELF_ABIS = {
    # machine number, pointer width, data encoding
    "x86_32": (3, 32, 1),
    "arm32": (40, 32, 1),
    "x86_64": (62, 64, 1),
    "ppc64le": (21, 64, 1),
    "arm64": (183, 64, 1),
    "riscv64": (243, 64, 1),
}


def _has_elf_header(header, minimum_size):
    if len(header) < minimum_size:
        return False
    return header[:4] == b"\x7fELF" and header[6] == 1


def _entry_is_in_segment(values, wide, entry):
    if values[0] != 1:  # PT_LOAD
        return False
    flags, start, length = (
        (values[1], values[3], values[6]) if wide else (values[6], values[2], values[5])
    )
    return bool(flags & 1 and start <= entry < start + length)


def _has_executable_entry(binary, header, layout, path):
    endian, wide = layout
    entry, offset = struct.unpack_from(endian + ("QQ" if wide else "II"), header, 24)
    size, count = struct.unpack_from(endian + "HH", header, 54 if wide else 42)
    layout = endian + ("IIQQQQQQ" if wide else "IIIIIIII")
    if size < struct.calcsize(layout):
        raise ValueError(f"{path}: malformed ELF program header")
    binary.seek(offset)
    for _ in range(count):
        record = binary.read(size)
        if len(record) != size:
            break
        values = struct.unpack_from(layout, record)
        if entry and _entry_is_in_segment(values, wide, entry):
            return True
    return False


def _observed_abi(machine, width, byte_order):
    for name, fmt in ELF_ABIS.items():
        if fmt == (machine, width, byte_order):
            return name
    return f"machine {machine} ({width}-bit)"


def _confirm_executable_abi(header, endian, path, abi):
    kind, machine = struct.unpack_from(endian + "HH", header, 16)
    width = {1: 32, 2: 64}.get(header[4])
    observed = _observed_abi(machine, width, header[5])
    if observed != abi:
        raise ValueError(f"{path}: expected ELF {abi}, found {observed}")
    if kind not in (2, 3):
        raise ValueError(f"{path}: expected ELF executable or PIE, found type {kind}")
    return width


def _executable_format(header, path, abi):
    if not _has_elf_header(header, 52):
        raise ValueError(
            f"{path}: expected ELF executable for {abi}, found non-ELF input"
        )
    endian = {1: "<", 2: ">"}.get(header[5])
    if not endian:
        raise ValueError(f"{path}: invalid ELF byte order")
    width = _confirm_executable_abi(header, endian, path, abi)
    return endian, width == 64


def verify_linux_executable(path, abi):
    """Check target ELF headers without executing code on the build host."""
    with Path(path).open("rb") as binary:
        header = binary.read(64)
        layout = _executable_format(header, path, abi)
        if _has_executable_entry(binary, header, layout, path):
            return
        raise ValueError(
            f"{path}: no executable ELF load segment contains the entry point"
        )


def _shared_library_layout(header, abi):
    if not _has_elf_header(header, 20):
        raise ValueError("invalid ELF header")
    machine, width, byte_order = ELF_ABIS[abi]
    expected_class, size = {32: (1, 52), 64: (2, 64)}[width]
    if (header[4], header[5]) != (expected_class, byte_order):
        raise ValueError(f"ELF word size or byte order does not match {abi}")
    if len(header) < size:
        raise ValueError(f"truncated ELF header for {abi}")
    return machine, width


def elf_header(header, abi):
    """Validate a complete class-specific shared library header, without symbols."""
    machine, width = _shared_library_layout(header, abi)
    kind, actual = struct.unpack_from("<HH", header, 16)
    if (kind, actual) != (3, machine):  # ET_DYN
        raise ValueError(f"expected a shared ELF {abi} library")
    return width == 64


def _sections(data, wide):
    word, section_format = ("Q", "<IIQQQQIIQQ") if wide else ("I", "<IIIIIIIIII")
    table = struct.unpack_from("<" + word, data, 40 if wide else 32)[0]
    entry_size, count = struct.unpack_from("<HH", data, 58 if wide else 46)
    if not table or entry_size < struct.calcsize(section_format):
        raise ValueError("missing or malformed ELF section table")
    if not count:  # Extended section count is stored in section zero.
        count = struct.unpack_from(section_format, data, table)[5]
    bounded(memoryview(data), table, count * entry_size)

    def section(index):
        if index >= count:
            raise ValueError("ELF string table index is out of range")
        return struct.unpack_from(section_format, data, table + entry_size * index)

    return count, section


def _exported_symbol(info, visibility, section_index):
    if info >> 4 not in (1, 2):  # GLOBAL/WEAK
        return False
    if info & 15 not in (0, 2, 10):  # NOTYPE/FUNC/IFUNC
        return False
    return visibility & 3 in (0, 3) and section_index != 0


def _has_dynamic_symbol(data, bounds, strings, symbol):
    start, length, size, wide = bounds
    bounded(memoryview(data), start, length)
    for offset in range(start, start + length, size):
        name = struct.unpack_from("<I", data, offset)[0]
        info, visibility, section_index = struct.unpack_from(
            "<BBH", data, offset + (4 if wide else 12)
        )
        if _exported_symbol(info, visibility, section_index):
            if cstring(strings, name)[0] == symbol:
                return True
    return False


def _check_symbol_table(string_kind, size, length, entry_width):
    if string_kind != 3:
        raise ValueError("malformed ELF dynamic symbols")
    if size < entry_width or length % size:
        raise ValueError("malformed ELF dynamic symbols")


def _dynamic_tables(data, wide):
    count, section = _sections(data, wide)
    for index in range(count):
        _, kind, _, _, start, length, link, _, _, size = section(index)
        if kind != 11:  # SHT_DYNSYM
            continue
        _, string_kind, _, _, strings_start, strings_length, _, _, _, _ = section(link)
        entry_width = 24 if wide else 16
        _check_symbol_table(string_kind, size, length, entry_width)
        strings = bounded(data, strings_start, strings_length)
        yield (start, length, size, wide), strings


def has_export(data, abi, symbol):
    wide = elf_header(data, abi)
    return any(
        _has_dynamic_symbol(data, bounds, strings, symbol)
        for bounds, strings in _dynamic_tables(data, wide)
    )
