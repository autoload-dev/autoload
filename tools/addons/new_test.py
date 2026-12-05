"""The generator writes a module, or one add-on into a module, with derived names."""

import json
import unittest
from pathlib import Path

from tools.addons.declarations import SEGMENT
from tools.addons.new import (
    SHARED_MODULE_FILES,
    TOKEN,
    Names,
    generate,
    shared_files,
    stale_shared_files,
    template_files,
    write_files,
)
from tools.addons.test_support import RepositoryTestCase
from tools.addons.uids import is_uid
from tools.setup.modules import SELFTEST, addon_modules


class NamesTest(RepositoryTestCase):
    def test_an_add_on_named_like_its_module(self) -> None:
        tokens = Names("platform_paths").tokens("9.3.0")
        self.assertEqual(tokens["module_name"], "autoload_platform_paths")
        self.assertEqual(tokens["extension"], "platform_paths_extension")
        self.assertEqual(tokens["class"], "PlatformPaths")
        self.assertEqual(tokens["title"], "Platform Paths")

    def test_an_add_on_of_a_module_with_several(self) -> None:
        tokens = Names("firebase", "core").tokens("9.3.0")
        self.assertEqual(tokens["extension"], "firebase_core")
        self.assertEqual(tokens["class"], "FirebaseCore")
        self.assertEqual(tokens["title"], "Firebase Core")

    def test_resource_uids_are_stable_and_godot_reads_them(self) -> None:
        first, again = Names("widget").tokens("9"), Names("widget").tokens("9")
        self.assertEqual(first["script_uid"], again["script_uid"])
        self.assertNotEqual(first["script_uid"], first["scene_uid"])
        self.assertTrue(is_uid(first["scene_uid"]))


class GenerateTest(RepositoryTestCase):
    def read(self, path: str) -> str:
        return (self.root / "addons" / path).read_text()

    def test_a_module_with_its_add_on_examples_and_settings(self) -> None:
        generate("widget", root=self.root)
        self.assertIn('name = "autoload_widget"', self.read("widget/MODULE.bazel"))
        self.assertEqual(
            self.read("widget/.bazelversion"), (self.root / ".bazelversion").read_text()
        )
        self.assertIn("cpp.require(\n    classes = [", self.read("widget/MODULE.bazel"))
        self.assertIn(
            'bazel_dep(name = "autoload_rules_godot", version = "0.2.0")',
            self.read("widget/bcr/smoke/MODULE.bazel"),
        )
        build = self.read("widget/widget/BUILD.bazel")
        self.assertIn('name = "shared_binding"', build)
        self.assertIn('name = "ios_binding"', build)
        self.assertIn("entry_symbol = _ENTRY_SYMBOL", build)
        self.assertIn(
            'entry_symbol = "widget_extension_init"',
            self.read("widget/widget/widget_extension.gdextension"),
        )
        self.assertIn(
            "widget_extension_android_plugin = macro(",
            self.read("widget/widget/native/backends/android/plugin.bzl"),
        )
        self.assertIn(
            'bazel_dep(name = "autoload_rules_godot", version = "0.2.0")',
            self.read("widget/MODULE.bazel"),
        )
        self.assertIn(
            "class Widget : public godot::Object",
            self.read("widget/widget/native/widget.h"),
        )
        plugin = "widget/widget/native/backends/android/dev/autoload/widget/widget/WidgetPlugin.java"
        self.assertIn("package dev.autoload.widget.widget;", self.read(plugin))
        examples = self.root / "examples/addons/widget"
        scene = (examples / "main/demo.tscn").read_text()
        uid = (examples / "main/demo.gd.uid").read_text().strip()
        self.assertRegex(uid, r"^uid://[a-z0-9]+$")
        self.assertIn(f'uid="{uid}" path="res://main/demo.gd"', scene)
        metadata = self.root / ".bcr/addons/widget/metadata.template.json"
        self.assertEqual(
            ["github:autoload-dev/autoload"],
            json.loads(metadata.read_text())["repository"],
        )
        source = (self.root / ".bcr/addons/widget/source.template.json").read_text()
        self.assertIn('"strip_prefix": "autoload_widget-{VERSION}"', source)
        self.assertIn(
            'module_path: "bcr/smoke"',
            (self.root / ".bcr/addons/widget/presubmit.yml").read_text(),
        )
        self.assertIn(
            "//examples/addons/widget/main",
            (examples / "BUILD.bazel").read_text(),
        )
        self.assertFalse((self.root / "addons/widget/examples").exists())
        generated = [
            path
            for tree in ("addons/widget", ".bcr/addons/widget", "examples/addons/widget")
            for path in (self.root / tree).rglob("*")
            if path.is_file()
        ]
        self.assertFalse([path for path in generated if TOKEN.search(path.read_text())])

    def test_an_add_on_joins_an_existing_module(self) -> None:
        generate("firebase", "core", root=self.root)
        module = self.read("firebase/MODULE.bazel")
        written = generate("firebase", "analytics", root=self.root)
        self.assertEqual(self.read("firebase/MODULE.bazel"), module)
        self.assertTrue(all("firebase/analytics/" in path.as_posix() for path in written))
        self.assertIn(
            'descriptor = "firebase_analytics.gdextension"',
            self.read("firebase/analytics/BUILD.bazel"),
        )

    def test_a_module_that_is_not_released_gets_no_registry_templates(self) -> None:
        generate("widget", root=self.root, release=False)
        self.assertFalse((self.root / ".bcr/addons").exists())

    def test_existing_add_ons_and_unusual_names_are_refused(self) -> None:
        generate("widget", root=self.root)
        with self.assertRaises(FileExistsError):
            generate("widget", root=self.root)
        for module, addon in (("Widget", None), ("widget", "core-api"), ("_w", None)):
            with self.subTest(module=module, addon=addon), self.assertRaises(ValueError):
                generate(module, addon, root=self.root)


