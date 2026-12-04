"""Exception-tag linkage for modules in their actual load order."""

from pathlib import Path
import tempfile
import unittest

from autoload_rules_godot_tools.wasm import TAG
from web.assemble import load_side_module

# Binaries assembled from the three WebAssembly text modules described below.
WASM = bytes.fromhex("0061736d01000000")
# (module (import "env" "signal" (tag (param i32))))
IMPORT = WASM + bytes.fromhex("01050160017f00 020f0103656e76067369676e616c040000")
# (module (tag (export "signal") (param i32)))
EXPORT = WASM + bytes.fromhex("01050160017f00 0d03010000 070a01067369676e616c0400")
# (module (func (export "signal")))
FUNCTION = WASM + bytes.fromhex(
    "010401600000 03020100 070a01067369676e616c0000 0a040102000b"
)


class TagTest(unittest.TestCase):
    def test_import_needs_a_previously_supplied_tag_in_its_namespace(self):
        request = {"template": "//test:template", "dlink": False, "threads": False}
        available = {("other", "signal"): TAG}
        with tempfile.TemporaryDirectory() as work:
            consumer = Path(work) / "consumer.wasm"
            provider = Path(work) / "provider.wasm"
            consumer.write_bytes(IMPORT)
            provider.write_bytes(FUNCTION)
            load_side_module(provider, request, available)
            with self.assertRaisesRegex(
                ValueError, r"consumer\.wasm: template //test:template.*env\.signal"
            ):
                load_side_module(consumer, request, available)
            provider.write_bytes(EXPORT)
            load_side_module(provider, request, available)
            with self.assertRaisesRegex(ValueError, r"env\.signal"):
                load_side_module(consumer, request, available)
            available = {("other", "signal"): TAG}
            load_side_module(provider, request, available)
            load_side_module(consumer, request, available)


if __name__ == "__main__":
    unittest.main()
