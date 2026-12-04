"""Godot 4.7 standalone PCK v4 and the rules_godot schema-1 inventory."""

import hashlib
import io
import json
import os
import posixpath
import re
import stat
import struct
from pathlib import Path

DESKTOP_TEXTURE_FORMATS = frozenset({"s3tc", "bptc", "s3tc_bptc"})
MOBILE_TEXTURE_FORMATS = frozenset({"etc2", "astc", "etc2_astc"})


def digest(data):
    return hashlib.sha256(data).hexdigest()


def relative(name):
    if (
        not isinstance(name, str)
        or any(c in name for c in ("\\", ":", "\0"))
        or any(part in ("", ".", "..") for part in name.split("/"))
    ):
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


def sandbox_roots_for_request(request_path, workspace=None):
    """Locate Bazel's input mirror from the action's own generated request."""
    workspace = workspace or Path.cwd()
    request = Path(os.path.abspath(request_path))
    if (
        workspace.parent.name != "execroot"
        or not request.is_relative_to(workspace / "bazel-out")
        or not request.is_symlink()
    ):
        return None
    relative_request = request.relative_to(workspace)
    target = Path(os.path.abspath(request.parent / request.readlink()))
    if target.parts[-len(relative_request.parts) :] != relative_request.parts:
        return None
    origin = target.parents[len(relative_request.parts) - 1]
    if (
        origin == workspace
        or origin.parent.name != "execroot"
        or origin.name != workspace.name
    ):
        return None
    return workspace, origin


def _is_bazel_link(link, expected, origin, mode_check):
    # A producer symlink is a second hop (even if it targets another member
    # of this tree). Only the sandbox's exact mirror of an artifact is legal.
    if expected is None or (link.parent / link.readlink()) != expected:
        return False
    try:
        return mode_check(expected.lstat().st_mode) and expected.resolve().is_relative_to(
            origin.resolve()
        )
    except (OSError, RuntimeError):
        return False


def tree_files(tree, sandbox_roots=None):
    tree = tree.absolute()
    origin = None
    if sandbox_roots:
        workspace, execroot = sandbox_roots
        if tree.is_relative_to(workspace / "bazel-out"):
            origin = execroot / tree.relative_to(workspace)
    if tree.is_symlink() and not _is_bazel_link(tree, origin, origin, stat.S_ISDIR):
        raise ValueError(f"asset tree root is an unexpected symlink: {tree}")
    if not tree.is_dir():
        raise ValueError(f"asset tree is not a directory: {tree}")
    files = set()
    for member in tree.rglob("*"):
        mode = member.lstat().st_mode
        rel = member.relative_to(tree)
        if stat.S_ISREG(mode) or (
            stat.S_ISLNK(mode)
            and _is_bazel_link(
                member, origin / rel if origin else None, origin, stat.S_ISREG
            )
        ):
            files.add(rel.as_posix())
        elif not stat.S_ISDIR(mode):
            raise ValueError(f"asset tree contains a symlink or special file: {member}")
    return files


def _string_list(items, *, nonempty=False):
    return (
        isinstance(items, list)
        and (items or not nonempty)
        and all(isinstance(item, str) and item.strip() for item in items)
        and len(set(items)) == len(items)
    )


