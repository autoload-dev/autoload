"""Verify the source engine version against Godot's executable banner."""

import json
from pathlib import Path
from subprocess import CompletedProcess
import tempfile
import unittest
from unittest.mock import patch

from autoload_rules_godot_tools import engine
from autoload_rules_godot_tools.editor_process import _verify_version
from autoload_rules_godot_tools.engine import _version, build, editor_api
from autoload_rules_godot_tools.godot_version import version_matches


class EngineVersionTest(unittest.TestCase):
    def _check_editor_version(self, version_file, banner, matches):
        root = version_file.parent
        executable = root / "godot"
        output = root / "editor-api.json"
        request = {
            "binary": str(executable),
            "version_file": str(version_file),
            "output": str(output),
        }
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
                self.assertEqual(
                    json.loads(output.read_text(encoding="utf-8"))["version"], banner
                )
            else:
                with self.assertRaisesRegex(ValueError, "Godot editor version mismatch"):
                    _verify_version(executable, root, editor_request, Path)
                with self.assertRaisesRegex(ValueError, "Godot editor version mismatch"):
                    editor_api(request)
                self.assertFalse(output.exists())

    def test_exact_release_pins(self):
        cases = (
            ("4.7.stable.official.abc123", "4.7", True),
            ("4.7.0.stable.official.abc123", "4.7", True),
            ("4.7.1.stable.official.abc123", "4.7", False),
            ("4.8.stable.official.abc123", "4", False),
            ("4.7.2.rc1.official.abc123", "4.7.2", False),
            ("4.7.2.rc1.official.abc123", "4.7.2.rc1", True),
            ("4.7.2.rc10.official.abc123", "4.7.2.rc1", False),
            ("4.7.2.stable.official.abc123", "4.7.2.stable.official", True),
            ("4.7.2.stable.official.abc123", "4.7.2.stable.official.abc", False),
            ("4.7.2.stable.custom_build", "4.7.2.stable.official", False),
            ("4.7.2", "4.7.2", False),
        )
        for banner, pin, matches in cases:
            with self.subTest(banner=banner, pin=pin):
                self.assertEqual(version_matches(banner, pin), matches)

    def test_validate_source_version(self):
        cases = (
            (0, "stable", {}, "4.7.stable.custom_build.abc123", True),
            (0, "dev1", {}, "4.7.dev1.custom_build.abc123", True),
            (
                0,
                "stable",
                {"GODOT_VERSION_STATUS": "rc1"},
                "4.7.rc1.custom_build.abc123",
                True,
            ),
            (0, "stable", {}, "4.7.dev1.custom_build.abc123", False),
            (0, "stable", {}, "4.7.1.stable.custom_build.abc123", False),
            (0, "stable", {}, "4.8.stable.custom_build.abc123", False),
            (2, "stable", {}, "4.7.2.stable.custom_build.abc123", True),
            (2, "stable", {}, "4.7.stable.custom_build.abc123", False),
            (2, "stable", {}, "4.7.3.stable.custom_build.abc123", False),
            (2, "stable", {}, "4.7.20.stable.custom_build.abc123", False),
        )
        for source_patch, status, env, banner, matches in cases:
            with (
                self.subTest(
                    source_patch=source_patch, status=status, env=env, banner=banner
                ),
                tempfile.TemporaryDirectory() as work,
            ):
                root = Path(work)
                (root / "version.py").write_text(
                    f'major = 4\nminor = 7\npatch = {source_patch}\nstatus = "{status}"\n',
                    encoding="utf-8",
                )
                version_file = root / "engine.version.json"
                source_version = _version(root, env)
                version_file.write_text(
                    json.dumps({"schema": 1, "version": source_version}), encoding="utf-8"
                )
                self._check_editor_version(version_file, banner, matches)

    def test_scons_uses_declared_jobs_and_rejects_profile_overrides(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            source = root / "source"
            source.mkdir()
            (source / "SConstruct").touch()
            (source / "version.py").write_text(
                'major = 4\nminor = 7\npatch = 2\nstatus = "stable"\n', encoding="utf-8"
            )
            profile = root / "test.gdbuild"
            profile.write_text(
                '{"disabled_build_options": {"threads": false}}', encoding="utf-8"
            )
            request = {
                "abi": "arm64",
                "artifacts": {},
                "jobs": 3,
                "modules": [],
                "options": {"threads": "yes"},
                "platform": "macos",
                "profile": str(profile),
                "scons": str(root / "scons"),
                "source": {"tree": str(source)},
                "variant": "editor",
                "version_file": str(root / "version.json"),
            }
            with (
                patch.object(engine.subprocess, "run") as run,
                patch.object(engine, "_artifacts"),
            ):
                with self.assertRaisesRegex(
                    ValueError, "set threads in godot_engine.build_options"
                ):
                    build(request)
                run.assert_not_called()
                profile.write_text(
                    '{"disabled_build_options": {"disable_3d": true}}', encoding="utf-8"
                )
                build(request)
                self.assertEqual(run.call_args.args[0][1], "-j3")
                self.assertIn("threads=yes", run.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
