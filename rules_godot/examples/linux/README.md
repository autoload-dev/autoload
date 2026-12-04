# Linux stock distributions

Use Python 3.11+ to extract the x86_64 and arm64 executables from the official Godot 4.7.2 stock export templates archive. The preparation script verifies the archive digest and stages the Linux template under the ignored `inputs/` directory. [Godot 4.7.2 release](https://github.com/godotengine/godot-builds/releases/tag/4.7.2-stable).

```sh
python3 examples/linux/prepare.py /path/to/Godot_v4.7.2-stable_export_templates.tpz
bazel --ignore_all_rc_files test \
  --platforms=//examples/linux:linux_x86_64 \
  --remote_executor= --remote_cache= --noremote_local_fallback \
  --nocache_test_results --test_output=all //examples/linux:startup_test
```

Run the test on a Linux x86_64 execution platform with the stock template's runtime libraries, including Fontconfig. The test target requires a matching execution platform. It runs the packaged product headlessly with the real `--check-dlc` game argument. Its fresh marker verifies the base greeting, a successful DLC mount, retained base resources, class registration and the DLC class's return value.

## Observed result

Bazel 9.3.3 built the base pack and qualified the DLC, archived the Linux product, and passed the startup test from its unpacked TAR.GZ in a local Ubuntu 24.04 x86_64 container. Remote execution and remote caching were disabled. The executable printed the official `4.7.2.stable.official.ed1daf0bf` version, and the fresh marker contained the expected greeting, retained resource, registered class and mounted DLC value.

## Archive and ABI checks

~~~sh
bazel build //examples/linux:game --platforms=//examples/linux:linux_x86_64 --output_groups=distribution
bazel run //examples/linux:game --platforms=//examples/linux:linux_x86_64 -- --headless
bazel build //examples/linux:arm64_game --platforms=//examples/linux:linux_arm64
~~~

Both architectures built with the corresponding pinned ELF. The arm64 target
under the x86_64 configuration failed in the archive action with
`expected ELF x86_64, found arm64`. The same check runs on a cross-build host.

~~~sh
bazel test //tests/distribution:mode_test //tests/distribution:pck_test \
  --platforms=//examples/linux:linux_x86_64 --keep_going --test_output=errors
~~~

These intentional failures preserve the original staging files. The first
archive drops the executable bit and the second swaps the PCK. The product
test rejects each archive before starting the game. The positive fixture
extracts under an installation path containing a space and starts from a
different directory without the product runfiles.

## Separate debug symbols

Set `split_debug_symbols = True` on your `godot_linux_distribution`. The
selected C++ toolchain must supply a GNU or LLVM `objcopy` that runs on
the execution platform and supports the target ELF. For a source engine,
set `build_options = {"debug_symbols": "yes"}` on its `godot_engine`.
Alternatively, give `godot_prebuilt_engine` a template ELF with embedded
DWARF. Build native libraries with embedded DWARF, for example with
`copts = ["-g"]` and `--strip=never` for C++. Use regular in-ELF DWARF
without split DWARF (`.dwo` files).

```sh
bazel build //path/to:linux \
  --platforms=//examples/linux:linux_x86_64 --strip=never \
  --output_groups=distribution,debug_symbols
```

Publish `linux-x86_64.tar.gz` as the release and keep
`linux-x86_64.debug-symbols.tar.gz` with that exact release. To fetch only
the companion archive, use `--output_groups=debug_symbols` with the same
build flags. A release pipeline can also use a `filegroup` with
`srcs = [":linux"]` and `output_group = "debug_symbols"`.

The split includes the engine, GDExtensions and other linked ELF files
installed alongside them. The symbols archive has a `manifest.json`
listing each ELF's release path, SHA-256 of the shipped ELF and debug
file path. A null debug path means the input lacked embedded DWARF. For
example, a stock template can ship unchanged with symbols for the
extensions. Requesting the companion archive fails with the affected paths
if every ELF lacks DWARF.

```sh
mkdir -p release symbols
tar -xzf linux-x86_64.tar.gz -C release
tar -xzf linux-x86_64.debug-symbols.tar.gz -C symbols
cp -R symbols/files/. release/
gdb release/game
```

GDB locates each `.debug` file via the corresponding ELF's
`.gnu_debuglink` and checks its CRC. For an address from a crash report,
use `addr2line -f -C -e symbols/files/.debug/game.debug 0xADDRESS` with
the ELF virtual address. For a PIE or shared library, use the address
after subtracting that module's load bias. Look up the debug file for the
crashing module in the manifest.

The tiny `//tests/distribution/symbols:release` target can be built with
the same output groups on Linux without building Godot. It packages a
native fixture executable and a shared library. After extracting the
two archives, get the address of `probe_entry` from the shipped library:

```sh
address=$(nm -D release/native/libprobe.so | awk '$3 == "probe_entry" {print $1}')
addr2line -f -e symbols/files/native/.debug/libprobe.so.debug "0x$address"
```
