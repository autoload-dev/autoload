"""Which changes reach the source-engine tests, which the Source engine workflow runs on."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tools.ci.source_engine_changes import (
    ENGINE_PATHS,
    reaching,
    watched,
)
from tools.setup.modules import REPLACEMENT_RULESET

# A Git that reads no user or system configuration, such as signing or hooks.
GIT_ENVIRONMENT = {
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
}


class SourceEngineChangesTest(unittest.TestCase):
    def setUp(self) -> None:
        environment = mock.patch.dict(os.environ, GIT_ENVIRONMENT)
        environment.start()
        self.addCleanup(environment.stop)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        for path in ENGINE_PATHS:
            self.write(path + "BUILD.bazel" if path.endswith("/") else path)

    def write(self, path: str, text: str = "") -> None:
        (self.root / path).parent.mkdir(parents=True, exist_ok=True)
        (self.root / path).write_text(text)
        subprocess.run(["git", "add", path], cwd=self.root, check=True)

    def test_current_engine_sources_and_pins_reach_the_tests(self) -> None:
        changed = [
            f"{REPLACEMENT_RULESET}/godot/private/engine.bzl",
            f"{REPLACEMENT_RULESET}/tools/engine.py",
            f"{REPLACEMENT_RULESET}/engine_support/scons.BUILD.bazel",
            "examples/engines/simulation/BUILD.bazel",
            "engines.MODULE.bazel",
            "tools/ci/work.py",
        ]
        for path in changed:
            self.write(path)
        self.assertEqual(
            changed,
            reaching(changed + ["rules_godot/tools/engine/pin.py"], watched(self.root)),
        )

    def test_replacement_source_engine_inputs_reach_the_workflow(self) -> None:
        self.assertEqual(
            [
                "rules_godot_replacement/godot/private/engine.bzl",
                "rules_godot_replacement/tools/engine.py",
                "rules_godot_replacement/engine_support/scons.BUILD.bazel",
            ],
            reaching(
                [
                    "rules_godot_replacement/godot/private/engine.bzl",
                    "rules_godot_replacement/tools/engine.py",
                    "rules_godot_replacement/engine_support/scons.BUILD.bazel",
                    "rules_godot_replacement/docs/editor.md",
                ],
                watched(self.root),
            ),
        )

    def test_a_package_with_a_source_engine_test_reaches_them_with_its_example(
        self,
    ) -> None:
        self.write("examples/petri/BUILD.bazel", 'tags = ["source_engine"]\n')
        self.write("examples/plain/BUILD.bazel", 'tags = ["android"]\n')
        self.write("examples/slim/tests/BUILD.bazel", 'tags = ["source_engine"]\n')
        self.assertEqual(
            [
                "examples/petri/main.gd",
                "examples/petri/tests/a.gd",
                "examples/slim/runtime.gdbuild",
            ],
            reaching(
                [
                    "examples/petri/main.gd",
                    "examples/petri/tests/a.gd",
                    "examples/petri_dish/main.gd",
                    "examples/plain/main.gd",
                    "examples/slim/runtime.gdbuild",
                ],
                watched(self.root),
            ),
        )

    def test_a_watched_path_that_no_longer_exists_fails(self) -> None:
        subprocess.run(
            ["git", "rm", "-q", "--cached", ENGINE_PATHS[0] + "BUILD.bazel"],
            cwd=self.root,
            check=True,
        )
        with self.assertRaisesRegex(FileNotFoundError, ENGINE_PATHS[0]):
            watched(self.root)


if __name__ == "__main__":
    unittest.main()
