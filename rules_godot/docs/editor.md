# Editor, import, editor export, and framework tests

All five rules are loaded from `@autoload_rules_godot//godot:defs.bzl`. The built-in
implementations use the ordinary upstream Godot CLI. Examples use stock Godot
4.7.2 on macOS ARM64; Linux launchers are available when the targets provide a
Linux editor. The generated POSIX launchers are not Windows launchers.

## Import and editor export

`godot_editor_plugin` puts its `config` at `root/plugin.cfg` and places its
`srcs` beneath that root, preserving paths relative to their Bazel package. Use
`deps` when the files need individually remapped locations. The root must be
under `res://addons/`. Plugin deps and bindings are authoring inputs and are
not implicitly runtime pack dependencies.

`godot_import` scans a fresh project using the `editor` from the import
execution configuration. The explicit `plugins` list replaces
`[editor_plugins]/enabled` in the staged config. `srcs` are the import roots;
`inputs` and label → `res://` entries in `remap` can supply supporting files
without exposing them as runtime output. `prefix` and `strip_prefix` apply
to the package-relative source and input files. The dependency authoring
closure is visible to the importer; redeclare the plugins required to load
that closure if it includes other custom formats. Use `deps` or `remap`,
not the workspace filesystem, to expose files outside the rule's package.
Put content that only needs to ship in the pack on `godot_project.deps`.
Changes to that content rebuild the pack without repeating imports that do
not need it. Keep any content the importer reads in its declared inputs.

The default outputs are a tree and its schema-1 path manifest. The downstream
`GodotContentInfo` exposes the sidecars and runtime files they reference, not
the original import roots or the whole `.godot` workspace cache. Its separate
authoring closure retains the original inputs. The runtime sidecar keeps the UID
Godot used during import, whether supplied by a declared sidecar or generated
by the editor. The pack indexes that UID at the logical source path so that
compiled scenes can resolve their external resources. The
[glTF regression test](../tests/import_uid/BUILD.bazel) loads a compiled scene
from its PCK and checks both its atlas UID and the material's texture.

An import inherits the pack's effective profile. Building the import directly
uses its own pinned profile if present, or the portable default. Two different
profile settings can configure the same import label independently. An
explicit incompatible pin fails during analysis. Texture profiles control
Godot's desktop (S3TC/BPTC) and mobile (ETC2/ASTC) import families. A custom
import or export hook can read the effective profile JSON from
`RULES_GODOT_CONTENT_PROFILE`; this does not inject arbitrary
`OS.has_feature()` flags into the editor.

`godot_export_pack` materializes the project authoring closure rather than the
controlled writer's payload closure. It uses exactly the named preset, a
fresh editor state, and the explicit plugin activation list. For folder-free
desktop presets, disabling unused VRAM compression options explicitly is
recommended. The preset's script export mode, custom feature tags, and
texture-format options must match the profile. Encrypted or unreadable PCKs
are not supported by this producer. The output inventory comes from the
actual PCK bytes and includes hook-produced files. Extra `inputs` are
available under `RULES_GODOT_EXPORT_INPUTS` at their workspace-relative path,
or under `external/<repo>/...` for a file from another repository. They are
not `res://` files unless declared in the project content. The staged
`export_presets.cfg` is reserved for the `presets` attribute.

The pinned editor can emit nondeterministic binary scenes when
`editor/export/convert_text_resources_to_binary` is enabled. The text
example explicitly disables that option. Third-party plugins can also add
nondeterministic data; inventory checking alone cannot prove reproducibility.
To reproduce a cold build, compare both PCK inputs and final SHA-256 across
independent output bases without a shared action cache.

For engine and extension checks, the editor's version and declared capabilities
are checked. Native authoring hosts also check the declared descriptor
against its staged bytes, then validate the selected shared library mode,
host ABI, descriptor selector, entry symbol, and destination. Native editor
bindings for a plugin can be declared on the plugin or the consuming rule.
A host needing a Windows launcher, C# project or custom SDK must supply and
qualify its own editor/tooling.

### Configure the editor execution platform

