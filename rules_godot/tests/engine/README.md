# Engine source bundle regression

The Android archive targets repackage the pinned Godot sources as POSIX ZIP
and compressed TAR. Both declare the archive as their source and invoke the
pinned Gradle wrapper through the public engine rule.

```sh
bazel build //tests/engine:android_zip //tests/engine:android_tar \
  --platforms=//examples/engine/ports:android_arm64 --spawn_strategy=local \
  --action_env=ANDROID_HOME --action_env=JAVA_HOME --action_env=GRADLE_USER_HOME \
  --output_groups=+engine_version
unzip -l bazel-bin/tests/engine/android_zip/godot.aar
unzip -l bazel-bin/tests/engine/android_tar/godot.aar

bazel build //tests/engine:invalid_archive \
  --platforms=//examples/engine/ports:android_arm64 --spawn_strategy=local
```

With JDK 17, SDK 36, NDK 29.0.14206865 and Gradle 8.11.1 on macOS, both
archive builds completed the Gradle action and produced an AAR containing a
Java archive, a manifest and the arm64-v8a JNI slice. The native engine was an
AArch64 ELF in both builds, and each version output reported Godot 4.7.2.
The invalid archive failed before SCons with `invalid source ZIP path:
'../escaped'`.

## Incremental object reuse

In a disposable ruleset checkout on macOS, run

```sh
bazel build --extra_toolchains=//toolchains:incremental --subcommands //tests/engine/incremental:editor
bazel-bin/tests/engine/incremental/editor
```

The fixture links two objects through a static library and prints `42`.
Change `tests/engine/incremental/src/shader.txt` to `43`, then repeat both
commands. The executable should print `43`. Only `value.o` should have a
`GodotEngineCompile` subcommand. It reads a generated header, an absolute
include relocated from the generator's sandbox and a macro include.
The `main.o` action stays cached. Restore `shader.txt` afterwards.

Next change only the return expression in `src/value.cpp` under that fixture.
The scan should run and reuse the SCons plan. Expect a single compile, the
`libprobe.a` archive and the link. Add a comment to `src/offset.h` instead
and check that the compile runs while an identical object keeps both
archive and link cached. Changing the include itself should rerun
`GodotEnginePrepare`. Restore the fixture after each check.

## Linux toolchain and remote cache

`//tests/engine/linux:toolchain` declares two unrelated tool names, target
flags, and a sysroot with a probe header. The C and C++ source files fail
compilation if they receive the wrong driver. The selected tools check the
sysroot, and the engine action links a runnable x86-64 ELF.

For each invocation, use a fresh output base and the same configured remote
worker. Use a worker image or SDK digest as `SDK_ID` and an already
configured NativeLink endpoint as `RBE`.

```sh
bazel --output_base="$OUT" build //tests/engine/linux:engine //examples/engine:probe_pack \
  --platforms=//tests/engine/linux:linux \
  --extra_execution_platforms=//tests/engine/linux:worker \
  --extra_toolchains=//tests/engine/linux:toolchain \
  --remote_executor="$RBE" --remote_cache="$RBE" --spawn_strategy=remote \
  --noremote_local_fallback --remote_download_outputs=all \
  --execution_log_json_file="$OUT.json" --action_env=RULES_GODOT_SDK_ID="$SDK_ID"
```

With a fresh local Linux amd64 NativeLink 1.9.0 worker in the pinned image
declared by the fixture, the baseline Engine and Pack actions executed
remotely. Both hit the remote cache in a fresh output base on the repeat.
Changing only the supplied SDK identity caused the Engine action to execute
again. The Pack action retained its remote hit and identical SHA-256. The
resulting x86-64 ELF also exited successfully in the Linux container.
`RULES_GODOT_SDK_ID=mutable-latest` failed analysis with the immutable-identity
diagnostic. With no identity, `aquery` reports `no-remote: 1` for the Engine action. This fixture uses a minimal SCons source bundle and measures
the compiler plumbing and cache partition, including an identity-only
mutation on the same worker image.

Separately, two fresh NativeLink 1.9.0 workers provisioned on macOS/arm64
independently ran the actual Godot Web and Android Source Engine actions
with local fallback disabled. The Web worker used Emscripten 4.0.20 and
produced the dynamic-linking loader and WASM artifacts. The Android worker
used SDK 36, NDK 29.0.14206865, JDK 17 and a preprovisioned Gradle cache.
Both Execution Logs show `GodotEngineBuild` on the remote runner with
`cacheHit=false`. The two workers used independent caches and SDK identities.

## SCons boolean aliases and Web outputs

With the Emscripten environment described in the
[source templates](../../examples/engine/ports/README.md), build both aliases:

```sh
bazel build //tests/engine:web_dlink_alias //tests/engine:web_plain_alias \
  --platforms=//examples/engine/ports:web --spawn_strategy=local \
  --action_env=PATH --action_env=EM_CONFIG \
  --action_env=EMSDK_NODE --action_env=EMSDK_PYTHON
```

Both targets use `threads = "NONE"`. The first uses `dlink_enabled = "ALL"`
and emits the main and side WASM. The other uses `dlink_enabled = "NONE"`
and emits only the main WASM. The observed outputs were verified as actual
WASM binaries after the Godot source builds.

## Linux LLVM detection

Repeat the Linux command above with `//tests/engine/linux:llvm_detector`
as the target. Its SCons fixture invokes the compiler-selection phase of the
unchanged Linux platform detector from the pinned Godot sources. It then
compiles and links the probe with the selected Bazel wrappers and their
declared sysroot. Before the fix the detector replaced the wrappers with
bare `clang` and `clang++`. With the fix, the worker compiled both translation
units and the resulting x86-64 ELF exited successfully.

## Keep import profiles out of the editor Exec configuration

Query the direct import and two Packs using the same project graph:

```sh
bazel aquery --include_artifacts=false \
  'mnemonic("GodotEngineBuild|GodotImport", deps(set(//examples/engine:imported_revision //examples/engine:import_pack //examples/engine:tagged_import_pack)))'
bazel build //examples/engine:imported_revision //examples/engine:import_pack \
  //examples/engine:tagged_import_pack //examples/editor:hook_pack \
  --output_groups=+inventory --spawn_strategy=local
```

The graph has one Custom Editor build and two import actions. The direct
import and the portable Pack share an import, while the tagged Pack has
its own configured import. Before the fix, just the direct import and
portable Pack used two Custom Editor builds and two imports.

The following targets exercise a nonportable import pinned behind a
portable project closure. Both fail analysis and name the imported target
and the two profile labels.

```sh
bazel build //examples/editor:portable_pack_rejects_tagged_import
bazel build //examples/editor:portable_export_rejects_tagged_import
```
