# Custom engine and native bindings

`//examples/engine:probe_template` compiles the pinned Godot 4.7.2 sources with
a small C++ module on macOS or Linux for arm64 or x86-64. The product tests start
the packaged game and check the value returned by the module through ClassDB.
The project declares the required class as a capability. The editor and
template both compile the module that provides it.

```sh
bazel build //examples/engine:probe_template --output_groups=+engine_version
```

## Linux distribution

On Linux x86-64 or arm64, install a C++ compiler, `pkg-config` and the
fontconfig runtime (`libfontconfig1` on Ubuntu). The headless editor needs
fontconfig for import. Run the command for your host to test both products with the
[incremental toolchain](../../README.md#incremental-engine-builds).

```sh
# Linux x86-64
bazel test --extra_toolchains=//toolchains:incremental --test_output=errors \
  //examples/engine/product:linux_probe_x86_64_test \
  //examples/engine/product:linux_import_x86_64_test

# Linux arm64
bazel test --extra_toolchains=//toolchains:incremental --test_output=errors \
  //examples/engine/product:linux_probe_aarch64_test \
  //examples/engine/product:linux_import_aarch64_test
```

Each test verifies the PCK in its distribution archive and starts the game
headless. The first expects `revision` 1 from the runtime. The second expects
`editor_revision` 1 from the [imported resource](#use-a-source-editor-for-import).

## Native macOS application

`probe_template` exports the objects and static libraries used by its normal
SCons macOS executable link. The closure includes exactly one native
`main` and the selected SDK linker flags. `godot_apple_link` forwards those
inputs in the Apple split. `macos_application` supplies the product's
minimum OS version, Bundle ID, pack resource and signing. The product test
opens the native ZIP, checks the shipped PCK against the declared pack's
inventory and runs the native executable.

```sh
bazel test --macos_cpus=arm64 --test_output=all //examples/engine/product:probe_test
bazel test --macos_cpus=arm64 --test_output=errors //examples/engine/product:swapped_pack_test
```

The first test expects the module's `revision` marker. The second deliberately
passes a different pack and fails the digest check before launching the app.
To reproduce the module-change check in a disposable copy, change the module
return value and the expectation in `product/expected.json` from 1 to 2,
then rerun `probe_test`.

The local arm64 builds produced the fresh markers `{"revision": 1}` and
`{"revision": 2}` from the signed application ZIPs. The Mach-O SHA-256
prefixes were `490b81069e5c` and `2a4bcd3c3dcf`. Both installed PCKs had SHA-256
`37879f5b1430b6ae1994ce84f7fb520225ceeb99cad07ef42d586d20d0bb4802`.
The swapped-pack probe stopped with `archive PCK differs from selected pack`.

## Source packages and platform products

A source bundle is a filegroup under a single `SConstruct` root, a TreeArtifact,
or a tar or zip archive with a single source root. An entry in `modules` provides
one such bundle with `SCsub` and `config.py` at its root. Filegroups preserve the
module root basename. An archive with a top-level module directory uses that
directory name. A flat module archive uses its Bazel target name.

A source build runs pinned SCons once per configured variant in a private
writable directory. `build_profile` goes to SCons as `build_profile=...`.
`build_options` accepts SCons options that do not override the selected variant,
platform, ABI, SDK or input and output paths. A source build derives its version
from `version.py` during execution and exposes it in the `engine_version` output
group. The provider's analysis-time `version` is unset for source builds.
`editor_api` contains the actual executable version and SHA-256 of canonical
extension API JSON. Generating it also checks any declared `class:` capabilities.

Desktop products expose the runtime executable or runnable editor and its
runfiles. Apple source templates expose a static archive and its C++ linking
context. The Apple application target owns SDK framework and resource
dependencies. Android source templates use upstream Gradle packaging to produce
a variant-specific AAR. Web templates expose corresponding JavaScript, WASM and
audio worklet files, plus the Godot side WASM for `dlink_enabled=yes`.

The configured C++ toolchain contributes its declared files. Apple source
engines use Bazel's Xcode and platform SDK selection. They can run remotely
when the selected Xcode is advertised for remote execution and SCons uses
the selected SDK and tools. Configure the execution platforms for that
Xcode and SDK as for other Bazel Apple actions. The executor resolves the
selected versions to its local `DEVELOPER_DIR` and `SDKROOT`.

For other SDKs or custom Apple SDK and tool paths, scope the eligible execution
platform using immutable `exec_properties` and pass
`--action_env=RULES_GODOT_SDK_ID="$WORKER_SDK_ID"` with the `sha256:` identity of
the worker image or SDK manifest. The identity becomes part of the engine
action's inputs. Without it, those builds use local execution. Android Gradle
dependencies must be available to the worker.
[Godot source build documentation](https://docs.godotengine.org/en/4.7/engine_details/development/compiling/index.html)

A prebuilt Apple template points at a native CcInfo target, for example
`cc_import` with a static archive. A prebuilt Android template points at a
single AAR. For Web, pass the loader or main WASM as `artifact` and the other
one and worklets in `data`. Label-level platform choices belong on the
configured target or an alias selected by the consumer.

`godot_gdextension` contributes the descriptor at a `res://` path and declares
its required entry symbol. A generated descriptor or descriptor from another
package needs an explicit `path`. `godot_extension_binding` associates it with a
native target in the consumer's ABI. Use a configured alias or select amongst
whole bindings to vary the native label. Apple resource aspects can follow the
binding's native dependency.

## Use a source editor for import

`//examples/engine:probe_editor` builds the same module into a Godot editor.
The import plugin for `//examples/engine:imported_revision` calls
`RulesGodotBuildProbe.revision()` in the headless editor and serializes that
value into a runtime resource. The product test opens the imported resource
from its PCK and checks both the source text and the revision.

```sh
bazel test //examples/engine/product:import_test --spawn_strategy=local --test_output=all
bazel aquery 'mnemonic("GodotImport", deps(//examples/engine/product:import_test))'
```

The import action takes the editor compiled in the import Exec configuration,
its runfiles, the inspected `probe_editor.api.json`, and the inner engine
version output forwarded by the public editor target. Inspection checks
the declared class in the generated Extension API. Import checks the
compiled editor's actual version against both metadata files. The local macOS
arm64 run used Godot `4.7.2.stable.custom_build` and produced the fresh
marker `{"editor_revision": 1, "source": "custom engine module"}`.

The [source port examples](ports/README.md) cover Web dlink, the Android AAR,
and the iOS Simulator archive.

## Reproduce incremental RBE

The following measurement uses the default driver. For per-object execution,
see [incremental engine builds](../../README.md#incremental-engine-builds).

Use a compatible NativeLink macOS/arm64 worker and advertise its Xcode in
Bazel's Xcode configuration. The example execution platform declares Xcode
build `27B52`. Use separate output bases so Bazel must consult the execution
service for any reusable result.

1. Build `//examples/engine:probe_template //examples/engine:probe_pack` with
   `--extra_execution_platforms=//examples/engine:mac_rbe`, remote execution
   and caching configured, `--noremote_local_fallback`, and
   `--execution_log_json_file`. Record the two artifacts' SHA-256 values.
2. Repeat in a fresh output base and check that both `GodotEngineBuild` and
   `GodotPack` are remote cache hits.
3. In a disposable checkout, change `revision()` in the module from 1 to 2
   and repeat. `GodotEngineBuild` must run on the worker, the engine binary
   must change, and `GodotPack` must stay a cache hit with the same bytes.
   Update the expected runtime marker to 2 and run `probe_test` there.
   SCons still rebuilds the configured engine as one Bazel action.

### Measured on 2026-12-02

The macOS arm64 NativeLink 1.9.0 worker used Xcode build `27B52`. Each
build had a fresh Bazel output base and local fallback was disabled.

| Build | `GodotEngineBuild` | `GodotPack` | Engine SHA-256 prefix |
| --- | --- | --- | --- |
| Baseline | Remote execution | Remote execution | `a1f4220eba7a` |
| Unchanged | Remote cache hit | Remote cache hit | `a1f4220eba7a` |
| Module revision 2 | Remote execution | Remote cache hit | `6c734edca9ff` |

The PCK SHA-256 was
`37879f5b1430b6ae1994ce84f7fb520225ceeb99cad07ef42d586d20d0bb4802`
in all three builds. The desktop product test ran on the worker and passed
with revision 1. The changed engine failed the original expectation with
`revision: expected 1, observed 2` and passed against the revised expectation.
This measures reuse of the PCK action and rebuild of the engine action.
Independent cold-build byte reproducibility was outside this measurement.
