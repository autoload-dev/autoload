# Gazelle for Godot

The repository's Gazelle language `godot` ([tools/gazelle/godot](../../tools/gazelle/godot))
writes the BUILD declarations of Godot projects and their content. Projects on the replacement
ruleset use `godot_content` and `godot_import`. Embedded-ruleset projects use `godot_resources`
and get a `gdunit_test` for each package of GdUnit suites. Packs, applications, editor views,
extensions and add-ons stay hand-written. It runs with the
ruleset's `bzl_library` generation (see [generated BUILD declarations](verification-recipes.md#generated-build-declarations)):

```sh
bazel run //tools/gazelle:update      # write the BUILD files
bazel run //tools/gazelle:check       # fail with the difference where one is stale
```

The run `//tools/gazelle:root` covers `examples/` and `e2e/` of the root module. The root
[BUILD file](../../BUILD.bazel) holds its directives.

## Projects using the replacement ruleset

Gazelle generates this API by default. For projects with assets that Godot imports,
put the editor label in the BUILD file beside `project.godot`. Subpackages inherit it.

```starlark
# gazelle:godot_import_editor @godot_stock//:editor
```

Gazelle generates `godot_project(config = "project.godot")` with dependencies on the
resources its settings name, such as the main scene and autoloads. It generates
`godot_content` for ordinary resources and `godot_import` for importable assets. An import's
`srcs` names its roots. Its `inputs` holds the corresponding sidecars and same-package glTF
companions. Assets whose sidecars name the `keep` or `skip` importer stay ordinary content.
A generated target in a subpackage has its project-relative `prefix`. Gazelle combines
static dependencies and literal `FileAccess` references into `deps` in the replacement API.

Keep a dynamic dependency in `deps` with `# keep`. Targets with custom `prefix`,
`strip_prefix` or `remap` mappings stay hand-written. A package with opaque `srcs` or import
`inputs` stays hand-written because Gazelle cannot determine which files those expressions
claim. Add resolve directives for manually mapped paths that other packages need to infer.
Declare the replacement GdUnit adapter and its test targets by hand.

To re-enable generation on a migrated project, give its replacement `godot_project` the
unaliased public load and replace transitional source-list wrappers with literal
`godot_content` and `godot_import` declarations when the embedded consumers no longer use
them. Preserve additional pack entries, such as license files, with explicit project or
content dependencies and `# keep`. Run Gazelle once to write the declarations, then use
`//tools/gazelle:root_check` to check the result.

## What it declares for embedded-ruleset projects

Projects that still use the embedded module select it explicitly at their root:

```starlark
# gazelle:map_kind godot_project godot_project @autoload_rules_godot//godot:defs.bzl
```

