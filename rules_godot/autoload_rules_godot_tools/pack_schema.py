"""Paths, JSON and profiles shared by Godot pack inputs and inventories."""

import hashlib
import json
import re
from pathlib import Path

DESKTOP_TEXTURE_FORMATS = frozenset({"s3tc", "bptc", "s3tc_bptc"})
MOBILE_TEXTURE_FORMATS = frozenset({"etc2", "astc", "etc2_astc"})


def digest(data):
    return hashlib.sha256(data).hexdigest()


def relative(name):
    if not isinstance(name, str) or any(c in name for c in ("\\", ":", "\0")):
        raise ValueError(f"invalid relative path {name!r}")
    if any(part in ("", ".", "..") for part in name.split("/")):
        raise ValueError(f"invalid relative path {name!r}")
    return name


def uri(path):
    if not isinstance(path, str) or not path.startswith("res://"):
        raise ValueError(f"expected a resource URI, got {path!r}")
    return "res://" + relative(path[6:])


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON member: {key}")
        result[key] = value
    return result


def _load_json(path):
    try:
        return json.loads(Path(path).read_bytes(), object_pairs_hook=_unique_pairs)
    except ValueError as error:
        raise ValueError(f"{path}: {error}") from error


def _valid_hash(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _string_list(items, *, nonempty=False):
    return (
        isinstance(items, list)
        and (items or not nonempty)
        and all(isinstance(item, str) and item.strip() for item in items)
        and len(set(items)) == len(items)
    )


def validate_capability_ids(items):
    if not isinstance(items, list):
        raise ValueError("requires must be an array of capability IDs")
    for item in items:
        if not isinstance(item, str) or not item.strip():
            raise ValueError(f"requires contains an invalid capability ID: {item!r}")


def _validate_profile_fields(profile):
    fields = {"script_mode", "feature_tags", "texture_formats"}
    if not isinstance(profile, dict) or set(profile) != fields:
        raise ValueError(f"invalid content profile: {profile!r}")
    if profile["script_mode"] not in ("text", "bytecode"):
        raise ValueError(f"invalid content profile: {profile!r}")
    if not all(
        _string_list(profile[field]) for field in ("feature_tags", "texture_formats")
    ):
        raise ValueError(f"invalid content profile: {profile!r}")


def _representable_tag(tag):
    if tag != tag.strip() or "," in tag:
        return False
    return not any(ord(char) < 32 or ord(char) == 127 for char in tag)


def validate_profile(profile):
    _validate_profile_fields(profile)
    unknown = (
        set(profile["texture_formats"]) - DESKTOP_TEXTURE_FORMATS - MOBILE_TEXTURE_FORMATS
    )
    if unknown:
        allowed = ", ".join(sorted(DESKTOP_TEXTURE_FORMATS | MOBILE_TEXTURE_FORMATS))
        raise ValueError(
            f"unsupported texture_formats {sorted(unknown)}. Choose from {allowed}."
        )
    for tag in profile["feature_tags"]:
        if not _representable_tag(tag):
            raise ValueError(
                f"Godot feature tag cannot be represented in _custom_features: {tag!r}"
            )


_UID_ALPHABET = "abcdefghijklmnopqrstuvwxy012345678"


def _uid_text(number):
    encoded = ""
    while not encoded or number:
        number, digit = divmod(number, len(_UID_ALPHABET))
        encoded = _UID_ALPHABET[digit] + encoded
    return "uid://" + encoded


def _uid_number(uid):
    if not isinstance(uid, str) or not re.fullmatch(r"uid://[a-y0-8]+", uid):
        raise ValueError(f"invalid Godot UID: {uid!r}")
    number = 0
    for char in uid[6:]:
        number = number * len(_UID_ALPHABET) + _UID_ALPHABET.index(char)
    if number >= 2**63 or uid != _uid_text(number):
        raise ValueError(f"out of range or noncanonical Godot UID: {uid}")
    return number


def _address(value):
    if isinstance(value, str) and value.startswith("uid://"):
        _uid_number(value)
        return value
    return uri(value)
