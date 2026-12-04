"""Read dynamic symbols from Mach-O libraries."""

import struct

from autoload_rules_godot_tools.binary_data import bounded, cstring

MACH_ABIS = {
    # CPU type and base subtype, without the capability bits
    "x86_64": (0x01000007, 3),
    "arm64": (0x0100000C, 0),
    "arm64e": (0x0100000C, 2),
}


def _uleb(data, offset):
    result = 0
    for shift in range(0, 70, 7):
        byte = data[offset]
        offset += 1
        result |= (byte & 127) << shift
        if byte < 128:
            return result, offset
    raise ValueError("malformed export trie offset")


def _trie_child(data, children, name):
    count = data[children]
    offset = children + 1
    for _ in range(count):
        edge, offset = cstring(data, offset)
        child, offset = _uleb(data, offset)
        if edge and name.startswith(edge):
            return child, name[len(edge) :]
    return None


def _trie_has_export(data, name):
    offset = 0
    # Match one path through the trie. Each edge must consume at least one byte.
    while name:
        size, terminal = _uleb(data, offset)
        match = _trie_child(data, terminal + size, name)
        if match is None:
            return False
        offset, name = match
    size, terminal = _uleb(data, offset)
    if not size:
        return False
    flags, _ = _uleb(data, terminal)
    return not flags & 8  # EXPORT_SYMBOL_FLAGS_REEXPORT


def _mach_slice(data, abi):
    magic = data[:4]
    endian, fat64 = {
        b"\xca\xfe\xba\xbe": (">", False),
        b"\xca\xfe\xba\xbf": (">", True),
        b"\xbe\xba\xfe\xca": ("<", False),
        b"\xbf\xba\xfe\xca": ("<", True),
    }.get(magic, (None, False))
    if endian is None:
        return data
    count = struct.unpack_from(endian + "I", data, 4)[0]
    fmt = endian + ("IIQQII" if fat64 else "IIIII")
    size = struct.calcsize(fmt)
    bounded(memoryview(data), 8, count * size)
    for index in range(count):
        cpu, subtype, offset, length, *_ = struct.unpack_from(fmt, data, 8 + index * size)
        if (cpu, subtype & 0xFFFFFF) == MACH_ABIS[abi]:
            return bounded(data, offset, length)
    raise ValueError(f"universal Mach-O library has no {abi} slice")


def _mach_header(data, abi):
    magic = data[:4]
    if magic not in (b"\xcf\xfa\xed\xfe", b"\xfe\xed\xfa\xcf"):
        raise ValueError("expected a 64-bit Mach-O shared library")
    endian = "<" if magic[0] == 0xCF else ">"
    cpu, subtype, kind, commands, command_bytes = struct.unpack_from(
        endian + "IIIII", data, 4
    )
    library_type = kind in (6, 8)  # MH_DYLIB, MH_BUNDLE
    if (cpu, subtype & 0xFFFFFF) != MACH_ABIS[abi] or not library_type:
        raise ValueError(f"Mach-O architecture or library type does not match {abi}")

    return endian, commands, command_bytes


def _load_commands(data, endian, commands, command_bytes):
    offset = 32
    bounded(memoryview(data), offset, command_bytes)
    for _ in range(commands):
        command, size = struct.unpack_from(endian + "II", data, offset)
        if size < 8 or offset + size > 32 + command_bytes:
            raise ValueError("malformed Mach-O load command")
        if command in (0x22, 0x80000022, 0x80000033, 2):
            yield command, bounded(memoryview(data), offset, size)
        offset += size


def _export_tables(data, endian, commands, command_bytes):
    trie, symtab = None, None
    for command, fields in _load_commands(data, endian, commands, command_bytes):
        if command in (0x22, 0x80000022, 0x80000033):
            pointer = 8 if command == 0x80000033 else 40
            export, length = struct.unpack_from(endian + "II", fields, pointer)
            if length:
                trie = bounded(data, export, length)
        elif command == 2:  # LC_SYMTAB
            symtab = struct.unpack_from(endian + "IIII", fields, 8)
    return trie, symtab


def _symtab_has_export(data, endian, symtab, symbol):
    if not symtab:
        return False
    start, count, string_offset, string_size = symtab
    strings = bounded(data, string_offset, string_size)
    bounded(memoryview(data), start, 16 * count)
    for offset in range(start, start + 16 * count, 16):
        name, kind, section = struct.unpack_from(endian + "IBB", data, offset)
        external = kind & 0xF1 == 1 and kind & 0x0E == 0x0E
        if not external or not section:
            continue
        if cstring(strings, name)[0] == symbol:
            return True
    return False


def has_export(data, abi, symbol):
    data = _mach_slice(data, abi)
    endian, commands, command_bytes = _mach_header(data, abi)
    trie, symtab = _export_tables(data, endian, commands, command_bytes)
    symbol = b"_" + symbol
    if trie is not None:
        return _trie_has_export(trie, symbol)
    return _symtab_has_export(data, endian, symtab, symbol)