**Packages.** The language works inside Godot projects only: below a directory that holds a
`project.godot`, without the directories Godot skips (those with a `.gdignore`, hidden ones and
nested projects, which are projects of their own). A project's directory always becomes a
package. Every other directory is a package only when it holds a BUILD file: the language never
creates one there, and the files of a directory without one belong to the nearest package
above. Adding an empty `BUILD.bazel` draws a
[package boundary](../../rules_godot/docs/public/project-layout.md#build-files-and-package-boundaries);
the next run fills it.

**Resources.** A file is a resource when its format is one Godot loads (scenes, scripts,
resources, shaders, images, audio, fonts, models), when it has a sidecar, such as a script of
another language with its `.uid`, or when a file of its package names its `res://` path. Its
sidecars always go with it. The resources of a package form import units:

| Import unit | Files | Name |
|---|---|---|
| An asset | An importable file with its `.import`, a glTF with its buffers and images | The file's stem, such as `gardens_far` for `gardens-far.png`; with the format where another unit has the name |
| The suites | The scripts that extend `GdUnitTestSuite` | `suites` |
| A directory | The other resources of the package's directory or of a subdirectory without a package | The package's name; `fixtures` in a package of suites; `resources` in a project's own package; a subdirectory's path below the package, such as `courier` |

Each `godot_resources` target has `prefix` set to its package's directory relative to the
project, so that its files appear at their places in the project.

**Projects.** `godot_project` is named after its directory and sets `project_file`. A new BUILD
file of a project also makes the project visible to the packages below it.

**Tests.** A package with suites gets a `gdunit_test` named after the package, or `tests` in a
project's own package, which names the project and runs the units that hold suites. It gets none
when a `gdunit_test` of the package already runs some of its suites but not all, or where
`# gazelle:godot_gdunit_test disabled` applies.

## Attributes it owns

| Kind | Attributes the language sets | Left to a person |
|---|---|---|
| `godot_resources` | `srcs`, `prefix`, `strip_prefix`, `deps`, `runtime_deps` | Every other attribute, such as `visibility`, `testonly`, `tags`, `resource_paths`, `import_inputs` and `runtime_references` |
| `godot_project` | `project_file`; `visibility` in a new BUILD file | Every other attribute, such as `main_scene`, `settings` and `deps` |
| `gdunit_test` | `project`, `suites` | Every other attribute, such as `size`, `tags` and `shard_count` |

Gazelle replaces an owned attribute and keeps the others. It deletes a `godot_resources`
target whose files are all gone.

## Dependencies

`deps` lists the targets that provide what a unit's files reference when Godot loads them:

- a `.tscn` or `.tres` file's external resources, by `path` and by `uid`;
- a script's `extends "res://…"`, its literal `load()` and `preload()` paths and UIDs, its
  `@icon`, and every name that may be a global class, from `extends` to type hints and calls;
- a shader's `#include` paths.

`runtime_deps` lists the targets that provide the files a script reads with `FileAccess` from
a literal `res://` path. Paths a script builds at runtime, such as a `load()` of a variable,
stay undetected and are declared by hand.

Gazelle's [scanner](../../tools/gazelle/godot/scanner.py) reads source files for dependency
inference. The embedded ruleset also checks the declarations at build time
([detected references](../../rules_godot/docs/public/resources.md#detected-references)).

A target provides the `res://` paths and UIDs of its files and the global classes their
`class_name` declares. An extension provides its `resource_path` and the classes that the C++
sources register (`register_class<…>`, `GDREGISTER_CLASS(…)`) of the targets its `library`
reaches in the package through `library` and `deps`, in every branch of a `select()`; an add-on
provides every path below its `directory`. Paths and class names hold within one project:
a reference resolves to a target of the referencing project, or to one outside every project,
such as an add-on, never to another project's. A built-in class resolves to nothing.

When several targets provide a reference, such as a class that two builds of one extension
register, the target keeps the one its `deps` or `runtime_deps` already name; without that
choice it gets none, and a message asks for it. A format can need a target that no file names, such as the
extension of a script language: `# gazelle:godot_format_dep .dart //path/to:extension` adds
it to every unit that holds a file of the format, and resolves a reference to a file of the
format that no target provides, such as a script the extension compiles, to it. A
directory's directives for a suffix replace those it inherits for that suffix.

## A person's choices

- **Grouping and names.** A `godot_resources` target keeps the files its `srcs` list,
  whatever its name; new files join the unit their kind gives them. Splitting a unit or
  renaming a target is an edit the next run preserves. A file that a target of another kind
  lists, such as a `godot_addon`, belongs to no unit. Labels and generated files in `srcs` stay.
- **`# keep`.** On a target, Gazelle leaves the whole target alone; on an attribute, that
  attribute; on one entry of `deps`, that entry, such as an umbrella dependency the files do not
  reference. The language resolves nothing for a kept `deps` or `runtime_deps`, so a
  reference that several targets provide reports nothing there. Gazelle resolves the
  generated target before it merges it into the existing one, so the language reads the
  `# keep` of the existing target while it generates.
- **Renamed projects and tests.** A `godot_project` matches by `project_file`, a `gdunit_test`
  by `suites`, so either may carry another name.
- **Opaque `srcs`.** A package with a `godot_resources` target whose `srcs` is no list of
  strings, such as a `glob` or a concatenation, keeps its resource targets as they are.

## Directives

| Directive | Effect |
|---|---|
| `# gazelle:godot_extension enabled\|disabled` | Whether the language declares anything in this directory and below |
| `# gazelle:godot_gdunit_test enabled\|disabled` | Whether it declares GdUnit tests there |
| `# gazelle:resolve godot class <Name> <label>` | The target that provides a global class, such as an add-on module's extension class |
| `# gazelle:resolve godot res res://<path> <label>` | The target that provides a resource path |
| `# gazelle:resolve godot uid uid://<id> <label>` | The target that provides a UID |
| `# gazelle:resolve_regexp godot res <regexp> <label>` | The target that provides every matching resource path |
| `# gazelle:godot_format_dep <suffix> <label>` | A target that the files of a format need, such as `.dart //path/to:extension` for a script language |

The resolve directives are Gazelle's own; `class`, `res` and `uid` are the kinds of reference.
A directive takes precedence over the index. Gazelle's `map_kind` applies to the three kinds.

## Design

- **Placement.** The language and the Python scanner are part of the root module. The
  scanner owns the dependency information Gazelle needs from source files. Its lexer and
  reference handling came from the embedded ruleset's resource scanner. The Go language uses
  Gazelle's module mappings for the generated loads.
- **Reference scanning.** As in the Gazelle plugin of rules_python, the language starts the
  scanner once on its first scan, sends one JSON line per package, reads one line back and
  stops the scanner after resolving dependencies. The scanner is a `py_binary` found in the
  Gazelle binary's runfiles. `GAZELLE_GODOT_SCANNER` selects another program with the same
  protocol.
- **Gazelle version.** It is written against Gazelle 0.51.3, the version of the root module.
  There the packages `rule` and `label` are already aliases of the `v2` module, while
  `language`, `config` and `resolve` have no `v2` form yet. Gazelle 2.0, in beta, moves load
  information onto `KindInfo`, passes a directory cache to `Imports` and `Resolve` and makes
  `GenerateResult.Imports` optional; moving changes the language's entry points, not its
  scanning, grouping or resolution.

## Tests

[scanner_test.py](../../tools/gazelle/godot/scanner_test.py) tests scanning and its protocol.
`//tools/gazelle/godot:generation_test` runs Gazelle over each tree in
[testdata](../../tools/gazelle/godot/testdata) and compares the BUILD files it writes with
the trees' `BUILD.out` files. `second_run_test` uses the embedded and replacement project
fixtures' `BUILD.out` files as input so any second-run change fails the test. After an intended change of the output,
`UPDATE_SNAPSHOTS=true bazel run
//tools/gazelle/godot:generation_test` rewrites the expected files.
