"""Find references in Godot project settings, scenes, shaders and import roots."""

import json
from urllib.parse import unquote, urlsplit

from tools.gazelle.godot.resource_text import (
    IMPORTER,
    PROJECT_FILE,
    add_reference,
    headings,
    is_identifier,
    is_punctuation,
    path_ref,
    statement_groups,
    tokens,
)


def scan_scene(path: str, text: str, result: dict) -> None:
    for section, attrs in headings(text):
        if section != "ext_resource":
            continue
        uid = attrs.get("uid")
        if value := attrs.get("path") or uid:
            add_reference(result["refs"], value, path, uid)


def scan_shader(path: str, text: str, result: dict) -> None:
    shader = [token for token in tokens(text, shader=True) if token[0] != "newline"]
    for hash_, directive, argument in zip(shader, shader[1:], shader[2:]):
        if not is_punctuation(hash_, "#") or not is_identifier(directive, "include"):
            continue
        if argument[0] == "string":
            add_reference(result["refs"], argument[1], path)


def _local_uri(value: object) -> str | None:
    if not isinstance(value, str) or value.startswith("data:"):
        return None
    parsed = urlsplit(value)
    if any((parsed.scheme, parsed.netloc, parsed.query, parsed.fragment)):
        return None
    return unquote(parsed.path)


def _model_uris(model: dict) -> list[str]:
    return [
        uri
        for group in ("buffers", "images")
        for entry in model.get(group, [])
        if (uri := _local_uri(entry.get("uri")))
    ]


def scan_model(path: str, text: str, result: dict) -> None:
    try:
        uris = _model_uris(json.loads(text))
    except ValueError, TypeError, AttributeError:
        return
    members = {member for uri in uris if (member := path_ref(uri, path))}
    result["members"] = sorted(members)


def scan_import(_path: str, text: str, result: dict) -> None:
    if match := IMPORTER.search(text):
        result["importer"] = match[1]


def _setting_values(statement: str) -> list[str]:
    entries = tokens(statement)
    start = next(
        (i + 1 for i, token in enumerate(entries) if is_punctuation(token, "=")),
        len(entries),
    )
    return [value for category, value, _ in entries[start:] if category == "string"]


def _entry_key(section: str | None, key: str) -> bool:
    if section in ("autoload", "autoload_prepend"):
        return True
    return section == "application" and key.split(".", 1)[0] == "run/main_scene"


def _setting_references(
    statement: str, section: str | None, key: str | None
) -> list[str]:
    if not key or section == "editor_plugins":
        return []
    values = _setting_values(statement)
    if _entry_key(section, key):
        return [values[0].removeprefix("*")] if values else []
    return [value for value in values if value.startswith(("res://", "uid://"))]


def scan_project(text: str, result: dict) -> None:
    try:
        statements = statement_groups(text)
    except ValueError:
        return
    for statement, section, key in statements:
        for value in _setting_references(statement, section, key):
            add_reference(result["refs"], value, PROJECT_FILE)
