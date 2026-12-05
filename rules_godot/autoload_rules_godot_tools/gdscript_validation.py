"""Run the stock editor's parser without starting the game."""

import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from autoload_rules_godot_tools.editor_env import editor_env
from autoload_rules_godot_tools.pack import _CFG_STRING, _GD_TOKEN, _literal


_SCRIPT_ERROR = re.compile(
    r"(?m)^SCRIPT ERROR: ((?:Parse|Compile)(?: Error)?: [^\n]+)\n"
    r"[^\S\n]*at: [^\n]+ \((res://[^\n]+):(\d+)\)"
)
_EMBEDDED_SOURCE = re.compile(r"(?m)^([ \t]*script/source\s*=\s*)(" + _CFG_STRING + ")")


def containing_resource(path):
    return path.partition("::")[0]


def without_tool_annotation(text):
    if not re.search(r"@\s*tool\b", text):
        return text
    # The editor may load a PackedScene during analysis and inspect its
    # scripts. Keep @tool code inert in the scratch filesystem while
    # preserving script line numbers for diagnostics.
    edits = []
    previous = None
    for token in _GD_TOKEN.finditer(text):
        if token.lastgroup in ("comment", "space"):
            continue
        if previous is not None and previous[0] == "@" and token[0] == "tool":
            edits.append((previous.start(), token.end()))
        previous = token
    for start, end in reversed(edits):
        text = (
            text[:start]
            + "".join("\n" if c == "\n" else " " for c in text[start:end])
            + text[end:]
        )
    return text


def _inert_embedded_source(match):
    if "@" not in match[2] or "tool" not in match[2]:
        return match[0]
    original = _literal(match[2])
    text = without_tool_annotation(original)
    if text == original:
        return match[0]
    return match[1] + json.dumps(text, ensure_ascii=False)


def analyze(editor, root, scripts, scratch):
    from autoload_rules_godot_tools.editor_config import _set_settings

    # Only the validation plugin should execute. Disable authored @tool
    # annotations in the private project, including scripts nested in text
    # resources. The editor keeps declared autoload names and their script types.
    for path in sorted(root.rglob("*")):
        if path.suffix not in (".gd", ".tscn", ".tres") or not path.is_file():
            continue
        original = path.read_text(encoding="utf-8-sig")
        text = (
            without_tool_annotation(original)
            if path.suffix == ".gd"
            else _EMBEDDED_SOURCE.sub(_inert_embedded_source, original)
        )
        if text != original:
            path.write_text(text, encoding="utf-8")

    addons = root / "addons"
    addons.mkdir(exist_ok=True)
    plugin = Path(tempfile.mkdtemp(prefix="rules_godot_validation_", dir=addons))
    shutil.copyfile(
        Path(__file__).with_name("validate_gdscript.gd"), plugin / "validate_gdscript.gd"
    )
    config = plugin / "plugin.cfg"
    config.write_text(
        '[plugin]\nname="GDScript Validation"\nscript="validate_gdscript.gd"\n',
        encoding="utf-8",
    )
    config_uri = "res://" + config.relative_to(root).as_posix()
    enable = {
        "editor_plugins": {"enabled": f"PackedStringArray({json.dumps(config_uri)})"}
    }
    _set_settings(root / "project.godot", enable)
    if (root / "project.binary").exists():
        _set_settings(root / "override.cfg", enable)

    request = scratch / "scripts.json"
    report = scratch / "checked.json"
    request.write_text(json.dumps(scripts), encoding="utf-8")
    command = [
        str(Path(editor).absolute()),
        "--headless",
        "--editor",
        "--path",
        str(root),
        "--lsp-port",
        "0",
        "--dap-port",
        "0",
        "--disable-render-loop",
        "--log-file",
        str(scratch / "godot.log"),
        "--",
        str(request),
        str(report),
    ]
    try:
        result = subprocess.run(
            command,
            cwd=root,
            env=editor_env(scratch),
            capture_output=True,
            text=True,
            errors="replace",
            timeout=120,
        )
    except subprocess.TimeoutExpired as error:
        raise ValueError("Godot GDScript validation timed out") from error
    output = re.sub(r"\x1b\[[0-9;]*m", "", result.stderr + "\n" + result.stdout)
    if result.returncode or not report.is_file():
        raise ValueError(
            f"Godot GDScript validation did not complete (status {result.returncode}):\n{output.strip()}"
        )
    observed = json.loads(report.read_bytes())
    diagnostics = {
        (path, int(line), message)
        for message, path, line in _SCRIPT_ERROR.findall(output)
    }
    unexplained = set(observed["missing"]) - {
        containing_resource(path) for path, _, _ in diagnostics
    }
    if observed["checked"] != len(scripts) or unexplained:
        raise ValueError(
            f"Godot did not check every GDScript source: {', '.join(sorted(unexplained))}\n{output.strip()}"
        )
    return sorted(diagnostics)
