"""Two independent command adapters for the godot_test v1 protocol."""

import argparse
from pathlib import Path
import shutil
import subprocess


def run(framework, default_suite):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--editor", required=True, type=Path)
    parser.add_argument("--reports", required=True, type=Path)
    parser.add_argument("--junit", required=True, type=Path)
    parser.add_argument("--filter")
    parser.add_argument("args", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    rest = args.args[1:] if args.args and args.args[0] == "--" else args.args
    suite = rest[0] if rest else default_suite
    if (
        len(rest) > 1
        or not suite.startswith("res://suites/")
        or not (args.project / suite[6:]).is_file()
    ):
        parser.error("pass one existing suite under res://suites/")
    if args.filter is not None and args.filter != Path(suite).stem:
        parser.error(
            f"unknown suite filter {args.filter!r}; expected exact suite basename"
        )
    base = [str(args.editor), "--headless", "--path", str(args.project)]
    # Adapter owns runtime-specific preparation (e.g. native test bindings).
    scan = subprocess.run(
        [*base, "--import", "--log-file", str(args.reports / "import.log")],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        check=False,
    )
    if scan.returncode or "SCRIPT ERROR:" in scan.stdout:
        print(scan.stdout, end="", flush=True)
        return scan.returncode or 1
    cmd = [*base, "-s"]
    if framework == "gut":
        cmd += [
            "res://addons/gut/gut_cmdln.gd",
            "-gtest=" + suite,
            "-gexit",
            "-gjunit_xml_file=" + str(args.reports / "results.xml"),
        ]
    elif framework == "gdunit":
        cmd += [
            "res://addons/gdUnit4/bin/GdUnitCmdTool.gd",
            "--ignoreHeadlessMode",
            "-a",
            suite,
            "-rd",
            str(args.reports),
        ]
    else:
        raise ValueError(framework)
    result = subprocess.run(cmd, check=False)
    reports = list(args.reports.rglob("results.xml"))
    if len(reports) != 1:
        print(f"expected exactly one fresh report, found {reports}", flush=True)
        return result.returncode or 2
    shutil.copyfile(reports[0], args.junit)
    return result.returncode
