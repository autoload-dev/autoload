# Acceptance results

Tested on 2026-12-02 with Bazel 9.3.3 and Godot 4.7.2. The public design,
its independent study fixtures and public upstream releases supplied the
contracts and test inputs. The examples below exercise the rules from BUILD
files. Product checks read actual packaged files or launch the product.

## Fast tests

From the ruleset workspace (`rules_godot/` in Autoload), run:

~~~sh
bazel test //tests:fast
~~~

The suite checks the public API, pack data, descriptor and platform staging
logic, driver requests, and editor and engine helpers. Its editor-launcher
test starts a stand-in executable. The suite needs no Godot binary or SDK.
Run `bazel test //tools/tests:gdscript_validation_test` separately to check
GDScript validation with the pinned stock editor.

## Follow-up review of 8af01fd

| Finding | Fix | Observed result and reproduction |
| --- | --- | --- |
| B1 · Prepared imports in exports | `c930196` | On macOS, the export hook read 42 from the prepared resource by path. The archived game loaded 42 by UID without loading the import-only dylib. Removing the import failed the product expectation. The hook uses the logical path because Godot can discard the raw source's UID from its temporary editor cache. [Export product](../examples/editor/prepared_export/README.md) |
| B2 · Native descriptor syntax | `0529546` | The parser selected the expected library from the godot-cpp descriptor with multiline dependencies. Godot 4.7.2 loaded an extension with an unquoted minimum of 4.1 and rejected a minimum of 4.8. [Descriptor tests](../tests/native_symbols/README.md) |
| B3 · Import texture format | `394a0de` | Both macOS products loaded an eight-pixel texture. The sidecars distinguished the portable and S3TC imports. A VRAM import producing S3TC failed with both an empty profile and an ETC2-only profile on this host. [Stock texture products](../examples/editor/texture_profile/README.md) |
| B4 · Sandbox location for TreeArtifacts | `8f28773` | With a separate `--sandbox_base`, `//examples/editor/sidecar:full_test` and the prepared-export product passed. The external Bzlmod consumer verified six resources, its generated tree and both palette owners. The pack unit test rejected a foreign file with the same digest and a producer symlink behind the sandbox link. [Consumer](../examples/consumer/README.md) · [Unit test](../tests/pack/test_pack.py) |
| B5 · Custom editor reuse | `194b4f0` | Before the fix, direct and portable imports produced two editor builds and two import actions. With the fix, a direct import and two packs (portable and tagged) built one editor and two imports. Both the portable pack and export rejected an incompatible pin during analysis. [Action query and targets](../tests/engine/README.md#keep-import-profiles-out-of-the-editor-exec-configuration) |
| B6 · Native feature selectors | `0529546`, `4a8746f` | The macOS editor loaded the selected dylib and rejected a missing entry symbol. Both iOS Simulator products reported the static extension, bundle resource and privacy manifest. The installed Android arm64 split product reported the extension and SDK callback. Android x86_64 was checked by extraction. PPC64 and RISC-V have selector tests only. [Selectors](../tests/native_symbols/README.md) · [Platform checks](../examples/platforms/README.md) |
| B7 · Writable engine source tree | `86f70b2` | The macOS engine fixture reproduced the original permission failure, then ran SCons successfully on the private copy of a read-only TreeArtifact. A fresh local build preserved the original SCsub bytes and produced an executable reporting the fixture version. [Source-tree fixture](../tests/engine/tree/BUILD.bazel) |
| B8 · Linux LLVM selection | `cf445e6` | On a Linux NativeLink worker the pinned upstream Godot detector kept both Bazel compiler wrappers. C and C++ compilation exercised the declared flags and sysroot, and the linked x86-64 ELF exited successfully. This probe exercises the compiler-selection phase of Godot and builds a small program. [Detector fixture](../tests/engine/README.md#linux-llvm-detection) |
| B9 · Web SCons booleans | `99bd99f` | Two full Godot Web source builds with `threads=NONE` produced valid main WASMs. Only `dlink_enabled=ALL` produced a side WASM. The other build used `dlink_enabled=NONE`. [Source-build targets](../tests/engine/README.md#scons-boolean-aliases-and-web-outputs) |

After integrating the nine fixes, all eight targets below passed with cached
test results disabled. Godot import, pack and export actions used the
Darwin sandbox. Apple signing used its local strategy.

~~~sh
bazel test --nocache_test_results --sandbox_base=/tmp/rules-godot-review-sandbox \
  --strategy=GodotImport=darwin-sandbox --strategy=GodotPack=darwin-sandbox \
  --strategy=GodotExportPack=darwin-sandbox \
  //tools/tests:editor_unit_test //tests/pack:pack_test //tests/api:contract_test \
  //tests/native_symbols:descriptor_test //examples/editor/sidecar:full_test \
  //examples/editor/prepared_export:prepared_test \
  //examples/editor/texture_profile:portable_test //examples/editor/texture_profile:s3tc_test
~~~

## Riftfall Web exception-tag regression

The Web distribution action accepted Riftfall's `SIDE_MODULE=2` Rust binding.
Relinking the same Rust archive with `SIDE_MODULE=1` introduced an import
of `env.__cpp_exception`. The action then rejected `libriftfall_binding.wasm`
against the same stock template. The accepted distribution started Riftfall's
seed-42, 20-unit match in Chrome with zero console errors and warnings.

A separate public-target test supplied the tag from a custom JavaScript
loader. Chrome loaded the same tag-importing extension that the stock template
had rejected, then mounted the DLC. [Reproduce the Web builds](../examples/platforms/README.md#webassembly-exception-tags)

## Platform qualification at c01f427

| Product | Build and observation |
| --- | --- |
| iOS static GDExtension | The adapter and an independent direct native application both launched on the iOS 27.2 arm64 Simulator. Godot loaded the static extension. Its transitive `Probe.bundle/marker.txt` reached the running app. The IPA and installed app contained the same parsed `PrivacyInfo.xcprivacy`. A third simulator application linked a source-built engine and loaded the extension and bundle resource. [Apple BUILD](../examples/platforms/ios/BUILD.bazel) |
| Android installed splits | Native APK and AAB targets built for arm64-v8a and x86_64. Bundletool extracted both sets. Four arm64 split APKs were installed and started on Android API 37. The installed game loaded the extension and resolved the AppAuth receiver. The fixture checks the PCK digest, manifest and JNI libraries. [Android BUILD](../examples/platforms/android/BUILD.bazel) · [Split installer](../examples/platforms/android/check.py) |
| Web side module and DLC | Chromium fetched the served distribution and a separate DLC URL. Godot loaded the native WASM side module, mounted the DLC and reported `{"dlc":true,"extension":true,"os":"Web"}`. This also passed using a source-built dlink engine and a separately compiled side module. A missing binding failed at analysis. [Web product check](../examples/platforms/web/check.py) |
| Incremental source engine on RBE | NativeLink ran the baseline engine and pack actions on macOS arm64 with Xcode 27B52. Both were remote cache hits in a fresh output base. Changing only the module revision rebuilt the engine on the worker, with the pack still a remote cache hit. The actual engine digest changed and the product reported revision 2. The old expectation for revision 1 failed. [Builds, digests and reproduction](../examples/engine/README.md#reproduce-incremental-rbe) |

The unsigned iOS device link used the same host and runtime. It retained the
extension entry point in a Mach-O arm64 executable with build platform iOS.
The device archives and simulator archives also carried their respective
build platform IDs. [Device link and inspection](../examples/platforms/README.md)

The two prebuilt-engine IPAs, APK, AAB and Web distribution contained the
same base PCK, SHA-256
`c4ff90ebdff690129f37ab95ea0acdde6498e5d19836df253b050dfe859a3bf1`.
The native rules own packaging and SDK dependencies. The repository examples
check the iOS URL scheme in the shipped plist and the Android intent on the
installed product. The separate AppAuth study fixtures exercised the callback
through to the Godot scene on both platforms and reported `identity=local-player`.
The Android fixture with the wrong scheme reported `missing_callback`.
[Platform setup and commands](../examples/platforms/README.md)

## Review acceptance after c01f427

| Finding | Public entry point and observed result |
| --- | --- |
| A01 | `//examples/linux:startup_test` started the extracted TAR.GZ from a separate working directory. Keeping the original stage tree intact, `//tests/distribution:mode_test` and `:pck_test` failed before launch for a lost mode and a substituted PCK. [Linux archive](../examples/linux/README.md) |
| A02 | `//examples/engine/product:probe_test` ran module revisions 1 and 2 from signed native macOS ZIPs. Their PCKs matched. The archive contained one native `main`; the wrong explicit pack failed before launch. The iOS direct and adapter applications passed again on the simulator. [Custom macOS product](../examples/engine/README.md) |
| A03 | Both public Apple helpers built from a separate module. The stock universal ZIP passed strict code-signature verification, retained both engine UUIDs and registered the expected bundle ID with Launch Services. The launched game wrote a fresh marker. Selecting arm64 against a universal payload failed the packaging action. [Stock macOS product](../examples/stock/README.md) |
| A04 | An ELF extension called a second library via `$ORIGIN`. Its native value reached the scene. Removing the library let the scene start but failed the product check. [Companion fixture](../examples/linux/selector/README.md) |
| A05 | Generic and profile-specific distributions on Linux and Web loaded different native binaries. The wrong binary at the correct destination failed its marker check on both platforms. [Linux](../examples/linux/selector/README.md) · [Chromium](../examples/platforms/web/selector/README.md) |
| A06 | A versioned SVG import option changed the same UID's runtime texture width from 8 to 4 pixels. Each inventory contained one processed sidecar. A genuinely independent owner still failed. [Import fixture](../examples/editor/sidecar/README.md) |
| A07 | The actual Godot editor and pack inventory agreed on the class cache of a multi-level script hierarchy. Both quoted `extends` forms contributed static edges. A missing base failed the pack build. [Inheritance fixture](../examples/editor/inheritance/README.md) |
| A08 | The pinned ELF templates built on each matching architecture. The x86_64 build with an arm64 executable failed in `GodotLinuxArchive` and named both ABIs. [ABI checks](../examples/linux/README.md) |
| A09 | Android source ZIP and TAR built through Gradle and produced arm64-v8a AARs. An invalid archive path failed before SCons. [Archive checks](../tests/engine/README.md) |
| A10 | Canonical SQL export, Bazel API test, configured return roles and public support labels agreed. The independent module started the Linux archive using explicit `pack` and a shared binding with `companions`. Selecting a different pack failed analysis. [API release check](../tests/api/README.md) |
| N01 | Four public adapter fixtures exercised a suite setup error, a case failure, all cases skipped and a successful report. Only success passed. All four original XML reports were preserved. [JUnit targets](../examples/editor/junit/BUILD.bazel) |
| N02 | The application qualified its own jointly mountable pair, resolved both new UIDs and both classes in both mount orders, and rejected the conflicting pair before the first mount. All three downloads could be distributed as alternatives. [DLC qualification](../examples/stock/coexistence/README.md) |
| N03 | A Linux NativeLink worker compiled with two separately named compiler wrappers and a declared sysroot. The unchanged repeat hit both remote caches. Changing the SDK identity reran the engine action and retained the PCK hit. Separate fresh NativeLink workers built the actual Android and Web engines. [Execution setup and scope](../tests/engine/README.md) |

The macOS and Linux x86_64 products were launched on their target platforms.
The arm64 Linux release and the x86_64 slice of the universal macOS release
were packaged and inspected. Linux's RBE toolchain test used a small SCons
fixture. The SDK-identity comparison varied the declared digest on one
worker image. The Android RBE worker used a seeded Gradle dependency cache.

The final integration reran the Android APK/AAB build, split inspection and
installed arm64 startup. The Web product loaded its side module and mounted
the separate DLC over HTTP in Chromium. With the capability-negotiating
driver, fresh NativeLink workers also reproduced all three Linux cache
observations and both cold Android and Web engine builds. The Linux worker
ran the new ELF. The Android AAR contained the arm64 ELF, and the Web
outputs included the main and side WASM modules.

## Local builds and tests

The following invocation ran all 22 test bodies on macOS arm64 with fresh
test results. All passed.

~~~sh
bazel test --nocache_test_results \
  //tests/api:contract_test //tests/pack:pack_test //tools/tests:editor_unit_test \
  //examples/stock:startup_test //examples/stock:dlc_test \
  //examples/stock/features:feature_test //examples/model:mesh_test \
  //examples/editor:gdunit_test //examples/editor:gut_test \
  //examples/editor:import_product_test //examples/editor:import_tagged_product_test \
  //examples/editor:hook_product_test //examples/editor:hook_bytecode_product_test \
  //examples/desktop_extension:product_test //tests/distribution:dotted_test \
  //examples/editor/sidecar:full_test //examples/editor/sidecar:reduced_test \
  //examples/editor/inheritance:class_cache_test //examples/editor/junit:success_test \
  //examples/stock/coexistence:ordered_test //examples/stock/coexistence:reverse_test \
  //examples/stock/coexistence:conflict_test
~~~

| Additional check | Observation |
| --- | --- |
| Stock desktop and DLC | The packaged macOS application launched its main scene. The Linux x86_64 product ran headlessly in local Ubuntu 24.04 with remote execution and caching disabled. The game checked the base, mounted the download, resolved its UID and global class, and retained an already loaded base resource. [Linux build](../examples/linux/README.md) |
| Resource graph | An independent Bzlmod consumer built a real generated asset tree, checked a remap across package boundaries and verified both owners in a diamond. Tree manifest, hash, UID, class, collision and archive validation have focused regression tests. [Consumer build](../examples/consumer/README.md) · [Pack tests](../tests/pack/README.md) |
| Editor, plugins and tests | GUI startup and `--game` used the same project view. Copy-back preflight rejected concurrent source edits and preserved the generated UID. GdUnit4 and GUT ran real suites, including deliberate failures. Imported resources and text/bytecode exports with an export hook ran in the packaged game. The feature fixture checked two positive `OS.has_feature()` values and one absent feature. [Editor contract](editor.md) · [Copy-back check](../tests/ownership/README.md) |
| Source editor and templates | A plugin called a class compiled into a custom editor. The packaged game opened the imported resource and reported `editor_revision=1`. Source-built Web and iOS products ran. An arm64 Android AAR built from source contained the expected Godot Java class and ELF JNI libraries. The installed split check used the prebuilt AAR. [Source editor](../examples/engine/README.md) · [Source ports](../examples/engine/ports/README.md) |
| Replaceable driver and native bindings | A second driver produced a stock PCK with its own writer and validated requests for all six operations. It delegated the other implementations to the shipped executable. A real shared GDExtension ran in the editor and desktop product. Wrong native symbols failed validation. Binary checks cover ELF, Mach-O slices and PE exports. [Driver conformance](driver.md) · [Binary checks](../tests/native_symbols/README.md) |

A missing greeting caused the startup expectation to fail. The geometry
regression goes further. Both versions have valid PCKs, two scenes pointing
to one mesh, and a fresh startup marker. The normal mesh had 24 vertices in
each scene. Replacing it with an empty ArrayMesh failed the product check
with `left_vertices: expected 24, observed 0`. Importing without the required
plugin, conflicting import profiles and an unbound Web descriptor also
failed at their respective boundaries. [Mesh regression](../examples/model/README.md)

## API, graph and reproducibility

Compared the SQL contract directly with the checked-in snapshot, including
module, result role, attribute type and default, and provider field order.
All **21 public entries, 91 Godot-specific attributes, ten Godot providers
and four support labels** matched the revised API. This supersedes the
89-attribute snapshot from c01f427. Removing a public provider field
and changing an attribute default each failed the ordinary contract test.
[Reproduce the export and mutations](../tests/api/README.md)

The Bazel test compares the snapshot to the implemented module
exports and provider fields using `starlark_doc_extract`. It reads the Android
definitions directly because their upstream Starlark dependency is private.
Macro arguments have no Starlark attribute type. Their expanded targets are
exercised by the builds above. [Public API](api.md) · [Executable comparison](../tests/api/compare.py)

~~~sh
bazel cquery 'filter("^//examples/stock:base$", deps(//examples/stock:desktop)) + //examples/stock:base'
bazel aquery 'mnemonic("GodotPack", deps(//examples/stock:desktop))'
bazel query 'somepath(//examples/platforms/android:play, //examples/platforms:base)'
~~~

The direct stock base and the macOS application's transitioned base resolved
to two configurations. In this run their configuration IDs were `a347121`
and `2c07dd3`. The app action graph contained one base pack action and one
DLC pack action, both in the native Apple configuration. The Android AAB graph reached the base through its native
base module and the Godot assets target. Content uses ordinary configured
edges. A platform-sensitive `select()` can change a pack's inputs.

Two local cold builds used distinct fresh output bases, batch mode and empty
`--disk_cache`, `--remote_cache` and `--remote_executor`. Execution logs
recorded execution for the four pack actions in both builds. The PCKs and
inventories were byte-identical across those runs.

~~~sh
for pass in 1 2; do
  work=$(mktemp -d)
  bazel --ignore_all_rc_files --batch --output_base="$work/base" build \
    //examples/stock:base //examples/stock:winter //examples/stock:winter_release \
    //examples/editor:hook_pack --output_groups=+inventory --lockfile_mode=error \
    --disk_cache= --remote_cache= --remote_executor= \
    --execution_log_json_file="$work/actions.json" --symlink_prefix="$work/out-"
  shasum -a 256 "$work"/out-bin/examples/{stock,editor}/*.{pck,inventory.json}
done
~~~

| Target | PCK SHA-256 |
| --- | --- |
| `//examples/stock:base` | `4d5ce8aa5a6f637a834e1796cd545aeec30e76d31206928fce1d67147864ab9d` |
| `//examples/stock:winter` and `:winter_release` | `b5732e371f5246a68f380aab6aa6f47868d24ea80f01e5a8f9f3aebd969143b2` |
| `//examples/editor:hook_pack` | `1a0f4086790364b81a2c20197c932e4b92e170ae2a4ed0a1372b8793fb018b5f` |

The DLC targets exercise both public forms of `against`. The table measures
these fixtures on this host. The remote cache result above measures a
different property for the specific source-engine graph.

## Evidence boundaries

- Mobile runtime coverage includes the iOS Simulator and an Android arm64
  emulator. The Android x86_64 split payloads were inspected. Physical device
  installation, store signing and distribution were outside these runs.
- The desktop and editor launchers use POSIX shell. Windows PE
  export checks cover binary structure. A native Windows launcher/runtime
  run and threaded browser deployment were outside the test matrix.
- A source engine builds in one Bazel SCons action per configured variant.
  NativeLink reuse was measured at the pack/engine boundary. Per-translation-unit
  reuse within SCons and cold reproducibility of the engine were unmeasured.
- The inventory covers known static references and declared requirements.
  Computed loads and dependencies inside opaque binary assets need a
  representative scene and product expectation.
