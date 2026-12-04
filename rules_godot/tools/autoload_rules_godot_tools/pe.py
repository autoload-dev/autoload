"""Read dynamic symbols from Windows PE libraries."""

import struct

from autoload_rules_godot_tools.binary_data import bounded

PE_ABIS = {"x86_32": (0x14C, 0x10B), "x86_64": (0x8664, 0x20B), "arm64": (0xAA64, 0x20B)}


def _pe_header(data, abi):
    if data[:2] != b"MZ":
        raise ValueError("expected a Windows PE library")
    header = struct.unpack_from("<I", data, 0x3C)[0]
    if bounded(data, header, 4) != b"PE\0\0":
        raise ValueError("invalid Windows PE signature")
    machine, count, _, _, _, optional_size, flags = struct.unpack_from(
        "<HHIIIHH", data, header + 4
    )
    optional_offset = header + 24
    optional = bounded(memoryview(data), optional_offset, optional_size)
    magic = struct.unpack_from("<H", optional)[0]
    if (machine, magic) != PE_ABIS[abi] or not flags & 0x2000:  # IMAGE_FILE_DLL
        raise ValueError(f"PE architecture or library type does not match {abi}")
    return optional, magic, optional_offset + optional_size, count


def _export_directory(optional, magic):
    directory = 112 if magic == 0x20B else 96
    if not struct.unpack_from("<I", optional, directory - 4)[0]:
        return None
    export_rva, export_size = struct.unpack_from("<II", optional, directory)
    if not export_rva or not export_size:
        return None
    return export_rva, export_size


def _section_mapper(data, sections, count):
    bounded(memoryview(data), sections, count * 40)

    def mapped(rva, size):
        for offset in range(sections, sections + count * 40, 40):
            _, address, length, start = struct.unpack_from("<IIII", data, offset + 8)
            if address <= rva < address + length and rva + size <= address + length:
                displacement = start + rva - address
                bounded(memoryview(data), displacement, size)
                return displacement, offset
        raise ValueError("PE address is outside the mapped sections")

    return mapped


def _named_exports(data, mapped, export_rva, symbol):
    exports, _ = mapped(export_rva, 40)
    _, _, _, _, _, _, funcs, names, func_table, name_table, ordinal_table = (
        struct.unpack_from(
            "<IIHHIIIIIII",
            data,
            exports,
        )
    )
    if not names or not funcs:
        return

    addresses, _ = mapped(func_table, funcs * 4)
    labels, _ = mapped(name_table, names * 4)
    ordinals, _ = mapped(ordinal_table, names * 2)
    for index in range(names):
        rva = struct.unpack_from("<I", data, labels + index * 4)[0]
        offset, _ = mapped(rva, 1)
        if not data.startswith(symbol + b"\0", offset):
            continue
        mapped(rva, len(symbol) + 1)
        ordinal = struct.unpack_from("<H", data, ordinals + index * 2)[0]
        if ordinal >= funcs:
            raise ValueError("PE export ordinal is out of range")
        yield struct.unpack_from("<I", data, addresses + ordinal * 4)[0]


def has_export(data, abi, symbol):
    optional, magic, sections, count = _pe_header(data, abi)
    directory = _export_directory(optional, magic)
    if directory is None:
        return False
    export_rva, export_size = directory
    mapped = _section_mapper(data, sections, count)
    address = next(_named_exports(data, mapped, export_rva, symbol), 0)
    if not address or export_rva <= address < export_rva + export_size:
        return False  # Empty slot or export forwarded to a different DLL.
    _, section = mapped(address, 1)
    return bool(
        struct.unpack_from("<I", data, section + 36)[0] & 0x20000000
    )  # executable
