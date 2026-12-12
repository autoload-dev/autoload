import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from desktop import read_expectation
from driver import main


class RequestValidationTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "request.json"

    def run_driver(self, operation, request):
        self.path.write_text(json.dumps(request), encoding="utf-8")
        with patch("sys.argv", ["driver", operation, "--request", str(self.path)]):
            main()

    def test_driver_envelope(self):
        for request in (None, [], {}, {"schema": True}, {"schema": 1.0}, {"schema": 2}):
            with (
                self.subTest(request=request),
                self.assertRaisesRegex(SystemExit, "Godot capabilities:"),
            ):
                self.run_driver("capabilities", request)
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            self.run_driver("capabilities", {"schema": 1, "extra": []})
        response = json.loads(stdout.getvalue())
        self.assertEqual(response["schema"], 1)
        self.assertIn("incremental-engine", response["capabilities"])

    def test_driver_dispatches_engine_phases(self):
        request = {"schema": 1}
        for phase in ("engine-build", "engine-prepare"):
            with self.subTest(phase=phase), patch("engine.build") as build:
                self.run_driver(phase, request)
                build.assert_called_once_with(request, phase)
        for phase in ("scan", "archive", "link"):
            module = "engine_scan" if phase == "scan" else "engine_products"
            with self.subTest(phase=phase), patch(module + "." + phase) as run:
                self.run_driver("engine-" + phase, request)
                run.assert_called_once_with(request)
        with patch("engine_incremental.compile_object") as compile_object:
            self.run_driver("engine-compile", request)
            compile_object.assert_called_once_with(request)
        with self.assertRaisesRegex(SystemExit, "unsupported driver operation"):
            self.run_driver("engine-unknown", request)

    def test_driver_operation_errors(self):
        with self.assertRaisesRegex(
            SystemExit, "Godot pack: missing required field 'entries'"
        ):
            self.run_driver("pack", {"schema": 1})
        with self.assertRaisesRegex(SystemExit, "Godot pack: .*NoneType"):
            self.run_driver("pack", {"schema": 1, "entries": None})

    def test_expectation_rejects_invalid_fields(self):
        valid = {"schema": 1, "marker": "user://startup.json"}
        cases = [
            ([], "JSON object"),
            ({**valid, "equal": {}}, "unknown expectation fields: equal"),
            ({**valid, "atleast": {}}, "unknown expectation fields: atleast"),
            ({**valid, "schema": True}, "integer schema 1"),
            ({**valid, "schema": 1.0}, "integer schema 1"),
            ({**valid, "marker": 42}, "user:// marker"),
            ({**valid, "marker": "user://../outside.json"}, "invalid relative path"),
            ({**valid, "equals": []}, "equals must be an object"),
            ({**valid, "equals": {"items": []}}, "JSON scalar"),
            ({**valid, "at_least": None}, "at_least must be an object"),
            ({**valid, "at_least": {"length": True}}, "must be a number"),
        ]
        for request, message in cases:
            with (
                self.subTest(request=request),
                self.assertRaisesRegex(ValueError, message),
            ):
                self.path.write_text(json.dumps(request), encoding="utf-8")
                read_expectation(self.path)

    def test_expectation_accepts_marker_and_optional_assertions(self):
        gate = {"schema": 1, "marker": "user://proof/startup.json"}
        self.path.write_text(json.dumps(gate), encoding="utf-8")
        self.assertEqual(read_expectation(self.path), ("proof/startup.json", {}, {}))
        gate.update(
            equals={"greeting": "Hello", "optional": None}, at_least={"length": 5}
        )
        self.path.write_text(json.dumps(gate), encoding="utf-8")
        self.assertEqual(
            read_expectation(self.path),
            ("proof/startup.json", gate["equals"], gate["at_least"]),
        )


if __name__ == "__main__":
    unittest.main()
