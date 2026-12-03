# Verification hosts

Read this page when deciding which tests a change needs locally, preparing a change for review, or changing
verification tooling. The [verification policy](verification.md) owns timing, TDD and reuse;
[recipes](verification-recipes.md) describe setup and individual fixtures.

## Supported verification matrix

This is the maintained representative verification set, not a Cartesian product. Product
support and acquisition availability remain in [platform setup](../../rules_godot/examples/platforms/README.md),
[versions](../../rules_godot/docs/verification.md) and [engines](../../rules_godot/README.md). A missing matrix cell
creates no automatic obligation to add it. Do not infer that all CPUs or upstream
Godot features are covered from one passing cell.

| Target / workflow | Where it runs | Representative engine/configuration | Required evidence when affected |
|---|---|---|---|
| Linux desktop: ruleset behavior and desktop app | Linux CI; local Linux for focused feedback | CI runner CPU, pinned prebuilt engine; default build configuration | Selected desktop tests, example checks/suites and exported-app assertions |
| macOS desktop: ruleset behavior and desktop app | macOS CI; local macOS for focused feedback | Host CPU, pinned prebuilt engine; default build configuration | Selected desktop tests, example checks/suites and exported-app assertions |
| Source-built engines | Source engine workflow: macOS ARM64 CI with Xcode and the Android SDK/NDK, and Linux CI for the cases Linux can build; local Mac for focused feedback | The stable and next-minor preview engines `patched` and `patched_beta`, with the patch/module fixture; the ruleset's tests tagged `source_engine` | Build and headless execution of the consumer's patched-engine apps; build-output tests of apps with source-built Android and iOS engines |
| Android packaging | The ruleset's tests in the Linux and macOS host jobs, with SDK/NDK and Java 21; the consumer's tests tagged `android` in the Linux job | Stable and preview prebuilt engines; ARM64 baseline; dedicated ARM64+x86_64 bundle case, each selected by its test's transition | APK/AAB build-output tests and platform library contracts in the ruleset; the consumer's Android smoke bundle |
| Android release symbols | The host jobs, with Android packaging | Optimized native compilation, debug information and stripping, selected by the test's transition | Match retained symbols/Build IDs/DWARF to delivered libraries |
| iOS packaging | macOS CI with Xcode, local Mac for focused feedback: the ruleset's tests in the macOS job; the consumer's tests tagged `ios` in the macOS job | Stable prebuilt x86_64 Simulator and prebuilt unsigned ARM64 device link in the ruleset; source-built ARM64 Simulator in the Source engine workflow | Build-output tests of configured products; the consumer's iOS smoke app; a device link is not a provisioned device IPA |
| iOS release symbols | The macOS job, with iOS packaging | Optimized build, stripping and dSYM, selected by the test's transition | Match executable/dSYM UUIDs and expected native libraries |
| Web applications | The Linux and macOS host jobs, with a Chromium browser (preinstalled on the macOS runner image, installed by the Linux job's setup) | Stable and preview prebuilt web templates, without threads | The ruleset's build-output test that compares the web export with Godot's own; the consumer's web smoke app, which starts in the headless browser and exits with its own code |
| Mobile operating-system behavior | Matching Android device/emulator or iOS device/simulator | One representative environment for the changed operating-system behavior | Focused runtime acceptance only if that behavior or explicit feature acceptance requires it |
| Signing/distribution | Appropriate identity, provisioning and environment | Configuration explicitly selected for the task | Only the signing/distribution operation in scope; never infer Store acceptance |

Each test runs in the host jobs that its tags select. The Android and iOS mobile artifact tests
run in jobs with their SDKs. The [Source engine](#source-engine-workflow) workflow selects the
root module's `source_engine` tests. Locally, `aspect work source-engine` selects
`--config=source-engine-main`, which excludes tests tagged `source_engine_extended`.

The web tests that start an application run it in the host's Chromium browser, which is no
declared input: Bazel caches their results against the application, not the browser, so a
browser update reruns none of them. A run that must cover a new browser passes
`--nocache_test_results`.

The matrix separates **host**, **operating system of the application**, **CPU/ABI**,
**engine origin and version**, **build mode/optimization/symbols**, **execution venue** and
**device class**.
They are not independent in every combination: Apple tooling requires macOS; an engine archive
supplies runtimes for specific platform slices; a device link does not require running that device. Add a combination
only when it covers a distinct supported failure mode or explicit acceptance requirement.
Do not multiply every test across all dimensions.

Linux ARM64 and macOS Intel acquisition support does not imply dedicated CI execution for
every editor platform. Windows hosts, Windows and Web applications and .NET/C# have no routine
verification commitment here. There is no default mobile GdUnit/device automation or
visual/manual desktop gameplay gate.

Engine compatibility uses the pinned stable release and pinned next-minor preview, not every
accepted patch/minor version. Engine acquisition/configuration changes require the relevant
archive, generator and build contracts; changing an extension API baseline requires its extension
compatibility checks. Package/symbol cases cover their specific contracts without replaying
all source suites in every release configuration.

## Host jobs and execution

CI runs both host jobs on every run: pull requests, the merge queue and a manual dispatch.
Bazel's caches keep unchanged work cheap. [CI](../../.github/workflows/ci.yml) has one job
per host, each `aspect ci <host>`: `linux` and `macos`. Each starts with the Android SDK's
setup; `linux` then runs the formatter, the checks that are no Bazel tests (Gazelle's
and the conventions tool's), `bazel build --config=lint` over every target and the
[file lint](verification-recipes.md#the-file-lint) over every file. Bazel selects
each host's tests by tag: the configs `ci-linux` and `ci-macos` of
[shared.bazelrc](../../shared.bazelrc) run every test with `--build_tests_only` but those
tagged `source_engine` and those of the other host's mobile operating system. A test that
needs Linux's Android toolchains is tagged `android`, one that needs macOS's iOS toolchains
`ios`. Their tests can inspect the shipped archive. Tests without either tag run on both
hosts where compatible. See the [mobile artifact checks](verification-recipes.md#mobile-artifact-checks).
The root module and the
ruleset each run one `bazel test`, one after the other, the root module's over its add-on
modules too: two servers that fetch the same repository at once can fail to move it into the
shared repository contents cache. Both hosts also run the standalone ruleset's
fixture-independent API, pack, native descriptor and editor tests in its own workspace
(`aspect work replacement:fast`). The replacement's editor and engine examples depend on
separately prepared fixtures. On Linux the formatter, the checks that are no Bazel
targets, the lint check of every target and the file lint run first; the add-on generator's self-test
follows in a server of its own: it tests a fresh module with `--config=ci-<host>` and, on
Linux, its `bcr/smoke` module. Last, the macOS job runs every registry test
module in place with the rules of the checkout (`python3 -m tools.ci.release_archive
--in-place`), so that a break shows before a release does;
[develop.axl](../../.aspect/develop.axl) says why only there. The merge queue requires both
jobs, `Linux` and `macOS`, by name. The matrix fails fast: the first job to fail cancels the
other, so it frees its runner and the merge queue removes the entry without waiting for the
slower job; the work it finished stays in Bazel's caches.

The named work lives in [`tools/ci/work.py`](../../tools/ci/work.py): the pieces that are no
single Bazel command, such as the Android SDK's setup, the add-on generator's self-test and
the source-engine cases; the checks are `aspect` tasks of their own. Locally, `aspect ci <host>`
runs a host's job, `aspect work <name>...` single pieces, and `aspect work` lists them. Where
a piece is one Bazel command, the documentation shows that command instead. The
[tiers](../../shared.bazelrc) `fast` (no test tagged `godot_process`, `source_engine`,
`android`, `ios` or `emscripten`) and `all` (every test but those tagged `source_engine`) select the
tests of `aspect tests --tier=<tier>`. The pre-push hook runs the checks and the `fast` tier,
as the [verification policy](verification.md#when-to-verify) describes.

Work that needs the Android SDK provisions the pinned SDK first and must not silently succeed
because it was invoked on an unsuitable host. `--build_tests_only` finds new test targets
without building unrelated app targets; Bazel still respects manual tags and platform
compatibility.

Each application of `examples/` and each add-on module's examples build and test in the same
jobs. An example project that builds an application has an `app`,
and its Android and iOS releases are tests tagged `android` and `ios` ([add-on guidance](../../addons/AGENTS.md#tests-and-ci)).
Their iOS tests follow the Apple host policy below.

Python's lint is a Bazel check: `--config=check` adds the aspect `python` of
[tools/lint/check.bzl](../../tools/lint/check.bzl) to a build or test, which runs Ruff and
ty on each Python target the build reaches through `deps` and fails it with their reports.
`bazel build --config=lint` builds only the check's stamps, in the root module with its
add-on modules and in the ruleset, whose targets need the Android NDK to be analysed. An add-on
module's Python target needs the tag `lint-genfiles`, without which rules_lint would skip its
sources from the root module; the check fails on one without it. Files without targets of their own, such as Markdown, GDScript
and shell scripts, are linted by the [file lint](verification-recipes.md#the-file-lint).

### Source engine workflow

The [Source engine](../../.github/workflows/source-engine.yml) workflow runs the root module's
`source_engine` tests on macOS and Linux. Bazel skips targets incompatible with each host.
The Apple silicon job covers the explicit patched engine fixtures and the macOS example
products. Linux covers the examples' Linux source-engine paths.

The root module's Fabric Xcode configuration selects Xcode for Apple toolchain
actions. SCons engine actions have a separate SDK identity.

To enable remote engine builds, add an `sdk-image` property to the Fabric worker
with the `sha256:<digest>` of its pinned VM image. Apply the Fabric configuration
first so NativeLink registers the property for exact matching. Verify dispatch for
the matching digest and rejection for a different digest with a fresh Bazel output
base for each check. Then set the repository Actions variable `MACOS_FABRIC_SDK_ID`
to the same digest. The workflow adds that digest to the engine action key and
uses it to select a remote worker. Without the variable, the job builds engines
in the CI VM and uses Fabric for other remote-capable actions.

The workflow runs on a pull request whose changes reach those tests, on the `source-engine`
label and on manual dispatch. The watched paths include the pinned source archives,
the replacement engine build code, example engines, the patched fixture and the named
CI work. The watcher also finds packages with a `source_engine` test.
[See the change detector](../../tools/ci/source_engine_changes.py).

`aspect work source-engine` selects the local subset. The full job adds the beta archive and
the two profile variants. Use [the source-built engine recipes](verification-recipes.md#source-built-engine-applications)
for individual cases and for the source mobile port coverage.

### Apple hosts

The work that needs a macOS runner is the macOS job, with the iOS apps, and the Source engine
workflow's macOS job, with the patched-engine scenario and the macOS example products.
Both jobs run on the self-hosted runners labeled `macos-ci`: four runners in one macOS VM
that keep their tools and repository cache on their own disk between jobs. The runner's
system Bazel configuration routes remote-capable actions to the host's build fabric, sharing
its workers and action cache with the host's own builds. The root module's
[`.bazelrc`](../../.bazelrc) adds `fabric-xcode` to `fabric` so Bazel selects an Xcode
available to both the runner and the workers. The private repository `autoload-dev/macos-ci`
sets up the VM, its runners and the Fabric client, including the published Xcode configuration.
CI runs the macOS job like the Linux job, on pull requests and in the merge queue.
CI's `Linux` and `macOS` jobs are the merge queue's required checks: a pull request
whose jobs fail there leaves the queue and does not reach main. The ruleset of main, which
requires the merge queue and those checks, is managed in the repository settings. Main receives the merge group's commit unchanged, so its
checks show on the commit and a push to main runs no CI. The merge queue also saves the
caches that later runs read, such as the Linux job's repository cache: Blacksmith's branch
protection for the Actions cache and sticky disks is off, so every branch reads a merge
group's entries.
