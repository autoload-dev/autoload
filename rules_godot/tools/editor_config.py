"""Read Godot ConfigFile settings and update project or plugin settings."""

import json
import re

_DELIMITER_DEPTH = {"(": 1, "[": 1, "{": 1, ")": -1, "]": -1, "}": -1}


def _cfg_line(line, depth=0):
    """Remove unquoted comments and count open Variant delimiters."""
    quoted = escaped = False
    for i, char in enumerate(line):
        if quoted:
            quoted = char != '"' or escaped
            escaped = char == "\\" and not escaped
            continue
        if char == '"':
            quoted = True
        elif char in ";#":
            return line[:i].rstrip(), depth
        else:
            depth += _DELIMITER_DEPTH.get(char, 0)
    return line.rstrip(), depth


def _section_header(line):
    return line.startswith("[") and line.endswith("]")


def _parse_sections(text):
    sections = {}
    section = sections.setdefault("", {})
    depth = 0
    key = None
    value = ""
    for line in text.splitlines():
        continued = bool(depth)
        fixed, depth = _cfg_line(line.strip(), depth)
        if continued:
            if key is None:
                raise ValueError("multiline Godot setting has no key")
            value += "\n" + fixed
        elif _section_header(fixed):
            section = sections.setdefault(fixed[1:-1], {})
            continue
        elif "=" in fixed:
            key, value = (part.strip() for part in fixed.split("=", 1))
        else:
            continue
        if depth == 0:
            section[key] = value
    return sections


def _sections(path):
    return _parse_sections(path.read_text(encoding="utf-8-sig"))


def _cfg_string(value):
    return json.loads(value)


def _settings_section(lines, name):
    header = f"[{name}]"
    start = next(
        (i + 1 for i, line in enumerate(lines) if _cfg_line(line.strip())[0] == header),
        None,
    )
    if start is None:
        lines.extend(("", header))
        return len(lines), len(lines)
    end = next(
        (
            i
            for i in range(start, len(lines))
            if re.fullmatch(r"\[[\w/.-]+\]", _cfg_line(lines[i].strip())[0])
        ),
        len(lines),
    )
    return start, end


def _rewrite_settings_section(lines, updates):
    pending = dict(updates)
    fixed = []
    skipping = 0
    for line in lines:
        if skipping:
            _, skipping = _cfg_line(line, skipping)
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if key not in pending or not re.match(r"^\s*[^;#\s][^=]*=", line):
            fixed.append(line)
            continue
        replacement = pending.pop(key)
        if replacement is not None:
            fixed.append(f"{key}={replacement}")
        _, skipping = _cfg_line(value)
    return [
        f"{key}={value}" for key, value in pending.items() if value is not None
    ] + fixed


def _settings_text(text, changes):
    """Change exact section+key pairs without reserializing Godot Variant values."""
    lines = text.splitlines()
    for name, updates in changes.items():
        start, end = _settings_section(lines, name)
        lines[start:end] = _rewrite_settings_section(lines[start:end], updates)
    return "\n".join(lines) + "\n"


def _set_settings(path, changes):
    path.write_text(
        _settings_text(path.read_text(encoding="utf-8-sig"), changes), encoding="utf-8"
    )


def _enabled_setting(text):
    return _parse_sections(text).get("editor_plugins", {}).get("enabled")


def _checked_active_plugins(config, declared):
    enabled = _enabled_setting(config.read_text(encoding="utf-8-sig")) or ""
    active = {_cfg_string(value) for value in re.findall(r'"(?:\\.|[^"\\])*"', enabled)}
    undeclared = active - declared
    if undeclared:
        raise ValueError(
            f"project.godot enables undeclared plugins: {sorted(undeclared)}"
        )
    return active


def _activate_plugins(config, plugins, mode):
    declared = set(plugins)
    if len(declared) != len(plugins):
        raise ValueError("duplicate plugin roots in the declared plugin list")
    if mode not in {"run", "import", "export"}:
        return
    if mode == "run" and _checked_active_plugins(config, declared) == declared:
        return
    _set_settings(
        config,
        {
            "editor_plugins": {
                "enabled": "PackedStringArray("
                + ", ".join(map(json.dumps, plugins))
                + ")"
            }
        },
    )