class SharedFilesTest(RepositoryTestCase):
    def read(self, path: str) -> str:
        return (self.root / "addons" / path).read_text()

    def test_the_shared_files_are_what_the_generator_writes(self) -> None:
        generate("widget", root=self.root)
        shared = shared_files("widget", self.root)
        self.assertIn(Path("addons/widget/.gitattributes"), shared)
        self.assertIn(Path("addons/widget/BUILD.bazel"), shared)
        self.assertIn(Path(".bcr/addons/widget/metadata.template.json"), shared)
        self.assertNotIn(Path("addons/widget/MODULE.bazel"), shared)
        for path, text in shared.items():
            self.assertEqual(text, (self.root / path).read_text(), path)

    def test_each_local_entry_point_imports_only_its_declared_rulesets(self) -> None:
        generate("widget", root=self.root)
        module = self.root / "addons/widget"
        regular = 'bazel_dep(name = "autoload_rules_godot")\n'
        development = 'bazel_dep(name = "autoload_rules_godot", dev_dependency = True)\n'
        for addon_dep, smoke_dep, addon_override, smoke_override in (
            (regular, "", True, True),
            (development, "", True, False),
            ("", regular, False, True),
        ):
            with self.subTest(addon=addon_dep, smoke=smoke_dep):
                (module / "MODULE.bazel").write_text(addon_dep)
                (module / "bcr/smoke/MODULE.bazel").write_text(smoke_dep)
                shared = shared_files("widget", self.root)
                addon = shared[Path("addons/widget/.bazelrc")]
                smoke = shared[Path("addons/widget/bcr/smoke/.bazelrc")]
                self.assertEqual(
                    addon_override, "module.autoload_rules_godot.bazelrc" in addon
                )
                self.assertEqual(
                    smoke_override, "bcr.autoload_rules_godot.bazelrc" in smoke
                )

    def test_every_module_carries_the_repository_license(self) -> None:
        generate("widget", root=self.root)
        license_text = (self.root / "LICENSE").read_text()
        self.assertEqual(license_text, self.read("widget/LICENSE"))
        self.assertEqual(
            license_text, shared_files("widget", self.root)[Path("addons/widget/LICENSE")]
        )
        self.assertIn('text = "LICENSE"', self.read("widget/BUILD.bazel"))

    def test_a_module_with_third_party_archives_shares_their_declaration(self) -> None:
        generate("widget", root=self.root)
        archive = Path("addons/widget/third_party/archive.bzl")
        self.assertNotIn(archive, shared_files("widget", self.root))
        archives = self.root / "addons/widget/third_party/archives.bzl"
        archives.parent.mkdir()
        archives.write_text('load(":archive.bzl", "github_archive")\n')
        shared = shared_files("widget", self.root)
        self.assertIn("def github_archive(", shared[archive])
        self.assertIn(
            "archive_versions_test(",
            shared[Path("addons/widget/tests/archives/BUILD.bazel")],
        )

    def test_every_shared_file_is_one_of_the_template(self) -> None:
        template = {relative for _, relative in template_files("module")}
        self.assertLessEqual(SHARED_MODULE_FILES, template)

    def test_the_stale_shared_files_of_every_module_are_written_again(self) -> None:
        generate("widget", root=self.root)
        generate("gadget", root=self.root, release=False)
        bazelrc = self.root / "addons/widget/.bazelrc"
        expected = bazelrc.read_text()
        bazelrc.write_text("common --config=x\n")
        (self.root / "addons/gadget/.bazelversion").write_text("0.0.0\n")
        written = write_files(self.root, stale_shared_files(self.root))
        self.assertEqual(expected, bazelrc.read_text())
        # Only the files that differed are written.
        self.assertEqual({}, stale_shared_files(self.root))
        self.assertEqual(
            (self.root / ".bazelversion").read_text(),
            (self.root / "addons/gadget/.bazelversion").read_text(),
        )
        self.assertIn(bazelrc, written)
        # A module that is not released keeps having no registry templates.
        self.assertFalse((self.root / ".bcr/addons/gadget").exists())


class DeclarationTest(RepositoryTestCase):
    def test_a_new_module_is_declared_in_the_root_s_segment(self) -> None:
        generate("widget", root=self.root)
        generate("gadget", root=self.root)
        text = (self.root / SEGMENT).read_text()
        self.assertLess(
            text.index('module_name = "autoload_gadget"'),
            text.index('module_name = "autoload_widget"'),
        )
        self.assertIn('    path = "addons/widget",\n', text)
        generate("widget", "extra", root=self.root)
        self.assertEqual((self.root / SEGMENT).read_text(), text)

    def test_the_self_test_module_is_no_add_on_module(self) -> None:
        generate(SELFTEST, root=self.root, release=False)
        self.assertTrue((self.root / "examples/addons/selftest/project.godot").is_file())
        self.assertNotIn(f"addons/{SELFTEST}", addon_modules(self.root))
        self.assertNotIn("autoload_selftest", (self.root / SEGMENT).read_text())


if __name__ == "__main__":
    unittest.main()
