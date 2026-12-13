# Incremental engine build support matrix

**Keep the single-action path for now.** Local macOS arm64, Linux arm64
and Linux x86-64 builds demonstrate per-object reuse. Remote execution and
remote cache reuse remain open. Other operating systems still use `GodotEngineBuild` even with
the incremental toolchain selected.

The [two toolchains](../../rules_godot/toolchains/BUILD.bazel) use the same
driver executable. Making incremental builds the default on macOS and Linux
changes which actions Bazel registers. Retiring `engine-build` also requires
a replacement for every remaining product and supported custom build that
needs that operation.
[Selection](../../rules_godot/godot/private/engine_actions.bzl) depends on the
target platform. An incremental failure does not trigger a retry with `GodotEngineBuild`.

## Reading and updating the matrix

Evidence through 2026-12-13. The local baseline is Godot 4.7.2, Bazel 9.3.3,
macOS arm64, driver `8a4d7f292` unless specified. Checks on that date with
driver `3239dc430` and the incremental toolchain used Bazel 9.3.3 in
`rules_godot/` and Bazel 9.3.0 in the root module. The patched products
use the [snapshot and beta pins](../../engines.MODULE.bazel). Linux checks used
Ubuntu 24.04, GCC 13.3 unless noted, and `processwrapper-sandbox` on an
arm64 Mac. Docker Desktop emulated x86-64 for the compiler probes and
workflow products. Apple's `container` ran the module and import tests on
Linux arm64 and repeated those two tests for x86-64 under Rosetta.
Native Linux x86-64 CI remains a separate check. Where noted, follow-up checks on
the same revision include the fixes to the [Prepare hash seed](../../rules_godot/tools/engine_scan.py)
and [compile paths, including DWARF](../../rules_godot/tools/engine_products.py).
The [macOS link fix](../../rules_godot/tools/engine_incremental.py) came
after those checks.

**Verified** covers only the named case. **Partial** records a narrower or
mixed result. **Open** means no qualifying evidence. **Fails** identifies an
observed failure. **Single** means the rule selects the single-action path.
**Excluded** marks a build shape outside the incremental contract.

