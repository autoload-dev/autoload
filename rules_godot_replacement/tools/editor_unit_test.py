"""Focused platform-independent regression tests for the editor driver."""
import json
from pathlib import Path
import tempfile
import unittest

from editor import _apply_edits, _check_report, _digest, _sections, _set_settings, _snapshot_edits, _stage


class EditorDriverTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()

    def test_apply_edits_preflight_and_uid_ownership(self):
        workspace = self.base / "workspace"
        root = self.base / "view" / "project"
        workspace.mkdir()
        root.mkdir(parents=True)
        for directory in (workspace, root):
            (directory / "source.gd").write_bytes(b"before")
            (directory / "other.gd").write_bytes(b"before")
        tracked = {name: {"file": name, "sha256": _digest(b"before")} for name in ("source.gd", "other.gd")}
        _snapshot_edits(workspace, root, tracked)
        (root / "source.gd").write_bytes(b"after")
        (root / "source.gd.uid").write_bytes(b"uid://abcd\n")
        (root / "new.gd").write_bytes(b"not owned")
        (root / "other.gd").write_bytes(b"also after")
        (workspace / "other.gd").write_bytes(b"concurrent")
        with self.assertRaisesRegex(ValueError, "changed in workspace"):
            _apply_edits(workspace, root.parent)
        self.assertEqual((workspace / "source.gd").read_bytes(), b"before")
        self.assertFalse((workspace / "source.gd.uid").exists())
        (workspace / "other.gd").write_bytes(b"before")
        _apply_edits(workspace, root.parent)
        self.assertEqual((workspace / "source.gd").read_bytes(), b"after")
        self.assertEqual((workspace / "source.gd.uid").read_bytes(), b"uid://abcd\n")
        self.assertFalse((workspace / "new.gd").exists())

    def test_multiline_godot_variant_rewrite(self):
        file = self.base / "project.godot"
        file.write_text('config_version=5\n[editor_plugins]\nenabled=PackedStringArray(\n'
                        '"res://a/plugin.cfg", "res://b/plugin.cfg") ; old\n'
                        '[application]\nconfig/name="x; y"\n', encoding="utf-8")
        _set_settings(file, {"editor_plugins": {"enabled": 'PackedStringArray("res://c/plugin.cfg")'}})
        sections = _sections(file)
        self.assertEqual(sections["editor_plugins"], {"enabled": 'PackedStringArray("res://c/plugin.cfg")'})
        self.assertEqual(sections["application"]["config/name"], '"x; y"')
        self.assertNotIn("plugin.cfg\") ; old", file.read_text())

    def test_reports_require_an_executed_case_and_fail_on_assertion(self):
        report = self.base / "report.xml"
        for xml in ["<testsuite/>", "<testsuites><testsuite><testcase><skipped/></testcase></testsuite></testsuites>"]:
            report.write_text(xml)
            with self.assertRaisesRegex(ValueError, "any test cases"):
                _check_report(report)
        report.write_text("<testsuite><testcase><failure/></testcase></testsuite>")
        self.assertEqual(_check_report(report), 1)
        report.write_text("<testsuites><testsuite><testcase/></testsuite></testsuites>")
        self.assertEqual(_check_report(report), 0)

    def test_stage_rejects_manifest_escape(self):
        root = self.base / "stage"
        root.mkdir()
        tree = self.base / "tree"
        tree.mkdir()
        manifest = self.base / "manifest.json"
        manifest.write_text(json.dumps({"schema": 1, "entries": [
            {"file": "../manifest.json", "path": "res://ok", "sha256": "0" * 64},
        ]}))
        with self.assertRaisesRegex(ValueError, "invalid project path"):
            _stage(root, {"entries": [], "manifests": [
                {"tree": str(tree), "manifest": str(manifest), "owner": "//:test"},
            ]}, Path)


if __name__ == "__main__":
    unittest.main()
