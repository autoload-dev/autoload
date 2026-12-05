"""
Gazelle's Godot scanner reads source dependencies directly from Godot files. The Go
language starts it once per invocation.

Each line on stdin is a request, `{"files": [{"file": <absolute path>, "path": <res://
path>}, ...]}`, and each line on stdout its answer, `{"files": [<scan>, ...]}` in the same
order. A scan holds the UIDs a file authors, the global classes it declares, the class it
extends by name, the references it makes at load time (`{"kind": "res"|"uid"|"class",
"value": ...}`), the res:// paths it reads at runtime and the files its importer reads. A
C++ source's scan holds the classes it registers with Godot instead.
"""

import json
import re
import sys
from pathlib import Path, PurePosixPath
from typing import IO

from tools.gazelle.godot.resource_scan import (
    scan_import,
    scan_model,
    scan_project,
    scan_scene,
    scan_shader,
)
from tools.gazelle.godot.resource_text import (
    ANALYZED_FORMATS,
    PROJECT_FILE,
    authored_uids,
)
from tools.gazelle.godot.script_scan import scan_script

_NATIVE_FORMATS = frozenset({".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp"})

# How an extension registers a class with Godot's ClassDB: godot-cpp's and a module's
# register_class templates and the engine's GDREGISTER macros.
_REGISTRATION = re.compile(
    r"register_(?:abstract_|internal_|runtime_|virtual_)?class<\s*(\w+)\s*>"
    r"|GDREGISTER_(?:ABSTRACT_|INTERNAL_|RUNTIME_|VIRTUAL_)?CLASS\(\s*(\w+)\s*\)"
)


def _empty() -> dict:
    return {
        "uids": [],
        "classes": [],
        "extends": None,
        "refs": [],
        "runtime": [],
        "members": [],
        "importer": "",
    }


_RESOURCE_SCANNERS = {
    ".gd": scan_script,
    ".gdshader": scan_shader,
    ".gdshaderinc": scan_shader,
    ".shader": scan_shader,
    ".shaderinc": scan_shader,
    ".tscn": scan_scene,
    ".tres": scan_scene,
    ".gltf": scan_model,
    ".import": scan_import,
}


def scan(path: str, text: str) -> dict:
    """The scan of one file at a res:// path, by its format."""
    suffix = PurePosixPath(path).suffix.lower()
    result = _empty()
    if suffix in _NATIVE_FORMATS:
        result["classes"] = sorted(
            {"".join(match) for match in _REGISTRATION.findall(text)}
        )
    elif path == PROJECT_FILE:
        scan_project(text, result)
    elif scanner := _RESOURCE_SCANNERS.get(suffix):
        scanner(path, text, result)
    result["uids"] = authored_uids(suffix, text)
    return result


def _read(file: str, path: str) -> dict:
    """The scan of a file on disk; one that cannot be read or is no text scans empty."""
    suffix = PurePosixPath(path).suffix.lower()
    if suffix not in ANALYZED_FORMATS | _NATIVE_FORMATS and path != PROJECT_FILE:
        return _empty()
    try:
        text = Path(file).read_text(encoding="utf-8")
    except OSError, UnicodeDecodeError:
        return _empty()
    return scan(path, text)


def serve(requests: IO[str], answers: IO[str]) -> None:
    """Answer each request line with one line, until the input ends."""
    for line in requests:
        request = json.loads(line)
        files = [_read(item["file"], item["path"]) for item in request["files"]]
        answers.write(json.dumps({"files": files}) + "\n")
        answers.flush()


if __name__ == "__main__":
    serve(sys.stdin, sys.stdout)
