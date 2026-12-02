"""Find GDScript identities and authored resource references."""

from collections import Counter
from collections.abc import Mapping
from itertools import pairwise

from tools.gazelle.godot.resource_text import (
    PROJECT_FILE,
    add_reference,
    is_identifier,
    is_punctuation,
    path_ref,
    string_argument,
    tokens,
)


def _code_tokens(text: str, *, shader: bool = False) -> list[tuple[str, str, int]]:
    """The tokens of the text, newlines removed."""
    return [token for token in tokens(text, shader=shader) if token[0] != "newline"]


_NO_TOKEN = ("", "", 0)


def _at(script: list, i: int) -> tuple[str, str, int]:
    """The token at script[i], or an empty one outside the script."""
    return script[i] if 0 <= i < len(script) else _NO_TOKEN


def _literal_argument(
    script: list, paren: int, constants: Mapping[str, str] | None = None
) -> str | None:
    """
    The first argument of the call opened at script[paren], if it is a lone string literal or
    a constant of the script whose value is one.
    """
    if not is_punctuation(_at(script, paren), "("):
        return None
    argument, closer = _at(script, paren + 1), _at(script, paren + 2)
    if not (is_punctuation(closer, ")") or is_punctuation(closer, ",")):
        return None
    if argument[0] == "identifier":
        return (constants or {}).get(argument[1])
    return argument[1] if argument[0] == "string" else None


def _literal_value(script: list, assign: int) -> str | None:
    """The value assigned at script[assign] if it is a lone string literal, which ends its line."""
    value, after = _at(script, assign + 1), _at(script, assign + 2)
    if value[0] != "string":
        return None
    # The statement ends after the literal: at the end of its line or at a semicolon.
    ends = after[2] != value[2] or is_punctuation(after, ";")
    return value[1] if ends else None


def _literal_constant(script: list, i: int) -> tuple[str, str] | None:
    """The name and value of a constant declared at script[i] whose value is a literal."""
    name = _at(script, i + 1)
    if not is_identifier(script[i], "const") or name[0] != "identifier":
        return None
    assign = next(
        (j for j in range(i + 2, i + 5) if is_punctuation(_at(script, j), "=")), None
    )
    value = None if assign is None else _literal_value(script, assign)
    return None if value is None else (name[1], value)


def _literal_constants(script: list) -> dict[str, str]:
    """
    The script's constants whose whole value is a string literal, by name. A name the script
    declares more than once, such as in an inner class, names nothing certain and is left out.
    """
    declared = Counter(
        name[1]
        for keyword, name in pairwise(script)
        if keyword[0] == "identifier"
        and keyword[1] in ("const", "var")
        and name[0] == "identifier"
    )
    found = (_literal_constant(script, i) for i in range(len(script)))
    return {name: value for name, value in filter(None, found) if declared[name] == 1}


_LOADERS = frozenset({"load", "preload", "load_threaded_request"})


_FILE_READS = frozenset(
    {
        "open",
        "open_compressed",
        "open_encrypted",
        "open_encrypted_with_pass",
        "get_file_as_bytes",
        "get_file_as_string",
    }
)


def _is_member_call(script: list, i: int) -> bool:
    """Whether the identifier at script[i] starts `Name.method(`."""
    return is_punctuation(_at(script, i + 1), ".") and is_punctuation(
        _at(script, i + 3), "("
    )


def _is_other_load(script: list, i: int) -> bool:
    """
    Whether the loader name at script[i] is no load call.

    It is none when it declares a function or calls another object's method.
    """
    before = _at(script, i - 1)
    if is_identifier(before, "func"):
        return True
    return is_punctuation(before, ".") and not is_identifier(
        _at(script, i - 2), "ResourceLoader"
    )


def _may_name_class(script: list, i: int) -> bool:
    """Whether the identifier at script[i] stands where it may name a global class."""
    before = _at(script, i - 1)
    return not (is_identifier(before, "class_name") or is_punctuation(before, "."))


def _extends_inner_class(script: list, i: int) -> bool:
    """Whether the extends at script[i] follows `class Name` or `class Name:`."""
    if is_punctuation(_at(script, i - 1), ":"):
        i -= 1
    return is_identifier(_at(script, i - 2), "class")


def _extended_class(script: list) -> str | None:
    """The global class the script itself extends by name, not one of its inner classes."""
    for i, token in enumerate(script):
        if is_identifier(token, "extends") and not _extends_inner_class(script, i):
            base = _at(script, i + 1)
            return base[1] if base[0] == "identifier" else None
    return None


def _script_load(script: list, i: int, constants: dict[str, str]) -> str | None:
    """The literal argument to a GDScript resource load or an icon annotation."""
    name = script[i][1]
    if name == "extends" and _at(script, i + 1)[0] == "string":
        return script[i + 1][1]
    if name == "icon" and is_punctuation(_at(script, i - 1), "@"):
        return string_argument(script, i + 1)
    if name in _LOADERS and not _is_other_load(script, i):
        return _literal_argument(script, i + 1, constants)
    return None


def _runtime_read(script: list, i: int, constants: dict[str, str]) -> str | None:
    if script[i][1] != "FileAccess" or not _is_member_call(script, i):
        return None
    if script[i + 2][1] not in _FILE_READS:
        return None
    value = _literal_argument(script, i + 3, constants)
    return path_ref(value, PROJECT_FILE) if value and value.startswith("res://") else None


def _class_names(script: list) -> set[str]:
    return {
        name[1]
        for token, name in pairwise(script)
        if is_identifier(token, "class_name") and name[0] == "identifier"
    }


def _identifiers(script: list) -> list[tuple[int, str]]:
    return [
        (i, name)
        for i, (category, name, _) in enumerate(script)
        if category == "identifier"
    ]


def _loads(path: str, script: list, constants: dict[str, str]) -> list[dict]:
    refs = []
    for i, name in _identifiers(script):
        if value := _script_load(script, i, constants):
            # preload and extends resolve relative to the script. load() resolves at the root.
            base = PROJECT_FILE if name in ("load", "load_threaded_request") else path
            add_reference(refs, value, base)
    return refs


def scan_script(path: str, text: str, result: dict) -> None:
    """Record script identities, static loads and literal FileAccess inputs."""
    script = _code_tokens(text)
    constants = _literal_constants(script)
    classes = _class_names(script)
    names = {name for i, name in _identifiers(script) if _may_name_class(script, i)}
    runtime = {_runtime_read(script, i, constants) for i, _ in _identifiers(script)}
    refs = _loads(path, script, constants)
    refs.extend({"kind": "class", "value": name} for name in sorted(names - classes))
    result.update(
        refs=refs,
        classes=sorted(classes),
        extends=_extended_class(script),
        runtime=sorted(value for value in runtime if value),
    )
