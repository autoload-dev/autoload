"""Focused platform-independent regression tests for the editor driver."""

import json
import os
from pathlib import Path
import struct
from subprocess import CompletedProcess
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

from autoload_rules_godot_tools import bindings, editor
from autoload_rules_godot_tools.editor import (
    _apply_edits,
    _check_report,
    _digest,
    _generated_sidecars,
    _import_members,
    _read_export_metadata,
    _sections,
    _set_settings,
    _snapshot_edits,
    _stage,
    _view,
    editor_test,
)
from autoload_rules_godot_tools.pack import collect


class EditorDriverTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()

    def test_apply_edits_preflight_and_uid_ownership(self):
        workspace = self.base / "workspace"
        root = self.base / "view" / "project"
        workspace.mkdir()
        root.mkdir(parents=True)
        for directory in (workspace, root):
            (directory / "source.gd").write_bytes(b"before")
            (directory / "other.gd").write_bytes(b"before")
        tracked = {
            name: {"file": name, "sha256": _digest(b"before")}
            for name in ("source.gd", "other.gd")
        }
        _snapshot_edits(workspace, root, tracked)
        (root / "source.gd").write_bytes(b"after")
        (root / "source.gd.uid").write_bytes(b"uid://abcd\n")
        (root / "new.gd").write_bytes(b"not owned")
        (root / "other.gd").write_bytes(b"also after")
        (workspace / "other.gd").write_bytes(b"concurrent")
        with self.assertRaisesRegex(ValueError, "changed in workspace"):
            _apply_edits(workspace, root.parent)
        self.assertEqual((workspace / "source.gd").read_bytes(), b"before")
        self.assertFalse((workspace / "source.gd.uid").exists())
        (workspace / "other.gd").write_bytes(b"before")
        _apply_edits(workspace, root.parent)
        self.assertEqual((workspace / "source.gd").read_bytes(), b"after")
        self.assertEqual((workspace / "source.gd.uid").read_bytes(), b"uid://abcd\n")
        self.assertFalse((workspace / "new.gd").exists())

    def test_generated_sidecars_follow_the_source_mapping_and_preserve_existing_settings(
        self,
    ):
        project = self.base / "project"
        project.mkdir()
        workspace = self.base / "checkout"
        workspace.mkdir()
        editable = {"icon.png": {"file": "original.png", "sha256": _digest(b"source")}}
        sidecar = project / "icon.png.import"
        sidecar.write_bytes(b"generated settings")
        (workspace / "original.png").write_bytes(b"source")
        with self.assertRaisesRegex(ValueError, "original.png.import"):
            _generated_sidecars(project, {}, editable, None)
        _generated_sidecars(project, {}, editable, workspace)
        destination = workspace / "original.png.import"
        self.assertEqual(destination.read_bytes(), sidecar.read_bytes())
        destination.write_bytes(b"authored settings")
        _generated_sidecars(project, {}, editable, workspace)
        self.assertEqual(destination.read_bytes(), b"authored settings")
        _generated_sidecars(project, {"res://icon.png.import": True}, editable, None)

    def test_multiline_godot_variant_rewrite(self):
        file = self.base / "project.godot"
        file.write_text(
            "config_version=5\n[editor_plugins]\nenabled=PackedStringArray(\n"
            '"res://a/plugin.cfg", "res://b/plugin.cfg") ; old\n'
            '[application]\nconfig/name="x; y"\n',
            encoding="utf-8",
        )
        _set_settings(
            file,
            {"editor_plugins": {"enabled": 'PackedStringArray("res://c/plugin.cfg")'}},
        )
        sections = _sections(file)
        self.assertEqual(
            sections["editor_plugins"],
            {"enabled": 'PackedStringArray("res://c/plugin.cfg")'},
        )
        self.assertEqual(sections["application"]["config/name"], '"x; y"')
        self.assertNotIn('plugin.cfg") ; old', file.read_text())

    def test_texture_import_checks_format_of_generic_sidecar_path(self):
        source = "res://icon.png"
        sidecar = self.base / "icon.png.import"
        imported = self.base / ".godot" / "imported"
        imported.mkdir(parents=True)

        for texture_format, matching_profile, other_profile in (
            ("s3tc", "s3tc_bptc", "etc2_astc"),
            ("bptc", "s3tc_bptc", "etc2_astc"),
            ("etc2", "etc2_astc", "s3tc_bptc"),
            ("astc", "etc2_astc", "s3tc_bptc"),
        ):
            with self.subTest(texture_format=texture_format):
                payload = imported / f"icon.png-1234.{texture_format}.ctex"
                payload.touch()
                destination = "res://" + payload.relative_to(self.base).as_posix()
                sidecar.write_text(
                    f'[remap]\nimporter="texture"\npath="{destination}"\n',
                    encoding="utf-8",
                )

                self.assertEqual(
                    _import_members(
                        self.base, source, {"texture_formats": [matching_profile]}
                    ),
                    [(source + ".import", sidecar), (destination, payload)],
                )
                with self.assertRaisesRegex(
                    ValueError, rf"res://icon\.png: .*\['{texture_format}'\]"
                ):
                    _import_members(
                        self.base, source, {"texture_formats": [other_profile]}
                    )

    def test_export_checks_feature_specific_main_scene_references(self):
        def blob(data):
            return struct.pack("<I", len(data)) + data

        settings = {
            "_custom_features": "night",
            "application/run/main_scene": "res://day.tscn",
            "application/run/main_scene.night": "res://night.tscn",
        }
        project_binary = (
            b"ECFG"
            + struct.pack("<I", len(settings))
            + b"".join(
                blob(key.encode()) + blob(struct.pack("<I", 4) + blob(value.encode()))
                for key, value in settings.items()
            )
        )
        inventory = {"profile": {"feature_tags": ["night"]}, "references": [], "uids": {}}
        payloads = {"res://project.binary": project_binary, "res://day.tscn": b""}
        owners = {"res://project.binary": ["//:export"]}
        with self.assertRaisesRegex(
            ValueError, r"res://project\.binary refers to missing res://night\.tscn"
        ):
            _read_export_metadata(inventory, payloads, owners)

        inventory["references"].clear()
        payloads["res://night.tscn"] = b""
        _read_export_metadata(inventory, payloads, owners)
        self.assertEqual(
            inventory["references"],
            [
                {
                    "source": "res://project.binary",
                    "path": "res://day.tscn",
                    "kind": "static",
                },
                {
                    "source": "res://project.binary",
                    "path": "res://night.tscn",
                    "kind": "static",
                },
            ],
        )

    def test_reports_require_an_executed_case_and_fail_on_assertion(self):
        report = self.base / "report.xml"
        for xml in [
            "<testsuite/>",
            "<testsuites><testsuite><testcase><skipped/></testcase></testsuite></testsuites>",
        ]:
            report.write_text(xml)
            with self.assertRaisesRegex(ValueError, "any test cases"):
                _check_report(report)
        report.write_text("<testsuite><testcase><failure/></testcase></testsuite>")
        self.assertEqual(_check_report(report), 1)
        report.write_text("<testsuites><testsuite><testcase/></testsuite></testsuites>")
        self.assertEqual(_check_report(report), 0)

    def test_only_opted_in_adapters_can_accept_shards_or_signal_empty_selection(self):
        def adapter(command, **_kwargs):
            launched.append(command)
            if empty_flag in command:
                Path(command[command.index(empty_flag) + 1]).touch()
            if xml is not None:
                Path(command[command.index("--junit") + 1]).write_text(xml)
            return CompletedProcess(command, exit_code)

        empty_flag = "--empty-selection"
        cases = [
            (False, "2", None, 0, "does not shard"),
            (True, "2", None, 0, 0),
            (True, "2", "<testsuite/>", 0, "any test cases"),
            (True, "2", "<broken", 0, "unclosed token"),
            (True, "2", None, 3, 3),
            (True, "1", None, 0, "did not produce JUnit XML"),
        ]
        for opted_in, shards, xml, exit_code, expected in cases:
            with self.subTest(
                opted_in=opted_in, shards=shards, xml=xml, exit_code=exit_code
            ):
                launched = []
                request = {
                    "editor": "editor",
                    "adapter": "adapter",
                    "adapter_manages_selection": opted_in,
                }
                with (
                    patch.dict(os.environ, {"TEST_TOTAL_SHARDS": shards}, clear=True),
                    patch.object(editor, "_view"),
                    patch.object(editor, "_verify_version"),
                    patch.object(editor, "_runfile", side_effect=Path),
                    patch.object(editor.subprocess, "run", side_effect=adapter),
                ):
                    if isinstance(expected, str):
                        with self.assertRaisesRegex(
                            (ValueError, ET.ParseError), expected
                        ):
                            editor_test(request, [])
                    else:
                        self.assertEqual(editor_test(request, []), expected)
                self.assertEqual(bool(launched), opted_in)

    def test_shared_extension_companion_is_installed_beside_library(self):
        descriptor = self.base / "extension.gdextension"
        descriptor.write_text(
            '[configuration]\nentry_symbol = "init"\ncompatibility_minimum = "4.7"\n'
            '[libraries]\nlinux = "libdemo.so"\n'
        )
        library = self.base / "build.so"
        library.write_bytes(b"native")
        companion = self.base / "snapshot.so"
        companion.write_bytes(b"snapshot")
        root = self.base / "view"
        request = {
            "entries": [
                {
                    "path": "res://addons/demo/demo.gdextension",
                    "file": str(descriptor),
                    "owner": "//:demo",
                }
            ],
            "manifests": [],
            "plugins": [],
            "bindings": [
                {
                    "descriptor": str(descriptor),
                    "path": "res://addons/demo/demo.gdextension",
                    "entry_symbol": "init",
                    "mode": "shared",
                    "native": str(library),
                    "target_abi": "x86_64",
                    "companions": {str(companion): "addons/demo/libsnapshot.so"},
                }
            ],
        }
        with (
            patch.object(editor, "_host_identity", return_value=("linux", "x86_64")),
            patch.object(editor, "_editor_precision", return_value="single"),
            patch.object(bindings, "verify_library"),
        ):
            _view(root, request, Path, "import")
        self.assertEqual((root / "addons/demo/libsnapshot.so").read_bytes(), b"snapshot")

    def test_stage_rejects_manifest_escape(self):
        root = self.base / "stage"
        root.mkdir()
        tree = self.base / "tree"
        tree.mkdir()
        manifest = self.base / "manifest.json"
        manifest.write_text(
            json.dumps(
                {
                    "schema": 1,
                    "entries": [
                        {
                            "file": "../manifest.json",
                            "path": "res://ok",
                            "sha256": "0" * 64,
                        },
                    ],
                }
            )
        )
        with self.assertRaisesRegex(ValueError, "invalid relative path"):
            _stage(
                root,
                {
                    "entries": [],
                    "manifests": [
                        {
                            "tree": str(tree),
                            "manifest": str(manifest),
                            "owner": "//:test",
                        },
                    ],
                },
                Path,
            )

    def test_asset_set_contract_agrees_with_pack(self):
        project = self.base / "project"
        project.mkdir()
        tree = self.base / "tree"
        tree.mkdir()
        (tree / "source.txt").write_bytes(b"fixture")
        manifest = self.base / "assets.json"
        request = {
            "entries": [],
            "manifests": [
                {"tree": str(tree), "manifest": str(manifest), "owner": "//:assets"},
            ],
        }
        row = dict(file="source.txt", path="res://asset.txt", sha256=_digest(b"fixture"))
        manifest.write_text(json.dumps(dict(schema=1, entries=[row])))
        _stage(project, request, Path)
        paths, _ = collect(request)
        self.assertEqual(
            (project / "asset.txt").read_bytes(), paths[row["path"]].read_bytes()
        )

        invalid = [
            ('{"schema":true,"entries":[]}', "schema-1"),
            ('{"schema":1,"schema":1,"entries":[]}', "duplicate JSON member: schema"),
            (
                json.dumps(dict(schema=1, entries=[dict(row, sha256=None)])),
                "SHA-256 disagrees",
            ),
            (json.dumps(dict(schema=1, entries=[])), "manifest differs from tree"),
            (
                json.dumps(dict(schema=1, entries=[dict(row, replaces=None)])),
                "invalid import replacement",
            ),
        ]
        for contents, error in invalid:
            manifest.write_text(contents)
            for consumer in (
                lambda: _stage(project, request, Path),
                lambda: collect(request),
            ):
                with (
                    self.subTest(error=error),
                    self.assertRaisesRegex(
                        ValueError, f"//:assets: .*assets.json: .*{error}"
                    ),
                ):
                    consumer()

    def test_editable_alias_requires_unique_path_only_for_writeback(self):
        project = self.base / "project"
        project.mkdir()
        source = self.base / "source.txt"
        source.write_bytes(b"fixture")
        request = {
            "entries": [
                dict(
                    file=str(source),
                    owner="//:aliases",
                    path=f"res://{name}",
                    edit="source.txt",
                )
                for name in ("first.txt", "second.txt")
            ],
            "manifests": [],
        }
        _stage(project, request, Path)
        self.assertEqual(
            (project / "first.txt").read_bytes(), (project / "second.txt").read_bytes()
        )
        with self.assertRaisesRegex(
            ValueError, r"source.txt.*res://first.txt.*res://second.txt"
        ):
            _stage(project, request, Path, writeback=True)
        self.assertEqual(source.read_bytes(), b"fixture")


if __name__ == "__main__":
    unittest.main()
