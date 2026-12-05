"""Preflight and apply for edits from a retained project view."""

import os
import tempfile
import unittest
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import patch

from autoload_rules_godot_tools import editor
from autoload_rules_godot_tools.editor_config import _sections, _set_settings
from autoload_rules_godot_tools.editor_edits import _apply_edits, _snapshot_edits
from autoload_rules_godot_tools.editor_view import _digest


_PLUGIN = "res://addons/test/plugin.cfg"


class RetainedEditorTest(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.workspace = self.base / "workspace"
        self.workspace.mkdir()
        self.view = self.base / "view"
        self.config = self.workspace / "project.godot"

    def _stage_editable_files(self, root):
        root.mkdir(parents=True)
        tracked = {}
        for name in ("source.gd", "other.gd"):
            for directory in (self.workspace, root):
                (directory / name).write_bytes(b"before")
            tracked[name] = {"file": name, "sha256": _digest(b"before")}
        _snapshot_edits(self.workspace, root, tracked, {})
        (root / "source.gd.uid").write_bytes(b"uid://abcd\n")
        (root / ".godot").mkdir()
        (root / ".godot/generated.tscn").touch()
        (root / "texture.png.import").touch()

    def _assert_source_unchanged(self):
        self.assertEqual((self.workspace / "source.gd").read_bytes(), b"before")
        self.assertFalse((self.workspace / "source.gd.uid").exists())

    def test_apply_edits_preflight_and_uid_ownership(self):
        root = self.view / "project"
        self._stage_editable_files(root)
        (root / "source.gd").write_text('const LEVEL = preload("res://new.tscn")\n')
        new_scene = root / "new.tscn"
        new_scene.write_text("[gd_scene format=3]\n")
        with self.assertRaisesRegex(ValueError, "res://new.tscn"):
            _apply_edits(self.workspace, self.view)
        self._assert_source_unchanged()
        self.assertFalse((self.workspace / "new.tscn").exists())

        new_scene.unlink()
        (root / "source.gd").write_bytes(b"after")
        (root / "other.gd").write_bytes(b"also after")
        other = self.workspace / "other.gd"
        other.write_bytes(b"concurrent")
        with self.assertRaisesRegex(ValueError, "changed in workspace"):
            _apply_edits(self.workspace, self.view)
        self._assert_source_unchanged()

        other.write_bytes(b"before")
        _apply_edits(self.workspace, self.view)
        self.assertEqual((self.workspace / "source.gd").read_bytes(), b"after")
        self.assertEqual((self.workspace / "source.gd.uid").read_bytes(), b"uid://abcd\n")
        for unowned in (".godot", "texture.png.import"):
            with self.subTest(unowned=unowned):
                self.assertFalse((self.workspace / unowned).exists())

    def _editor_requests(self):
        self.config.write_text(
            'config_version=5\n\n[application]\nconfig/name="original"\n'
        )
        production = {
            "editor": "fake-editor",
            "entries": [
                dict(
                    path="res://project.godot",
                    file=str(self.config),
                    edit="project.godot",
                    owner="//:project",
                ),
            ],
            "manifests": [],
            "plugins": [],
            "bindings": [],
        }
        plugin_cfg = self.base / "plugin.cfg"
        plugin_cfg.touch()
        test = {
            **production,
            "entries": [
                *production["entries"],
                dict(path=_PLUGIN, file=str(plugin_cfg), owner="//:test_plugin"),
            ],
            "plugins": [_PLUGIN],
        }
        return production, test

    def _prepare(self, _editor, root, _home, request, _resolve):
        settings = _sections(root / "project.godot").get("editor_plugins", {})
        plugin = root / "addons/test/plugin.cfg"
        if request["plugins"]:
            self.assertEqual(settings.get("enabled"), f'PackedStringArray("{_PLUGIN}")')
            self.assertTrue(plugin.is_file())
            (root / "generated.tres").touch()
        else:
            self.assertNotIn("enabled", settings)
            self.assertFalse(plugin.exists())

    def _fake_editor(self):
        self.enterContext(
            patch.dict(
                os.environ,
                BUILD_WORKSPACE_DIRECTORY=str(self.workspace),
                HOME=str(self.base / "user"),
                XDG_STATE_HOME="",
            )
        )
        self.enterContext(patch.object(editor, "_runfile", side_effect=Path))
        self.enterContext(patch.object(editor, "_prepare", side_effect=self._prepare))
        self.enterContext(
            patch.object(editor.subprocess, "run", return_value=CompletedProcess([], 0))
        )
        self.enterContext(patch.object(editor, "_run_live_editor", return_value=0))

    def _run(self, request, *args):
        self.assertEqual(editor.editor_run(request, list(args)), 0)

    def _assert_reapply_is_noop(self, request):
        before = self.config.read_bytes()
        self._run(request, "--apply-edits", str(self.view))
        self.assertEqual(self.config.read_bytes(), before)

    def test_test_editor_activation_stays_in_the_retained_view(self):
        production, test = self._editor_requests()
        self._fake_editor()
        self._run(test, "--view", str(self.view), "--state-scope=session")
        self._assert_reapply_is_noop(test)

        retained = self.view / "project/project.godot"
        _set_settings(retained, {"application": {"config/name": '"edited"'}})
        self._run(test, "--apply-edits", str(self.view))

        settings = _sections(self.config)
        self.assertEqual(settings["application"]["config/name"], '"edited"')
        self.assertNotIn("enabled", settings.get("editor_plugins", {}))
        self.assertIn(_PLUGIN, retained.read_text())
        self.assertFalse((self.workspace / "generated.tres").exists())
        self._assert_reapply_is_noop(test)
        self._run(production, "--state-scope=session")


if __name__ == "__main__":
    unittest.main()
