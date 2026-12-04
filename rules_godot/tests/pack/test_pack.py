"""Regressions for resource ownership and schema-1 validation."""

import json
from pathlib import Path
import tempfile
import unittest

from autoload_rules_godot_tools.pack import (
    collect,
    digest,
    inspect_pck,
    inventory_for,
    pack,
    read_inventory,
    sandbox_roots_for_request,
    symbols,
    validate_references,
    write_pck,
)

PROFILE = {"script_mode": "text", "feature_tags": [], "texture_formats": []}
SCENE = b"[gd_scene format=3]\n"
MAIN = b'[application]\nrun/main_scene="res://main.tscn"\n'


class PackTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def inputs(self, files, name, against=None):
        output = self.root / name
        output.mkdir()
        entries = []
        for i, (path, data) in enumerate(files.items()):
            f = output / str(i)
            f.write_bytes(data)
            entries.append(dict(path=path, file=str(f), owner=name))
        return dict(
            entries=entries,
            manifests=[],
            requires=[],
            profile=PROFILE,
            against=against,
            pck=output / "out.pck",
            inventory=output / "inventory.json",
        )

    def base(self):
        request = self.inputs(
            {
                "res://project.godot": MAIN,
                "res://main.tscn": SCENE,
                "res://a.gd": b"extends Node\nclass_name A\n",
                "res://a.gd.uid": b"uid://ba\n",
            },
            "base",
        )
        pack(request)
        return request["inventory"]

    def test_inventory_writer_rejects_invalid_requirements_and_texture_formats(self):
        request = self.inputs(
            {"res://project.godot": b"config_version=5\n"}, "validation"
        )
        for bad in ("", " \t", "\u00a0", None):
            with (
                self.subTest(bad=bad),
                self.assertRaisesRegex(ValueError, "invalid capability ID"),
            ):
                pack(dict(request, requires=[bad]))
        with self.assertRaisesRegex(ValueError, "unsupported texture_formats.*typo"):
            pack(dict(request, profile=dict(PROFILE, texture_formats=["typo"])))
        self.assertFalse(request["pck"].exists())
        self.assertFalse(request["inventory"].exists())

        profile = dict(
            PROFILE,
            texture_formats=["s3tc", "bptc", "s3tc_bptc", "etc2", "astc", "etc2_astc"],
        )
        pack(
            dict(
                request,
                profile=profile,
                requires=["class:CustomNode", "class:CustomNode"],
            )
        )
        inventory = read_inventory(request["inventory"])
        self.assertEqual(inventory["profile"], profile)
        self.assertEqual(inventory["requires"], ["class:CustomNode"])

    def test_scanner_finds_actual_literals_and_project_settings(self):
        gd = b'''# preload("res://comment.tres")
const EXAMPLE = """preload('res://string.tres')
class_name Fake
"""
const EXAMPLE2 = 'preload("res://also_string.tres")'
const REAL = preload(
    # comment
    'res://real.tres'
)
class_name Visible extends Node
'''
        file = (
            MAIN
            + b'\n[autoload]\nBootstrap="*res://bootstrap.gd" ; actual\n\n[other]\nrun/main_scene="res://not_the_main.tscn"'
        )
        _, names, refs = symbols({"res://script.gd": gd, "res://project.godot": file})
        self.assertEqual(list(names), ["Visible"])
        self.assertEqual(names["Visible"]["base"], "Node")
        self.assertEqual(
            {row["path"] for row in refs},
            {"res://real.tres", "res://main.tscn", "res://bootstrap.gd"},
        )

    def test_scene_uid_and_fallback_ownership(self):
        data = {
            "res://scene.tscn": SCENE
            + b'[ext_resource path="res://a.tres" uid="uid://ba" id="1"]',
            "res://a.tres": b"",
            "res://b.tres": b"",
        }
        _, _, refs = symbols(data)
        self.assertEqual(refs[0]["uid"], "uid://ba")
        validate_references(refs, data, {})
        validate_references(refs, data, {"uid://ba": "res://a.tres"})
        with self.assertRaisesRegex(ValueError, "resolves to"):
            validate_references(refs, data, {"uid://ba": "res://b.tres"})
        del data["res://a.tres"]
        validate_references(refs, data, {"uid://ba": "res://b.tres"})
        with self.assertRaisesRegex(ValueError, "missing"):
            validate_references(refs, data, {})

    def test_missing_static_reference_identifies_all_referring_targets(self):
        request = self.inputs(
            {
                "res://project.godot": MAIN,
                "res://main.tscn": SCENE
                + b'[ext_resource path="res://themes/ui.tres" uid="uid://ba" id="1"]',
            },
            "game",
        )
        scene = request["entries"][1]
        scene["owner"] = "//game:main"
        request["entries"].append(dict(scene, owner="//game:demo"))
        with self.assertRaises(ValueError) as failure:
            pack(request)
        diagnostic = str(failure.exception)
        self.assertIn(
            "res://main.tscn refers to missing res://themes/ui.tres (UID uid://ba)",
            diagnostic,
        )
        self.assertIn("Referencing targets: //game:demo, //game:main", diagnostic)
        self.assertIn("referring target's deps", diagnostic)

        theme = self.root / "ui.tres"
        theme.write_bytes(b'[gd_resource type="Theme" format=3]\n[resource]\n')
        request["entries"].append(
            dict(path="res://themes/ui.tres", file=theme, owner="//themes:ui")
        )
        pack(request)
        self.assertEqual(
            read_inventory(request["inventory"])["references"],
            [
                {
                    "source": "res://main.tscn",
                    "path": "res://themes/ui.tres",
                    "kind": "static",
                    "uid": "uid://ba",
                },
                {
                    "source": "res://project.godot",
                    "path": "res://main.tscn",
                    "kind": "static",
                },
            ],
        )

    def test_tree_symlink_and_traversal(self):
        tree = self.root / "execroot/_main/bazel-out/tree"
        tree.mkdir(parents=True)
        physical = tree / "asset"
        physical.write_bytes(b"asset")
        workspace = self.root / "custom-sandbox-base/container/9/execroot/_main"
        link_root = workspace / "bazel-out/tree"
        link_root.mkdir(parents=True)
        request_path = workspace / "bazel-out/action.request.json"
        original_request = tree.parent / request_path.name
        original_request.write_text("{}")
        request_path.symlink_to(original_request)
        roots = sandbox_roots_for_request(request_path, workspace)
        self.assertEqual(roots, (workspace, tree.parents[1]))
        (link_root / "asset").symlink_to(physical)
        manifest = self.root / "manifest.json"
        request = {
            "entries": [],
            "manifests": [dict(tree=link_root, manifest=manifest, owner="fixture")],
        }
        entry = dict(file="asset", path="res://asset", sha256=digest(b"asset"))
        manifest.write_text(json.dumps({"schema": 1, "entries": [entry]}))
        self.assertIn("res://asset", collect(request, sandbox_roots=roots)[0])
        entry["file"] = "../asset"
        manifest.write_text(json.dumps({"schema": 1, "entries": [entry]}))
        with self.assertRaisesRegex(ValueError, "invalid relative path"):
            collect(request, sandbox_roots=roots)
        entry["file"] = "asset"
        manifest.write_text(json.dumps({"schema": 1, "entries": [entry]}))
        escaped = self.root / "elsewhere"
        escaped.write_bytes(b"asset")
        with self.assertRaisesRegex(ValueError, "symlink"):
            collect(request)
        link = link_root / "asset"
        link.unlink()
        link.symlink_to(escaped)
        with self.assertRaisesRegex(ValueError, "symlink"):
            collect(request, sandbox_roots=roots)
        link.unlink()
        link.symlink_to(physical)
        physical.unlink()
        physical.symlink_to(escaped)
        with self.assertRaisesRegex(ValueError, "symlink"):
            collect(request, sandbox_roots=roots)

    def test_inventory_types_and_released_ownership(self):
        base = self.base()
        valid = read_inventory(base)
        bad = [
            ("schema", True),
            ("pck_sha256", 0),
            ("profile", {}),
            ("requires", [False]),
            ("references", [{"kind": "dynamic"}]),
            ("uids", {"uid://ba": "res://missing.gd"}),
            ("global_classes", {"Wrong": valid["global_classes"]["A"]}),
            ("entries", [dict(valid["entries"][0], owners="fixture")]),
        ]
        for key, value in bad:
            with self.subTest(key=key):
                base.write_text(json.dumps(dict(valid, **{key: value})))
                with self.assertRaisesRegex(ValueError, "invalid inventory"):
                    read_inventory(base)
        base.write_text('{"schema": 1, "schema": 1}')
        with self.assertRaisesRegex(ValueError, "duplicate JSON member"):
            read_inventory(base)

    def test_dlc_against_archived_inventory_and_collisions(self):
        base = self.base()
        dlc = self.inputs(
            {
                "res://b.gd": b'const Base = preload("uid://ba")\nclass_name B\n',
                "res://b.gd.uid": b"uid://bb\n",
            },
            "dlc",
            base,
        )
        pack(dlc)
        released = read_inventory(dlc["inventory"])
        self.assertEqual(released["against"], read_inventory(base)["pck_sha256"])
        self.assertEqual(released["uids"], {"uid://bb": "res://b.gd"})
        for name, additions in [
            ("path", {"res://main.tscn": SCENE}),
            ("uid", {"res://new.gd": b"", "res://new.gd.uid": b"uid://ba"}),
            ("class", {"res://new.gd": b"class_name A"}),
        ]:
            with (
                self.subTest(name=name),
                self.assertRaisesRegex(ValueError, "overrides existing"),
            ):
                pack(self.inputs(additions, name, base))
        with self.assertRaisesRegex(ValueError, "not a DLC"):
            pack(self.inputs({"res://extra.txt": b"x"}, "chain", dlc["inventory"]))
        wrong = self.inputs(
            {"res://project.godot": MAIN, "res://main.tscn": SCENE}, "wrong_base"
        )
        pack(wrong)
        with self.assertRaisesRegex(
            ValueError, r"refers to missing uid://ba\n.*wrong_dlc\n.*against inventory"
        ):
            pack(
                self.inputs(
                    {"res://load.gd": b'const Base = preload("uid://ba")\n'},
                    "wrong_dlc",
                    wrong["inventory"],
                )
            )
        base.write_text("{}")
        with self.assertRaisesRegex(ValueError, "invalid inventory"):
            pack(self.inputs({"res://extra.txt": b"x"}, "bad", base))

    def test_dlc_cannot_replace_the_logical_path_of_imported_asset(self):
        base = self.inputs(
            {
                "res://project.godot": MAIN,
                "res://main.tscn": SCENE
                + b'[ext_resource path="res://surface.png" id="1"]',
                "res://surface.png.import": b'[remap]\npath="res://.godot/imported/surface.ctex"\n',
                "res://.godot/imported/surface.ctex": b"compiled texture",
            },
            "remapped",
        )
        pack(base)
        dlc = self.inputs({"res://surface.png": b"override"}, "alias", base["inventory"])
        with self.assertRaisesRegex(ValueError, "overrides existing.*surface.png"):
            pack(dlc)

    def test_feature_tags_preserve_source_and_reject_unrepresentable_names(self):
        files = {"res://project.godot": MAIN, "res://main.tscn": SCENE}
        req = self.inputs(files, "features")
        req["profile"] = dict(PROFILE, feature_tags=["second", "first"])
        pack(req)
        config = inspect_pck(req["pck"])["res://project.godot"]
        self.assertEqual(config, b'_custom_features="first,second"\n' + MAIN)
        self.assertEqual(Path(req["entries"][0]["file"]).read_bytes(), MAIN)
        for tag in ["local,override", " leading", "line\nbreak", "null\x00character"]:
            with (
                self.subTest(tag=tag),
                self.assertRaisesRegex(ValueError, "cannot be represented"),
            ):
                req["profile"] = dict(PROFILE, feature_tags=[tag])
                pack(req)

    def test_feature_tags_confirm_authored_configuration(self):
        config = b'_custom_features="second,first"\n' + MAIN
        req = self.inputs(
            {"res://project.godot": config, "res://main.tscn": SCENE}, "authored"
        )
        req["profile"] = dict(PROFILE, feature_tags=["first", "second"])
        pack(req)
        self.assertEqual(inspect_pck(req["pck"])["res://project.godot"], config)
        req["profile"] = dict(PROFILE, feature_tags=["different"])
        with self.assertRaisesRegex(ValueError, "conflicts with the pack profile"):
            pack(req)

    def test_pck_header_and_padded_directory_paths(self):
        pck = self.root / "sample.pck"
        write_pck(pck, {"res://project.binary": b"metadata", "res://empty": b""})
        self.assertEqual(
            inspect_pck(pck), {"res://project.binary": b"metadata", "res://empty": b""}
        )
        damaged = bytearray(pck.read_bytes())
        damaged[32:40] = bytes(8)
        pck.write_bytes(damaged)
        with self.assertRaisesRegex(ValueError, "invalid data or directory offset"):
            inspect_pck(pck)

    def test_cache_symbol_must_own_script(self):
        invalid_cache = b'list=[{"class": &"Ghost", "base": &"Node", "path": "res://missing.gd", "language": &"GDScript", "icon": "", "is_tool": false, "is_abstract": false}]'
        key = "res://.godot/global_script_class_cache.cfg"
        with self.assertRaisesRegex(ValueError, "has no owned script"):
            inventory_for({key: invalid_cache}, {key: ["exporter"]}, PROFILE, [])


if __name__ == "__main__":
    unittest.main()
