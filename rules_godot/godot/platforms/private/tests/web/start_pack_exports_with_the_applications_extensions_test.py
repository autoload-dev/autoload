"""
A start pack without extensions exports with extension support in an application whose
loadable pack brings one.

Its project overrides the splash color for web_extensions, which Godot's export reads into
the page: the override reaches the export only when the export has the feature.
"""

import sys
import unittest
from pathlib import Path


class StartPackTest(unittest.TestCase):
    def test_the_web_extensions_override_reaches_the_page(self) -> None:
        # The application's directory, beside its archive.
        page = next(
            Path(path) / "index.html"
            for path in sys.argv[1:]
            if (Path(path) / "index.html").is_file()
        )
        self.assertIn("background-color: #ff0000", page.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
