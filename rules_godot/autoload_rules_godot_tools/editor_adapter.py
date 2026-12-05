"""Run a Godot test adapter and check its JUnit report."""

import os
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from autoload_rules_godot_tools.editor_env import editor_env
from autoload_rules_godot_tools.editor_process import _verify_version
from autoload_rules_godot_tools.editor_view import _runfile, _view


def _check_report(report):
    if not report.is_file():
        raise ValueError(f"test adapter did not produce JUnit XML at {report}")
    root = ET.parse(report).getroot()
    if root.tag not in ("testsuite", "testsuites"):
        raise ValueError(f"invalid JUnit root {root.tag!r}")
    ran = [case for case in root.iter("testcase") if case.find("skipped") is None]
    if not ran:
        raise ValueError("test adapter did not execute any test cases")
    if any(node.tag.rsplit("}", 1)[-1] in ("failure", "error") for node in root.iter()):
        return 1
    return 0


def _test_result(status, report, empty_selection):
    xml_output = os.environ.get("XML_OUTPUT_FILE")
    if report.is_file() and xml_output:
        shutil.copyfile(report, xml_output)
    if status:
        return status
    if empty_selection is not None and empty_selection.is_file():
        if not report.exists():
            return 0
    return _check_report(report)


def editor_test(request, argv):
    sharded = int(os.environ.get("TEST_TOTAL_SHARDS", "1")) != 1
    manages_selection = request.get("adapter_manages_selection", False)
    if sharded and not manages_selection:
        raise ValueError(
            "godot_test does not shard with this adapter; use separate godot_test targets"
        )
    with tempfile.TemporaryDirectory(
        prefix="godot-test-", dir=os.environ.get("TEST_TMPDIR")
    ) as temp:
        base = Path(temp)
        root = base / "project"
        _view(root, request, _runfile, "test")
        editor = _runfile(request["editor"])
        _verify_version(editor, base / "home", request, _runfile)
        reports = base / "reports"
        reports.mkdir()
        report = reports / "junit.xml"
        args = [
            "--project",
            str(root),
            "--editor",
            str(editor),
            "--reports",
            str(reports),
            "--junit",
            str(report),
        ]
        selector = os.environ.get("TESTBRIDGE_TEST_ONLY")
        if selector is not None:
            args += ["--filter", selector]
        empty_selection = base / "empty-selection"
        can_select_none = manages_selection and (sharded or bool(selector))
        if can_select_none:
            args += ["--empty-selection", str(empty_selection)]
        adapter = _runfile(request["adapter"])
        result = subprocess.run(
            [str(adapter), *args, "--", *argv], env=editor_env(base / "home"), cwd=root
        ).returncode
        return _test_result(result, report, empty_selection if can_select_none else None)
