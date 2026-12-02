# GDExtension binding binary validation

On macOS, pass a Clang/LLD toolchain directory to `check.sh`. The Android NDK LLVM distribution can cross-compile both the ELF and PE probe libraries without linking an SDK runtime. The Xcode compiler independently builds the two different macOS slices. The check verifies that a symbol present on one slice cannot satisfy the binding on another.

```sh
bash tests/native_symbols/check.sh /path/to/ndk/toolchains/llvm/prebuilt/darwin-x86_64/bin
```

The build-time validator reads ELF dynamic symbols, the selected Mach-O slice's exports, and the PE export tables directly. Neither its execution platform nor the user's shell path selects the tool that interprets the target binary.

## Native extension descriptor checks

Run `bazel test //tests/native_symbols:descriptor_test` for the portable
descriptor and feature-selection checks. Godot selects the matching
`[libraries]` entry with the most features. In a tie, declaration order
wins. The checked descriptor can contain multiline Godot Variant values,
such as the dictionaries in godot-cpp's `[dependencies]`, and can spell
`compatibility_minimum = 4.1` without quotes. Package companion libraries
through the corresponding platform SDK's dependency and packaging rules.

The static selectors use known OS, ABI, variant and precision features.
Android includes Godot's Android ABI name, such as `arm64-v8a`. iOS uses
the configured target to determine `simulator`. macOS includes Godot's
`universal` runtime feature even for a thin binary. Additional
`feature:<name>` capabilities describe features of a particular template.

Godot's PPC64 feature is `ppc64` and the SCons RISC-V architecture is
`rv64`. Godot 4.7.2 advertises `riscv` on standard RV64 builds because its
`rv64` runtime branch checks for `__riscv_xlen == 8`. A patched template
that exposes `rv64` can declare `feature:rv64`. The portable test exercises
both selectors. No PPC64 or RISC-V process is required for this test.