def manifest_entries(
    tree, manifest_path, owner, *, processed_import=False, sandbox_roots=None
):
    """Read the schema-1 tree contract shared by pack and authoring views."""
    try:
        manifest = _load_json(manifest_path)
    except (OSError, ValueError) as error:
        raise ValueError(f"{owner}: tree manifest {error}") from error
    try:
        if (
            not isinstance(manifest, dict)
            or type(manifest.get("schema")) is not int
            or manifest["schema"] != 1
            or not isinstance(manifest.get("entries"), list)
        ):
            raise ValueError("expected a schema-1 tree manifest with an entries array")
        actual = tree_files(tree, sandbox_roots)
        seen, destinations = set(), set()
        for entry in manifest["entries"]:
            if (
                not isinstance(entry, dict)
                or not {"file", "path", "sha256"} <= entry.keys()
            ):
                raise ValueError(f"invalid manifest entry: {entry!r}")
            name, dest = relative(entry["file"]), uri(entry["path"])
            if name in seen or dest in destinations:
                raise ValueError(
                    f"duplicate asset tree member or resource URI: {name} -> {dest}"
                )
            if name not in actual:
                raise ValueError(f"missing asset tree member: {name} -> {dest}")
            src = tree / name
            data = src.read_bytes()
            if not _valid_hash(entry["sha256"]) or digest(data) != entry["sha256"]:
                raise ValueError(f"manifest SHA-256 disagrees for {name} -> {dest}")
            replace = entry.get("replaces")
            if "replaces" in entry and (
                not processed_import
                or not dest.endswith(".import")
                or not isinstance(replace, dict)
                or not _valid_hash(replace.get("sha256"))
                or not _string_list(replace.get("owners"), nonempty=True)
            ):
                raise ValueError(f"invalid import replacement at {dest}")
            seen.add(name)
            destinations.add(dest)
            yield dest, src, data, replace
        if actual != seen:
            raise ValueError(f"manifest differs from tree: {sorted(actual ^ seen)}")
    except (OSError, ValueError) as error:
        raise ValueError(f"{owner}: tree manifest {manifest_path}: {error}") from error


def collect(request, *, sandbox_roots=None):
    candidates = {}
    replacements = {}

    def add(dest, src, owner):
        uri(dest)
        candidates.setdefault(dest, {}).setdefault(src, set()).add(owner)

    for entry in request["entries"]:
        add(entry["path"], Path(entry["file"]), entry["owner"])
    for item in request["manifests"]:
        for dest, src, _, replace in manifest_entries(
            Path(item["tree"]),
            item["manifest"],
            item["owner"],
            processed_import=item.get("processed_import", False),
            sandbox_roots=sandbox_roots,
        ):
            if replace is not None:
                replacements.setdefault(dest, []).append((src, replace))
            add(dest, src, item["owner"])
    files, owners = {}, {}
    for dest, entries in candidates.items():
        changes = replacements.get(dest, [])
        # Multiple import actions cannot claim the same runtime sidecar,
        # even if they both processed the same authoring input.
        if len(changes) == 1:
            generated, replace = changes[0]
            for source, labels in list(entries.items()):
                if source != generated and labels.intersection(replace["owners"]):
                    if digest(source.read_bytes()) == replace["sha256"]:
                        labels.difference_update(replace["owners"])
                        if not labels:
                            del entries[source]
        if len(entries) != 1:
            details = ", ".join(
                f"{sorted(labels)} ({file})" for file, labels in entries.items()
            )
            raise ValueError(f"duplicate ownership for {dest}: {details}")
        ((files[dest], labels),) = entries.items()
        owners[dest] = sorted(labels)
    return files, owners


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


def inspect_pck(path):
    payload = Path(path).read_bytes()
    header = "<4sIIIIIQQ"
    if len(payload) < struct.calcsize(header):
        raise ValueError(f"{path}: truncated pack header")
    magic, version, _, _, _, flags, base, index = struct.unpack_from(header, payload)
    if magic != b"GDPC" or version not in (3, 4) or flags & ~2:
        raise ValueError("expected an unencrypted standalone PCK v3/v4")
    if not struct.calcsize(header) <= base <= index <= len(payload) - 4:
        raise ValueError(f"{path}: invalid data or directory offset")
    stream = io.BytesIO(payload)
    stream.seek(index)
    entries = {}
    (count,) = struct.unpack("<I", stream.read(4))
    if count > (len(payload) - index - 4) // 40:
        raise ValueError(f"{path}: impossible pack directory count {count}")
    for _ in range(count):
        try:
            (size,) = struct.unpack("<I", stream.read(4))
            if size < 4 or size % 4:
                raise ValueError(f"{path}: invalid pack resource path length {size}")
            resource = uri(
                "res://" + stream.read(size).rstrip(b"\0").decode().removeprefix("res://")
            )
            start, length, checksum, record_flags = struct.unpack(
                "<QQ16sI", stream.read(36)
            )
        except (struct.error, UnicodeError) as error:
            raise ValueError(f"{path}: invalid pack directory record") from error
        data = payload[base + start : base + start + length]
        if (
            record_flags
            or start + length > index - base
            or len(data) != length
            or hashlib.md5(data).digest() != checksum
            or resource in entries
        ):
            raise ValueError(f"{path}: invalid PCK record for {resource}")
        entries[resource] = data
    return entries


