"""Recognize static and possible dependencies in Godot project resources."""

import re

from autoload_rules_godot_tools.pack_script import (
    _GD_TOKEN,
    _gd_symbols,
    _literal,
    _script_address,
)

# Formats whose data cannot itself address other project resources.
_LEAF_EXTENSIONS = {
    "bmp",
    "dds",
    "exr",
    "flac",
    "gif",
    "ico",
    "jpeg",
    "jpg",
    "mp3",
    "ogg",
    "otf",
    "png",
    "qoi",
    "tga",
    "ttf",
    "uid",
    "wav",
    "webp",
    "woff",
    "woff2",
}
_RUNTIME_LOOKUPS = {
    "DirAccess",
    "FileAccess",
    "ResourceUID",
    "call",
    "call_deferred",
    "get_as_text",
    "load_resource_pack",
    "load_threaded_get",
    "load_threaded_request",
}
_RESOURCE_CALLS = {"change_scene_to_file", "load", "preload"}
_FILE_READS = {
    "file_exists",
    "get_file_as_bytes",
    "get_file_as_string",
    "get_md5",
    "get_sha256",
}
_LOCAL_DECLARATIONS = {"class", "const", "enum", "for", "func", "signal", "var"}
TEXT_EXTENSIONS = {
    "gd",
    "gdshader",
    "gdshaderinc",
    "godot",
    "import",
    "remap",
    "tscn",
    "tres",
    "uid",
}
EMBEDDED_GDSCRIPT = re.compile(
    rb'(?m)^(?:\xef\xbb\xbf)?[ \t]*\[(?:sub_resource|gd_resource)(?:[ \t]+\w+[ \t]*=[ \t]*"(?:\\.|[^"\\\r\n])*")*'
    rb'[ \t]+type[ \t]*=[ \t]*"GDScript"(?=[ \t\]])'
)


def _literal_path(token, source):
    try:
        return _script_address(_literal(token), source)
    except ValueError:
        # Keep unfamiliar or computed paths outside the static contract.
        return None


def _class_edge(words, index, shadowed):
    if not index or words[index] in shadowed:
        return False
    previous = words[index - 1]
    if previous in ("->", "as", "is"):
        return True
    if index < 3 or previous != ":":
        return False
    return words[index - 3] in ("var", "const")


def _call_kind(words, index):
    word = words[index]
    receiver = words[max(index - 2, 0) : index]
    if word in _FILE_READS and receiver == ["FileAccess", "."]:
        return "builtin"
    if word == "icon" and words[index - 1 : index] == ["@"]:
        return "builtin"
    return word if word in _RESOURCE_CALLS else None


def _known_call(kind, words, index):
    if kind == "builtin":
        return True
    if kind == "change_scene_to_file":
        return words[max(index - 4, 0) : index] == ["get_tree", "(", ")", "."]
    if not index or words[index - 1] != ".":
        return True
    return kind == "load" and words[max(index - 2, 0) : index] == ["ResourceLoader", "."]


def _call_path(tokens, index, source):
    arguments = tokens[index + 2 : index + 4]
    if len(arguments) != 2:
        return None
    literal, delimiter = arguments
    if literal.lastgroup != "string" or delimiter[0] not in (")", ","):
        return None
    return _literal_path(literal[0], source)


def _declared_classes(words, classes):
    shadowed = {
        word
        for index, word in enumerate(words[1:])
        if words[index] in _LOCAL_DECLARATIONS
    }
    edges = set()
    for index, word in enumerate(words):
        if word in classes and _class_edge(words, index, shadowed):
            edges.add((classes[word]["path"], word))
    return edges


def _class_edges(words, base, classes):
    # A script base can define a same-named type alias. In that case only
    # top-level inheritance and path references are conclusive here.
    if base is not None:
        kind, name = base
        if kind == "path":
            return set()
        if name in classes:
            return {(classes[name]["path"], name)}
    return _declared_classes(words, classes)


def _literal_resource(tokens, words, index, source):
    word = words[index]
    if tokens[index].lastgroup == "string":
        if re.match(r"""^['"](?:res|uid)://""", word):
            return _literal_path(word, source), False
        return None
    kind = _call_kind(words, index)
    if kind is not None and words[index + 1 : index + 2] == ["("]:
        return _call_path(tokens, index, source), _known_call(kind, words, index)
    return None


def _literal_edges(tokens, words, source):
    static, possible, uncertain = set(), set(), False
    for index in range(len(tokens)):
        reference = _literal_resource(tokens, words, index, source)
        if reference is None:
            continue
        path, known = reference
        if not path:
            uncertain = True
        elif known:
            static.add((path, ""))
        else:
            possible.add(path)
    return static, possible, uncertain


def _script_edges(text, source, classes):
    tokens = [
        m for m in _GD_TOKEN.finditer(text) if m.lastgroup not in ("space", "comment")
    ]
    words = [token[0] for token in tokens]
    _, _, base = _gd_symbols(text, source)
    static, possible, uncertain = _literal_edges(tokens, words, source)
    static.update(_class_edges(words, base, classes))
    possible.update(classes[word]["path"] for word in words if word in classes)
    runtime_lookup = any(
        token[0] in _RUNTIME_LOOKUPS for token in tokens if token.lastgroup != "string"
    )
    return static, possible, uncertain or runtime_lookup


def _resource_strings(text, source):
    paths = set()
    for token in _GD_TOKEN.finditer(text):
        if token.lastgroup != "string" or not re.match(
            r"""^['"]\*?(?:res|uid)://""", token[0]
        ):
            continue
        raw = token[0]
        if raw[1] == "*":
            raw = raw[0] + raw[2:]
        if path := _literal_path(raw, source):
            paths.add(path)
    return paths


def _shader_edges(data, source):
    text = re.sub(r"/\*.*?\*/", "", data.decode("utf-8-sig"), flags=re.DOTALL)
    paths = {
        (_literal_path(token, source), "")
        for token in re.findall(r'(?m)^\s*#\s*include\s+("[^"\n]*")', text)
    }
    return paths, set(), any(path is None for path, _ in paths)


def _scene_edges(data, source):
    # An embedded script can discover resources outside the ext_resource table.
    opaque = bool(
        EMBEDDED_GDSCRIPT.search(data)
        or re.search(rb'(?m)^\[sub_resource type="CSharpScript"', data)
    )
    return set(), _resource_strings(data.decode("utf-8-sig"), source), opaque


def extra_edges(source, data, classes):
    kind = source.rsplit(".", 1)[-1].lower()
    if kind in _LEAF_EXTENSIONS or source.startswith("res://.godot/"):
        return set(), set(), False
    if kind == "gd":
        return _script_edges(data.decode("utf-8-sig"), source, classes)
    if kind in ("gdshader", "gdshaderinc"):
        return _shader_edges(data, source)
    if kind in ("tscn", "tres"):
        return _scene_edges(data, source)
    if kind in ("import", "remap"):
        return set(), set(), False
    if kind == "godot":
        text = data.decode("utf-8-sig")
        # Project settings also carry resource paths in arrays and custom keys.
        # Count those as possible uses. Main scenes and autoloads are in symbols().
        return set(), _resource_strings(text, source), False
    # Binary scenes/resources and arbitrary loaders/config formats are opaque.
    return set(), set(), True