Update a row when its evidence or scope changes. Record the date, revision,
target and execution platform, the fixture or workflow and the observed result.
Keep a failing trigger until the same case passes. A unit test, action graph,
cache hit and execution on a worker answer different questions. Use the
[verification recipes](verification-recipes.md#incremental-engine-builds)
to reproduce the checks.

## Platforms and products

| Target and product | Local execution | Remote execution | Remote cache across output bases | Evidence or missing check |
|---|---|---|---|---|
| macOS arm64 release template | Verified | Open | Open | [Custom module](../../rules_godot/examples/engine/README.md#native-macos-application) built and relinked. The small native fixture also checked one `_main` and the response file with both toolchains. |
| macOS arm64 editor and packaged game | Verified | Open | Open | With driver `3239dc430`, `probe_test` and [`import_test`](../../rules_godot/examples/engine/README.md#use-a-source-editor-for-import) passed on the packaged games. The editor built in the execution configuration. Inspect checked the module class in the editor API. Both markers followed the module edit and its reversal. |
| macOS arm64 debug template | Verified | Open | Open | With driver `3239dc430`, the packaged [module probe](verification-recipes.md#incremental-engine-builds) reported `OS.is_debug_build()` true for `template_debug` and false for `template_release` at the same Bazel compilation mode. |
| macOS arm64 patched editor, snapshot and preview runtimes | Verified | Open | Open | With driver `3239dc430`, the [patched products](verification-recipes.md#source-engine-workflow-products) ran the 4.7.3 RC editor headless and launched the 4.7.3 RC and 4.8 beta games. Each reported the patched name and `BazelProbe` answer 42. The editor built in both configurations. |
| macOS arm64 patched build profiles | Verified | Open | Open | At `3239dc430`, `without_tree_test` found `CodeEdit` but no `Tree`. `without_advanced_gui_test` found neither class. The unprofiled snapshot and beta exposed both. |
| macOS arm64 Petri and Lichtpost | Verified | Open | Open | At `3239dc430`, the four [Petri tests](../../examples/petri/tests/BUILD.bazel) passed, including the simulation tests and both sidecar checks. Petri's desktop app and Lichtpost's [slim app](../../examples/lichtpost/tests/BUILD.bazel) passed build tests. Those tests do not launch the packaged apps. |
| Linux x86-64 Petri and Lichtpost | Verified | Open | Open | With the driver fixes, [all five workflow tests](verification-recipes.md#source-engine-workflow-products) passed twice. All four engine configurations used all five phases. Petri ran 16 test cases and both sidecar checks. The repeat executed no engine actions. Petri's archived game started headless. Lichtpost's archived slim game matched the delivery, pipe and fall snapshots and rejected the invalid replay. |
| Linux x86-64 split debug symbols | Verified | Open | Open | The slim release had no `.debug_info`. The [companion archive](../../rules_godot/examples/linux/README.md#separate-debug-symbols) contained DWARF. The manifest SHA-256 and `.gnu_debuglink` CRC matched. `addr2line` resolved `main` to `platform/linuxbsd/godot_linuxbsd.cpp:70`. |
| Linux x86-64 compiler and linker selection | Verified | Open | Open | At `3239dc430`, both [compiler probes](../../rules_godot/tests/engine/README.md#linux-toolchain-and-remote-cache) ran as x86-64 ELF executables and exited 0. The drivers checked C and C++ selection, sysroot and object order. Both binaries defined `ordered_link_probe`. Godot's LLVM detection preserved the wrappers. With the driver fixes, both probes passed with GCC 13.3 and again with Clang 18.1.3 behind the same wrappers. Each ELF's `.comment` section identified the compiler. A full Clang engine build remains open. |
| Linux x86-64 editor and release template | Verified | Open | Open | With driver `3239dc430`, [the Linux module and import tests](../../rules_godot/examples/engine/README.md#linux-distribution) passed on both archived games. The editor built in the execution configuration and passed the API check for the module class. The editor and runtime reported `4.7.2.stable.custom_build`. With the driver fixes, `linux_probe_x86_64_test` and `linux_import_x86_64_test` also passed under Rosetta. |
| Linux x86-64 debug template | Open | Open | Open | Exercise `template_debug` separately. |
| Linux arm64 editor and release template | Verified | Open | Open | With the driver fixes, `linux_probe_aarch64_test` and `linux_import_aarch64_test` passed on the [archived games](../../rules_godot/examples/engine/README.md#linux-distribution). Both engine binaries were AArch64 ELFs. The first import failed on missing `libfontconfig.so.1` and passed after installing `libfontconfig1` without rebuilding the engine. |
| macOS x86-64 editor and release template | Partial | Open | Open | With the link fix on macOS arm64 and Xcode 27.2, [cross-building the probe](verification-recipes.md#incremental-engine-builds) executed all five phases. Both products were x86-64 Mach-O executables. Startup and import remain open. |
| Windows editor and templates | Single | Single | Single | Cover Windows object, archive, link and executable conventions. |
| Android templates | Single | Single | Single | Preserve ABI selection, Gradle packaging and AAR contents. |
| iOS, tvOS and visionOS templates | Single | Single | Single | Produce the static archive and linking context for the selected SDK and slice. Check simulator and device separately where applicable. |
| Web templates | Single | Single | Single | Preserve JS, WASM, worklets and optional side WASM. |

The last four rows describe routing only. The [source ports](../../rules_godot/examples/engine/ports/README.md)
and [artifact selection](../../rules_godot/godot/private/engine_source.bzl) define
the products to preserve. Prebuilt engines bypass source compilation.

### Coverage priorities

1. Run the [Source engine workflow](verification-platforms.md#source-engine-workflow)
   with explicit incremental selection on native Linux x86-64. The local
   emulated run lacked Wayland and screen reader dependencies. A green
   default-driver job leaves incremental CI coverage open. On macOS, verify
   the workflow's remote execution requirement for all five phases.
2. Exercise macOS x86-64 startup, Linux debug templates and the remaining
   custom builders. These builds already reach incremental actions when
   users select the toolchain.
3. Before retiring the single action, cover [Petri's Android and iOS products](../../examples/petri/README.md#build-for-android-and-ios)
   and the [Web source port](../../rules_godot/examples/engine/ports/README.md#web-dlink).
   Windows, tvOS and visionOS have no corresponding product in that workflow.

## What changes invalidate

These local macOS arm64 results use the [small native fixture](../../rules_godot/tests/engine/README.md#incremental-object-reuse)
and disposable variants, except where noted. Counts describe executed actions.
Scan extracts directives from loose files. Prepare runs SCons to configure,
generate and discover dependencies. See the [driver protocol](../../rules_godot/docs/driver.md#incremental-engine-builds)
for the supported command shapes and plan layout.

| Trigger | Status | What ran or what to check |
|---|---|---|
| Repeat unchanged | Verified | No engine actions. |
| Loose module function body | Verified | On `probe_template`, one Scan, one Compile, the module Archive and Link. Prepare stayed cached. |
| Module body in the editor and release template | Verified | Changing `revision()` from 1 to 2 recompiled only `register_types.cpp` in each variant (2 of 2,572 objects on Linux x86-64 and arm64, 2 of 2,567 on macOS arm64). Both module archives and links ran. Prepare stayed cached. The runtime and imported resource reported 2, then 1 on reversal. At `3239dc430`, Linux x86-64 and macOS arm64 also showed one Scan per variant and fresh Inspect and Import actions. With the driver fixes, the same object counts and markers held on macOS arm64 and Linux x86-64 under Rosetta, and the check also passed on Linux arm64. |
| Linux x86-64 function body in the small native fixture | Verified | At `3239dc430`, adding 1 in `value.cpp` changed the result from 42 to 43. Only Scan, Compile for `value.o`, Archive and Link ran. |
| Direct link input changes | Verified | Only its object and the final link after Scan. No Archive. A program with no archives also ran. |
| Unused header body | Verified | Scan only. |
| Shared header body, direct and transitive consumers | Verified | Scan, both consuming compiles, one archive and link. Prepare and the unrelated library stayed cached. |
| Comment in a used header | Verified | Scan and one compile. Identical object bytes kept Archive and Link cached. |
| Switch an include | Verified | Prepare rediscovered dependencies. Subsequent edits to the old header skipped the former consumer. |
| Change a macro or computed include dependency | Verified | Prepare and the affected compiles. The fixture read `offset.h` through a macro. Editing the module header's define in the real template rebuilt two objects. |
| Generator input changes | Verified | Changing `shader.txt` regenerated the header, resolved its relocated absolute include and compiled only `value.o`. The output changed from 42 to 43. |
| Native source in ZIP or compressed TAR | Verified | A function body edit and a header comment reran Prepare without Scan. Only the consuming object compiled. Archive and Link ran only for changed object bytes. |
| Native source in a TreeArtifact | Partial | Initial builds passed. Rebuilds passed in isolation but twice failed in the mixed bundle probe when the read-only tree producer hit `Permission denied` on `tree/version.py` in the Darwin sandbox, before any engine action. Retest the producer independently. |
| Non-native program from a custom SCons command | Fails | [The shell-copy fixture](../../rules_godot/tests/engine/tree/src/SConstruct) passes with the default toolchain. Incremental Prepare reports `incremental engine build found no native objects`. |
| Generator reads a scanned implementation body, or custom post-link step | Excluded | Use the default toolchain. Preserve full inputs and side effects or reject unsupported builds explicitly before retiring it. |
| Module with no inputs under the compile working directory | Verified | The [driver regression test](../../rules_godot/tests/tools/engine_unit_test.py) reproduced a missing `source/` directory before the compiler started. With the fixes, the test compiler read the module as `../modules/probe/main.cpp` on macOS arm64 and Linux x86-64. |
| Petri editor across macOS arm64 configurations | Verified | At `3239dc430`, two objects differed. `editor_help` embedded a process-dependent documentation hash and `gray_scott_field` embedded the compile sandbox in `__FILE__`. With the fixes, all 1,591 objects and the linked editors matched byte for byte across the target and execution configurations. All four Petri tests passed. |
| Patched editor across macOS arm64 configurations | Verified | At `3239dc430`, only `editor_help` differed. With the fixes, all 1,587 objects and the linked editors matched byte for byte. The headless editor test passed and the execution configuration produced the project pack. |
| Linux x86-64 debug paths | Verified | Replaying Lichtpost's `adler32.c` command twice with GCC 13.3 exposed a different temporary `DW_AT_comp_dir` in each object. The first relative-path fix also made Godot's `-ffile-prefix-map` relative, so it no longer matched. With [the corrected replay](../../rules_godot/tools/engine_products.py), the same four compiles with and without that map produced identical bytes and `DW_AT_comp_dir=.`. |
| Independent Linux x86-64 builds of the small native fixture | Verified | With Clang 18.1.3, `-gdwarf-4 -g2` and the driver fixes, [two fresh output bases](verification-recipes.md#incremental-engine-builds) executed all five phases. Both objects and the executable matched byte for byte. Both runs printed 42. |
| Independent macOS arm64 builds of the reduced editor and release template | Verified | With Xcode 27.2 on an arm64 Mac mini, two fresh builds produced identical objects and libraries but different executables. On an arm64 MacBook Pro, four links of the same template inputs also differed. Adding `-Wl,-reproducible` stabilized all four links. With the link fix, [two fresh builds](verification-recipes.md#incremental-engine-builds) matched across all 2,567 objects, libraries, both executables and the template link closure. Both binaries reported `4.7.2.stable.custom_build` in each build. |
| Independent clean builds of other engine configurations | Open | Drivers `c33716300` and `8a4d7f292` produced different executable hashes for all 12 paired module edits. Repeat clean builds at one revision to isolate variation before comparing binary contents and runtime behavior. |
| Switch the macOS arm64 template variant | Verified | At `3239dc430`, switching `probe_template` to debug ran Prepare, 1,000 compiles, 12 archives and Link. Switching back ran Prepare and Link with all release objects and archives cached. The editor stayed cached both ways. |
| Remove and restore a class exclusion in the same build profile | Verified | At `3239dc430`, editing `classes.gdbuild` reran Prepare, 305 of 763 compiles, one Archive and Link for `runtime_without_tree` only. Only `register_scene_types` changed bytes. With no exclusion all 763 objects matched `stable_runtime`. Restoring the profile restored every original object and hid `Tree` again. |
| Change build options, source pin, SDK or toolchain | Open | Compare the affected variants and runtime behavior with a clean build. Verify unrelated actions remain reusable and stale outputs cannot survive. |

### Which optimizations have evidence?

- **Dependency discovery.** The rule batches loose inputs.
  [The scanner](../../rules_godot/tools/engine_scan.py) preserves directives. [The SCons hook](../../rules_godot/engine_support/incremental.py)
  caches header inspection per run and uses the compiler for computed includes.
  Vendored code and shader headers can remain full Prepare inputs.
- **Plan generation.** [The plan writer](../../rules_godot/tools/engine_incremental.py)
  reads each object record once, indexes shared inputs and batches dependency
  markers. [Unit tests](../../rules_godot/tests/tools/engine_unit_test.py)
  cover marker splitting, hard links, copying across filesystems and symlinks.
- **Action reuse.** [The rule](../../rules_godot/godot/private/engine_incremental.bzl)
  declares each compile's own inputs, separates direct objects from archive
  members and links without rerunning SCons. [Replay](../../rules_godot/tools/engine_products.py)
  mounts only declared inputs and creates the requested Linux launcher.
  The local edits above exercise reuse. The timings cover the combined changes.

## Remote execution and cache reuse

The [macOS](../../rules_godot/examples/engine/README.md#reproduce-incremental-rbe)
and [Linux](../../rules_godot/tests/engine/README.md#linux-toolchain-and-remote-cache)
remote results cover the single-action path. The [Source engine workflow](verification-platforms.md#source-engine-workflow)
forces remote execution for `GodotEngineBuild` on macOS. Its strategy does not
cover the five incremental mnemonics.

| Execution and cache check | Status | Evidence or missing check |
|---|---|---|
| macOS with local-only Xcode | Verified | The small native fixture ran all five action kinds in `darwin-sandbox` with `remotable=false` and `remoteCacheable=false`. The real template also showed `no-remote` on Scan, Prepare and Link in `aquery`. |
| Linux without SDK identity | Verified | On Linux x86-64 at `3239dc430`, the small native fixture ran all five action kinds in `processwrapper-sandbox` with `remotable=false` and `remoteCacheable=false`. The compiler probe rejected `RULES_GODOT_SDK_ID=mutable-latest` during analysis. |
| Remote eligibility | Open | Verify an advertised Xcode on macOS or an immutable SDK identity for custom tools and Linux. Confirm the selected worker matches and disable local fallback. |
| Cold worker execution | Open | Show remote execution of Scan, Prepare, Compile, Archive and Link on misses. Use separate sandboxes and verify the linked product, editor and generated headers. |
| Repeat from a fresh output base | Open | Confirm remote cache hits for unchanged actions and a usable product. Repeat with minimal downloads to exercise plan and object trees. |
| Edit and rebuild remotely | Open | Repeat the body, include and generator cases. Check worker execution for misses and remote hits for unaffected objects and archives. |
| Change SDK or worker image | Open | Verify the declared identity partitions toolchain-dependent actions. Test a new worker without relying on files from the previous one. |
| Concurrent editor and template | Open | Check worker limits and scheduling under load. Prepare requests eight local CPUs and SCons jobs per variant. Compile and Archive request one CPU each. Local resource estimates do not establish worker capacity. |

## Optimization opportunities

Track elapsed time alongside reuse. Keep an optimization separate from a
correctness gap unless a supported workflow depends on it. Parallel action
durations overlap.

| Scenario | Observed cost | Next comparison and correctness check |
|---|---|---|
| One module body edit | Local `probe_template` median 1.95 s over seven edits. Link took 0.99 s. | Split executable linking from native archive and symbol checks in the profile. Compare linker choices while preserving link order, the single entry point and the packaged runtime marker. |
| One header define edit | Same template, five edits, median 10.03 s including 7.87 s in Prepare. | Profile SCons configuration, generation and include discovery separately. Compare against a clean build after changing conditional and macro includes. |
| Edit CLI help in `main/main.cpp` | Both variants skipped Prepare and rebuilt only `main.cpp`, reusing 5,308 of 5,310 objects. Scan through Link took 6.97 s. The app took 27.37 s with one Inspect, 14 Imports and three Packs. | Determine which editor inputs affect import output. Compare imported bytes and pack inventories with a clean import, including a change that must invalidate them. |
| Edit `scene_forward_clustered.glsl` | No Scan. Two Prepare actions spanned 25.84 s. Nine objects compiled, including `editor_help.cpp`. Three archives and two links ran. Engine time was 34.09 s and app time 58.61 s, again with 14 Imports and three Packs. | Trace the generated inputs of `editor_help.cpp`. Test narrower shader generation and import reuse against clean shader and runtime outputs. |
| Build an app, then run `aspect check` | The first check took 4 min 56 s and compiled 2,881 editor objects again in the target configuration. | Compare execution and target configuration action keys, tools, environment and input digests. All recorded arguments and normalized input paths matched. That alone cannot justify sharing the objects. |

The last three observations come from a downstream macOS arm64 application
with Godot 4.7.2, Bazel 9.3.0 and driver `c33716300`. It built a 2,881-object
editor and a 2,429-object template. The editor moved from `darwin_arm64-opt-exec`
to `darwin_arm64-fastbuild` for the check. The first two rows use only the reduced
release template. These timings describe different workloads.

The [local workflow checks](verification-recipes.md#source-engine-workflow-products)
at `3239dc430` also compiled each editor twice on macOS arm64. Each
configuration compiled 1,587 objects for the patched editor and 1,591 for
Petri. Matching object bytes alone cannot establish that the actions can
share a cache key.

On Linux x86-64 the two Petri editors each compiled 1,572 objects. Their
binaries differed. The recorded C++ toolchain flags also differed between
`k8-fastbuild` and `k8-opt-exec`, including `-DNDEBUG`, `-D_FORTIFY_SOURCE=1`
and section flags. This pair cannot test reproducibility with identical inputs.
Petri's runtime compiled 1,001 objects and Lichtpost's slim runtime 1,906.

## When can the single-action path go away?

1. **Default on macOS and Linux.** Exercise the supported editor and template
   variants on both hosts, including the patched products, imports and profiles.
   Verify the remote rows for the execution platforms used in CI. Make the
   workflow select and check the incremental actions explicitly.
2. **Product coverage.** Replace the remaining single-action product paths
   or explicitly decide their support scope. Resolve the custom builder and
   generator cases and check the driver capability guard with alternate drivers.
3. **Retirement.** Compare clean and incremental products and runtime markers,
   automate representative edits and check the action graphs of actual consumers.
   Remove the old operation and selection flag only when no supported source
   build still needs them. Keep SCons for configuration and generation.
