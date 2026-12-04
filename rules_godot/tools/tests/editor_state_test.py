"""User state selection for editor and game launches."""

import os
import tempfile
import unittest
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import patch

from autoload_rules_godot_tools import editor


class EditorStateTest(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.user_home = self.base / "user"
        self.user_home.mkdir()
        for workspace in ("first", "second"):
            (self.base / workspace).mkdir()
        config = self.base / "project.godot"
        config.write_text("config_version=5\n", encoding="utf-8")
        self.request = {
            "editor": "godot",
            "entries": [
                dict(path="res://project.godot", file=str(config), owner="//:project")
            ],
            "manifests": [],
            "plugins": [],
            "bindings": [],
        }
        self.launches = []
        self.enterContext(
            patch.dict(os.environ, HOME=str(self.user_home), XDG_STATE_HOME="")
        )
        self.enterContext(patch.object(editor, "_runfile", side_effect=Path))
        self.enterContext(patch.object(editor.subprocess, "run", side_effect=self._godot))
        self.enterContext(
            patch.object(editor, "_run_live_editor", side_effect=self._live_editor)
        )

    def _godot(self, command, *, env, **_kwargs):
        home = Path(env["HOME"])
        if "--version" in command:
            return CompletedProcess(command, 0, stdout="4.7.2.stable")
        if "--import" in command:
            self.assertFalse((home / "saved").exists())
            self.assertNotEqual(home, self.user_home)
            return CompletedProcess(command, 0, stdout="")
        self.assertFalse(any(arg.startswith("--state-scope") for arg in command))
        self.launches.append((home, (home / "saved").exists()))
        (home / "saved").touch()
        return CompletedProcess(command, 0)

    def _live_editor(self, command, env, _edits):
        return self._godot(command, env=env).returncode

    def _launch(self, workspace, *args):
        with patch.dict(os.environ, BUILD_WORKSPACE_DIRECTORY=str(self.base / workspace)):
            self.assertEqual(editor.editor_run(self.request, list(args)), 0)
        return self.launches[-1]

    def test_default_worktree_state_survives_game_and_editor_launches(self):
        first_home, saved = self._launch("first", "--game")
        self.assertFalse(saved)
        self.assertEqual(self._launch("first"), (first_home, True))

        second_home, saved = self._launch("second", "--game", "--state-scope=worktree")
        self.assertFalse(saved)
        self.assertNotEqual(second_home, first_home)
        self.assertEqual(
            self._launch("first", "--state-scope=worktree"), (first_home, True)
        )

    def test_global_game_and_editor_state_is_shared_across_worktrees(self):
        self.assertEqual(
            self._launch("first", "--game", "--state-scope=global"),
            (self.user_home, False),
        )
        self.assertEqual(
            self._launch("second", "--state-scope=global"), (self.user_home, True)
        )

    def test_session_state_is_removed_even_when_the_project_view_is_retained(self):
        first_home, saved = self._launch("first", "--game", "--state-scope=session")
        self.assertFalse(saved)
        self.assertFalse(first_home.exists())

        view = self.base / "retained"
        second_home, saved = self._launch(
            "first", "--view", str(view), "--state-scope=session"
        )
        self.assertFalse(saved)
        self.assertFalse(second_home.exists())
        self.assertTrue((view / "project/project.godot").is_file())


if __name__ == "__main__":
    unittest.main()
