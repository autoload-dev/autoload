"""Compare the packed class table to the pinned editor's actual scanning."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess

parser = argparse.ArgumentParser()
for name in ("project", "editor", "reports", "junit"):
    parser.add_argument("--" + name, type=Path, required=True)
parser.add_argument("remaining", nargs="*")
args = parser.parse_args()
subprocess.run(
    [
        args.editor,
        "--headless",
        "--path",
        args.project,
        "--import",
        "--log-file",
        args.reports / "editor.log",
    ],
    check=True,
)

path = args.project / ".godot/global_script_class_cache.cfg"
cache = path.read_text(encoding="utf-8").partition("=")[2].strip()
editor_rows = json.loads(re.sub(r'([:,]\s*)&"', r'\1"', cache))
actual = {row["class"]: row for row in editor_rows}
inventory_path = (
    Path(os.environ["RUNFILES_DIR"])
    / "_main/examples/editor/inheritance/pack.inventory.json"
)
inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
assert actual == inventory["global_classes"], (actual, inventory["global_classes"])
expected_edges = {
    ("res://leaf.gd", "res://tree/bridge.gd"),
    ("res://tree/bridge.gd", "res://tree/root.gd"),
    ("res://tree/relative.gd", "res://tree/root.gd"),
}
assert {(row["source"], row["path"]) for row in inventory["references"]} == expected_edges
print(json.dumps({name: row["base"] for name, row in actual.items()}, sort_keys=True))
args.junit.write_text(
    '<testsuite><testcase name="godot_class_cache"/></testsuite>\n', encoding="utf-8"
)
