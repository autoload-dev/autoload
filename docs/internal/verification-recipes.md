# Verification recipes and fixtures

Use the section needed for the task at hand; this page is not a checklist to execute in full.
The [verification policy](verification.md) determines when evidence is needed, and
[verification hosts](verification-platforms.md) determines the representative scope.

- New environment or missing SDKs: [toolchains](#toolchains).
- API source changes: [API documentation](#api-documentation).
- New or moved Starlark modules: [generated BUILD declarations](#generated-build-declarations).
- Platform Paths operating-system integration:
  [runtime acceptance](#platform-paths-runtime-acceptance).
- Offloading work and tests to BuildBuddy: [remote execution](#remote-execution-with-buildbuddy).
- Diagnosing archive downloads and extracted repository reuse: [repository caches](#repository-caches).
- Finding an existing ruleset regression: [fixture catalogue](#regression-fixtures).

## Toolchains

A checkout needs only Bazelisk (`bazel`) and the Aspect CLI (`aspect`). Bazelisk runs the Bazel
of [.bazelversion](../../.bazelversion), the launcher the Aspect CLI of
[.aspect/version.axl](../../.aspect/version.axl). Prebuilt tools (jactionlint, rumdl, the CodeScene
CLI, Node, Android's sdkmanager) are pinned in [multitool.lock.json](../../multitool.lock.json)
and come through Bazel; Python tools run with Bazel's rules_python interpreter, the linters'
packages from [tools/lint/requirements.txt](../../tools/lint/requirements.txt); Java for the
Android SDK tools is Bazel's remote JDK 21 unless `JAVA_HOME` is set. The Android SDK pins
(API levels, build tools, NDK) are in [tools/android/sdk.json](../../tools/android/sdk.json).
`aspect help` lists the tasks. Prefix direct commands that need the repository environment
with `aspect exec --`: it sets the Android variables
([.aspect/config.axl](../../.aspect/config.axl)) and puts Bazel's Python on the path as
`python3`. Bazel actions continue to use their declared toolchains. Native C/C++
compilers remain host prerequisites; source-engine and iOS checks need macOS and Xcode.

For a complete development environment in a fresh clone, run:

```sh
./bootstrap.sh
```

It places the pinned Bazelisk and Aspect launcher in `~/.local/bin` (or `BIN_DIR`), verified
by their releases' checksums, and names what is missing from the host or PATH. It then runs
`aspect bootstrap`, which installs the pre-commit and pre-push hooks and the missing Android
SDK/NDK components, and ends with `aspect doctor`, which names what the setup still lacks;
run it again whenever the setup seems off. Bootstrap reuses SDK components outside the
checkout across worktrees; set `ANDROID_HOME` or `ANDROID_NDK_HOME` before setup for a
nonstandard installation;
`--android=false` and `--hooks=false` skip a part, and `--tools-only` installs just the two
tools, as CI does. A new worktree needs none of it again; how worktrees reuse Bazel's state
is in [agent setup](agent-setup.md#worktrees).
Bootstrap is safe to repeat but is not a required step before each check.

For work that does not need Android, `aspect bootstrap --android=false` installs just the
hooks. Android tasks prepare their own prerequisites through `android:setup`;
`aspect work android:setup` prepares only the Android environment. Java, SDK manager, Node and
workflow-lint tools are installed when their owning tasks require them. `//tools/android:requirements_test`
checks provisioning declarations without installing SDK components.

Before its checks, the pre-push hook verifies that the working tree matches the pushed
commit. CI uses the same tasks through the shared
[setup action](../../.github/actions/setup/action.yml), which installs the pinned Bazelisk and
Aspect launcher and configures Bazel's repository cache. Android
workflow jobs reuse cached missing SDK components; host-only ones do not install Java or
Android SDKs. CI logs Xcode/SDK versions on its macOS jobs; compare with `xcodebuild -version` locally when CI runner
equivalence matters. GitHub's runner images can change.

CI does not collect or upload Bazel diagnostic artifacts. For a specific local
investigation, enable the needed logs on that invocation:

```sh
bazel test //path/to:target --execution_log_compact_file=/tmp/execution_log.binpb.zst --remote_grpc_log=/tmp/bazel-remote-grpc.log --profile=/tmp/bazel-profile.json.gz
```

The compact execution log records actions, their inputs, outputs and cache results.
The gRPC log records calls to a remote cache or executor. Open the JSON trace profile in
[Perfetto](https://ui.perfetto.dev) or summarize it with `bazel analyze-profile` to inspect
the critical path and action timings. Keep these files only for the investigation.

## Repository caches

Bazel's download cache stores fetched bytes by digest. When a Remote Asset downloader
is configured, it can fetch pinned bytes from the upstream URL and Bazel checks the same
digest after retrieval. The BuildBuddy and Fabric configurations keep HTTP fallback for
downloads the service cannot handle. Use the `fetch` events in a build event JSON file to
identify the URL and outcome of a downloader warning.

The root, add-on modules, and standalone ruleset enable Bazel 9's
`--experimental_remote_repo_contents_cache` startup option. It uses the configured
HTTP or gRPC `--remote_cache` or `--remote_executor` to share eligible extracted
repositories, including generated BUILD files. Bazel still verifies recorded inputs
when reusing a repository. Bazel 9.3 skips repository trees containing cross-repository
symlinks. [Bazel's repository cache notes](https://github.com/bazelbuild/bazel/discussions/27509)

- Download pins cover the Godot source, editor, template and Android archives, SCons,
  godot-cpp, the per-platform Emscripten archives, add-on archives, and the root's
  other archive and file overrides. The root also pins all eight CycloneDX CLI assets
  and the SPDX tools-java ZIP through the validator extension's checksum tags.
  [CycloneDX CLI release](https://github.com/CycloneDX/cyclonedx-cli/releases/tag/v0.33.1),
  [SPDX tools-java release](https://github.com/spdx/tools-java/releases/tag/v2.0.7).
- The first-party stock editor hub, Godot license inventory, godot-cpp, Emscripten
  and iOS template repositories declare reproducible outputs. The iOS repository
  copies the BUILD text from its declared input.
- Local SDK, Xcode and compiler discovery uses host state. Keep those repositories
  out of the reproducible contents cache. Upstream repo rules still control their
  own metadata. A `checksum.sri` rejection identifies a download request without a
  digest. Fix the pin in its owning rule or extension before expecting downloader reuse.

## API documentation

Run `bazel test //tests/api:contract_test` in `rules_godot/`. The
[contract check](../../rules_godot/tests/api/README.md) compares public rules,
macros and providers with the reviewed surface and checks documentation on
these entries and the stock editor extension. Read the matching
`bazel-bin/tests/api/*.textproto` when reviewing an extracted description.
Review the local Android definitions and their upstream inherited attributes
in source. The godot-cpp extension and license repository rule also need
source review because they load private dependencies of `package_metadata`.
The release currently packages the [consumer guides](../../rules_godot/README.md)
and annotated source.

## Generated BUILD declarations

Gazelle generates Autoload's project, content and import targets. Keep hand-written
product or extension graphs in their owning packages and regenerate changed project
declarations from the repository root.

```sh
bazel run //tools/gazelle:root
bazel run //tools/gazelle:root_check
```

See [Gazelle for Godot](gazelle.md) for package discovery and directives.

## The file lint

The file lint ([tools/lint/files.py](../../tools/lint/files.py)) runs the linters of files
that have no Bazel targets of their own: gdlint on GDScript (`.gdlintrc`), rumdl on Markdown
(`.rumdl.toml`), shellcheck on shell scripts and the
[convention rules that judge each file on its own](conventions.md#run-and-maintain-the-checks).
It selects their files by name from `git ls-files`, in the whole repository, the add-on and
registry test modules included, and runs each tool once over its files, all at the same
time:

```sh
bazel run //tools/lint:files                      # the files changed since the merge base with origin/main
bazel run //tools/lint:files -- --scope=all       # every file Git lists, as the Linux job runs it
bazel run //tools/lint:files -- --scope=staged    # the staged files as the index holds them, as the pre-commit hook runs it
bazel run //tools/lint:files -- path/to/file.md   # the files given
```

`--scope=staged` checks what the commit records: it checks the index out into a temporary
directory, about a third of a second, and runs the tools there, so that a partially staged
file is checked without its unstaged changes and the working tree stays untouched. pre-commit
and lint-staged instead set the unstaged changes aside, with a patch file or `git stash`,
and restore them afterwards; the repository's worktrees share the stash, and a hook stopped
midway would leave the working tree without them.

`aspect check`, and with it the pre-push hook, lints the changed files, but rumdl checks every
Markdown file in each run: its rules MD057 and MD051 resolve the local links and their
fragments, which a change of another file can break. A finding fails the
run with the tool's own diagnostics, one per line as `<path>:<line>: <message>`; a tool that
cannot check exits with another code than 1, which fails the run too. With `--fix` it runs
the formatters that rules_lint's `format_multirun` has no place for instead: `rumdl fmt` on
Markdown and clang-format on Objective-C. `aspect format` runs them through
[tools/format](../../tools/format/BUILD.bazel), beside Ruff, Buildifier, clang-format on C
and C++ ([.clang-format](../../.clang-format), with Godot's style for the Dart extension;
[.gitattributes](../../.gitattributes) leaves Godot's engine modules out, whose lock files pin
their files) and shfmt on shell scripts
([.editorconfig](../../.editorconfig)).

gdformat, GDScript's formatter, is left out: it rewrites the repository's scripts in a style
of its own, such as `class Name:` with `extends` on the next line and method chains broken
into `. method(` lines, so a third of them would change for the worse. google-java-format is
left out too: its `--aosp` style fits most of the 17 Java files, but it would need a Maven
artifact, a `java_binary` with the JVM's `--add-exports` flags and a JDK in every formatter
run, and the engine's own Android files, which keep Godot's tabs, excluded.

To add a linter, add its executable under a variable to `FILE_TOOLS` in
[files.bzl](../../tools/lint/files.bzl), and a `Tool` with that variable to `TOOLS` in
`files.py` with the files it takes and its arguments. Any program that takes paths, prints
findings as above and exits 1 on them fits; a new convention rule that judges each file on its
own needs no change here, only its registration in
[per_file.py](../../tools/conventions/per_file.py).

The tools are millisecond scans of a few hundred files: the whole tree takes about six
seconds, so Bazel's per-package caching would buy little. It did cost a Gazelle language,
a generated filegroup per package and kind, and aspects built on rules_lint's private
helpers. [alint](https://alint.org) was tried as the host instead (0.23): its `command`
rule starts one process per file, one file after the other, and took 497 seconds for the
same tools over the whole tree, folding each file's findings into a single line. Its native
rules, which start no process, suit checks of the repository's shape.

## Profiles

A Bazel server keeps the analysis of one configuration: a command that changes the build
options, such as `--config=android`, discards the analysis of the previous one. So that
desktop and mobile work keep theirs, [tools/bazel](../../tools/bazel) runs each profile in an
output base and server of its own. `AUTOLOAD_BAZEL_PROFILE` names the profile; without it,
Bazel uses the workspace's own output base, the `default` profile. The named work sets the
profile of the source-engine work, `source-engine` ([tools/ci/work.py](../../tools/ci/work.py)),
so the pre-push hook and the desktop work stay warm in `default`. Mobile and desktop tests can select their own product configurations.

```sh
AUTOLOAD_BAZEL_PROFILE=source-engine aspect exec -- bazel test //examples/petri/...
```

A profile's output base lies beside the default one, named by the MD5 of it and the profile,
so `aspect output-bases` and `aspect gc` treat it like any other. Its server exits after
`AUTOLOAD_BAZEL_PROFILE_IDLE_SECONDS`, 15 minutes by default. Actions do not run twice:
the remote or disk cache that `~/.bazelrc` sets, such as the macos-ci host's Bazel cache
server, and path mapping share their results across profiles. Profiles belong to the root module: the ruleset and the add-on modules keep their
own server, also for the commands that root-module work starts there.

## Check ruleset module resolution

The root module resolves `@autoload_rules_godot` from `rules_godot/`. For a change to the
module declarations, run `bazel test //tools/setup:checkout_test` from the repository root
and query the affected consumer or add-on target. Use [the release archive test](releasing.md#ruleset-archive)
for the independently published module.

## Remote execution with BuildBuddy

The root and add-on modules import [buildbuddy.bazelrc](../../buildbuddy.bazelrc). Its configs need a
BuildBuddy API key, which stays outside the repository: a credential helper for
`*.buildbuddy.io` in `~/.bazelrc` that answers Bazel's `get` request with an
`x-buildbuddy-api-key` header, for example from the macOS keychain.

```sh
bazel build --config=buildbuddy //...         # this host's target platform, Linux work remote
bazel test --config=buildbuddy-linux //...    # target Linux, so tests run remotely too
```

`--config=buildbuddy` keeps the host as target platform: actions that only this host can
run, such as Xcode compiles and signing, stay local, and tests run on an execution platform
that matches the target platform. `--config=buildbuddy-linux` targets Linux for every
command, so build, run and test share one configuration; Apple-only tests are then skipped
as incompatible. Each invocation reports the repository, commit, branch and tree status as
build metadata through `buildbuddy_status.sh`, with a tag naming the module.

### When remote execution pays off

BuildBuddy is a regular way to build and test here, not a fallback. Consider it for every
run that does real work, and choose by what the run needs:

- **Parallelism:** executors run as many actions and tests at once as `--jobs` in
  `buildbuddy.bazelrc` allows, beyond this host's cores, so many uncached compiles or a
  larger suite can finish sooner.
- **A free host:** remote work keeps this host usable during builds or suites that would
  otherwise occupy it for minutes.
- **Linux targets:** from a Mac, tests that need a Linux target run only with
  `--config=buildbuddy-linux`; Android builds run on the executors (see below).
- **Shared results:** the remote cache serves every worktree and later remote run, and each
  invocation gets a BuildBuddy page with its timing profile.

Against that stands a fixed cost per invocation. Each remote round trip adds seconds for
scheduling, input upload and result download, more when BuildBuddy cannot reuse a warm
runner, and switching between a local and a remote config discards Bazel's analysis cache.
Cache hits cost about the same either way, so a run of a few short uncached actions can
finish locally first. `--config=buildbuddy` keeps actions only this host can run, such as
Xcode compiles, local, so Apple-heavy work gains less.

When unsure, try it and compare: Bazel's summary line shows how many actions ran `remote`
and the critical path, and the invocation page shows where the time went.

To use Bazel flags for one task, set `AUTOLOAD_BAZEL_FLAGS` to whitespace-separated
flags. [tools/bazel](../../tools/bazel), which Bazelisk runs in place of Bazel in every
module, adds them to every command that reads build options, including those of `aspect`
tasks and of the build tools under `tools/`; the command's own flags win. A Bazel binary
started without Bazelisk ignores the variable.

```sh
AUTOLOAD_BAZEL_FLAGS=--config=buildbuddy aspect tests --tier=all
AUTOLOAD_BAZEL_FLAGS=--config=buildbuddy-linux aspect exec -- bazel test //...
```

Some work needs this host as execution platform even under a remote config, such as the
formatters that `bazel run` starts here. Adding `--config=host-execution` from
[shared.bazelrc](../../shared.bazelrc) after the remote config names this host again; the
remote cache still applies.

Native Android targets use the SDK and NDK installed on the Bazel host. Run
`aspect work android:setup` to install the versions in [sdk.json](../../tools/android/sdk.json),
and run native Android commands through `aspect exec --` to set the SDK and NDK paths.
With a macOS SDK and NDK, add `--config=host-execution` after `--config=buildbuddy` to run
those actions on macOS and still use the remote cache.

For settings on every invocation, such as `common --config=buildbuddy`, create
`user.bazelrc` at the repository root. The root and add-on modules import it, and git ignores it.

CI's host jobs write `ci.bazelrc` at the repository root to set `--config=ci` (shared.bazelrc)
on root-workspace commands. A stale `MODULE.bazel.lock` then fails the command
instead of being rewritten. Locally, Bazel updates the file, and
`aspect generate` regenerates it; `--config=ci` reproduces CI's check, at the price of a
reload of every package when the mode changes.

## Platform Paths runtime acceptance

Use this recipe when changing Platform Paths' Android or iOS operating-system integration,
or when explicitly accepting its mobile runtime behavior. A BUILD-only move or documentation
edit does not require repeating it. Build commands and SDK setup remain in the
[example README](../../addons/platform_paths/README.md#mobile-builds).

On Android, install and launch on a matching ARM64 device/emulator. Check all five path
categories, their scopes, absence of an unnecessary storage permission prompt, legitimate
Temporary/Cache equality and behavior after relaunch. If Downloads is unavailable, use
available app-specific external storage to check successful resolution.

On iOS, use a simulator/device matching the platform slice of the selected runtime and check
the five container locations. Use existing signing attributes if a provisioned device is the
chosen environment. Both operating systems should show useful category-specific reasons for unavailable/failed lookups
while preserving unaffected rows. Build/package inspection complements these runtime checks;
no mobile automation framework or Store deployment is required.

## Regression fixtures

The standalone ruleset exercises its API, build driver and native product fixtures in
[`rules_godot/tests/`](../../rules_godot/tests) and
[`rules_godot/examples/`](../../rules_godot/examples).
Use the [platform verification matrix](verification-platforms.md) to choose a focused
test. From `rules_godot/`, run `bazel test //tests:fast` for the ruleset's API, pack, and
tool tests that need no Godot binary or SDK. Autoload's real-project scenarios in
[`e2e/rules_godot/`](../../e2e/rules_godot) run from the repository root.

### Build driver conformance

Run from the `rules_godot/` workspace. The alternate driver writes the
conformance project's PCK independently. It delegates the other operations
to the shipped executable after checking the request format.

```sh
bazel test //tests/driver:conformance --extra_toolchains=//tests/driver:alternate
```

On macOS, the full fixture also checks stock import, export, Linux staging and
capability checks for a macOS link closure and an authored import sidecar.
Use the pinned stock export templates archive for the two runtime inputs.

```sh
python3 examples/stock/prepare.py /path/to/Godot_v4.7.2-stable_export_templates.tpz
python3 examples/linux/prepare.py /path/to/Godot_v4.7.2-stable_export_templates.tpz
tests/driver/check.sh --spawn_strategy=local
```

The Linux staging fixture consumes the ELF as data. Use a Linux x86-64 executor
for the fixture that distinguishes the C and C++ tools and requires a sysroot
header.

```sh
bazel build --platforms=//tests/engine/linux:linux \
  --extra_toolchains=//tests/engine/linux:toolchain,//tests/driver:alternate \
  //tests/engine/linux:engine
bazel build --platforms=//tests/engine/linux:linux \
  --extra_toolchains=//tests/engine/linux:toolchain,//tests/driver:compatible \
  //tests/engine/linux:engine
bazel-bin/tests/engine/linux/engine
```

The first build fails the capability check. The second builds and runs the
engine fixture using the declared tools and sysroot.

### Incremental engine builds

Use the [support matrix](incremental-engine.md) to choose a case. In the
standalone `rules_godot/` workspace, the [small native fixture](../../rules_godot/tests/engine/README.md#incremental-object-reuse)
checks object reuse. The [module edit](../../rules_godot/README.md#incremental-engine-builds)
exercises a real release template. Use a disposable checkout for edits.

For the header comparison on `probe_template`, define a numeric macro in
`examples/engine/custom_modules/build_probe/register_types.h` and return it
from `revision()`. Warm the target, then change only the macro value. Check
the subcommands for Prepare, compiles of `register_types.cpp` and
`register_module_types.gen.cpp`, one archive and the link. To compare bundle
formats, package the small fixture's `src/` under one root as ZIP, TAR or
a [generated directory](../../rules_godot/tests/engine/tree/defs.bzl).
Keep its native SConstruct and change only the source bundle. Repeat the
comment and body edits and run the executable after each build.

#### Linux compilers and linker

On Linux x86-64, start with the [compiler probes](../../rules_godot/tests/engine/README.md#linux-toolchain-and-remote-cache).
Their C and C++ drivers require the declared sysroot. The second probe also
runs Godot's LLVM detection with the wrappers. Both use GCC underneath.
Check that each executable exits successfully and defines the linker symbol
after the driver has checked the object order.

```sh
(
  set -e
  bazel build --extra_toolchains=//toolchains:incremental,//tests/engine/linux:toolchain \
    --platforms=//tests/engine/linux:linux --subcommands \
    //tests/engine/linux:engine //tests/engine/linux:llvm_detector
  for name in engine llvm_detector; do
    binary="bazel-bin/tests/engine/linux/$name"
    nm "$binary" | grep ' A ordered_link_probe$'
    "$binary"
  done
)
```

To test Clang separately, use a disposable checkout. In
`tests/engine/linux/first_driver` replace both occurrences of `/usr/bin/gcc`
with `/usr/bin/clang`. In `second_driver` replace `/usr/bin/g++` with
`/usr/bin/clang++`. Repeat both probes and confirm the compiler in each ELF
with `readelf -p .comment "$binary"`. Restore both wrappers.

For a clean Clang comparison, add `CCFLAGS=["-gdwarf-4", "-g2"]` to the
`Environment` call in `tests/engine/incremental/src/SConstruct`. Run the
following in a disposable Linux x86-64 checkout with no remote cache.
Both executables should print 42 and all three comparisons should pass.

```sh
(
  set -e
  out=$(mktemp -d)
  for n in 1 2; do
    bazel --batch --output_base="$out/base$n" build --symlink_prefix="$out/$n-" \
      --extra_toolchains=//toolchains:incremental --remote_executor= --remote_cache= \
      --repo_env=CC=/usr/bin/clang --repo_env=CXX=/usr/bin/clang++ \
      --subcommands //tests/engine/incremental:editor
    "$out/$n-bin/tests/engine/incremental/editor"
  done
  for file in editor__tool editor__tool.direct/source/main.o editor__tool.objects/source/value.o; do
    cmp "$out/1-bin/tests/engine/incremental/$file" "$out/2-bin/tests/engine/incremental/$file"
  done
)
```

#### Packaged games and incremental edits

For the real editor and release template, use the host C++ toolchain.
Select the command for your host in a disposable `rules_godot/` checkout.
The [Linux distribution](../../rules_godot/examples/engine/README.md#linux-distribution)
needs `pkg-config` and fontconfig. Both tests check the archived PCK before startup.

```sh
# Linux x86-64
bazel test --extra_toolchains=//toolchains:incremental --subcommands --test_output=errors --keep_going \
  //examples/engine/product:linux_probe_x86_64_test \
  //examples/engine/product:linux_import_x86_64_test

# Linux arm64
bazel test --extra_toolchains=//toolchains:incremental --subcommands --test_output=errors --keep_going \
  //examples/engine/product:linux_probe_aarch64_test \
  //examples/engine/product:linux_import_aarch64_test

# macOS arm64
bazel test --extra_toolchains=//toolchains:incremental --macos_cpus=arm64 --subcommands \
  --test_output=errors --keep_going //examples/engine/product:probe_test //examples/engine/product:import_test
```

Change only the return value of `revision()` in
`examples/engine/custom_modules/build_probe/register_types.cpp` from 1 to 2.
Repeat the command. Both tests should now report 2 against the old expectation
of 1. Check for one compile of `register_types.cpp` per variant, the corresponding
archives and links, and a fresh import. Neither Prepare nor `GodotEngineBuild`
should run. Set `revision` in `examples/engine/product/expected.json` and
`editor_revision` in `examples/engine/product/import.expected.json` to 2.
Both tests should pass without further engine actions. Restore all three files
and check that the original expectations pass again.

For a variant switch on macOS arm64, add `"debug": OS.is_debug_build()` to
the marker in `examples/engine/probe/main.gd` and `"debug": true` to `equals`
in `examples/engine/product/expected.json`. Run the same `probe_test`.
The release template should report false. Change only `probe_template`'s
`variant` in `examples/engine/BUILD.bazel` to `template_debug` and repeat.
Expect a new template plan, a cached editor and a true marker. Switch back
to `template_release` with a false expectation, verify it and restore the files.

#### macOS cross-builds and reproducibility

For a macOS x86-64 cross-build on Apple silicon, check the two Mach-O
architectures. Running the binaries requires an x86-64 execution environment.

```sh
bazel build --extra_toolchains=//toolchains:incremental --subcommands \
  --platforms=@apple_support//platforms:macos_x86_64 --macos_cpus=x86_64 \
  //examples/engine:probe_template //examples/engine:probe_editor
file bazel-bin/examples/engine/probe_template bazel-bin/examples/engine/probe_editor__tool
```

For independent macOS arm64 builds of the reduced editor and template,
start with two fresh output bases. Disable remote execution and caching.
Check that both runs compile the objects, link both binaries and produce
the same files. Inspect `*.link.json` for `-Wl,-reproducible` if identical
objects and libraries still produce different executable bytes.

```sh
(
  set -e
  out=$(mktemp -d)
  for n in 1 2; do
    bazel --batch --output_base="$out/base$n" build --symlink_prefix="$out/$n-" \
      --extra_toolchains=//toolchains:incremental --macos_cpus=arm64 \
      --remote_executor= --remote_cache= --subcommands \
      //examples/engine:probe_template //examples/engine:probe_editor
  done
  for name in probe_template probe_editor__tool; do
    first="$out/1-bin/examples/engine/$name"
    second="$out/2-bin/examples/engine/$name"
    for tree in direct objects libraries; do
      diff -qr "$first.$tree" "$second.$tree"
    done
    cmp "$first" "$second"
  done
  diff -qr "$out/1-bin/examples/engine/probe_template.link" "$out/2-bin/examples/engine/probe_template.link"
)
```

#### Source engine workflow products

From the repository root, use `aspect exec` to supply the Android environment.
The root's `source-engine` config registers the NDK toolchain even for desktop
tests. Select the incremental driver explicitly for these local checks.

```sh
# macOS arm64 and Linux x86-64
aspect exec -- bazel test --config=source-engine --subcommands --test_output=errors \
  --extra_toolchains=@autoload_rules_godot//toolchains:incremental \
  //examples/petri/tests:all //examples/lichtpost/tests:slim_app_build_test

# macOS arm64 only
aspect exec -- bazel test --config=source-engine --subcommands --test_output=errors \
  --extra_toolchains=@autoload_rules_godot//toolchains:incremental \
  //e2e/rules_godot/patched_engine/tests:all
```

On a cold build, check for Scan, Prepare, Compile, Archive and Link for
each source-built engine, including the editors in both the target and
execution configurations. A `GodotEngineBuild` subcommand for any of these
engines means the single-action path ran.

On Linux x86-64, also request [Lichtpost's separate symbols](../../rules_godot/examples/linux/README.md#separate-debug-symbols).
The build test requests the release. Fetch the companion archive explicitly
with the same toolchains.

```sh
aspect exec -- bazel build --extra_toolchains=@androidndk//:all \
  --extra_toolchains=@autoload_rules_godot//toolchains:incremental \
  --output_groups=distribution,debug_symbols //examples/lichtpost:slim_linux_app
```

Extract the two archives separately. In the release directory run
`./game --headless -- --replay="$root/examples/lichtpost/tests/delivery.json"`
with `root` set to the absolute repository root. Compare the JSON after
`LICHTPOST_RESULT` to `expected` in the fixture. Repeat for `pipe.json` and
`fall.json`. Expect exit 2 for `invalid.json`. Petri's extracted `game` takes
`--headless --quit-after 3` for a startup check.

Match the shipped Lichtpost `game` SHA-256 against
`manifest.json`. Check that `.debug_info` is in `files/.debug/game.debug`
and that the stripped binary's `.gnu_debuglink` names that file and matches
its CRC. Use `addr2line` on the debug file to resolve `main`. Check
`DW_AT_comp_dir` with `readelf --debug-dump=info` on a `slim_runtime` object.
Expect `.` in place of the temporary compile sandbox.

After the tests on macOS arm64, compare both configurations of each editor.
The commands assume the default compilation mode and Bazel convenience
symlinks. Check the object trees before comparing the linked executables.

```sh
(
  set -e
  for package in examples/engines/simulation e2e/rules_godot/patched_engine/engines; do
    editor="bin/$package/editor__tool"
    target="bazel-out/darwin_arm64-fastbuild/$editor"
    exec_editor="bazel-out/darwin_arm64-opt-exec/$editor"
    diff -qr "$target.objects" "$exec_editor.objects"
    diff -qr "$target.direct" "$exec_editor.direct"
    cmp "$target" "$exec_editor"
  done
)
```

If `editor_help` differs, compare `files/source/editor/doc/doc_data_compressed.gen.h`
in both `.plan` trees. If `gray_scott_field` differs, check the source path
in each object with `strings`. A successful comparison covers these two
configurations on this host. It cannot establish remote cache reuse.

For the [patched products](#source-built-engine-applications), change
`disabled_classes` to `[]` in `e2e/rules_godot/patched_engine/classes.gdbuild`
and repeat the patched engine tests. Only `runtime_without_tree` should need new
engine actions. Expect `without_tree_test` to observe `tree=true` against its
old false expectation. Compare with `stable_runtime_test` by copying the
fixture's `tests/stable.json` over `tests/without_tree.json`. All five tests
should pass. Restore both files and verify that `Tree` disappears again
while `CodeEdit` stays available.

#### Execution and cache checks

Check local-only routing with the default local Xcode in `rules_godot/`.

```sh
bazel aquery --extra_toolchains=//toolchains:incremental --include_artifacts=false \
  'mnemonic("GodotEngine.*", //examples/engine:probe_template)'
```

Look for `no-remote` on Scan, Prepare and Link. Compile and Archive expand
during execution. Add `--execution_log_json_file="$OUT.json"` to a fresh
build of the small fixture and inspect `runner`, `remotable` and
`remoteCacheable` for all five mnemonics. Set `OUT` to a fresh absolute
path before running the build. Repeat on Linux x86-64 with the host C++
toolchain and no `RULES_GODOT_SDK_ID`. Expect local execution with
`remotable=false` and `remoteCacheable=false`. Adding
`--action_env=RULES_GODOT_SDK_ID=mutable-latest` to the compiler probe
build must fail analysis before any engine action runs.

For remote execution, start with the worker setup in the
[macOS example](../../rules_godot/examples/engine/README.md#reproduce-incremental-rbe)
or [Linux fixture](../../rules_godot/tests/engine/README.md#linux-toolchain-and-remote-cache).
Keep the platform, SDK and C++ toolchain flags. Add the incremental toolchain
and force all five strategies on a worker that supports them. For example,
on a configured macOS client with a matching advertised Xcode, set `RBE` to
the service endpoint and `OUT` to a new absolute output base. Run from
`rules_godot/`.

```sh
bazel --output_base="$OUT" build //examples/engine:probe_template \
  --extra_toolchains=//toolchains:incremental \
  --extra_execution_platforms=//examples/engine:mac_rbe \
  --remote_executor="$RBE" --remote_cache="$RBE" --noremote_local_fallback \
  --strategy=GodotEngineScan=remote --strategy=GodotEnginePrepare=remote \
  --strategy=GodotEngineCompile=remote --strategy=GodotEngineArchive=remote \
  --strategy=GodotEngineLink=remote --execution_log_json_file="$OUT.json"
```

Start with a cold remote cache namespace. Inspect the execution log for
each mnemonic, runner and cache result. Repeat with the same cache and a
fresh `OUT` for each of an unchanged build, a module body edit and an
include change. Compare command inputs and the program's result. A fixture
without archives cannot prove remote archive execution. A successful build
that only reads cache entries leaves worker execution unverified.

### A project's own add-on

The Linux smoke scenario keeps an add-on of its own beside its content, as a consumer
does: `main/addons/native_counter/` wraps a godot-cpp extension class in GDScript, the pack
includes it and a GdUnit suite in the project's `tests/` uses it. The add-on modules cover
add-ons that several projects share. On a Linux host:

```sh
bazel test //e2e/rules_godot/smoke/linux:project_addon_counts_test
```

autoload_gdunit's run tests also launch an intentionally failing suite and require the JUnit
report to keep the assertion's details, expected 5 versus actual 4:

```sh
bazel test //e2e/addons/gdunit/...
```

The mobile smoke paths `smoke/android` and `smoke/ios` package their own copy of the add-on.
From the repository root, run
`aspect exec -- bazel test --config=android --test_tag_filters=android //e2e/rules_godot/...`, or `ios` for iOS.

### Source-built engine applications

From the repository root on macOS arm64 with Xcode selected:

```sh
aspect exec -- bazel test --config=source-engine //e2e/rules_godot/patched_engine/tests:all
bazel aquery 'mnemonic("GodotEngineBuild|GodotPack", deps(//e2e/rules_godot/patched_engine/tests:all))'
```

The [source pins](../../engines.MODULE.bazel) select a 4.7 maintenance snapshot
for `stable_runtime` and a 4.8 beta archive for `beta_runtime`. Both use the same
patch and `BazelProbe` module. The startup tests verify the module's answer, the patched engine name
and Godot's minor version. The snapshot profile variants check that disabling a class in a
`.gdbuild` leaves `CodeEdit` available, while disabling advanced GUI removes both
`Tree` and `CodeEdit`. A separate source editor runs the same project headless.

`aspect work source-engine:full` runs the root's compatible tagged tests.
`aspect work source-engine` excludes the beta and profile variants.

With the default toolchain, a configured `godot_engine` target owns one SCons build action.
Consumers with the same engine target and configuration share that action.
A C++ module edit or a profile change reruns SCons for the affected variant.
For per-object reuse, see the [incremental checks](#incremental-engine-builds).
Content and packaging have their own actions. A consumer that builds an engine
with a separate native compile graph can give its artifact to `godot_prebuilt_engine`.
A macOS native archive supplies its link inputs through `CcInfo`.

The replacement ruleset's source ports cover the Android arm64 AAR and the arm64 iOS
Simulator archive. The mobile products in this root select their own native runtime and
packaging rules. For a focused mobile source build, use the commands in
[Petri's Android and iOS guide](../../examples/petri/README.md#build-for-android-and-ios).

### Packaged desktop application

The desktop smoke scenarios `smoke/linux` and `smoke/macos` each own a project with a C ABI
and a godot-cpp extension and an imported SVG texture, and are compatible with their own
host only:

```sh
bazel test //e2e/rules_godot/smoke/linux/... //e2e/rules_godot/smoke/macos/...
```

`app_boots_with_extensions_test` inspects the desktop archive and boots the exported
application, requiring both extensions to load and register their Godot class and the
imported texture to load from the pack. On macOS, `app_is_adhoc_signed_test` verifies the
archived bundle's ad hoc signature from `macos_application`.
CI's host jobs run them.

### Mobile artifact checks

The consumer mobile smoke tests use native packaging rules with stock Godot templates.
The tests select the required Android CPU or Simulator architecture:

```sh
aspect exec -- bazel test --config=android //e2e/rules_godot/smoke/android:bundle_packages_extension_and_pack_test
bazel test //e2e/rules_godot/smoke/ios:static_app_links_extension_test
```

| Tag | Application | Checks |
| --- | --- | --- |
| `android` | arm64 App Bundle | Java Activity and AppAuth plugin, Maven classes, manifest, native libraries and uncompressed PCK |
| `ios` | stock x86_64 Simulator application | statically linked entry point, packaged PCK and privacy manifest |

### Browser application

The Web smoke tests serve a stock distribution in installed Chromium, with an isolated
profile and a loopback listener for the engine exit event. Run from the repository root:

```sh
bazel test //e2e/rules_godot/smoke/web/...
```

Use `--test_env=CHROME_BIN=/path/to/chromium` to select a Chromium binary explicitly.

### Cache reuse and invalidation

Use `bazel cquery` to compare configured dependencies and `bazel aquery` to compare
action inputs. Compare execution logs when the task needs the list of actions an edit reran.
See the [verification architecture](verification-architecture.md#verifications-without-precedent).
