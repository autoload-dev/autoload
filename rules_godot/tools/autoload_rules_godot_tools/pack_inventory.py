"""Write and validate schema-1 inventories and their logical resources."""

import re

from autoload_rules_godot_tools.pack_metadata import _cache_symbols
from autoload_rules_godot_tools.pack_schema import (
    _address,
    _load_json,
    _string_list,
    _uid_number,
    _valid_hash,
    digest,
    uri,
    validate_capability_ids,
    validate_profile,
)
from autoload_rules_godot_tools.pack_symbols import symbols


def _has_resource(paths, path):
    return any(path + suffix in paths for suffix in ("", ".import", ".remap"))


def _validate_uid_paths(paths, uids):
    reverse = {}
    for uid, path in uids.items():
        _uid_number(uid)
        uri(path)
        if path in reverse:
            raise ValueError(f"multiple UIDs for {path}: {reverse[path]} and {uid}")
        if not _has_resource(paths, path):
            raise ValueError(f"UID {uid} has no owned resource at {path}")
        reverse[path] = uid


def _valid_class_strings(row):
    fields = ("class", "base", "path", "language", "icon")
    return all(isinstance(row.get(key), str) for key in fields)


def _valid_class_identity(name, row):
    if not isinstance(name, str) or not re.fullmatch(r"[^\W\d]\w*", name):
        return False
    return row["class"] == name and bool(row["language"])


def _valid_class_flags(row):
    return all(type(row.get(key)) is bool for key in ("is_tool", "is_abstract"))


def _class_fields(name, row):
    problem = f"invalid global class metadata for {name!r}"
    if not isinstance(row, dict) or not _valid_class_strings(row):
        raise ValueError(problem)
    if not _valid_class_identity(name, row):
        raise ValueError(problem)
    if not _valid_class_flags(row):
        raise ValueError(problem)


def _owns_class_script(paths, path, language):
    if language == "GDScript" and not path.endswith((".gd", ".gdc")):
        return False
    return _has_resource(paths, path)


def _validate_class_paths(paths, classes):
    owned = {}
    for name, row in classes.items():
        _class_fields(name, row)
        path = uri(row["path"])
        if not _owns_class_script(paths, path, row["language"]):
            raise ValueError(f"global class {name} has no owned script at {path}")
        if path in owned:
            raise ValueError(
                f"multiple global classes for {path}: {owned[path]} and {name}"
            )
        owned[path] = name


def _validate_symbols(paths, uids, classes):
    if not isinstance(uids, dict) or not isinstance(classes, dict):
        raise ValueError("invalid inventory symbol maps")
    _validate_uid_paths(paths, uids)
    _validate_class_paths(paths, classes)


def _validate_cached_uids(uids, cached):
    for uid, path in cached.items():
        if uid in uids and uids[uid] != path:
            raise ValueError(
                f"UID cache disagrees with source: {uid} in {path} and {uids[uid]}"
            )


def _validate_cached_classes(classes, cached):
    for name, row in cached.items():
        if name in classes and classes[name]["path"] != row["path"]:
            raise ValueError(f"class cache disagrees with source: {name}")


def _inventory_symbols(payloads, scanned):
    uids, classes, refs = symbols(payloads) if scanned is None else scanned
    cached_uids, cached_classes = _cache_symbols(payloads)
    _validate_cached_uids(uids, cached_uids)
    _validate_cached_classes(classes, cached_classes)
    return dict(uids, **cached_uids), dict(classes, **cached_classes), refs


def inventory_for(
    payloads, owners, profile, requires, *, validate_ownership=True, scanned=None
):
    validate_capability_ids(requires)
    validate_profile(profile)
    uids, classes, refs = _inventory_symbols(payloads, scanned)
    if validate_ownership:
        _validate_symbols(payloads, uids, classes)
    return dict(
        schema=1,
        profile=profile,
        entries=[
            dict(path=p, size=len(b), sha256=digest(b), owners=sorted(owners[p]))
            for p, b in sorted(payloads.items())
        ],
        uids=uids,
        global_classes=classes,
        requires=sorted(set(requires)),
        references=refs,
    )


def _reference_target(row, source, paths, uids):
    path = _address(row.get("path"))
    if source not in paths:
        raise ValueError(f"reference source is not owned: {source}")
    if "uid" not in row:
        return path
    uid = row["uid"]
    _uid_number(uid)
    uri(path)
    resolved = uids.get(uid)
    if resolved is None:
        return path
    if not _has_resource(paths, path):
        return resolved
    if resolved != path:
        raise ValueError(f"{source}: {uid} resolves to {resolved}, but path names {path}")
    return path


def _missing_reference(source, uid, path, referring_detail):
    message = f"{source} refers to missing {path}"
    owners, hint = referring_detail
    if owners is not None:
        if uid is not None:
            message += f" (UID {uid})"
        message += f"\n  Referencing targets: {', '.join(owners[source])}\n  {hint}"
    return message


def _checked_reference(row, paths, uids):
    if not isinstance(row, dict) or row.get("kind") != "static":
        raise ValueError(f"invalid inventory reference: {row!r}")
    source = uri(row.get("source"))
    target = _reference_target(row, source, paths, uids)
    if target.startswith("uid://"):
        return source, target, target in uids
    return source, target, _has_resource(paths, target)


def validate_references(
    refs, paths, uids, *, allow_external=False, owners=None, missing_hint=""
):
    if not isinstance(refs, list):
        raise ValueError("invalid inventory reference list")
    for row in refs:
        source, target, found = _checked_reference(row, paths, uids)
        if not allow_external and not found:
            raise ValueError(
                _missing_reference(source, row.get("uid"), target, (owners, missing_hint))
            )


def _inventory_version(data):
    if not isinstance(data, dict):
        return False
    schema = data.get("schema")
    return type(schema) is int and schema == 1


def _inventory_hashes(data):
    return _valid_hash(data.get("pck_sha256")) and (
        "against" not in data or _valid_hash(data["against"])
    )


def _inventory_header(data):
    problem = "invalid schema-1 header"
    if not _inventory_version(data) or not _inventory_hashes(data):
        raise ValueError(problem)
    if not isinstance(data.get("entries"), list) or not _string_list(
        data.get("requires")
    ):
        raise ValueError(problem)


def _validate_entry_fields(row, name):
    problem = f"invalid inventory entry {name}"
    if not _valid_hash(row.get("sha256")):
        raise ValueError(problem)
    if type(row.get("size")) is not int or row["size"] < 0:
        raise ValueError(problem)
    if not _string_list(row.get("owners"), nonempty=True):
        raise ValueError(problem)


def _inventory_entry_names(rows):
    names = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError(f"invalid inventory entry: {row!r}")
        name = uri(row.get("path"))
        if name in names:
            raise ValueError(f"invalid inventory entry {name}")
        _validate_entry_fields(row, name)
        names.add(name)
    return names


def read_inventory(path):
    data = _load_json(path)
    try:
        _inventory_header(data)
        validate_profile(data.get("profile"))
        names = _inventory_entry_names(data["entries"])
        _validate_symbols(names, data.get("uids"), data.get("global_classes"))
        validate_references(
            data.get("references"), names, data["uids"], allow_external="against" in data
        )
    except ValueError as error:
        raise ValueError(f"invalid inventory {path}: {error}") from error
    return data
