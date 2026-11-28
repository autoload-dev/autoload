"""unique-extension-names: no two add-on modules' extension libraries share a name."""

import unittest

from tools.conventions.rules.unique_extension_names import UniqueExtensionNames
from tools.conventions.test_support import AddonModuleTest

_GADGET = "addons/gadget/gadget/BUILD.bazel"


class UniqueExtensionNamesTest(AddonModuleTest):
    rule = UniqueExtensionNames()

    def setUp(self) -> None:
        super().setUp()
        self.module("widget")
        self.module("gadget")
        self.text = (self.root / _GADGET).read_text()

    def replaced(self, old: str, new: str) -> None:
        changed = self.text.replace(old, new)
        self.assertNotEqual(changed, self.text)
        self.write(_GADGET, changed)

    def test_library_names_are_unique_across_modules(self) -> None:
        self.replaced(
            'library_name = "gadget_extension"', 'library_name = "widget_extension"'
        )
        findings = self.messages()
        self.assertEqual(len(findings), 1)
        self.assertIn("widget_extension is taken by", findings[0])

    def test_a_library_without_library_name_is_named_after_its_target(self) -> None:
        changed = self.text.replace(
            '    library_name = "gadget_extension",\n', ""
        ).replace('name = "gadget_extension_library"', 'name = "widget_extension"')
        self.assertNotEqual(changed, self.text)
        self.write(_GADGET, changed)
        findings = self.messages()
        self.assertEqual(len(findings), 1)
        self.assertIn("widget_extension is taken by", findings[0])

    def test_library_names_are_read_from_calls_not_text(self) -> None:
        # A comment declares no library.
        self.write(
            _GADGET,
            self.text
            + '# godot_extension_library(name = "x", library_name = "widget_extension")\n',
        )
        self.assertEqual([], self.messages())
        self.replaced(
            'library_name = "gadget_extension"',
            'library_name = "widget" + "_extension"',
        )
        findings = self.messages()
        self.assertEqual(len(findings), 1)
        self.assertIn("cannot read the library name", findings[0])


if __name__ == "__main__":
    unittest.main()
