"""Read the UIDs, global classes and static references in project source."""

import re

from autoload_rules_godot_tools.pack_schema import _address, _uid_number, uri
from autoload_rules_godot_tools.pack_script import (
    _CFG_STRING,
    _class_cache_base,
    _gd_symbols,
    _literal,
)

_RESOURCE_ATTR = re.compile(r"(\w+)\s*=\s*(" + _CFG_STRING + ")")


def _settings(text):
    section = ""
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("[") and (
            match := re.fullmatch(r"\[([^\]]+)\]\s*(?:[;#].*)?", line)
        ):
            section = match[1]
        elif match := re.match(
            r"([^;#=]+?)\s*=\s*(" + _CFG_STRING + r")(?=\s*(?:[;#]|$))", line
        ):
            yield section, match[1].strip(), _literal(match[2])


def _external_resource(attrs, path):
    if "path" not in attrs and "uid" not in attrs:
        raise ValueError(f"{path}: ext_resource must declare a path or UID")
    row = dict(
        source=path,
        path=_address(attrs.get("path", attrs.get("uid"))),
        kind="static",
    )
    if "uid" in attrs and "path" in attrs:
        _uid_number(attrs["uid"])
        row["uid"] = attrs["uid"]
    return row


def _resource_symbols(text, path):
    """Read the UID and external resource references from a text scene or resource."""
    uid = None
    references = []
    for line in text.splitlines():
        line = line.lstrip()
        if not line.startswith(("[gd_scene ", "[gd_resource ", "[ext_resource ")):
            continue
        attrs = {name: _literal(value) for name, value in _RESOURCE_ATTR.findall(line)}
        if line.startswith("[ext_resource "):
            references.append(_external_resource(attrs, path))
        elif "uid" in attrs:
            uid = attrs["uid"]
    return uid, references


def _remap_symbols(text, path):
    uid = None
    references = []
    for section, key, value in _settings(text):
        if section != "remap":
            continue
        if key == "uid":
            uid = value
        elif key == "path" or key.startswith("path."):
            references.append(dict(source=path, path=uri(value), kind="static"))
    return uid, references


def _project_references(text, path):
    for section, key, value in _settings(text):
        if section == "application":
            if key != "run/main_scene" and not key.startswith("run/main_scene."):
                continue
        elif section not in ("autoload", "autoload_prepend"):
            continue
        yield dict(source=path, path=_address(value.removeprefix("*")), kind="static")


def _resource_uid(text, path, ext):
    if ext == "uid":
        return text.strip(), path[:-4], []
    if ext in ("tscn", "tres"):
        uid, refs = _resource_symbols(text, path)
        return uid, path, refs
    if ext in ("import", "remap"):
        uid, refs = _remap_symbols(text, path)
        return uid, path[: -(len(ext) + 1)], refs
    if path == "res://project.godot":
        return None, path, list(_project_references(text, path))
    return None, path, []


def _register_class(classes, declaration):
    if declaration is None:
        return
    name = declaration["class"]
    if name in classes:
        raise ValueError(
            f"global class {name} in {declaration['path']} and {classes[name]['path']}"
        )
    classes[name] = declaration


def _register_uid(uids, uid, owner):
    if uid is None:
        return
    _uid_number(uid)
    if uid in uids and uids[uid] != owner:
        raise ValueError(f"duplicate UID {uid}: {uids[uid]} and {owner}")
    uids[uid] = owner


def symbols(payloads):
    uids, classes, references, script_bases = {}, {}, [], {}
    for path, data in payloads.items():
        ext = path.rsplit(".", 1)[-1]
        if ext not in ("gd", "uid", "tscn", "tres", "import", "remap", "godot"):
            continue
        text = data.decode("utf-8-sig")
        if ext == "gd":
            decl, refs, script_bases[path] = _gd_symbols(text, path)
            references.extend(refs)
            _register_class(classes, decl)
        else:
            uid, owner, refs = _resource_uid(text, path, ext)
            references.extend(refs)
            _register_uid(uids, uid, owner)
    for decl in classes.values():
        decl["base"] = _class_cache_base(decl["path"], script_bases, uids)
    return uids, classes, sorted(references, key=lambda row: (row["source"], row["path"]))
