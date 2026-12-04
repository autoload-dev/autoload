"""Read the WebAssembly metadata used by the Godot loader."""

from dataclasses import dataclass
from pathlib import Path


TAG = 4


class Reader:
    def __init__(self, data):
        self.data = memoryview(data)
        self.position = 0

    def take(self, count):
        start = self.position
        self.position += count
        if self.position > len(self.data):
            raise ValueError("truncated WebAssembly binary")
        return self.data[start : self.position]

    def byte(self):
        return self.take(1)[0]

    def number(self):
        result = 0
        for shift in range(0, 70, 7):
            byte = self.byte()
            result |= (byte & 0x7F) << shift
            if byte < 0x80:
                return result
        raise ValueError("invalid WebAssembly integer")

    def name(self):
        return bytes(self.take(self.number()))

    def limits(self):
        flags = self.number()
        self.number()  # Minimum.
        if flags & 1:
            self.number()  # Maximum.
        return flags


def _sections(path):
    binary = Reader(Path(path).read_bytes())
    if binary.take(8) != b"\x00asm\x01\x00\x00\x00":
        raise ValueError(f"{path}: invalid WebAssembly binary")
    while binary.position < len(binary.data):
        kind = binary.byte()
        yield kind, Reader(binary.take(binary.number()))


def _exports(section):
    for _ in range(section.number()):
        name = section.name().decode()
        external = section.byte()
        section.number()  # Index in the corresponding kind's index space.
        yield name, external


def exports(path):
    for kind, section in _sections(path):
        if kind == 7:
            return {name for name, external in _exports(section) if external == 0}
    return set()


@dataclass
class ModuleMetadata:
    dylink: bool
    shared_memory: bool
    imports: dict[tuple[str, str], int]
    exports: dict[str, int]


def metadata(path):
    dylink, memories = False, []
    imports, exported = {}, {}
    for kind, section in _sections(path):
        if kind == 0:
            dylink |= section.name() in (b"dylink", b"dylink.0")
        elif kind == 2:
            for _ in range(section.number()):
                module = section.name()
                name = section.name()
                external = section.byte()
                if external == 0:  # Function.
                    section.number()
                elif external == 1:  # Table.
                    section.byte()
                    section.limits()
                elif external == 2:  # Memory.
                    memories.append(section.limits())
                elif external == 3:  # Global.
                    section.byte()
                    section.byte()
                elif external == TAG:
                    section.byte()
                    section.number()
                else:
                    raise ValueError(
                        f"{path}: unsupported WebAssembly import type {external}"
                    )
                imports[module.decode(), name.decode()] = external
        elif kind == 5:
            memories.extend(section.limits() for _ in range(section.number()))
        elif kind == 7:
            exported.update(_exports(section))
    return ModuleMetadata(dylink, any(flags & 2 for flags in memories), imports, exported)
