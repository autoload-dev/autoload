# autoload_rules_godot

Autoload's third-party Bazel module builds Godot projects as Bazel targets.
In an application's `MODULE.bazel`, use
`bazel_dep(name = "autoload_rules_godot", version = "<published-version>")`
for a version available in your Bazel registry. For a release outside the
registry, use the matching `archive_override` from the
[Autoload release notes](https://github.com/autoload-dev/autoload/releases).
The checkout and archive quickstarts use a local Bzlmod override.

Content producers name resources under `res://`. A base pack, an editor workspace, a framework test and each native
product can consume the same project. An engine label selects a stock binary
or a source build with project-specific modules.

## Build a first pack

Use Bazel 9.3.3.

### From a source checkout

From the Autoload repository root, first run `cd rules_godot`.

```sh
(
  cd examples/consumer
  bazel build //game:base //game:inventory
  python3 check.py bazel-bin/game/base.pck bazel-bin/game/base.inventory.json
)
```

The check inspects the PCK and its inventory. The consumer builds a generated
asset tree and exercises a cross-package remap and two contributions to one resource.

### From an extracted Autoload module release archive

Start at the top level of the extracted archive and use its small registry
consumer at `bcr/smoke/`.

```sh
(
  cd bcr/smoke
  bazel test //:pack_smoke_test
)
```

Bazel builds `bazel-bin/pack.pck` in the smoke workspace and reports a passing
test after checking the pack.

### In your own project

Put this `BUILD.bazel` beside `project.godot` in a project containing
`main.gd`, `main.gd.uid` and `main.tscn`. Use your own project file names in
`srcs`.

```starlark
load("@autoload_rules_godot//godot:defs.bzl", "godot_pack", "godot_project")

godot_project(name = "game", srcs = ["main.gd", "main.gd.uid", "main.tscn"])
godot_pack(name = "base", project = ":game")
```

From that Bazel package, run `bazel build :base` to produce `base.pck`.
Request the `inventory` output group with
`bazel build :base --output_groups=+inventory` to also write
`base.inventory.json`.

A normal file dependency on `:base` sees one PCK. A typed consumer can read
`GodotPackInfo`. A `filegroup(output_group = "inventory")` exposes the release
inventory to other tools.

### Open the project in Godot

Add the [stock editor setup](docs/stock-editors.md) to `MODULE.bazel`, then add
`godot_editor` to the existing `load()` in your BUILD file and declare the
target below. Run `bazel run :edit` from that package.

```starlark
godot_editor(name = "edit", project = ":game", editor = "@godot_stock//:editor")
```

See the [editor guide](docs/editor.md) to run the game headlessly or manage
local editor state.

## Explore the source checkout

The full examples and tests are under `rules_godot/` in the
[Autoload source repository](https://github.com/autoload-dev/autoload).
For a module release's full examples, use its matching Autoload source tag.
Run the following command blocks from `rules_godot/`.

## Build and test the stock macOS application

The editor examples fetch pinned Godot 4.7.2 through `@godot_stock//:editor`.
To test the macOS application, provide the official export templates TPZ.
The preparation script extracts and verifies the universal release executable.

```sh
python3 examples/stock/prepare.py /path/to/Godot_v4.7.2-stable_export_templates.tpz
bazel build //examples/stock:desktop
bazel test //examples/stock:startup_test //examples/stock:dlc_test
bazel build //examples/stock:base --output_groups=+inventory
```

The startup test extracts the signed ZIP from `macos_application`, verifies
the PCK in the bundle and runs the archive executable in a fresh user directory. It
checks the scene's JSON result. The DLC test also verifies the installed
base digest, mounts the download, resolves its UID and global class, and
checks a resource already loaded from the base. The manual
`//examples/stock:missing_greeting_test` exercises the missing-resource case.

See `examples/stock/README.md` for macOS signing and Launch Services and
`examples/linux/README.md` for the Linux x86_64 stock product.
[Official Godot 4.7.2 artifacts](https://github.com/godotengine/godot-builds/releases/tag/4.7.2-stable).

## Choose an entry point

| Task | Example and contract |
| --- | --- |
| Compose content, choose a profile or package DLC | [Composition guide](docs/api.md) |
| Look up a public rule, provider, or toolchain | [Starlark API index](docs/api-index.md) |
| Fetch an official editor without building from source | [Bzlmod setup](docs/stock-editors.md) |
| Import with a plugin, run an export hook, edit the project or run GdUnit4/GUT | [Editor and test contracts](docs/editor.md), `examples/editor/BUILD.bazel` |
| Compile a module into a custom Godot runtime | `examples/engine/README.md` |
| Bind a desktop GDExtension | `examples/desktop_extension/README.md` |
| Build an iOS application, Android APK/AAB or Web distribution | `examples/platforms/README.md` |
| Use a source template with a native host | `examples/engine/ports/README.md` |
| Supply a build toolchain | [Driver protocol and conformance fixture](docs/driver.md) |

`godot_linux_distribution` exposes one release TAR.GZ per ABI. Linux
products support `bazel run` and their startup tests unpack the archive.
Both macOS product paths use `macos_application`. Stock uses the pre-signing
hook and custom engines supply native link inputs through `godot_apple_link`.

Native application rules own SDK dependencies, manifests, signing and final
packaging. Platform inputs can be prepared independently. For Android,
`--config=android` selects the local SDK/NDK toolchains for those builds.

## Incremental engine builds

To cache native objects independently for Linux or macOS, select the
incremental driver for a build of your existing `godot_engine` targets.
For example, from the ruleset checkout on Apple silicon run

```sh
bazel build --extra_toolchains=@autoload_rules_godot//toolchains:incremental \
  --subcommands //examples/engine:probe_template
```

Change the return value in `examples/engine/custom_modules/build_probe/register_types.cpp`
and repeat. Look for one `GodotEngineCompile` for that file, plus
`GodotEnginePrepare` and `GodotEngineLink`. Restore the change afterwards.
In a consumer workspace, use the same flag with your application target.
The default toolchain and other target operating systems keep the single
`GodotEngineBuild` action.

Bazel schedules each C, C++, Objective-C, Objective-C++ or assembly object
as a one-CPU action. SCons still plans the build, runs generators and
assembles the final products. Changes to the sources can rerun those steps.
The [driver protocol](docs/driver.md#incremental-engine-builds) describes
the plan and how to inspect it. Use the same toolchain selection on repeated
builds to reuse the compiled objects.

## Engine parallelism

With the default driver each configured editor or template runs one `GodotEngineBuild` action. For
local-only actions the default job count comes from `hw.logicalcpu` on macOS
or `nproc` on Linux, with one job if detection is unavailable. To give each
of two builds up to nine jobs on an 18-CPU Mac, run from the ruleset checkout

```sh
bazel build --local_resources=cpu=18 --repo_env=RULES_GODOT_ENGINE_JOBS=9 \
  //examples/engine:probe_editor //examples/engine:probe_template
```

The rule reports nine CPUs per action to Bazel's local scheduler. SCons
receives `-j9` and Android Gradle uses the same limit for `--max-workers`.
The bundled driver lowers both limits to the CPU count visible to the process,
including CPU affinity and Linux cgroup v2 quotas. Bazel's CPU estimate allows
overlap. For a strict aggregate limit, enforce it on the worker. If you reduce
`--local_resources=cpu`, set the per-action limit too. The rule cannot read
that flag or the number of free CPUs.

Actions eligible for remote execution default to one job, even when run
locally. Set `--repo_env=RULES_GODOT_REMOTE_ENGINE_JOBS=4` for a pool that
provides at least four CPUs per action. Configure that capacity on the
executor separately. Size the budget for the smallest eligible slot, since
an executor can expose more CPUs than the slot owns. An explicit local limit
also caps this value so the same request can run on local fallback.

With the incremental driver these limits apply to preparation and linking.
Bazel schedules the object actions under its own CPU and job limits.
Both settings take positive integers. Put the flags in a personal Bazel rc
file to reuse them. The effective budget is part of the engine request and
changing it invalidates that action. Automatic local CPU detection stays out
of remote requests.

## Inspect configured boundaries

```sh
bazel query 'deps(//examples/stock:desktop, 2)'
bazel cquery //examples/stock:base --output=files
bazel cquery //examples/stock:released_inventory --output=files
bazel aquery 'mnemonic("GodotPack", deps(//examples/stock:desktop))'
```

A pack propagates its profile to its project or DLC inputs. The host → pack
edge uses the consumer's ordinary target configuration. A `select()` below
that edge may change the content when building for another target platform.
Use the inventory digest to compare bytes, configured targets and actions
to compare build graphs, and an execution log to establish actual cache hits.