Import and export run the build driver in the `editor_build` execution group.
Bazel configures the `editor`, `plugins`, and `extensions` dependencies for the
same execution platform. To restrict this group to registered platforms with
a particular constraint, set
`exec_group_compatible_with = {"editor_build": ["//platforms:constraint"]}`
on the import or export target. The common `exec_compatible_with` attribute
constrains the default group. Use `editor_build.`-prefixed keys in
`exec_properties` for group-specific overrides.
[Execution groups in Bazel](https://bazel.build/extending/exec-groups)

## Public build driver requests

The tools toolchain uses `tool import --request FILE` and
`tool export-pack --request FILE`. Both schema-1 JSON requests contain
`entries` (the `file`, `path`, and `owner` fields), `manifests`
(`tree`, `manifest`, `owner`), and the ordered `plugins` list of
`res://addons/.../plugin.cfg` paths. `requires` holds the effective
capability IDs. `bindings` has the descriptor file, its logical `path`,
`entry_symbol`, `mode`, the native binary, and `target_abi`. The
`editor` executable, optional version string, optional `version_file`
and `api` identity files, and `profile` are explicit inputs.
All physical request paths are execroot-relative. Launch/test actions have
their own launcher manifest and do not invoke the build driver.

For import, `roots` names the subset of entries to collect, `config` may
be null, and `tree` and `manifest` name the required outputs. Export
requests carry `presets`, `preset`, the `extra_inputs` physical file and
workspace-relative path records, and the declared `pck` and `inventory`
outputs. The driver reports invalid paths and action errors with a nonzero
exit status; import/export are not tools that read undeclared workspace files.

## Editor workflow and source ownership

```sh
bazel run //examples/editor:edit
bazel run //examples/editor:edit -- --game --headless -- --once
bazel run //examples/editor:edit -- --view /tmp/rules-godot-view
# After closing Godot:
bazel run //examples/editor:edit -- --apply-edits /tmp/rules-godot-view
```

The default editor session opens declared worktree sources for live editing.
Godot saves changes to those files directly. After saving a declared file in
VS Code, switch back to Godot to see the change in the same session. For an
open scene, Godot may ask you to reload the file from disk.

A remapped source keeps its declared `res://` path in Godot and its original
path in the worktree. New scenes, resources, GDScripts, and shaders saved by
Godot land under the `godot_project` target's Bazel package at their `res://`
path. For example, `res://levels/first.tscn` in `//game:project` becomes
`game/levels/first.tscn`. Declare new files in Bazel so they are available in
the next run. Move or delete sources in the worktree and update their Bazel
declarations. If a new resource would overwrite an undeclared file, the
launcher reports the path to the saved copy in the retained view.
For a project from another Bazel repository, new resources stay in the view
and the launcher reports where to recover them.

Generated or external inputs, import output, and Godot's cache stay in the
temporary project view. When the editor target declares plugins, its project
settings stay in the view too. Edit the worktree's settings file to keep a
project settings change in that case.

The launcher removes the temporary project view when the run exits normally.
Forced termination can leave the view on disk. Each run has its own process
group for Godot and its preparation commands. Stopping the launcher also
stops descendants that stay in that group. Programs launched in a new session
or process group have a separate lifetime.

`--game` runs an isolated project view with the editor binary without
`--editor`; Godot's `--` separator and subsequent user arguments are preserved.
The launcher forwards other Godot arguments but reserves project/mode flags.
The launcher activates the target's declared `plugins` in the staged project
before headless preparation. Include any plugins already enabled in
`project.godot` in that list. A test editor target can activate its own plugins
through its declaration.

A file contributed at several `res://` paths through `remap` can appear at
each path in a game or test view and in a pack. Use a single editable path per
source in an editor session or with `--sidecars write`. The launcher reports
both paths before starting Godot when writeback would be ambiguous.

`--view DIR` creates a **new** retained view at `DIR/project`, suitable for
reopening with the same Godot version. Changes stay there until you run
`--apply-edits DIR`. Apply copies edits to declared worktree sources and
new `.uid` files next to tracked scripts or shaders. In `project.godot`,
it preserves the worktree's plugin activation while applying other settings.
Generated and external inputs, import output, and Godot caches stay in the view.

Apply stops before writing if it finds an edited source that also changed in
the worktree, a tracked source deleted in the view, or new project files that
need Bazel declarations. If it lists new files, copy them and the associated
edits to the worktree, declare the new files, and start a fresh view. To recover
a view created before file tracking was added, copy its edits manually. Delete
sources in the worktree and update their Bazel declarations. Close the editor
before applying and keep other processes from editing the same files during
apply. A successful apply updates the snapshot for subsequent edits.

### Choose where Godot stores saves and Editor Settings

The `--state-scope` option applies to the final editor or game process,
including a headless game or an editor launched with `--view`. The editor
uses `global` by default. With `bazel run`, `--game` defaults to `branch` on
a named Git branch, including before its first commit. A detached `HEAD` or
a workspace without a Git branch uses `local`. An explicit scope overrides
either default.

| Scope | Godot user data and Editor Settings |
| --- | --- |
| `branch` | Reuses this user's state for the named branch in this Git clone, across commits and linked worktrees. A separate clone starts with its own state. An explicit `branch` needs a named branch. |
| `local` | Reuses state from `.autoload_rules_godot/` in the Bazel workspace across launches and branch changes. The directory supplies its own Git ignore file. |
| `global` | Uses the user's normal Godot directories. Worktrees share Editor Settings and see the same game saves when their projects use the same `user://` location. |
| `session` | Starts with fresh user state and removes it when the run exits normally. |

```sh
bazel run //examples/editor:edit -- --game --state-scope=local
bazel run //examples/editor:edit -- --game --headless --state-scope=session -- --once
```

Place `--state-scope` before Godot's `--` separator. An already built
launcher invoked directly without Bazel's workspace context defaults to
`global` for the editor and `session` for `--game`. `branch` and `local`
require Bazel's workspace context.

`branch` state lives below `autoload_rules_godot/branches/` in
`~/Library/Application Support/` on macOS or `${XDG_STATE_HOME:-$HOME/.local/state}/`
on Linux. Its key is the resolved shared Git directory and the branch name.

This controls files such as game saves written to `user://` and Godot's
user-level Editor Settings. Godot keeps the `.godot` cache and local editor
metadata with the project view. `project.godot` follows the source ownership
rules described above. Preparation, build actions, and `godot_test` continue
to use isolated state.

### Keep import settings and UIDs in version control

Run the editor target in its normal project configuration. Godot prepares
the same staged project, including enabled plugins and native bindings.

```sh
bazel run //path/to:edit -- --sidecars write
bazel run //path/to:edit -- --sidecars check
```

`write` creates missing `.uid` and `.import` files beside their owned
checkout sources and prints the paths to declare in the corresponding
content or import targets. Existing checkout files retain their contents.
`check` exits with an error if Godot generated a sidecar missing from
the declared inputs. A package that enforces this in CI can wrap the editor
target in Skylib's `native_test` with `args = ["--sidecars", "check"]`.
Use the check when introducing assets or changing import settings. The
generated files carry the UIDs and import settings that Godot used.

## Framework adapter protocol v1

The framework-free core stages `project` plus `suites` into an isolated
writable directory. For a suite that exercises a native extension, include
its descriptor in the project or suite content and pass its shared binding
in `extensions`. The binding is selected for the machine that runs the test.
`editor`, the launcher and `adapter` are configured on
Bazel's **test execution group**. The core verifies the editor version and
invokes the public executable (with Bazel runfiles available) from the staged
project directory:

```text
adapter --project ABS_PROJECT --editor ABS_EDITOR --reports ABS_REPORT_DIR \
        --junit ABS_RESULT [--filter BAZEL_SELECTOR] \
        [--empty-selection ABS_MARKER] -- [test args...]
```

The adapter owns framework setup, any required test-only native files, an
initial editor `--import` if needed, interpreting `--filter`, executing
the tests, and producing the JUnit XML at `ABS_RESULT`. Core supplies
`--filter` only when Bazel sets `TESTBRIDGE_TEST_ONLY`. Arguments under
`--` are the rule's common `args` and Bazel's extra test args. A successful
adapter must exit zero with at least one non-skipped case and no
`<failure>` or `<error>` elements. The core copies the original XML
to Bazel's `XML_OUTPUT_FILE` when present, including on failure. Adapter
nonzero status is propagated.

Set `adapter_manages_selection = True` on adapters that implement Bazel test
selection. When sharding, the adapter reads `TEST_TOTAL_SHARDS` and
`TEST_SHARD_INDEX` and touches `TEST_SHARD_STATUS_FILE`, including for empty
shards. When a requested filter or shard selects nothing, the adapter may touch
the file supplied by `--empty-selection` and exit zero without creating JUnit XML.
A supplied JUnit report is always validated on success. A run that executed no
cases for another reason must still fail. Setting `shard_count` greater than
one requires an adapter that opts in. The launcher also rejects multiple
shards forced by Bazel for adapters that have not opted in.

The independent GdUnit4 (6.2.3) and GUT (9.7.1) examples download only pinned
public release sources, verify the SHA-256 on extract, and belong only to
their respective test closures. Each example accepts its exact suite basename
as the filter. Bazel fetches the pinned editor on demand. Prepare the
[macOS release template](../README.md#build-and-test-the-stock-macos-application)
before running the product tests.

```sh
python3 examples/editor/prepare_frameworks.py
bazel test //examples/editor:gdunit_test //examples/editor:gut_test
bazel test //examples/editor:gdunit_test --test_filter=ScoreTest
bazel test //examples/editor:import_product_test //examples/editor:import_tagged_product_test
bazel test //examples/editor:hook_product_test //examples/editor:hook_bytecode_product_test
bazel build //examples/editor:import_pack //examples/editor:hook_pack --output_groups=+inventory
```

The import product tests verify the declared factor (integer 42) and the
profile inherited by the same import target under both configurations.
The portable and bytecode exports both verify the hook-produced marker in
the actual release product. The example archives are optional and installed
locally, so the framework test targets are tagged `manual` but run normally
when selected explicitly. The examples also include intentional failures:
`//examples/editor:number_without_importer`,
`//examples/editor:incompatible_profile`,
`//examples/editor:gdunit_failure`, and `//examples/editor:gut_failure`.

References: [Godot CLI](https://docs.godotengine.org/en/stable/tutorials/editor/command_line_tutorial.html),
[Godot export preset source](https://github.com/godotengine/godot/blob/4.7.2-stable/editor/export/editor_export_preset.h),
[GdUnit4 v6.2.3](https://github.com/godot-gdunit-labs/gdUnit4/tree/v6.2.3),
[GUT v9.7.1](https://github.com/bitwes/Gut/tree/v9.7.1),
and [Bazel test execution groups](https://bazel.build/extending/exec-groups).
