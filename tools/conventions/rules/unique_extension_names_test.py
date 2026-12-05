"""Entry symbols are unique across the add-on modules' GDExtensions."""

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

    def test_entry_symbols_are_unique_across_modules(self) -> None:
        self.replaced(
            '_ENTRY_SYMBOL = "gadget_extension_init"',
            '_ENTRY_SYMBOL = "widget_extension_init"',
        )
        self.assertEqual(
            [
                (
                    "violation",
                    f"extension entry symbol widget_extension_init is taken by {_GADGET}",
                ),
            ],
            self.findings(),
        )

    def test_a_literal_entry_symbol_is_checked(self) -> None:
        self.replaced(
            "entry_symbol = _ENTRY_SYMBOL", 'entry_symbol = "widget_extension_init"'
        )
        findings = self.messages()
        self.assertEqual(len(findings), 1)
        self.assertIn("widget_extension_init is taken by", findings[0])

    def test_entry_symbols_are_read_from_calls_not_text(self) -> None:
        self.write(
            _GADGET,
            self.text
            + '# godot_gdextension(name = "x", entry_symbol = "widget_extension_init")\n',
        )
        self.assertEqual([], self.findings())
        self.replaced(
            '_ENTRY_SYMBOL = "gadget_extension_init"',
            '_ENTRY_SYMBOL = "widget" + "_extension_init"',
        )
        self.assertEqual(
            [("not_checked", "cannot read the entry_symbol of this godot_gdextension")],
            self.findings(),
        )


if __name__ == "__main__":
    unittest.main()
