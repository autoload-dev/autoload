"""The checkout-shaped tree of the modules' files a test declares."""

import tempfile
import unittest
from pathlib import Path

from tools.setup import checkout
from tools.setup.modules import module_paths, registry_test_modules


class CheckoutTest(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = checkout.copy(Path(directory.name))

    def test_checkout_contains_the_replacement_and_add_on_manifests(self) -> None:
        overrides = dict(checkout.overrides(self.root))
        self.assertEqual("rules_godot_replacement", overrides["rules_godot"])
        self.assertEqual("addons/gdunit", overrides["autoload_gdunit"])
        snapshot = self.root / "rules_godot_replacement"
        self.assertTrue((snapshot / "UPSTREAM_REVISION").is_file())
        self.assertTrue((snapshot / "bcr/smoke/MODULE.bazel").is_file())
        self.assertIn("addons/gdunit", module_paths(self.root))
        self.assertIn("addons/gdunit/bcr/smoke", registry_test_modules(self.root))
        self.assertNotIn("rules_godot_replacement", module_paths(self.root))

    def test_a_file_no_test_declares_is_missing(self) -> None:
        with self.assertRaises(FileNotFoundError):
            checkout.runfile("rules_godot/undeclared.txt")

    def test_the_copy_is_writable_and_leaves_the_runfiles_alone(self) -> None:
        manifest = self.root / "MODULE.bazel"
        text = manifest.read_text()
        manifest.write_text("changed")
        self.assertFalse(manifest.is_symlink())
        self.assertEqual(text, checkout.runfile("_main/MODULE.bazel").read_text())


if __name__ == "__main__":
    unittest.main()
