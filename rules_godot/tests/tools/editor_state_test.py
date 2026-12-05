"""User state selection for editor and game launches."""

import os
import tempfile
import unittest
from pathlib import Path
from subprocess import CompletedProcess, run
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

    def _git(self, workspace, *args):
        return run(
            [
                "git",
                "-C",
                str(self.base / workspace),
                "-c",
                "user.name=State Test",
                "-c",
                "user.email=test@example.com",
                "-c",
                "core.hooksPath=/dev/null",
                *args,
            ],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    def _repository(self):
        self._git("first", "init", "-q", "-b", "topic/saves")
        self._git("first", "commit", "-qm", "Initial", "--allow-empty")

    def test_editor_defaults_to_global_even_on_a_named_branch(self):
        self._repository()
        self.assertEqual(self._launch("first"), (self.user_home, False))
        self.assertEqual(
            self._launch("second", "--game", "--state-scope=global"),
            (self.user_home, True),
        )

    def test_branch_state_survives_commits_and_isolates_a_branch_switch(self):
        self._git("first", "init", "-q", "-b", "topic/saves")
        topic_home, saved = self._launch("first", "--game")
        self.assertFalse(saved)
        self.assertTrue(topic_home.is_relative_to(self.user_home))
        self._git("first", "commit", "-qm", "Initial", "--allow-empty")
        self.assertEqual(self._launch("first", "--game"), (topic_home, True))
        self._git("first", "commit", "-qm", "Next", "--allow-empty")
        self.assertEqual(self._launch("first", "--game"), (topic_home, True))

        self._git("first", "switch", "-qc", "other")
        other_home, saved = self._launch("first", "--game")
        self.assertFalse(saved)
        self.assertNotEqual(other_home, topic_home)
        self._git("first", "switch", "-q", "topic/saves")
        self.assertEqual(self._launch("first", "--game"), (topic_home, True))

    def test_linked_worktree_shares_branch_state_and_clone_starts_fresh(self):
        self._repository()
        topic_home, saved = self._launch("first", "--game")
        self.assertFalse(saved)
        self._git(
            "first", "worktree", "add", "-qf", str(self.base / "linked"), "topic/saves"
        )
        self.assertEqual(
            self._launch("linked", "--state-scope=branch"), (topic_home, True)
        )

        self._git("", "clone", "-q", "first", "clone")
        clone_home, saved = self._launch("clone", "--game")
        self.assertFalse(saved)
        self.assertNotEqual(clone_home, topic_home)

    def test_detached_game_uses_ignored_workspace_state(self):
        self._repository()
        self._git("first", "switch", "-q", "--detach")
        local, saved = self._launch("first", "--game")
        self.assertFalse(saved)
        self.assertEqual(local, self.base / "first/.autoload_rules_godot")
        self.assertEqual(
            self._git("first", "status", "--porcelain", "--untracked-files=all"), ""
        )
        self.assertFalse((self.base / "first/.gitignore").exists())

        self._git("first", "switch", "-q", "topic/saves")
        self.assertEqual(
            self._launch("first", "--game", "--state-scope=local"), (local, True)
        )

    def test_game_outside_a_repository_uses_local_state(self):
        local, saved = self._launch("first", "--game")
        self.assertFalse(saved)
        self.assertEqual(local, self.base / "first/.autoload_rules_godot")
        self.assertEqual(self._launch("first", "--game"), (local, True))

    def test_explicit_branch_requires_a_named_branch(self):
        self._repository()
        self._git("first", "switch", "-q", "--detach")
        for workspace in ("first", "second"):
            with (
                self.subTest(workspace=workspace),
                self.assertRaisesRegex(ValueError, "named Git branch"),
            ):
                self._launch(workspace, "--game", "--state-scope=branch")

    def test_direct_game_uses_session_and_direct_editor_uses_global(self):
        with patch.dict(os.environ, BUILD_WORKSPACE_DIRECTORY=""):
            self.assertEqual(editor.editor_run(self.request, ["--game"]), 0)
            home, saved = self.launches[-1]
            self.assertFalse(saved)
            self.assertFalse(home.exists())
            self.assertEqual(editor.editor_run(self.request, []), 0)
            self.assertEqual(self.launches[-1], (self.user_home, False))
            for scope in ("branch", "local"):
                with (
                    self.subTest(scope=scope),
                    self.assertRaisesRegex(ValueError, "bazel run"),
                ):
                    editor.editor_run(self.request, ["--game", f"--state-scope={scope}"])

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
