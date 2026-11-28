"""A custom HTML shell is a member of a web pack but stays out of its PCK."""

import sys
import unittest
from pathlib import Path

from tools.pack.pck import pck_file_contents

PATHS: list[str] = []


class PageFilesTest(unittest.TestCase):
    def test_the_shell_stays_out_and_the_scene_is_in(self) -> None:
        pck = next(Path(path) for path in PATHS if path.endswith(".pck"))
        paths = pck_file_contents(pck, include_paths=True)["paths"]
        self.assertNotIn("shell.html", paths)
        self.assertTrue(any(path.startswith("main.tscn") for path in paths), paths)


if __name__ == "__main__":
    PATHS = sys.argv[1:]
    unittest.main(argv=sys.argv[:1])