_UID_ALPHABET = "abcdefghijklmnopqrstuvwxy012345678"
_CFG_STRING = r'"(?:\\.|[^"\\])*"'
_RESOURCE_ATTR = re.compile(r"(\w+)\s*=\s*(" + _CFG_STRING + ")")
# Recognize strings and comments before inspecting code tokens. This is a
# scanner for literal dependency edges, not a GDScript parser.
_GD_TOKEN = re.compile(
    r"""(?P<comment>\#[^\n]*)"""
    r"""|(?P<string>"{3}(?:\\[\s\S]|(?!"{3})[^\\])*"{3}|'{3}(?:\\[\s\S]|(?!'{3})[^\\])*'{3}"""
    r"""|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')"""
    r"|(?P<name>[^\W\d]\w*)|(?P<space>\s+)|(?P<other>.)"
)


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


def _literal(token):
    quote = token[0]
    width = 3 if token.startswith(quote * 3) else 1
    inner = token[width:-width]
    # JSON handles the shared escapes. Godot also allows escaping apostrophes.
    escaped = re.sub(
        r"""\\.|["\n\r\t]""",
        lambda m: {
            r"\'": "'",
            '"': r"\"",
            "\n": r"\n",
            "\r": r"\r",
            "\t": r"\t",
        }.get(m[0], m[0]),
        inner,
    )
    return json.loads('"' + escaped + '"')


def _script_address(value, script):
    if not value.startswith(("res://", "uid://")):
        value = "res://" + posixpath.normpath(
            posixpath.join(posixpath.dirname(script[6:]), value)
        )
    return _address(value)


def _class_base(expression):
    token = _GD_TOKEN.match(expression.lstrip())
    if not token:
        return None
    if token.lastgroup == "string":
        return "path", _literal(token[0])
    if token.lastgroup == "name":
        return "name", token[0]
    return None


def _gd_symbols(text, path):
    tokens = [
        m for m in _GD_TOKEN.finditer(text) if m.lastgroup not in ("space", "comment")
    ]
    references = []
    declaration = {}
    base = None
    for i, token in enumerate(tokens):
        word = token[0]
        if (
            word in ("class_name", "extends", "@")
            and token.start() == text.rfind("\n", 0, token.start()) + 1
        ):
            line = text[token.start() :].partition("\n")[0]
            if word == "class_name" and (
                match := re.match(r"class_name\s+([^\W\d]\w*)", line)
            ):
                declaration["class"] = match[1]
                inline_base = re.match(r"\s+extends\b", line[match.end() :])
                if inline_base:
                    base = _class_base(line[match.end() + inline_base.end() :])
            elif word == "extends":
                base = _class_base(line[len("extends") :])
            elif word == "@":
                if re.match(r"@tool\b", line):
                    declaration["is_tool"] = True
                if re.match(r"@abstract\b", line):
                    declaration["is_abstract"] = True
                if match := re.match(r"@icon\(\s*(" + _CFG_STRING + r")\s*\)", line):
                    declaration["icon"] = _literal(match[1])
        if (
            word == "preload"
            and i + 3 < len(tokens)
            and (i == 0 or tokens[i - 1][0] != ".")
            and tokens[i + 1][0] == "("
            and tokens[i + 2].lastgroup == "string"
            and tokens[i + 3][0] == ")"
        ):
            name = _script_address(_literal(tokens[i + 2][0]), path)
            references.append(dict(source=path, path=name, kind="static"))
    if base and base[0] == "path":
        references.append(
            dict(source=path, path=_script_address(base[1], path), kind="static")
        )
    if "class" in declaration:
        declaration = dict(
            {"base": "RefCounted", "icon": "", "is_tool": False, "is_abstract": False},
            **declaration,
            path=path,
            language="GDScript",
        )
    else:
        declaration = None
    return declaration, references, base


