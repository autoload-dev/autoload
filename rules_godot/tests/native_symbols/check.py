"""Check the platform validators against the cross-compiled fixture libraries."""

from pathlib import Path
import sys
from autoload_rules_godot_tools.native_symbols import verify_library

p = Path(sys.argv[1])
cases = [
    ("universal.dylib", "macos", "arm64", "probe_entry"),
    ("universal.dylib", "macos", "x86_64", "other_entry"),
    ("aarch64.so", "linux", "arm64", "probe_entry"),
    ("x86_64.so", "linux", "x86_64", "probe_entry"),
    ("i686.so", "android", "x86_32", "probe_entry"),
    ("armv7a.so", "android", "arm32", "probe_entry"),
    ("aarch64.dll", "windows", "arm64", "probe_entry"),
    ("x86_64.dll", "windows", "x86_64", "probe_entry"),
    ("i686.dll", "windows", "x86_32", "probe_entry"),
]
for filename, platform, abi, symbol in cases:
    verify_library(p / filename, platform, abi, symbol)
    try:
        verify_library(p / filename, platform, abi, "missing")
    except ValueError as error:
        assert "missing dynamic entry symbol" in str(error), error
    else:
        raise AssertionError(filename)
for filename, platform, abi in [
    ("arm64.dylib", "macos", "x86_64"),
    ("universal.dylib", "macos", "arm64e"),
    ("aarch64.so", "linux", "x86_64"),
    ("aarch64.dll", "windows", "x86_64"),
]:
    try:
        verify_library(p / filename, platform, abi, "probe_entry")
    except ValueError as error:
        print(error)
    else:
        raise AssertionError(filename)
try:
    verify_library(p / "universal.dylib", "macos", "x86_64", "probe_entry")
except ValueError as error:
    print(error)
else:
    raise AssertionError("incorrect Mach-O slice consulted")
print(
    f"{len(cases)} real compiler-built files or slices, missing exports and wrong ABIs verified"
)
