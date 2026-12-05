"""Regression for Godot type analysis in a project with an autoload."""

from contextlib import chdir
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

from python.runfiles import runfiles

from autoload_rules_godot_tools.content_validation import ContentValidation


_FILES = (
    "project.godot",
    "main.tscn",
    "services.gd",
    "scene_services.tscn",
    "counter.gd",
    "bridge.gd",
    "player.gd",
)


class GDScriptValidationTest(unittest.TestCase):
    def test_autoload_has_its_real_type_without_running_callbacks(self):
        with tempfile.TemporaryDirectory() as temp, chdir(temp):
            root = Path(temp) / "project"
            root.mkdir()
            for filename in _FILES:
                source = "broken.gd" if filename == "player.gd" else filename
                shutil.copyfile(_FIXTURE / source, root / filename)
            # A descriptor without an editor binding can trigger a script
            # reload during the initial resource scan.
            (root / "unused.gdextension").write_text(
                '[configuration]\nentry_symbol = "unused_library_init"\n'
                '[libraries]\nlinux = "missing.so"\nmacos = "missing.dylib"\n'
                'windows = "missing.dll"\n',
                encoding="utf-8",
            )

            check = ContentValidation(
                dict(
                    owner="//:test",
                    modes=dict(
                        gdscript_errors="error", indirect_deps="off", unused_deps="off"
                    ),
                )
            )
            check.scripts(
                {f"res://{name}": ["//:test"] for name in _FILES}, _EDITOR, root=root
            )
            with self.assertRaisesRegex(
                ValueError,
                r'res://player.gd:7: Parse Error: Cannot return value of type "int"',
            ):
                check.finish()
            self.assertEqual(len(check.failures), 1)
            self.assertEqual(list(root.glob("*.marker")), [])


if __name__ == "__main__":
    resolver = runfiles.Create()
    _EDITOR = Path(resolver.Rlocation(sys.argv.pop(1))).absolute()
    _FIXTURE = Path(resolver.Rlocation(sys.argv.pop(1))).absolute().parent
    unittest.main()