def _class_cache_base(script, script_bases, uids):
    # Godot's background class scan follows absolute script paths to their
    # declared base. It emits an empty base if the chain uses a relative path.
    visited = set()
    while script in script_bases and script not in visited:
        visited.add(script)
        base = script_bases[script]
        if not base:
            return "RefCounted"
        mode, value = base
        if mode == "name":
            return value
        if value.startswith("uid://"):
            script = uids.get(value)
        elif value.startswith("res://"):
            script = value
        else:
            return ""
    return ""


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
            references.append(row)
        elif "uid" in attrs:
            uid = attrs["uid"]
    return uid, references


def symbols(payloads):
    uids, classes, references, script_bases = {}, {}, [], {}
    for path, data in payloads.items():
        ext = path.rsplit(".", 1)[-1]
        if ext not in ("gd", "uid", "tscn", "tres", "import", "remap", "godot"):
            continue
        text = data.decode("utf-8-sig")
        uid = None
        owner = path
        if ext == "uid":
            uid, owner = text.strip(), path[:-4]
        elif ext in ("tscn", "tres"):
            uid, refs = _resource_symbols(text, path)
            references.extend(refs)
        elif ext in ("import", "remap"):
            owner = path[: -(len(ext) + 1)]
            for section, key, value in _settings(text):
                if section == "remap" and key == "uid":
                    uid = value
                if section == "remap" and (key == "path" or key.startswith("path.")):
                    references.append(dict(source=path, path=uri(value), kind="static"))
        elif ext == "gd":
            decl, refs, script_bases[path] = _gd_symbols(text, path)
            references.extend(refs)
            if decl:
                name = decl["class"]
                if name in classes:
                    raise ValueError(
                        f"global class {name} in {path} and {classes[name]['path']}"
                    )
                classes[name] = decl
        elif path == "res://project.godot":
            for section, key, value in _settings(text):
                if (
                    section == "application"
                    and (key == "run/main_scene" or key.startswith("run/main_scene."))
                ) or section in ("autoload", "autoload_prepend"):
                    references.append(
                        dict(
                            source=path,
                            path=_address(value.removeprefix("*")),
                            kind="static",
                        )
                    )
        if uid is not None:
            _uid_number(uid)
            if uid in uids and uids[uid] != owner:
                raise ValueError(f"duplicate UID {uid}: {uids[uid]} and {owner}")
            uids[uid] = owner
    for decl in classes.values():
        decl["base"] = _class_cache_base(decl["path"], script_bases, uids)
    return uids, classes, sorted(references, key=lambda row: (row["source"], row["path"]))


def _cache_symbols(payloads):
    """Read the actual exported caches, also for binary scenes and bytecode scripts."""
    classes = {}
    uids = {}
    cache = payloads.get("res://.godot/uid_cache.bin")
    if cache is not None:
        stream = io.BytesIO(cache)
        try:
            (count,) = struct.unpack("<I", stream.read(4))
            for _ in range(count):
                number, size = struct.unpack("<QI", stream.read(12))
                path = stream.read(size)
                if len(path) != size:
                    raise ValueError("truncated path in uid_cache.bin")
                name = uri(path.decode())
                uid = _uid_text(number)
                _uid_number(uid)
                if uid in uids:
                    raise ValueError(f"duplicate UID in cache: {uid}")
                uids[uid] = name
        except (struct.error, UnicodeError) as error:
            raise ValueError("invalid uid_cache.bin") from error
        if stream.read(1):
            raise ValueError("unexpected suffix in uid_cache.bin")
    raw = payloads.get("res://.godot/global_script_class_cache.cfg")
    if raw is not None:
        # The exporter writes Array[Dictionary] and StringName literals.
        data = raw.decode().strip().removeprefix("list=").strip()
        if data.startswith("Array[Dictionary](") and data.endswith(")"):
            data = data[len("Array[Dictionary](") : -1]
        rows = json.loads(re.sub(r'([:,]\s*)&"', r'\1"', data))
        if not isinstance(rows, list):
            raise ValueError("invalid global class cache")
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("class"), str):
                raise ValueError(f"invalid global class cache record: {row!r}")
            if row["class"] in classes:
                raise ValueError(f"duplicate global class in cache: {row['class']}")
            classes[row["class"]] = row
    return uids, classes


