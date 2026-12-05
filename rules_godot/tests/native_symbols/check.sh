#!/usr/bin/env bash
set -euo pipefail

# Pass the bin directory of an LLVM toolchain that provides clang and LLD.
# Use the macOS SDK's native compiler and lipo for the universal dylib.
llvm="${1:?pass the bin directory of an LLVM toolchain}"
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT

xcrun clang -arch arm64 -dynamiclib "$here/native.c" -o "$out/arm64.dylib"
xcrun clang -arch x86_64 -dynamiclib -DSYMBOL=other_entry "$here/native.c" -o "$out/x86_64.dylib"
xcrun lipo -create "$out/arm64.dylib" "$out/x86_64.dylib" -output "$out/universal.dylib"

for arch in aarch64 x86_64 i686 armv7a; do
    "$llvm/clang" --target="$arch-linux-android28" -nostdlib -shared "$here/native.c" -o "$out/$arch.so"
done
for arch in aarch64 x86_64 i686; do
    "$llvm/clang" --target="$arch-pc-windows-msvc" -c "$here/native.c" -o "$out/$arch.obj"
    "$llvm/lld-link" /dll /noentry "$out/$arch.obj" /out:"$out/$arch.dll"
done

PYTHONPATH="$repo/tools" python3 "$here/check.py" "$out"
