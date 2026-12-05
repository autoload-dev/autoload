"""Lex the resource files and project settings that the Gazelle scanner reads."""

import json
import posixpath
import re
from collections.abc import Iterator

ANALYZED_FORMATS = frozenset(
    {
        ".tscn",
        ".tres",
        ".gd",
        ".gdshader",
        ".gdshaderinc",
        ".shader",
        ".shaderinc",
        ".gltf",
        ".uid",
        ".import",
    }
)


PROJECT_FILE = "res://project.godot"


def _project_relative(value: str, source: str) -> str:
    """A reference without its res:// prefix; a relative one is joined to its source's directory."""
    if value.startswith("res://"):
        return value[6:]
    if ":" in value or value.startswith("/"):
        raise ValueError("only resource paths or res:// paths are supported")
    return posixpath.join(posixpath.dirname(source[6:]), value)


def res_path(value: str, source: str = PROJECT_FILE) -> str:
    """Normalize a resource reference, rejecting escapes and non-resource URLs."""
    value = _project_relative(value, source)
    if any(char in value for char in "\\\0:") or value.startswith("/"):
        raise ValueError("invalid resource path")
    value = posixpath.normpath(value)
    if value in ("", ".", "..") or value.startswith("../"):
        raise ValueError("resource path escapes the project")
    return "res://" + value


def path_ref(value: str, source: str) -> str | None:
    try:
        return res_path(value, source)
    except ValueError:
        return None


def add_reference(
    refs: list[dict], value: str, source: str, uid: str | None = None
) -> None:
    if value.startswith("uid://"):
        uid = value
    elif path := path_ref(value, source):
        refs.append({"kind": "res", "value": path})
    if uid:
        refs.append({"kind": "uid", "value": uid})


# GDScript and shader tokens.


_ESCAPES = {"n": "\n", "r": "\r", "t": "\t", "\\": "\\", '"': '"', "'": "'"}


_UNICODE_ESCAPE = re.compile(r"[0-9a-fA-F]{4}")


def _read_escape(text: str, index: int, raw: bool) -> tuple[str, int]:
    """The text of the escape sequence at text[index], a backslash, and where it ends."""
    escape = text[index + 1]
    if raw:
        return "\\" + escape, index + 2
    if escape in _ESCAPES:
        return _ESCAPES[escape], index + 2
    if escape == "u":
        digits = text[index + 2 : index + 6]
        if _UNICODE_ESCAPE.fullmatch(digits):
            return chr(int(digits, 16)), index + 6
    return "\\" + escape, index + 2


def _starts_string(text: str, index: int) -> bool:
    return text[index] in "\"'" or text.startswith(('r"', "r'"), index)


def _read_string(text: str, start: int) -> tuple[str, bool, int]:
    """The value of the string starting at text[start], whether it is closed, and where it ends."""
    raw = text[start] == "r"
    index = start + 1 if raw else start
    quote = text[index]
    delimiter = quote * (3 if text.startswith(quote * 3, index) else 1)
    index += len(delimiter)
    value = []
    while index < len(text):
        if text.startswith(delimiter, index):
            return "".join(value), True, index + len(delimiter)
        if text[index] == "\\" and index + 1 < len(text):
            decoded, index = _read_escape(text, index, raw)
            value.append(decoded)
        else:
            value.append(text[index])
            index += 1
    return "".join(value), False, index


_WORD = re.compile(r"\w*")


def _identifier_end(text: str, index: int) -> int:
    # \w* matches the empty string, so a match always exists.
    match = _WORD.match(text, index + 1)
    return match.end() if match else index + 1


def _starts_line_comment(text: str, index: int, shader: bool) -> bool:
    """Whether a comment to the end of the line starts at text[index]: // in a shader, # else."""
    return text.startswith("//", index) if shader else text[index] == "#"


def _line_comment_end(text: str, index: int) -> int:
    """Where the comment at text[index] ends: at its line's newline, which it leaves out."""
    end = text.find("\n", index)
    return len(text) if end < 0 else end


def _block_comment_end(text: str, index: int) -> int:
    end = text.find("*/", index + 2)
    return len(text) if end < 0 else end + 2