def validate_capability_ids(items):
    if not isinstance(items, list):
        raise ValueError("requires must be an array of capability IDs")
    for item in items:
        if not isinstance(item, str) or not item.strip():
            raise ValueError(f"requires contains an invalid capability ID: {item!r}")


def validate_profile(profile):
    if (
        not isinstance(profile, dict)
        or set(profile) != {"script_mode", "feature_tags", "texture_formats"}
        or profile["script_mode"] not in ("text", "bytecode")
        or not _string_list(profile["feature_tags"])
        or not _string_list(profile["texture_formats"])
    ):
        raise ValueError(f"invalid content profile: {profile!r}")
    unknown = (
        set(profile["texture_formats"]) - DESKTOP_TEXTURE_FORMATS - MOBILE_TEXTURE_FORMATS
    )
    if unknown:
        allowed = ", ".join(sorted(DESKTOP_TEXTURE_FORMATS | MOBILE_TEXTURE_FORMATS))
        raise ValueError(
            f"unsupported texture_formats {sorted(unknown)}. Choose from {allowed}."
        )
    for tag in profile["feature_tags"]:
        if (
            tag != tag.strip()
            or "," in tag
            or any(ord(char) < 32 or ord(char) == 127 for char in tag)
        ):
            raise ValueError(
                f"Godot feature tag cannot be represented in _custom_features: {tag!r}"
            )


def _has_resource(paths, path):
    return any(path + suffix in paths for suffix in ("", ".import", ".remap"))


def _validate_symbols(paths, uids, classes):
    if not isinstance(uids, dict) or not isinstance(classes, dict):
        raise ValueError("invalid inventory symbol maps")
    reverse = {}
    for uid, path in uids.items():
        _uid_number(uid)
        uri(path)
        if path in reverse:
            raise ValueError(f"multiple UIDs for {path}: {reverse[path]} and {uid}")
        if not _has_resource(paths, path):
            raise ValueError(f"UID {uid} has no owned resource at {path}")
        reverse[path] = uid
    owned = {}
    for name, row in classes.items():
        if (
            not isinstance(row, dict)
            or not all(
                isinstance(row.get(key), str)
                for key in ("class", "base", "path", "language", "icon")
            )
            or not isinstance(name, str)
            or not re.fullmatch(r"[^\W\d]\w*", name)
            or row["class"] != name
            or not row["language"]
            or type(row.get("is_tool")) is not bool
            or type(row.get("is_abstract")) is not bool
        ):
            raise ValueError(f"invalid global class metadata for {name!r}")
        path = uri(row["path"])
        if (
            row["language"] == "GDScript" and not path.endswith((".gd", ".gdc"))
        ) or not _has_resource(paths, path):
            raise ValueError(f"global class {name} has no owned script at {path}")
        if path in owned:
            raise ValueError(
                f"multiple global classes for {path}: {owned[path]} and {name}"
            )
        owned[path] = name


def inventory_for(
    payloads, owners, profile, requires, *, validate_ownership=True, scanned=None
):
    validate_capability_ids(requires)
    validate_profile(profile)
    if scanned is None:
        uids, classes, refs = symbols(payloads)
    else:
        uids, classes, refs = scanned
        uids, classes = dict(uids), dict(classes)
    cached_uids, cached_classes = _cache_symbols(payloads)
    for uid, path in cached_uids.items():
        if uid in uids and uids[uid] != path:
            raise ValueError(
                f"UID cache disagrees with source: {uid} in {path} and {uids[uid]}"
            )
    for name, row in cached_classes.items():
        if name in classes and classes[name]["path"] != row["path"]:
            raise ValueError(f"class cache disagrees with source: {name}")
    uids.update(cached_uids)
    classes.update(cached_classes)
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


