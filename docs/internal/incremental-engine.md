# Incremental engine build support matrix

**Keep the single-action path for now.** Local macOS arm64 builds demonstrate
per-object reuse. Linux end-to-end execution and remote execution remain open.
The other target platforms still use `GodotEngineBuild` even with the
incremental toolchain selected.

The [two toolchains](../../rules_godot/toolchains/BUILD.bazel) use the same
driver executable. Making incremental builds the default on macOS and Linux
changes which actions Bazel registers. Retiring `engine-build` also requires
a replacement for every remaining product and supported custom build that
needs that operation.
[Selection](../../rules_godot/godot/private/engine_actions.bzl) depends on the
target platform. An incremental failure does not trigger a retry with `GodotEngineBuild`.

## Reading and updating the matrix

Evidence through 2026-12-13. The local baseline is Godot 4.7.2, Bazel 9.3.3,
macOS arm64, driver `8a4d7f292`. Earlier results are marked separately.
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
| macOS arm64 editor and packaged game | Verified | Open | Open | At `c33716300`, `probe_test` built the editor in the execution configuration and passed the packaged runtime check. Repeat on the current driver with a changed module and check the editor API and import results. |
| macOS arm64 patched engines, preview, build profiles and debug template | Open | Open | Open | Exercise the [patched products](verification-recipes.md#source-built-engine-applications), class exclusions, version and headless editor. Check `template_debug` separately. |
| Linux x86-64 editor and templates | Partial | Open | Open | A [unit test](../../rules_godot/tests/tools/engine_unit_test.py) checks C++ launcher selection with the subprocess mocked. Run C, C++, sysroot, LLVM detection, ordered linking and a real editor and game on Linux. |
| macOS x86-64 and Linux arm64 | Open | Open | Open | The OS selects the incremental path. The tested CPU does not establish support for another ABI. |
| Windows editor and templates | Single | Single | Single | Cover Windows object, archive, link and executable conventions. |
| Android templates | Single | Single | Single | Preserve ABI selection, Gradle packaging and AAR contents. |
| iOS, tvOS and visionOS templates | Single | Single | Single | Produce the static archive and linking context for the selected SDK and slice. Check simulator and device separately where applicable. |
| Web templates | Single | Single | Single | Preserve JS, WASM, worklets and optional side WASM. |

The last four rows describe routing only. The [source ports](../../rules_godot/examples/engine/ports/README.md)
and [artifact selection](../../rules_godot/godot/private/engine_source.bzl) define
the products to preserve. Prebuilt engines bypass source compilation.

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
| Reproducible outputs | Open | Drivers `c33716300` and `8a4d7f292` produced different executable hashes for all 12 paired module edits. Repeat clean builds at one revision to isolate variation before comparing binary contents and runtime behavior. |
| Change build options, profile, source pin, SDK or toolchain | Open | Compare the affected variants and runtime behavior with a clean build. Verify unrelated actions remain reusable and stale outputs cannot survive. |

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
| Linux without SDK identity | Open | Verify local-only execution for every phase and rejection of a mutable identity. |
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
