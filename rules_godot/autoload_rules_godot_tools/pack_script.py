"""Scan GDScript source for global class declarations and literal resources."""

import json
import posixpath
import re

from autoload_rules_godot_tools.pack_schema import _address

_CFG_STRING = r'"(?:\\.|[^"\\])*"'
# Recognize strings and comments before inspecting code tokens. This is a
# scanner for literal dependency edges, not a GDScript parser.
_GD_TOKEN = re.compile(
    r"""(?P<comment>\#[^\n]*)"""
    r"""|(?P<string>"{3}(?:\\[\s\S]|(?!"{3})[^\\])*"{3}|'{3}(?:\\[\s\S]|(?!'{3})[^\\])*'{3}"""
    r"""|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')"""
    r"|(?P<name>[^\W\d]\w*)|(?P<space>\s+)|(?P<other>.)"
)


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


def _class_annotation(line, declaration):
    if re.match(r"@tool\b", line):
        declaration["is_tool"] = True
    if re.match(r"@abstract\b", line):
        declaration["is_abstract"] = True
    if match := re.match(r"@icon\(\s*(" + _CFG_STRING + r")\s*\)", line):
        declaration["icon"] = _literal(match[1])


def _script_base(token, text, declaration, base):
    word = token[0]
    if word not in ("class_name", "extends", "@"):
        return base
    if token.start() != text.rfind("\n", 0, token.start()) + 1:
        return base
    line = text[token.start() :].partition("\n")[0]
    if word == "extends":
        return _class_base(line[len("extends") :])
    if word == "@":
        _class_annotation(line, declaration)
    elif match := re.match(r"class_name\s+([^\W\d]\w*)", line):
        declaration["class"] = match[1]
        inline = re.match(r"\s+extends\b", line[match.end() :])
        if inline:
            return _class_base(line[match.end() + inline.end() :])
    return base


def _preload_literal(tokens, index):
    if index and tokens[index - 1][0] == ".":
        return None
    call = tokens[index + 1 : index + 4]
    if len(call) != 3:
        return None
    opening, argument, closing = call
    if opening[0] != "(" or closing[0] != ")":
        return None
    return argument[0] if argument.lastgroup == "string" else None


def _script_class(declaration, path):
    if "class" not in declaration:
        return None
    return dict(
        {"base": "RefCounted", "icon": "", "is_tool": False, "is_abstract": False},
        **declaration,
        path=path,
        language="GDScript",
    )


def _gd_symbols(text, path):
    tokens = [
        m for m in _GD_TOKEN.finditer(text) if m.lastgroup not in ("space", "comment")
    ]
    references = []
    declaration = {}
    base = None
    for index, token in enumerate(tokens):
        base = _script_base(token, text, declaration, base)
        if token[0] != "preload":
            continue
        if literal := _preload_literal(tokens, index):
            name = _script_address(_literal(literal), path)
            references.append(dict(source=path, path=name, kind="static"))
    if base and base[0] == "path":
        references.append(
            dict(source=path, path=_script_address(base[1], path), kind="static")
        )
    return _script_class(declaration, path), references, base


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
