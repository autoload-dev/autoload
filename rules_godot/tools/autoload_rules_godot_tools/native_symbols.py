"""Check the architecture and dynamic entry point of a GDExtension library."""

from pathlib import Path
import struct


ELF_ABIS = {
    # machine number, pointer width, data encoding
    "x86_32": (3, 32, 1),
    "arm32": (40, 32, 1),
    "x86_64": (62, 64, 1),
    "ppc64le": (21, 64, 1),
    "arm64": (183, 64, 1),
    "riscv64": (243, 64, 1),
}
MACH_ABIS = {
    # CPU type and base subtype, without the capability bits
    "x86_64": (0x01000007, 3),
    "arm64": (0x0100000C, 0),
    "arm64e": (0x0100000C, 2),
}
PE_ABIS = {"x86_32": (0x14C, 0x10B), "x86_64": (0x8664, 0x20B), "arm64": (0xAA64, 0x20B)}


def _bounded(data, offset, size):
    if offset < 0 or size < 0 or offset + size > len(data):
        raise ValueError("binary table is outside the file")
    return data[offset : offset + size]


def _cstring(data, offset):
    end = data.find(b"\0", offset)
    if offset < 0 or end < 0:
        raise ValueError("binary string is not NUL terminated")
    return data[offset:end], end + 1


def verify_linux_executable(path, abi):
    """Check target ELF headers without executing code on the build host."""
    with Path(path).open("rb") as binary:
        header = binary.read(64)
        if len(header) < 52 or header[:4] != b"\x7fELF" or header[6] != 1:
            raise ValueError(
                f"{path}: expected ELF executable for {abi}, found non-ELF input"
            )
        endian = {1: "<", 2: ">"}.get(header[5])
        if not endian:
            raise ValueError(f"{path}: invalid ELF byte order")
        kind, machine = struct.unpack_from(endian + "HH", header, 16)
        width = {1: 32, 2: 64}.get(header[4])
        observed = next(
            (
                name
                for name, fmt in ELF_ABIS.items()
                if fmt == (machine, width, header[5])
            ),
            f"machine {machine} ({width}-bit)",
        )
        if observed != abi:
            raise ValueError(f"{path}: expected ELF {abi}, found {observed}")
        if kind not in (2, 3):
            raise ValueError(f"{path}: expected ELF executable or PIE, found type {kind}")
        wide = width == 64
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
            flags, start, length = (
                (values[1], values[3], values[6])
                if wide
                else (values[6], values[2], values[5])
            )
            if values[0] == 1 and flags & 1 and start <= entry < start + length and entry:
                return
        raise ValueError(
            f"{path}: no executable ELF load segment contains the entry point"
        )


def elf_header(header, abi):
    """Validate a complete class-specific shared library header, without symbols."""
    if len(header) < 20 or header[:4] != b"\x7fELF" or header[6] != 1:
        raise ValueError("invalid ELF header")
    machine, width, byte_order = ELF_ABIS[abi]
    expected_class = 2 if width == 64 else 1
    if header[4] != expected_class or header[5] != byte_order:
        raise ValueError(f"ELF word size or byte order does not match {abi}")
    if len(header) < (64 if width == 64 else 52):
        raise ValueError(f"truncated ELF header for {abi}")
    kind, actual = struct.unpack_from("<HH", header, 16)
    if kind != 3 or actual != machine:  # ET_DYN
        raise ValueError(f"expected a shared ELF {abi} library")
    return width == 64


def _elf(data, abi, symbol):
    wide = elf_header(data, abi)
    word, section_format = ("Q", "<IIQQQQIIQQ") if wide else ("I", "<IIIIIIIIII")
    table = struct.unpack_from("<" + word, data, 40 if wide else 32)[0]
    entry_size, count = struct.unpack_from("<HH", data, 58 if wide else 46)
    if not table or entry_size < struct.calcsize(section_format):
        raise ValueError("missing or malformed ELF section table")
    if not count:  # Extended section count is stored in section zero.
        count = struct.unpack_from(section_format, data, table)[5]
    _bounded(memoryview(data), table, count * entry_size)

    def section(index):
        if index >= count:
            raise ValueError("ELF string table index is out of range")
        return struct.unpack_from(section_format, data, table + entry_size * index)

    for index in range(count):
        _, kind, _, _, start, length, link, _, _, size = section(index)
        if kind != 11:  # SHT_DYNSYM
            continue
        _, string_kind, _, _, strings_start, strings_length, _, _, _, _ = section(link)
        if string_kind != 3 or size < (24 if wide else 16) or length % size:
            raise ValueError("malformed ELF dynamic symbols")
        strings = _bounded(data, strings_start, strings_length)
        _bounded(memoryview(data), start, length)
        for offset in range(start, start + length, size):
            name = struct.unpack_from("<I", data, offset)[0]
            info, visibility, section_index = struct.unpack_from(
                "<BBH", data, offset + (4 if wide else 12)
            )
            if info >> 4 not in (1, 2) or info & 15 not in (
                0,
                2,
                10,
            ):  # GLOBAL/WEAK, NOTYPE/FUNC/IFUNC
                continue
            if visibility & 3 not in (0, 3) or section_index == 0:
                continue
            if _cstring(strings, name)[0] == symbol:
                return True
    return False


def _uleb(data, offset):
    result = 0
    for shift in range(0, 70, 7):
        byte = data[offset]
        offset += 1
        result |= (byte & 127) << shift
        if byte < 128:
            return result, offset
    raise ValueError("malformed export trie offset")