def _project_feature_tags(data, tags):
    text = data.decode("utf-8-sig")
    first_section = re.search(r"(?m)^[^\S\r\n]*\[", text)
    header = text[: first_section.start()] if first_section else text
    declarations = re.findall(r"(?m)^[^\S\r\n]*_custom_features[^\S\r\n]*=", header)
    if declarations:
        values = [
            value
            for section, key, value in _settings(header)
            if key == "_custom_features"
        ]
        declared_tags = values[0].split(",") if len(values) == 1 and values[0] else []
        if (
            len(declarations) != 1
            or len(values) != 1
            or sorted(declared_tags) != sorted(tags)
        ):
            raise ValueError(
                "project.godot _custom_features conflicts with the pack profile"
            )
        return data
    if not tags:
        return data
    # Godot reads _custom_features from the root section as a single string.
    newline = b"\r\n" if b"\r\n" in data else b"\n"
    position = len(header.encode("utf-8")) + (
        3 if data.startswith(b"\xef\xbb\xbf") else 0
    )
    prefix = data[:position]
    if header and not prefix.endswith(b"\n"):
        prefix += newline
    declaration = "_custom_features=" + json.dumps(
        ",".join(sorted(tags)), ensure_ascii=False
    )
    return prefix + declaration.encode("utf-8") + newline + data[position:]


def _logical_namespace(paths):
    logical_paths = set(paths)
    for path in paths:
        for ending in (".import", ".remap"):
            if path.endswith(ending):
                logical_paths.add(path.removesuffix(ending))
    return logical_paths


def validate_references(
    refs, paths, uids, *, allow_external=False, owners=None, missing_hint=""
):
    if not isinstance(refs, list):
        raise ValueError("invalid inventory reference list")
    for row in refs:
        if not isinstance(row, dict) or row.get("kind") != "static":
            raise ValueError(f"invalid inventory reference: {row!r}")
        source = uri(row.get("source"))
        path = _address(row.get("path"))
        if source not in paths:
            raise ValueError(f"reference source is not owned: {source}")
        uid = row.get("uid")
        if "uid" in row:
            _uid_number(uid)
            uri(path)
            resolved = uids.get(uid)
            if resolved is not None and resolved != path and _has_resource(paths, path):
                raise ValueError(
                    f"{source}: {uid} resolves to {resolved}, but path names {path}"
                )
            if resolved is not None and not _has_resource(paths, path):
                path = resolved
        if path.startswith("uid://"):
            found = path in uids
        else:
            found = _has_resource(paths, path)
        if not allow_external and not found:
            message = f"{source} refers to missing {path}"
            if owners is not None:
                if uid is not None:
                    message += f" (UID {uid})"
                message += f"\n  Referencing targets: {', '.join(owners[source])}\n  {missing_hint}"
            raise ValueError(message)


def read_inventory(path):
    data = _load_json(path)
    try:
        if (
            not isinstance(data, dict)
            or type(data.get("schema")) is not int
            or data["schema"] != 1
            or not _valid_hash(data.get("pck_sha256"))
            or not isinstance(data.get("entries"), list)
            or not _string_list(data.get("requires"))
            or ("against" in data and not _valid_hash(data["against"]))
        ):
            raise ValueError("invalid schema-1 header")
        validate_profile(data.get("profile"))
        names = set()
        for row in data["entries"]:
            if not isinstance(row, dict):
                raise ValueError(f"invalid inventory entry: {row!r}")
            name = uri(row.get("path"))
            if (
                name in names
                or not _valid_hash(row.get("sha256"))
                or type(row.get("size")) is not int
                or row["size"] < 0
                or not _string_list(row.get("owners"), nonempty=True)
            ):
                raise ValueError(f"invalid inventory entry {name}")
            names.add(name)
        _validate_symbols(names, data.get("uids"), data.get("global_classes"))
        validate_references(
            data.get("references"), names, data["uids"], allow_external="against" in data
        )
    except ValueError as error:
        raise ValueError(f"invalid inventory {path}: {error}") from error
    return data


