"""Test engine build limits, profiles and editor version checks."""

import json
import tempfile
import unittest
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import patch

import engine
import engine_incremental
from editor_process import _verify_version
from engine import _version, build, editor_api
from godot_version import version_matches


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


class IncrementalEngineTest(unittest.TestCase):
    def test_plan_separates_object_inputs_and_keeps_job_count_out_of_commands(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            source = root / "source"
            records = root / "records"
            source.mkdir()
            records.mkdir()
            headers = [f"h{i}.h" for i in range(65)]
            for name in ["main.cc", "value.cc", *headers]:
                (source / name).write_text(name)
            for name, inputs in [
                ("main", ["main.cc"]),
                ("value", ["value.cc", *headers]),
            ]:
                record = {
                    "inputs": ["source/" + path for path in inputs],
                    "output": name + ".o",
                }
                (records / (name + ".o.json")).write_text(json.dumps(record))
            plan = root / "plan"
            request = {"jobs": 9, "options": {}, "plan": str(plan), "objects": "objects"}
            engine_incremental.write_plan(request, root, source)
            files = sorted((plan / "files/source").iterdir())
            for name, expected in [
                ("main", {"main.cc"}),
                ("value", {"value.cc", *headers}),
            ]:
                markers = (plan / "inputs" / (name + ".o")).iterdir()
                actual = {
                    files[int(i)].name
                    for marker in markers
                    for i in marker.name.split(",")
                }
                self.assertEqual(actual, expected)
                command = json.loads(
                    (plan / "commands" / (name + ".o.json")).read_bytes()
                )
                self.assertEqual(command["object"], "objects/" + name + ".o")
                self.assertNotIn("jobs", command)

    def test_linux_compile_uses_declared_tool(self):
        request = {
            "arguments": ["@STAGING@/compile_cxx", "-c", "a.cpp", "-o", "a.o"],
            "directory": "source",
            "root": "plan/files",
            "object": "objects/a.o",
            "output": "a.o",
            "linux_toolchain": {"tools": {}},
            "use_llvm": False,
        }
        with (
            patch(
                "engine_linux.compilers", return_value={"CXX": Path("/tools/compile_cxx")}
            ),
            patch("subprocess.run") as run,
        ):
            engine_incremental.compile_object(request)
            args = run.call_args.args[0]
            self.assertEqual(args[0], "/tools/compile_cxx")
            self.assertEqual(args[-1], str(Path("objects/a.o").absolute()))


class EngineBuildTest(unittest.TestCase):
    def test_worker_cpu_limits(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            child = root / "worker"
            child.mkdir()
            (root / "cpu.max").write_text("250000 100000")
            (child / "cpu.max").write_text("max 100000")
            self.assertEqual(engine.engine_jobs.cgroup_limit(root, "/worker"), 2)
            (child / "cpu.max").write_text("50000 100000")
            self.assertEqual(engine.engine_jobs.cgroup_limit(root, "/worker"), 1)

    def test_worker_affinity_and_quota_bound_the_request(self):
        with (
            patch("os.cpu_count", return_value=16),
            patch("os.sched_getaffinity", return_value={2, 4, 6}, create=True),
            patch("sys.platform", "linux"),
            patch.object(engine.engine_jobs, "_linux_quota", return_value=None) as quota,
        ):
            request = {"jobs": 9}
            self.assertEqual(engine.engine_jobs.worker_count(request), 3)
            quota.return_value = 2
            self.assertEqual(engine.engine_jobs.worker_count(request), 2)

    def test_missing_and_invalid_jobs(self):
        self.assertEqual(engine.engine_jobs.worker_count({}), 1)
        for invalid in [True, 0, -1, "8"]:
            with (
                self.subTest(jobs=invalid),
                self.assertRaisesRegex(ValueError, "positive integer"),
            ):
                engine.engine_jobs.worker_count({"jobs": invalid})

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
                patch.object(engine.engine_jobs, "capacity", return_value=6) as capacity,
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

                request.update(platform="android", variant="template_release")
                capacity.return_value = 2
                build(request)
                self.assertIn("-j2", run.call_args_list[-2].args[0])
                self.assertIn("--max-workers=2", run.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
