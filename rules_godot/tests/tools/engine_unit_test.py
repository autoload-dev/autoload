"""Test engine build limits, profiles and editor version checks."""

import base64
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import patch

import engine
import engine_incremental
import engine_products
import engine_scan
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
    def test_scan_tracks_include_changes_without_implementation_bodies(self):
        with tempfile.TemporaryDirectory() as work:
            source = Path(work) / "main.cpp"
            output = Path(work) / "includes.json"
            request = {"files": [str(source)], "output": str(output)}

            def project(header, value):
                source.write_text(f'#include "{header}"\nint f() {{return {value};}}\n')
                engine_scan.scan(request)
                return output.read_bytes()

            self.assertEqual(project("a.h", 1), project("a.h", 2))
            self.assertNotEqual(project("a.h", 2), project("b.h", 2))

    def test_directives_keep_continuations_and_multiline_comments(self):
        body = b"#define NAME " + bytes([92]) + b'\n "value.h"\n#include NAME\n'
        projected = engine_scan._projection(body + b"int value;\n")
        self.assertEqual(base64.b64decode(projected), body)
        comment = b"#if 1 /* multiple\nlines */\n#endif\n"
        self.assertEqual(base64.b64decode(engine_scan._projection(comment)), comment)

    def test_archive_members_are_separate_from_direct_link_inputs(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            (root / "records").mkdir()
            (root / "archives").mkdir()
            for name in ("main.o", "a.o", "b.o"):
                (root / "records" / (name + ".json")).write_text(
                    json.dumps({"output": name, "inputs": []})
                )
            for name in ("a", "b"):
                archive = {"output": name + ".a", "sources": [name + ".o"]}
                (root / "archives" / (name + ".json")).write_text(json.dumps(archive))
            (root / "program.json").write_text(
                json.dumps({"sources": ["main.o"], "arguments": ["c++", "main.o"]})
            )
            plan = root / "plan"
            link = root / "link.json"
            request = {
                "platform": "macos",
                "plan": str(root / "compiles"),
                "archive_plan": str(plan),
                "link_request": str(link),
                "objects": "objects",
                "libraries": "libs",
                "direct": "direct",
                "options": {},
                "artifacts": {"executable": "editor"},
                "version_file": "version",
            }
            engine_incremental.write_plan(request, root, root, "4.7.2")
            self.assertTrue((root / "compiles/direct/main.o.json").is_file())
            self.assertEqual(
                set(json.loads(link.read_bytes())["inputs"]), {"main.o", "a.a", "b.a"}
            )
            for index, name in enumerate(("a", "b")):
                archive = json.loads(
                    (plan / "commands" / (name + ".a.json")).read_bytes()
                )
                self.assertEqual(list(archive["inputs"]), [name + ".o"])
                self.assertTrue((plan / "inputs" / (name + ".a") / str(index)).is_file())

    def test_only_default_macos_clang_link_requests_reproducible_output(self):
        clang = ["clang++", "main.o", "-o", "editor"]
        self.assertEqual(
            engine_incremental._link_arguments("macos", clang),
            [*clang, "-Wl,-reproducible"],
        )
        self.assertEqual(engine_incremental._link_arguments("linux", clang), clang)
        for options in (
            ["-fuse-ld=lld"],
            ["-Wl,-reproducible"],
            ["-Wl,-random_uuid"],
            ["-Xlinker", "-random_uuid"],
            ["-Wl,-dead_strip,-random_uuid"],
            ["-Xlinker", "-reproducible"],
            ["-Wl,-dead_strip,-ld_classic"],
        ):
            with self.subTest(options=options):
                command = [*clang, *options]
                self.assertEqual(
                    engine_incremental._link_arguments("macos", command), command
                )

    def test_plan_reuses_private_files_and_materializes_symlinks(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            staging = root / "staging"
            staging.mkdir()
            source = staging / "source.cc"
            source.write_text("original")
            alias = staging / "alias.cc"
            alias.symlink_to(source)
            plan = root / "plan"
            records = {"object": {"inputs": ["source.cc", "alias.cc"]}}
            engine_incremental._stage_files(records, staging, plan, {})
            files = plan / "files"
            self.assertTrue((files / "source.cc").samefile(source))
            self.assertFalse((files / "alias.cc").is_symlink())
            with patch("os.link", side_effect=OSError("cross-device link")):
                engine_incremental._publish(source, files / "fallback.cc")
            self.assertEqual((files / "fallback.cc").read_text(), "original")
            alias.unlink()
            source.unlink()
            for name in ("source.cc", "alias.cc"):
                self.assertEqual((files / name).read_text(), "original")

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
            engine_incremental._write_objects(request, root, "source", set())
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

    def test_prepare_keeps_documentation_hash_stable_across_processes(self):
        def generate(seed):
            request = {"scans": [], "source": {"files": []}, "modules": []}
            env = dict(os.environ, PYTHONHASHSEED=seed)
            engine_scan.configure(request, Path.cwd(), env)
            # Godot's make_doc_header embeds hash(compressed_bytes) in C++.
            return subprocess.check_output(
                [sys.executable, "-c", "print(hash(b'documentation'))"], env=env
            )

        self.assertEqual(generate("1"), generate("2"))

    def test_module_source_name_is_independent_of_compile_sandbox(self):
        # Like __FILE__, record the source name as seen by the compiler.
        compiler = """\
import sys
from pathlib import Path

source = Path(sys.argv[1])
Path(sys.argv[3]).write_text(f"{source.as_posix()}:{source.read_text()}")
"""
        with tempfile.TemporaryDirectory() as work:
            source = Path(work) / "main.cpp"
            source.write_text("body")
            output = Path(work) / "main.o"
            request = {
                "arguments": [
                    sys.executable,
                    "-c",
                    compiler,
                    "@STAGING@/modules/probe/main.cpp",
                    "-o",
                    "main.o",
                ],
                "directory": "source",
                "inputs": {"modules/probe/main.cpp": str(source)},
                "object": str(output),
                "output": "main.o",
                "linux_toolchain": None,
            }
            engine_products.compile_object(request)
            self.assertEqual(output.read_text(), "../modules/probe/main.cpp:body")

    def _linux_compile(self, *flags):
        request = {
            "arguments": ["@STAGING@/compile_cxx", *flags, "-c", "a.cpp", "-o", "a.o"],
            "directory": "source",
            "inputs": {"source/a.cpp": "input.cpp"},
            "object": "objects/a.o",
            "output": "a.o",
            "linux_toolchain": {
                "tools": {"CXX": {"path": sys.executable, "flags": [], "env": {}}},
                "sysroot": "",
            },
            "use_llvm": False,
        }
        with patch("subprocess.run") as run:
            engine_products.compile_object(request)
        return run.call_args.args[0], run.call_args.kwargs["cwd"]

    def test_linux_compile_uses_declared_tool(self):
        args, _ = self._linux_compile()
        self.assertEqual(Path(args[0]).name, "compile_cxx")
        self.assertEqual(args[-1], str(Path("objects/a.o").absolute()))

    def test_linux_debug_symbols_map_the_compile_directory(self):
        args, cwd = self._linux_compile("-gdwarf-4", "-g2")
        self.assertIn(f"-fdebug-prefix-map={cwd}=.", args)

    def test_replay_preserves_the_recorded_debug_path_mapping(self):
        args, cwd = self._linux_compile("-g2", "-ffile-prefix-map=@STAGING@/source=.")
        self.assertIn(f"-ffile-prefix-map={cwd}=.", args)
        self.assertEqual(sum("prefix-map=" in arg for arg in args), 1)


class EngineBuildTest(unittest.TestCase):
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