def pack(request, *, sandbox_roots=None):
    files, owners = collect(request, sandbox_roots=sandbox_roots)
    profile = request["profile"]
    validate_profile(profile)
    validate_capability_ids(request["requires"])
    payloads = {p: f.read_bytes() for p, f in files.items()}
    if profile["script_mode"] == "bytecode" and any(p.endswith(".gd") for p in files):
        raise ValueError(
            "bytecode from source scripts requires godot_export_pack and the matching script export preset"
        )
    uids, classes, refs = symbols(payloads)
    available = set(files)
    _validate_symbols(available, uids, classes)
    visible_uids = dict(uids)
    against = request["against"]
    if against:
        prior = read_inventory(against)
        if "against" in prior:
            raise ValueError("against must name a base inventory, not a DLC inventory")
        if not {"res://project.godot", "res://project.binary"}.intersection(
            e["path"] for e in prior["entries"]
        ):
            raise ValueError("released base inventory does not contain project settings")
        fields = ("feature_tags", "texture_formats")
        if prior["profile"]["script_mode"] != profile["script_mode"] or any(
            set(prior["profile"][key]) != set(profile[key]) for key in fields
        ):
            raise ValueError("DLC profile differs from base inventory")
        base_paths = {e["path"] for e in prior["entries"]}
        collisions = (
            (_logical_namespace(base_paths) & _logical_namespace(available))
            | (prior["uids"].keys() & uids)
            | (prior["global_classes"].keys() & classes)
        )
        if collisions:
            raise ValueError(
                f"DLC overrides existing paths or symbols: {sorted(collisions)}"
            )
        if any(p in available for p in ("res://project.godot", "res://project.binary")):
            raise ValueError("DLC cannot introduce project settings")
        available.update(base_paths)
        visible_uids.update(prior["uids"])
        # 4.7 reloads these two shared indices on mount. Emit an index only
        # when extending it; rebuilding from the released inventory preserves
        # the base lookups even for a fresh read of the metadata file.
        merged = base_metadata(
            dict(prior["uids"], **uids), dict(prior["global_classes"], **classes), []
        )
        if uids:
            dest = "res://.godot/uid_cache.bin"
            payloads[dest], owners[dest] = merged[dest[6:]], ["rules_godot"]
        if classes:
            dest = "res://.godot/global_script_class_cache.cfg"
            payloads[dest], owners[dest] = merged[dest[6:]], ["rules_godot"]
    else:
        if "res://project.godot" not in files:
            raise ValueError("missing project.godot")
        config = "res://project.godot"
        payloads[config] = _project_feature_tags(
            payloads[config], profile["feature_tags"]
        )
        for name, data in base_metadata(
            uids, classes, [p for p in files if p.endswith(".gdextension")]
        ).items():
            dest = "res://" + name
            if dest in payloads:
                raise ValueError(f"reserved pack metadata path: {dest}")
            payloads[dest], owners[dest] = data, ["rules_godot"]
    hint = (
        "Add the target that provides the resource to the referring target's deps, "
        "or correct the reference to match the resource's res:// path or UID."
    )
    if against:
        hint += " For a resource shipped in the base, use an against inventory that contains it."
    validate_references(refs, available, visible_uids, owners=owners, missing_hint=hint)
    if spec := request.get("validation"):
        from autoload_rules_godot_tools.content_validation import ContentValidation

        validation = ContentValidation(spec)
        validation.dependencies(
            owners, payloads.__getitem__, scanned=(uids, classes, refs)
        )
        validation.scripts(
            owners,
            spec.get("editor"),
            payloads=payloads,
            base_inventory=prior if against else None,
            bindings=spec.get("bindings", ()),
        )
        validation.finish()
    inventory = inventory_for(
        payloads,
        owners,
        profile,
        request["requires"],
        validate_ownership=not against,
        scanned=(uids, classes, refs),
    )
    if against:
        inventory.update(against=prior["pck_sha256"], uids=uids, global_classes=classes)
    write_pck(request["pck"], payloads)
    inventory["pck_sha256"] = digest(Path(request["pck"]).read_bytes())
    Path(request["inventory"]).write_text(
        json.dumps(inventory, sort_keys=True, indent=2) + "\n"
    )
