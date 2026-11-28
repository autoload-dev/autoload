"""Tests of the check that fails or reports content validation findings."""

import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path

from tools.validation import check

_FAILED = {
    "owner": "//game:player",
    "heading": "Godot reports errors in its scripts or scenes",
    "failures": ['res://player.gd:12: Parse Error: Identifier "speeed" not declared.'],
    "warnings": [],
}
_PASSED = {"owner": "//game:enemy", "heading": "", "failures": [], "warnings": []}


class CheckTest(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.directory, True)
        self.findings = []
        for name, findings in [("player", _FAILED), ("enemy", _PASSED)]:
            path = self.directory / f"{name}.validation.json"
            path.write_text(json.dumps(findings))
            self.findings.append(path)
        self.output = self.directory / "check.txt"

    def test_fail_mode_ends_with_godots_diagnostics(self) -> None:
        with self.assertRaises(SystemExit) as raised:
            check.check(self.findings, "fail", self.output)
        self.assertEqual(
            "//game:player: Godot reports errors in its scripts or scenes:\n"
            '  res://player.gd:12: Parse Error: Identifier "speeed" not declared.',
            raised.exception.code,
        )

    def test_report_mode_warns_and_lists_the_failures(self) -> None:
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            check.check(self.findings, "report", self.output)
        self.assertIn("WARNING: //game:player: Godot reports errors", stderr.getvalue())
        self.assertNotIn("//game:enemy", stderr.getvalue())
        self.assertIn("//game:player", self.output.read_text())

    def test_findings_without_failures_pass_in_both_modes(self) -> None:
        for mode in ["fail", "report"]:
            check.check(self.findings[1:], mode, self.output)
            self.assertEqual("", self.output.read_text())


if __name__ == "__main__":
    unittest.main()
