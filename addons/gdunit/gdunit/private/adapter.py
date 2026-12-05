"""Stage and run GdUnit suites through the rules_godot test adapter protocol."""

import argparse
import os
import subprocess
import sys
from pathlib import Path

_SUITE_LIST = "addons/autoload_gdunit/suites.txt"
_RUN_SCRIPT = "res://addons/autoload_gdunit/run.gd"


def _select(project: Path, selector: str) -> list[str]:
    suites = (project / _SUITE_LIST).read_text(encoding="utf-8").splitlines()
    for suite in suites:
        if not (project / suite.removeprefix("res://")).is_file():
            raise ValueError(
                f"named suite {suite} is missing from staged content; check suite_paths and suites"
            )

    matches = [suite for suite in suites if selector in suite]
    if not matches:
        print(f"autoload_gdunit: --test_filter={selector} matches no suite")
        return []

    total = int(os.environ.get("TEST_TOTAL_SHARDS", "1"))
    index = int(os.environ.get("TEST_SHARD_INDEX", "0"))
    selected = matches[index::total]
    if not selected:
        print("autoload_gdunit: no suites in this shard")
    return selected


def _run(args: argparse.Namespace) -> int:
    if status_file := os.environ.get("TEST_SHARD_STATUS_FILE"):
        Path(status_file).touch()
    selected = _select(args.project, args.filter)
    if not selected:
        if args.empty_selection is None:
            raise ValueError("the test lists no suite")
        args.empty_selection.touch()
        return 0

    forwarded = args.forwarded[1:]
    separator = forwarded.index("--") if "--" in forwarded else len(forwarded)
    engine_args = forwarded[:separator]
    gdunit_args = forwarded[separator + 1 :]

    undeclared = os.environ.get("TEST_UNDECLARED_OUTPUTS_DIR")
    logs = Path(undeclared) / "godot" if undeclared else args.reports
    logs.mkdir(parents=True, exist_ok=True)
    editor = [str(args.editor), "--headless", "--path", str(args.project)]
    imported = subprocess.run(
        [*editor, "--import", "--log-file", str(logs / "import.log")],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
        check=False,
    )
    if imported.returncode or "SCRIPT ERROR:" in imported.stdout:
        print(imported.stdout, file=sys.stderr, end="")
        return imported.returncode or 1

    runtime = [
        *editor,
        *engine_args,
        "--log-file",
        str(logs / "runtime.log"),
        "--script",
        _RUN_SCRIPT,
        "--",
        *gdunit_args,
    ]
    env = {
        **os.environ,
        "XML_OUTPUT_FILE": str(args.junit),
        "GODOT_GDUNIT_SUITES": "\n".join(selected),
    }
    return subprocess.run(runtime, env=env, check=False).returncode


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--editor", required=True, type=Path)
    parser.add_argument("--reports", required=True, type=Path)
    parser.add_argument("--junit", required=True, type=Path)
    parser.add_argument("--filter", default="")
    parser.add_argument("--empty-selection", type=Path)
    parser.add_argument("forwarded", nargs=argparse.REMAINDER)
    try:
        return _run(parser.parse_args())
    except (OSError, ValueError) as error:
        print(f"autoload_gdunit: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
