"""Live editor saves and recovery of new worktree resources."""

import os
import shlex
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from autoload_rules_godot_tools import editor, editor_edits
from autoload_rules_godot_tools.editor_edits import _WorktreeEdits


def _save(path, data):
    # Godot's POSIX safe save replaces the link target if the editor
    # project file is a symlink.
    resolved = path.resolve()
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(data)
    temporary.replace(resolved)


def _edit_live_fixture(root, workspace):
    scene = root / "nested/main.tscn"
    owned = workspace / "authored/original.tscn"
    _save(scene, b"editor save")
    assert owned.read_bytes() == b"editor save"
    _save(owned, b"worktree save")
    assert scene.read_bytes() == b"worktree save"

    _save(root / "project.godot", b"plugin settings")
    _save(root / "generated.tscn", b"generated edit")
    new_scene = root / "nested/new.tscn"
    destination = workspace / "game/nested/new.tscn"
    _save(new_scene, b"new scene")
    deadline = time.monotonic() + 3
    while not new_scene.is_symlink() and time.monotonic() < deadline:
        time.sleep(0.02)
    assert destination.read_bytes() == b"new scene"
    _save(new_scene, b"second editor save")
    assert destination.read_bytes() == b"second editor save"
    # Save immediately before exit to exercise the final scan.
    _save(root / "nested/final.tscn", b"last save")
    _save(root / "nested/actor.gd", b"extends Node\n")
    _save(root / "nested/actor.gd.uid", b"uid://actor\n")
    if (workspace / "game/nested/collision.tscn").is_file():
        _save(root / "nested/collision.tscn", b"editor collision")


def _request(fake, workspace, generated):
    return {
        "editor": str(fake),
        "entries": [
            dict(path=logical, file=str(file), edit=edit, owner="//:project")
            for logical, file, edit in (
                (
                    "res://project.godot",
                    workspace / "game/project.godot",
                    "game/project.godot",
                ),
                (
                    "res://nested/main.tscn",
                    workspace / "authored/original.tscn",
                    "authored/original.tscn",
                ),
                ("res://generated.tscn", generated, None),
            )
        ],
        "new_source_root": "game",
        "manifests": [],
        "plugins": ["res://addons/test/plugin.cfg"],
        "bindings": [],
    }


def _write_scene_preserving_directory_mtime(scene):
    before = scene.parent.stat()
    scene.write_bytes(b"new scene")
    os.utime(scene.parent, ns=(before.st_atime_ns, before.st_mtime_ns))


class LiveEditorTest(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def _prepare(self, _editor, root, *_args):
        self.assertFalse((root / "nested/main.tscn").is_symlink())
        (root / "prepared.tscn").write_bytes(b"import output")

    def _launch(self, workspace, generated):
        fake = self.base / "fake-godot"
        fixture = shlex.join((sys.executable, __file__))
        fake.write_text(f'#!/bin/sh\nexec {fixture} "$@"\n', encoding="utf-8")
        fake.chmod(0o755)
        with (
            patch.dict(
                os.environ,
                BUILD_WORKSPACE_DIRECTORY=str(workspace),
                HOME=str(self.base / "user"),
                PYTHONPATH=str(Path(editor.__file__).parent.parent),
                XDG_STATE_HOME="",
            ),
            patch.object(editor, "_runfile", side_effect=Path),
            patch.object(editor, "_prepare", side_effect=self._prepare),
            patch.object(tempfile, "tempdir", str(self.base)),
        ):
            return editor.editor_run(_request(fake, workspace, generated), [])

    def _run_live_fixture(self, conflict):
        workspace = self.base / ("conflict" if conflict else "clean")
        (workspace / "authored").mkdir(parents=True)
        (workspace / "game/nested").mkdir(parents=True)
        config = workspace / "game/project.godot"
        config.write_bytes(b"config_version=5\n")
        scene = workspace / "authored/original.tscn"
        scene.write_bytes(b"initial scene")
        generated = self.base / "generated.tscn"
        generated.write_bytes(b"generated scene")
        collision = workspace / "game/nested/collision.tscn"
        if conflict:
            collision.write_bytes(b"existing worktree file")

        self.assertEqual(self._launch(workspace, generated), int(conflict))
        self.assertEqual(scene.read_bytes(), b"worktree save")
        self.assertEqual(config.read_bytes(), b"config_version=5\n")
        self.assertEqual(generated.read_bytes(), b"generated scene")
        self.assertEqual(
            (workspace / "game/nested/final.tscn").read_bytes(), b"last save"
        )
        self.assertEqual(
            (workspace / "game/nested/actor.gd.uid").read_bytes(), b"uid://actor\n"
        )
        self.assertFalse((workspace / "game/prepared.tscn").exists())
        retained = list(self.base.glob("godot-view-*"))
        self.assertEqual(len(retained), int(conflict))
        if conflict:
            self.assertEqual(collision.read_bytes(), b"existing worktree file")
            self.assertEqual(
                (retained[0] / "project/nested/collision.tscn").read_bytes(),
                b"editor collision",
            )

    @unittest.skipUnless(os.name == "posix", "the editor launcher requires POSIX")
    def test_default_editor_saves_live_and_keeps_unowned_inputs_isolated(self):
        for conflict in (False, True):
            with self.subTest(conflict=conflict):
                self._run_live_fixture(conflict)

    def test_live_scan_rediscovers_resources_with_unchanged_directory_mtime(self):
        root = self.base / "project"
        root.mkdir()
        scene = root / "new.tscn"
        with patch.object(editor_edits, "monotonic", return_value=0) as clock:
            edits = _WorktreeEdits(root, self.base, Path("game"))
            _write_scene_preserving_directory_mtime(scene)
            edits.publish_new()
            self.assertFalse(scene.is_symlink())
            clock.return_value = 2
            edits.publish_new()
        self.assertTrue(scene.is_symlink())
        self.assertEqual((self.base / "game/new.tscn").read_bytes(), b"new scene")

    def test_new_resources_in_a_project_from_another_repository_stay_recoverable(self):
        root = self.base / "project"
        root.mkdir()
        scene = root / "new.tscn"
        with patch.object(editor_edits, "monotonic", return_value=0):
            edits = _WorktreeEdits(root, self.base, None)
            _write_scene_preserving_directory_mtime(scene)
            editor._run_live_editor([sys.executable, "-c", "pass"], os.environ, edits)
        self.assertIn(Path("new.tscn"), edits.failed)
        self.assertEqual(scene.read_bytes(), b"new scene")
        self.assertFalse((self.base / "new.tscn").exists())


if __name__ == "__main__":
    if sys.argv[1:2] == ["--path"]:
        _edit_live_fixture(
            Path(sys.argv[2]), Path(os.environ["BUILD_WORKSPACE_DIRECTORY"])
        )
    else:
        unittest.main()
