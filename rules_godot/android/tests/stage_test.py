"""Verify Android runtime AAR staging without a Godot or Android toolchain."""

import json
from pathlib import Path
import struct
import tempfile
import unittest
from zipfile import ZipFile

from android.stage import runtime


def shared_library(machine, entry=b"entry"):
    """Build a minimal ELF64 with a dynamic entry symbol for the staging checks."""
    header = bytearray(64)
    header[:7] = b"\x7fELF\x02\x01\x01"
    struct.pack_into("<HH", header, 16, 3, machine)
    struct.pack_into("<Q", header, 40, len(header))
    struct.pack_into("<HH", header, 58, 64, 3)
    strings = b"\0" + entry + b"\0"
    symbol = struct.pack("<IBBHQQ", 1, 0x12, 0, 1, 0, 0)
    strings_offset = len(header) + 3 * 64
    symbol_offset = strings_offset + len(strings)
    sections = (
        bytes(64)
        + struct.pack(
            "<IIQQQQIIQQ",
            0,
            3,
            0,
            0,
            strings_offset,
            len(strings),
            0,
            0,
            1,
            0,
        )
        + struct.pack(
            "<IIQQQQIIQQ",
            0,
            11,
            0,
            0,
            symbol_offset,
            len(symbol),
            1,
            0,
            8,
            len(symbol),
        )
    )
    return bytes(header) + sections + strings + symbol


class RuntimeAarTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def binding(self, name, machine, companions):
        binary = self.root / f"{name}.so"
        binary.write_bytes(shared_library(machine))
        descriptor = self.root / f"{name}.gdextension"
        descriptor.write_text(
            '[configuration]\nentry_symbol="entry"\ncompatibility_minimum="4.7"\n'
            f'[libraries]\nandroid="lib{name}.so"\n',
            encoding="utf-8",
        )
        return {
            "descriptor": str(descriptor),
            "path": f"res://{descriptor.name}",
            "entry_symbol": "entry",
            "native": str(binary),
            "companions": {
                str(self.root / file): destination
                for file, destination in companions.items()
            },
        }

    def stage(self, extensions, architecture="arm64", abi="arm64-v8a", machine=183):
        engine = self.root / "engine.aar"
        output = self.root / "runtime.aar"
        with ZipFile(engine, "w") as archive:
            archive.writestr("AndroidManifest.xml", b"manifest")
            archive.writestr("classes.jar", b"classes")
            archive.writestr(f"jni/{abi}/libgodot_android.so", shared_library(machine))
            archive.writestr(
                "jni/armeabi-v7a/libgodot_android.so", b"discard unselected ABI"
            )
        request = self.root / "runtime.json"
        request.write_text(
            json.dumps(
                {
                    "source": str(engine),
                    "output": str(output),
                    "architecture": architecture,
                    "abi": abi,
                    "variant": "template_release",
                    "version": "4.7.2",
                    "version_file": None,
                    "extensions": extensions,
                }
            ),
            encoding="utf-8",
        )
        runtime(request)
        return output

    def test_packages_companions_in_the_selected_abi(self):
        for architecture, abi, machine in (
            ("arm64", "arm64-v8a", 183),
            ("x86_64", "x86_64", 62),
        ):
            with self.subTest(abi=abi):
                companion = shared_library(machine, b"support")
                (self.root / "built_support.so").write_bytes(companion)
                binding = self.binding(
                    "demo", machine, {"built_support.so": "libsupport.so"}
                )
                with ZipFile(
                    self.stage([binding], architecture, abi, machine)
                ) as archive:
                    self.assertEqual(
                        set(archive.namelist()),
                        {
                            "AndroidManifest.xml",
                            "classes.jar",
                            f"jni/{abi}/libgodot_android.so",
                            f"jni/{abi}/libdemo.so",
                            f"jni/{abi}/libsupport.so",
                        },
                    )
                    self.assertEqual(archive.read(f"jni/{abi}/libsupport.so"), companion)

    def test_preserves_an_extension_without_companions(self):
        binding = self.binding("demo", 183, {})
        with ZipFile(self.stage([binding])) as archive:
            self.assertEqual(
                archive.read("jni/arm64-v8a/libdemo.so"), shared_library(183)
            )

    def test_checks_engine_and_extension_abi(self):
        with self.assertRaisesRegex(
            ValueError, "libgodot_android.so: expected a shared ELF arm64 library"
        ):
            self.stage([], machine=62)
        with self.assertRaisesRegex(
            ValueError, "demo.so: expected a shared ELF arm64 library"
        ):
            self.stage([self.binding("demo", 62, {})])

    def test_rejects_non_jni_companion_destinations(self):
        for destination in (
            "support.txt",
            "support.so",
            "nested/libsupport.so",
            "libdemo.so\0extra.so",
        ):
            with self.subTest(destination=destination):
                (self.root / "built_support.so").write_bytes(shared_library(183))
                binding = self.binding("demo", 183, {"built_support.so": destination})
                with self.assertRaisesRegex(
                    ValueError, r"res://demo\.gdextension: .*lib\*\.so"
                ):
                    self.stage([binding])

    def test_rejects_invalid_or_wrong_abi_companions(self):
        for companion, message in (
            (b"not an ELF", "invalid ELF header"),
            (shared_library(183)[:20], "truncated ELF header"),
            (shared_library(183)[:63], "truncated ELF header"),
            (shared_library(62), "expected a shared ELF arm64 library"),
        ):
            with self.subTest(message=message):
                (self.root / "built_support.so").write_bytes(companion)
                binding = self.binding("demo", 183, {"built_support.so": "libsupport.so"})
                with self.assertRaisesRegex(ValueError, f"built_support.so.*{message}"):
                    self.stage([binding])

    def test_rejects_jni_collisions_with_engine_extension_or_another_companion(self):
        for destination in (
            "libgodot_android.so",
            "libdemo.so",
            "libother.so",
            "libsupport.so",
        ):
            with self.subTest(destination=destination):
                for file in ("built_support.so", "other_support.so"):
                    (self.root / file).write_bytes(shared_library(183))
                demo = self.binding("demo", 183, {"built_support.so": destination})
                other = self.binding("other", 183, {"other_support.so": "libsupport.so"})
                with self.assertRaisesRegex(
                    ValueError, f"ambiguous JNI destination: jni/arm64-v8a/{destination}"
                ):
                    self.stage([demo, other])


if __name__ == "__main__":
    unittest.main()
