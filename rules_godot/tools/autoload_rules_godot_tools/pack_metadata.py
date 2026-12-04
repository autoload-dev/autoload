"""Read exported Godot indices and generate indices for base and add-on packs."""

import io
import json
import re
import struct

from autoload_rules_godot_tools.pack_schema import _uid_number, _uid_text, uri


def _uid_cache_entry(stream):
    number, size = struct.unpack("<QI", stream.read(12))
    path = stream.read(size)
    if len(path) != size:
        raise ValueError("truncated path in uid_cache.bin")
    name = uri(path.decode())
    uid = _uid_text(number)
    _uid_number(uid)
    return uid, name


def _read_uid_cache(cache):
    uids = {}
    stream = io.BytesIO(cache)
    try:
        (count,) = struct.unpack("<I", stream.read(4))
        for _ in range(count):
            uid, name = _uid_cache_entry(stream)
            if uid in uids:
                raise ValueError(f"duplicate UID in cache: {uid}")
            uids[uid] = name
    except (struct.error, UnicodeError) as error:
        raise ValueError("invalid uid_cache.bin") from error
    if stream.read(1):
        raise ValueError("unexpected suffix in uid_cache.bin")
    return uids


def _read_class_cache(raw):
    # The exporter writes Array[Dictionary] and StringName literals.
    data = raw.decode().strip().removeprefix("list=").strip()
    if data.startswith("Array[Dictionary](") and data.endswith(")"):
        data = data[len("Array[Dictionary](") : -1]
    rows = json.loads(re.sub(r'([:,]\s*)&"', r'\1"', data))
    if not isinstance(rows, list):
        raise ValueError("invalid global class cache")
    classes = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("class"), str):
            raise ValueError(f"invalid global class cache record: {row!r}")
        if row["class"] in classes:
            raise ValueError(f"duplicate global class in cache: {row['class']}")
        classes[row["class"]] = row
    return classes


def _cache_symbols(payloads):
    uid_cache = payloads.get("res://.godot/uid_cache.bin")
    class_cache = payloads.get("res://.godot/global_script_class_cache.cfg")
    return (
        _read_uid_cache(uid_cache) if uid_cache is not None else {},
        _read_class_cache(class_cache) if class_cache is not None else {},
    )


def base_metadata(uids, classes, extensions):
    cache = bytearray(struct.pack("<I", len(uids)))
    ids = set()
    for uid, path in sorted(uids.items()):
        number = _uid_number(uid)
        if number in ids or number >= 2**63:
            raise ValueError(f"duplicate or out of range numeric UID {uid}")
        ids.add(number)
        encoded = path.encode()
        cache += struct.pack("<QI", number, len(encoded)) + encoded
    metadata = {
        ".godot/uid_cache.bin": bytes(cache),
        ".godot/global_script_class_cache.cfg": (
            "list="
            + json.dumps([classes[k] for k in sorted(classes)], ensure_ascii=False)
            + "\n"
        ).encode(),
    }
    if extensions:
        metadata[".godot/extension_list.cfg"] = (
            "\n".join(sorted(extensions)) + "\n"
        ).encode()
    return metadata
