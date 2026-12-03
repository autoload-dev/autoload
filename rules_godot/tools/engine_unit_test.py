"""Verify the source engine version against Godot's executable banner."""

import json
from pathlib import Path
from subprocess import CompletedProcess
import tempfile
import unittest
from unittest.mock import patch

from editor import _verify_version
from engine import _version, editor_api


class EngineVersionTest(unittest.TestCase):
    def test_validate_source_version(self):
        cases = (
            (0, "4.7.stable.custom_build.abc123", True),
            (0, "4.7.dev1.custom_build.abc123", True),
            (0, "4.7.1.stable.custom_build.abc123", False),
            (0, "4.8.stable.custom_build.abc123", False),
            (2, "4.7.2.stable.custom_build.abc123", True),
            (2, "4.7.stable.custom_build.abc123", False),
            (2, "4.7.3.stable.custom_build.abc123", False),
            (2, "4.7.20.stable.custom_build.abc123", False),
        )
        for source_patch, banner, matches in cases:
            with self.subTest(source_patch=source_patch, banner=banner), tempfile.TemporaryDirectory() as work:
                root = Path(work)
                (root / "version.py").write_text(f"major = 4\nminor = 7\npatch = {source_patch}\n", encoding="utf-8")
                version_file = root / "engine.version.json"
                source_version = _version(root)
                version_file.write_text(json.dumps({"schema": 1, "version": source_version}), encoding="utf-8")
                executable = root / "godot"
                output = root / "editor-api.json"
                request = {"binary": str(executable), "version": source_version, "output": str(output)}
                editor_request = {"version_file": str(version_file)}

                def run(arguments, *, cwd=None, **_kwargs):
                    if arguments[-1] == "--version":
                        return CompletedProcess(arguments, 0, stdout=banner + "\n")
                    self.assertEqual(arguments[-1], "--dump-extension-api")
                    assert cwd is not None
                    (cwd / "extension_api.json").write_text('{"classes": []}', encoding="utf-8")
                    return CompletedProcess(arguments, 0)

                with patch("subprocess.run", side_effect=run):
                    if matches:
                        _verify_version(executable, root, editor_request, Path)
                        editor_api(request)
                        self.assertEqual(json.loads(output.read_text(encoding="utf-8"))["version"], banner)
                    else:
                        with self.assertRaisesRegex(ValueError, "Godot editor version mismatch"):
                            _verify_version(executable, root, editor_request, Path)
                        with self.assertRaisesRegex(ValueError, "Godot editor version mismatch"):
                            editor_api(request)
                        self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