def _skip_trivia(text: str, index: int, shader: bool) -> int | None:
    """Where the whitespace or comment at text[index] ends; None where a token starts."""
    char = text[index]
    if char != "\n" and char.isspace():
        return index + 1
    if _starts_line_comment(text, index, shader):
        return _line_comment_end(text, index)
    if shader and text.startswith("/*", index):
        return _block_comment_end(text, index)
    return None


def _read_token(text: str, index: int) -> tuple[str, str, int]:
    """The category, value and end of the token starting at text[index]."""
    char = text[index]
    if char == "\n":
        return "newline", char, index + 1
    if _starts_string(text, index):
        value, closed, end = _read_string(text, index)
        return ("string" if closed else "invalid"), value, end
    if char.isalpha() or char == "_":
        end = _identifier_end(text, index)
        return "identifier", text[index:end], end
    return "punctuation", char, index + 1


def tokens(text: str, *, shader: bool = False) -> list[tuple[str, str, int]]:
    """Read strings and comments without mistaking examples in comments for loads."""
    result = []
    index, line = 0, 1
    while index < len(text):
        end = _skip_trivia(text, index, shader)
        if end is None:
            category, value, end = _read_token(text, index)
            result.append((category, value, line))
        line += text.count("\n", index, end)
        index = end
    return result


def is_punctuation(token: tuple, value: str) -> bool:
    """
    Whether a token from lex or tokens is the punctuation `value`, not a string.

    A string token holds its decoded text, so the string `"("` has the value `(`.
    """
    return token[:2] == ("punctuation", value)


DECLARATION_KEYWORDS = frozenset(
    ("class", "class_name", "const", "enum", "extends", "func", "signal", "static", "var")
)


def _ends_argument(script: list, index: int, after_comma: bool) -> bool:
    """Whether a lone argument ends before script[index], at `)` or where the file cuts it off."""
    if index >= len(script):
        return True
    category, value = script[index][:2]
    if category == "punctuation":
        # Any other punctuation continues the argument's expression, such as `+` or `.`.
        return value in (")", "@")
    # A declaration's keyword ends an argument that the file cuts off. After a comma, it
    # stands where Godot expects a second argument. Any other name or string goes on with
    # the expression, such as `if` or `as`.
    return category == "identifier" and value in DECLARATION_KEYWORDS and not after_comma


def string_argument(script: list, paren: int) -> str | None:
    """
    The string that the arguments opening at script[paren] consist of, or None.

    Godot takes them for a single string argument with or without a comma after it, also
    when the file cuts off the arguments after the string. It does not for two arguments or
    an expression.
    """
    if paren + 1 >= len(script) or not is_punctuation(script[paren], "("):
        return None
    if script[paren + 1][0] != "string":
        return None
    after = paren + 2
    comma = after < len(script) and is_punctuation(script[after], ",")
    if comma:
        after += 1
    return script[paren + 1][1] if _ends_argument(script, after, comma) else None


def is_identifier(token: tuple, value: str) -> bool:
    """Whether a token from lex or tokens is the identifier or keyword `value`, not a string."""
    return token[:2] == ("identifier", value)


# Text scene and resource headings.


_SECTION = re.compile(r"^[ \t]*\[([a-z_]+)\b", re.MULTILINE)


_KEY = re.compile(r"[A-Za-z_][A-Za-z_0-9]*")


_CLOSING = {"(": ")", "[": "]", "{": "}"}


_ASSIGN = re.compile(r"\s*=\s*")


def _quote_end(text: str, index: int) -> int:
    """Where a quoted value ends: at its closing quote, or the end of the text."""
    while index < len(text) and text[index] != '"':
        index += 2 if text[index] == "\\" else 1
    return index


def _in_value(text: str, index: int, depth: list[str]) -> bool:
    """Whether text[index] belongs to a heading attribute's value: it ends at a separator."""
    if index >= len(text):
        return False
    return bool(depth) or text[index] not in " \t\n]"


def _value_end(text: str, index: int) -> int:
    """Return where a heading attribute's value starting at index ends."""
    depth: list[str] = []
    while _in_value(text, index, depth):
        char = text[index]
        if char == '"':
            index = _quote_end(text, index + 1)
        elif char in _CLOSING:
            depth.append(_CLOSING[char])
        elif depth and char == depth[-1]:
            depth.pop()
        index += 1
    return index


def _skip_blanks(text: str, index: int) -> int:
    """The index of the first character from text[index] on that is no space or tab."""
    while index < len(text) and text[index] in " \t":
        index += 1
    return index


