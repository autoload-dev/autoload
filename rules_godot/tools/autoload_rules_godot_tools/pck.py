"""Read Godot standalone PCK v3/v4 and write deterministic Godot 4.7 PCK v4."""

import hashlib
import io
import struct
from pathlib import Path

from autoload_rules_godot_tools.pack_schema import uri


def write_pck(path, payloads):
    directory = bytearray()
    with Path(path).open("wb") as stream:
        stream.write(struct.pack("<4sIIIIIQQ", b"GDPC", 4, 4, 7, 2, 2, 128, 0))
        stream.write(bytes(128 - stream.tell()))
        for path, data in sorted(payloads.items()):
            name = uri(path)[6:].encode()
            name += bytes(-len(name) % 4)
            directory += struct.pack("<I", len(name)) + name
            directory += struct.pack(
                "<QQ16sI", stream.tell() - 128, len(data), hashlib.md5(data).digest(), 0
            )
            stream.write(data)
            stream.write(bytes(-stream.tell() % 32))
        offset = stream.tell()
        stream.write(struct.pack("<I", len(payloads)) + directory)
        stream.seek(32)
        stream.write(struct.pack("<Q", offset))


def _pack_index(payload, path):
    header = "<4sIIIIIQQ"
    if len(payload) < struct.calcsize(header):
        raise ValueError(f"{path}: truncated pack header")
    magic, version, _, _, _, flags, base, index = struct.unpack_from(header, payload)
    if magic != b"GDPC" or version not in (3, 4) or flags & ~2:
        raise ValueError("expected an unencrypted standalone PCK v3/v4")
    if not struct.calcsize(header) <= base <= index <= len(payload) - 4:
        raise ValueError(f"{path}: invalid data or directory offset")
    return base, index


def _directory_record(stream, path):
    try:
        (size,) = struct.unpack("<I", stream.read(4))
        if size < 4 or size % 4:
            raise ValueError(f"{path}: invalid pack resource path length {size}")
        resource = uri(
            "res://" + stream.read(size).rstrip(b"\0").decode().removeprefix("res://")
        )
        start, length, checksum, record_flags = struct.unpack("<QQ16sI", stream.read(36))
    except (struct.error, UnicodeError) as error:
        raise ValueError(f"{path}: invalid pack directory record") from error
    return resource, start, length, checksum, record_flags


def _resource_data(payload, record, path):
    resource, start, length, checksum, flags = record
    data = payload[start : start + length]
    if flags or len(data) != length:
        raise ValueError(f"{path}: invalid PCK record for {resource}")
    if start + length > len(payload) or hashlib.md5(data).digest() != checksum:
        raise ValueError(f"{path}: invalid PCK record for {resource}")
    return bytes(data)


def inspect_pck(path):
    payload = Path(path).read_bytes()
    base, index = _pack_index(payload, path)
    stream = io.BytesIO(payload)
    stream.seek(index)
    region = memoryview(payload)[base:index]
    entries = {}
    (count,) = struct.unpack("<I", stream.read(4))
    if count > (len(payload) - index - 4) // 40:
        raise ValueError(f"{path}: impossible pack directory count {count}")
    for _ in range(count):
        record = _directory_record(stream, path)
        resource = record[0]
        data = _resource_data(region, record, path)
        if resource in entries:
            raise ValueError(f"{path}: invalid PCK record for {resource}")
        entries[resource] = data
    return entries
