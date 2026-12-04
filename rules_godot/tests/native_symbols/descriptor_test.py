"""Match explicit Godot ConfigFile variants from declared native host features."""

from pathlib import Path
import tempfile
import unittest

from autoload_rules_godot_tools.bindings import destination, native_features


class DescriptorTest(unittest.TestCase):
    def destination(self, text, tags, **overrides):
        with tempfile.TemporaryDirectory() as work:
            descriptor = Path(work) / "probe.gdextension"
            descriptor.write_text(text, encoding="utf-8")
            spec = {
                "path": "res://extensions/probe.gdextension",
                "descriptor": descriptor,
                "entry_symbol": "entry",
                "version": "4.7.2.stable.official",
                **overrides,
            }
            return destination(spec, tags)

    def test_multiline_dependencies_and_unquoted_bounds(self):
        text = """
[configuration]
entry_symbol = "entry"
compatibility_minimum = 4.1
compatibility_maximum = 4.7 ; includes every patch
[libraries]
ios.template_release.mobile = "lib/first.a"
ios.template_release.single = "lib/second.a"
[dependencies]
ios.template_release = {
    "res://lib/fixture;layout.xcframework": ""
}
"""
        tags = native_features("ios", "arm64", "template_release")
        self.assertEqual(self.destination(text, tags), "extensions/lib/first.a")
        with self.assertRaisesRegex(ValueError, "incompatible with Godot 4.8"):
            self.destination(text, tags, version="4.8.0")

    def test_invalid_multiline_variant_reports_location(self):
        text = '[configuration]\nentry_symbol = "entry"\n[dependencies]\nios = {\n'
        with self.assertRaisesRegex(
            ValueError, r"probe.gdextension:4: unterminated Variant"
        ):
            self.destination(text, {"ios"})

    def test_host_tags_use_godot_names(self):
        self.assertIn("ppc64", native_features("linux", "ppc64le", "template_release"))
        riscv = native_features("linux", "riscv64", "template_release")
        self.assertIn("riscv", riscv)
        self.assertNotIn("rv64", riscv)
        self.assertIn(
            "rv64",
            native_features("linux", "riscv64", "template_release", ["feature:rv64"]),
        )
        editor = native_features("macos", "arm64", "editor", precision="double")
        self.assertTrue(
            {"editor", "debug", "double", "pc", "universal", "arm", "64"} <= set(editor)
        )
        self.assertFalse({"template_debug", "single", "release"} & set(editor))
        mobile = native_features("android", "arm64", "template_release")
        self.assertTrue(
            {"template", "template_release", "mobile", "single", "arm64-v8a"}
            <= set(mobile)
        )
        self.assertFalse({"pc", "universal", "simulator"} & set(mobile))
        self.assertIn(
            "simulator",
            native_features("ios", "arm64", "template_release", simulator=True),
        )


if __name__ == "__main__":
    unittest.main()