def _trie_has_export(data, name):
    offset = 0
    # Match one path through the trie. Each edge must consume at least one byte.
    while True:
        size, terminal = _uleb(data, offset)
        children = terminal + size
        if not name:
            if not size:
                return False
            flags, _ = _uleb(data, terminal)
            return not flags & 8  # EXPORT_SYMBOL_FLAGS_REEXPORT
        count = data[children]
        offset = children + 1
        for _ in range(count):
            edge, offset = _cstring(data, offset)
            child, offset = _uleb(data, offset)
            if edge and name.startswith(edge):
                name = name[len(edge) :]
                offset = child
                break
        else:
            return False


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
    _bounded(memoryview(data), 8, count * size)
    for index in range(count):
        cpu, subtype, offset, length, *_ = struct.unpack_from(fmt, data, 8 + index * size)
        if (cpu, subtype & 0xFFFFFF) == MACH_ABIS[abi]:
            return _bounded(data, offset, length)
    raise ValueError(f"universal Mach-O library has no {abi} slice")


def _macho(data, abi, symbol):
    data = _mach_slice(data, abi)
    magic = data[:4]
    if magic not in (b"\xcf\xfa\xed\xfe", b"\xfe\xed\xfa\xcf"):
        raise ValueError("expected a 64-bit Mach-O shared library")
    endian = "<" if magic[0] == 0xCF else ">"
    cpu, subtype, kind, commands, command_bytes = struct.unpack_from(
        endian + "IIIII", data, 4
    )
    if (cpu, subtype & 0xFFFFFF) != MACH_ABIS[abi] or kind not in (
        6,
        8,
    ):  # MH_DYLIB, MH_BUNDLE
        raise ValueError(f"Mach-O architecture or library type does not match {abi}")

    symbol = b"_" + symbol
    offset = 32
    _bounded(memoryview(data), offset, command_bytes)
    trie, symtab = None, None
    for _ in range(commands):
        command, size = struct.unpack_from(endian + "II", data, offset)
        if size < 8 or offset + size > 32 + command_bytes:
            raise ValueError("malformed Mach-O load command")
        if command in (0x22, 0x80000022, 0x80000033):
            fields = _bounded(memoryview(data), offset, size)
            pointer = 8 if command == 0x80000033 else 40
            export, length = struct.unpack_from(endian + "II", fields, pointer)
            if length:
                trie = _bounded(data, export, length)
        elif command == 2:  # LC_SYMTAB
            fields = _bounded(memoryview(data), offset, size)
            symtab = struct.unpack_from(endian + "IIII", fields, 8)
        offset += size

    if trie is not None:
        return _trie_has_export(trie, symbol)
    if symtab:
        start, count, string_offset, string_size = symtab
        strings = _bounded(data, string_offset, string_size)
        _bounded(memoryview(data), start, 16 * count)
        for offset in range(start, start + 16 * count, 16):
            name, kind, section = struct.unpack_from(endian + "IBB", data, offset)
            if (
                kind & 0xF1 == 1
                and kind & 0x0E == 0x0E
                and section
                and _cstring(strings, name)[0] == symbol
            ):
                return True
    return False


def _pe(data, abi, symbol):
    if data[:2] != b"MZ":
        raise ValueError("expected a Windows PE library")
    header = struct.unpack_from("<I", data, 0x3C)[0]
    if _bounded(data, header, 4) != b"PE\0\0":
        raise ValueError("invalid Windows PE signature")
    machine, count, _, _, _, optional_size, flags = struct.unpack_from(
        "<HHIIIHH", data, header + 4
    )
    optional_offset = header + 24
    optional = _bounded(memoryview(data), optional_offset, optional_size)
    magic = struct.unpack_from("<H", optional)[0]
    if (machine, magic) != PE_ABIS[abi] or not flags & 0x2000:  # IMAGE_FILE_DLL
        raise ValueError(f"PE architecture or library type does not match {abi}")
    directory = 112 if magic == 0x20B else 96
    if not struct.unpack_from("<I", optional, directory - 4)[0]:
        return False
    export_rva, export_size = struct.unpack_from("<II", optional, directory)
    if not export_rva or not export_size:
        return False

    sections = optional_offset + optional_size
    _bounded(memoryview(data), sections, count * 40)

    def mapped(rva, size):
        for offset in range(sections, sections + count * 40, 40):
            _, address, length, start = struct.unpack_from("<IIII", data, offset + 8)
            if address <= rva < address + length and rva + size <= address + length:
                displacement = start + rva - address
                _bounded(memoryview(data), displacement, size)
                return displacement, offset
        raise ValueError("PE address is outside the mapped sections")

    exports, _ = mapped(export_rva, 40)
    _, _, _, _, _, _, funcs, names, func_table, name_table, ordinal_table = (
        struct.unpack_from(
            "<IIHHIIIIIII",
            data,
            exports,
        )
    )
    if not names or not funcs:
        return False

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
        address = struct.unpack_from("<I", data, addresses + ordinal * 4)[0]
        if not address or export_rva <= address < export_rva + export_size:
            return False  # Empty slot or export forwarded to a different DLL.
        _, section = mapped(address, 1)
        return bool(
            struct.unpack_from("<I", data, section + 36)[0] & 0x20000000
        )  # executable
    return False


def verify_library(path, platform, abi, symbol):
    formats = {
        "android": (_elf, ELF_ABIS),
        "linux": (_elf, ELF_ABIS),
        "macos": (_macho, MACH_ABIS),
        "windows": (_pe, PE_ABIS),
    }
    reader, architectures = formats[platform]
    if abi not in architectures:
        raise ValueError(f"{path}: unsupported {platform} GDExtension ABI {abi}")
    try:
        if not reader(Path(path).read_bytes(), abi, symbol.encode()):
            raise ValueError(f"missing dynamic entry symbol {symbol}")
    except (ValueError, IndexError, struct.error) as error:
        raise ValueError(f"{path}: {error}") from error