def _attribute_start(text: str, index: int) -> tuple[re.Match[str], re.Match[str]] | None:
    """The key and the equals sign of the heading attribute at text[index], if there is one."""
    key = _KEY.match(text, index)
    if key is None:
        return None
    equals = _ASSIGN.match(text, key.end())
    return None if equals is None else (key, equals)


IMPORTER = re.compile(r'^importer="([^"]*)"', re.MULTILINE)


_IMPORT_UID = re.compile(r'^\s*uid\s*=\s*"(uid://[a-z0-9]+)"', re.MULTILINE)


def headings(text: str) -> Iterator[tuple[str, dict[str, str]]]:
    """Read resource headings, including brackets and quotes inside attribute values."""
    for match in _SECTION.finditer(text):
        attrs = {}
        index = _skip_blanks(text, match.end())
        while found := _attribute_start(text, index):
            key, equals = found
            value_end = _value_end(text, equals.end())
            value = text[equals.end() : value_end]
            attrs[key[0]] = tokens(value)[0][1] if value.startswith('"') else value
            index = _skip_blanks(text, value_end)
        if text[index : index + 1] == "]":
            yield match[1], attrs


def authored_uids(suffix: str, text: str) -> list[str]:
    """A scene's descriptor and a resource's sidecars author identities."""
    if suffix == ".uid":
        return [text.strip()]
    if suffix == ".import":
        return _IMPORT_UID.findall(text)
    if suffix in (".tscn", ".tres"):
        section, attrs = next(headings(text), ("", {}))
        if section in ("gd_scene", "gd_resource") and attrs.get("uid"):
            return [attrs["uid"]]
    return []


# Project configuration statements may span several lines.


SECTION = re.compile(r"^\s*\[([^]\r\n]+)\]\s*(?:;.*)?$")


_ASSIGNMENT = re.compile(r'^\s*(?!;)("(?:[^"\\\r\n]|\\.)*"|[^=\r\n]+?)\s*=')


CLOSING = {"(": ")", "[": "]", "{": "}"}


_BRACKET_DEPTH = dict.fromkeys(CLOSING, 1) | dict.fromkeys(CLOSING.values(), -1)


class TextScan:
    """Track the string literals and bracket depth of Godot text across lines."""

    def __init__(self) -> None:
        self.quote = False
        self.escape = False
        self.balance = 0

    def in_string(self, char: str) -> bool:
        """Advance past char; whether it belongs to a string literal, quotes included."""
        if not self.quote:
            self.quote = char == '"'
            return self.quote
        self.quote = self.escape or char != '"'
        self.escape = not self.escape and char == "\\"
        return True

    def continues(self, line: str) -> bool:
        """Scan a line up to its comment; whether its statement continues past it."""
        for char in line:
            if self.in_string(char):
                continue
            if char == ";":
                break
            self.balance += _BRACKET_DEPTH.get(char, 0)
        return self.balance != 0 or self.quote


def _decoded_key(key: str) -> str:
    """
    Decode a quoted setting key to the setting key of its unquoted spelling.

    Godot accepts quoted setting keys. Decode the ordinary JSON string form so a quoted
    key has the same setting key as its unquoted spelling. Unrecognized escapes remain
    authored text and are never evaluated here.
    """
    if not key.startswith('"'):
        return key
    try:
        return json.loads(key)
    except ValueError:
        return key


def _statement_start(line: str, section: str | None) -> tuple[str | None, str | None]:
    """The section after a statement's first line, and the key that line assigns."""
    match = SECTION.match(line.strip())
    if match:
        return match.group(1), None
    assignment = _ASSIGNMENT.match(line)
    return section, _decoded_key(assignment.group(1).strip()) if assignment else None


def statement_groups(text: str) -> list[tuple[str, str | None, str | None]]:
    """Preserve authored text while keeping multiline Variant values together."""
    groups = []
    section = None
    pending = []
    pending_key = None
    scan = TextScan()
    for line in text.splitlines(keepends=True):
        if not pending:
            section, pending_key = _statement_start(line, section)
        pending.append(line)
        if not scan.continues(line):
            groups.append(("".join(pending), section, pending_key))
            pending, pending_key = [], None
    if pending:
        raise ValueError("Unterminated statement in base project.godot")
    return groups
