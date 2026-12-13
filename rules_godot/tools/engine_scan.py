"""Project loose C/C++ inputs to the directives used by SCons and the compiler."""

import base64
import json
from pathlib import Path


def _projection(data):
    # SCons's C scanner needs include directives. Preserve conditional and
    # continued directives for the compiler's macro-include fallback as well.
    lines = []
    continued = False
    for line in data.splitlines(keepends=True):
        if continued or line.lstrip().startswith(b"#"):
            # A directive can end inside a block comment. Keep the whole
            # file when that would change the preprocessor's lexer state.
            if line.count(b"/*") != line.count(b"*/"):
                return base64.b64encode(data).decode("ascii")
            lines.append(line)
            continued = line.rstrip().endswith(b"\\")
    return base64.b64encode(b"".join(lines)).decode("ascii")


def scan(request):
    files = {path: _projection(Path(path).read_bytes()) for path in request["files"]}
    Path(request["output"]).write_text(json.dumps(files, sort_keys=True))


def configure(request, staging, environment):
    # Godot embeds Python's hash of the compressed editor docs in generated C++.
    environment["PYTHONHASHSEED"] = "0"
    environment["RULES_GODOT_STAGING"] = str(staging)
    projections = {}
    for scan_file in request["scans"]:
        projections.update(json.loads(Path(scan_file).read_bytes()))
    originals = {}
    for root, bundle in [("source", request["source"])] + [
        ("modules/" + module["name"], module) for module in request["modules"]
    ]:
        for item in bundle["files"]:
            path = item["source"]
            if path in projections:
                item["projection"] = base64.b64decode(projections[path])
                originals[root + "/" + item["destination"]] = path
    request["originals"] = originals
