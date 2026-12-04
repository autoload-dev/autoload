# autoload_rules_godot

Autoload's third-party Bazel module builds Godot projects as Bazel targets.
In an application's `MODULE.bazel`, use
`bazel_dep(name = "autoload_rules_godot", version = "<published-version>")`
for a version available in your Bazel registry. To use a local copy, follow
one of the local Bzlmod override examples below.

Content producers name resources under `res://`. A base pack, an editor workspace, a framework test and each native
product can consume the same project. An engine label selects a stock binary
or a source build with project-specific modules.

## Build a first pack

Use Bazel 9.3.3. Both quickstarts resolve the ruleset from the enclosing
directory with a local Bzlmod override.

### From a source checkout

From the Autoload repository root, first run `cd rules_godot`. In a
standalone ruleset checkout, start at its root.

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

A project owns `project.godot`. The default resolves in the calling BUILD
package. The following two targets produce a standalone PCK and its inventory.

```starlark
load("@autoload_rules_godot//godot:defs.bzl", "godot_pack", "godot_project")

godot_project(name = "game", srcs = ["main.gd", "main.gd.uid", "main.tscn"])
godot_pack(name = "base", project = ":game")
```

A normal file dependency on `:base` sees one PCK. A typed consumer can read
`GodotPackInfo`. A `filegroup(output_group = "inventory")` exposes the release
inventory to other tools.

## Explore the source checkout

The full examples and tests below are available in a standalone ruleset
checkout or under `rules_godot/` in the
[Autoload source repository](https://github.com/autoload-dev/autoload).
For a module release's full examples, use its matching Autoload source tag.
Run the following command blocks from the ruleset root.

## Build and test the stock macOS application

The desktop and editor examples use Godot 4.7.2. On macOS, point the
preparation script at the official macOS universal editor
ZIP and the export templates TPZ. It verifies the editor archive, preserves
its signed app bundle and verifies the extracted release executable.

```sh
python3 examples/stock/prepare.py /path/to/Godot_v4.7.2-stable_macos.universal.zip /path/to/export_templates.tpz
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
| Compose content, qualify DLC or consume provider fields | [Public API](docs/api.md), `examples/stock/BUILD.bazel` |
| Fetch an official editor without building from source | [Bzlmod setup](docs/stock-editors.md) |
| Import with a plugin, run an export hook, edit the project or run GdUnit4/GUT | [Editor and test contracts](docs/editor.md), `examples/editor/BUILD.bazel` |
| Compile a module into a custom Godot runtime | `examples/engine/README.md` |
| Bind a desktop GDExtension | `examples/desktop_extension/README.md` |
| Build an iOS application, Android APK/AAB or Web distribution | `examples/platforms/README.md` |
| Use a source template with a native host | `examples/engine/ports/README.md` |
| Supply a build toolchain | [Driver protocol and conformance fixture](docs/driver.md) |
| Inspect the evidence and its limits | [Acceptance results](docs/verification.md) |

`godot_linux_distribution` exposes one release TAR.GZ per ABI. Linux
products support `bazel run` and their startup tests unpack the archive.
Both macOS product paths use `macos_application`. Stock uses the pre-signing
hook and custom engines supply native link inputs through `godot_apple_link`.

Native application rules own SDK dependencies, manifests, signing and final
packaging. Platform inputs can be prepared independently. For Android,
`--config=android` selects the local SDK/NDK toolchains for those builds.

## Inspect configured boundaries

```sh
bazel query 'deps(//examples/stock:desktop, 2)'
bazel cquery //examples/stock:base --output=files
bazel cquery //examples/stock:released_inventory --output=files
bazel aquery 'mnemonic("GodotPack", deps(//examples/stock:desktop))'
bazel test //tests/api:contract_test
```

A pack propagates its profile to its project or DLC inputs. The host → pack
edge uses the consumer's ordinary target configuration. A `select()` below
that edge may change the content when building for another target platform.
Use the inventory digest to compare bytes, configured targets and actions
to compare build graphs, and an execution log to establish actual cache hits.
