# Build driver protocol v1

The public `godot_tools_toolchain` constructor selects the executable for six
build actions. A project can register its implementation in `MODULE.bazel`
with `register_toolchains("//build:godot_driver")`. Exec platform constraints
belong on the Bazel `toolchain` declaration. For example, an editor action
can run on Linux while its content is destined for Android.

```starlark
load("@autoload_rules_godot//toolchains:defs.bzl", "godot_tools_toolchain")

godot_tools_toolchain(
    name = "driver_v1",
    api_version = 1,
    tool = ":my_driver",
)

toolchain(
    name = "godot_driver",
    toolchain = ":driver_v1",
    toolchain_type = "@autoload_rules_godot//toolchains:tools_type",
)
```

Bazel invokes the tool as `my_driver <operation> --request <file>`. The
request is a UTF-8 JSON object with integer `schema: 1`. The table lists every
v1 build operation. A nullable member is represented by JSON `null`.
Readers can ignore additional members that leave the operation's semantics
intact. Extensions that require different behavior use the compatibility
handshake below.

Filesystem paths in a request are relative to the action's execroot.
Resource URIs begin with `res://` and name files in the staged project or in
the resulting PCK. Physical paths in tree manifests are relative to the
corresponding tree. Preserve the distinction between these three namespaces.
Bazel provides declared input files and tools with their runfiles. Keep
temporary state in an action-local directory, create every requested output,
and report errors via diagnostics and a nonzero exit status. Standard output
and standard error are ordinary build logs.

## Compatibility handshake

`api_version` stays at 1. Six build operations form the original v1 contract.
A driver for those operations can continue to process original v1 inputs.
For an extended request, Bazel calls the selected executable as
`tool capabilities --request FILE` before invoking the build operation. The
request file is the same schema-1 file the build operation will receive.
This read-only query prints one UTF-8 JSON object to stdout.

```json
{"schema": 1, "capabilities": ["export-prepared-imports", "import-sidecar-replacement", "linux-toolchain-actions", "macos-link-closure"]}
```

The driver can advertise any supported subset. Unknown names can be ignored.
A legacy driver can leave the query unimplemented. If the driver fails the
query or omits a required capability, the guard rejects the request before
invoking the build operation. The guard bypasses the query for original
requests.

| Capability | Required when |
| --- | --- |
| `macos-link-closure` | `engine-build` requests the macOS link response file alongside the archive and executable. |
| `linux-toolchain-actions` | `engine-build` supplies explicit C, C++ and link actions in `linux_toolchain`. |
| `linux-toolchain-link-arguments` | The explicit Linux `LINK` action supplies an `argument_index`. |
| `export-prepared-imports` | `export-pack` receives prepared runtime imports. |
| `import-sidecar-replacement` | `import` sees an authored sidecar for one of its roots, or a content operation consumes a manifest containing a `replaces` record. |

## Operations

| Name | Request members in addition to `schema` | Declared outputs |
| --- | --- | --- |
| `engine-build` | `platform`, `abi`, `simulator`, `variant`, `source`, `modules`, `profile`, `options`, `compiler`, `scons`, `jobs`, `artifacts`, `version_file` | Each path in `artifacts` and `version_file` |
| `inspect` | `binary`, `version`, `version_file`, `capabilities`, `output` | Editor identity JSON at `output` |
| `import` | `editor`, `version`, `version_file`, `api`, `config`, `entries`, `manifests`, `requires`, `profile`, `plugins`, `bindings`, `roots`, `owner`, `tree`, `manifest` | Runtime tree at `tree` and a tree manifest at `manifest` |
| `export-pack` | `editor`, `version`, `version_file`, `api`, `entries`, `manifests`, `requires`, `profile`, `plugins`, `bindings`, `presets`, `preset`, `extra_inputs`, `owner`, `pck`, `inventory` | Godot-exported standalone PCK and its inventory |
| `pack` | `entries`, `manifests`, `requires`, `profile`, `against`, `pck`, `inventory` | Assembled standalone PCK and its inventory |
| `stage` | `directory`, `executable`, `binary`, `pck`, `inventory`, `data`, `downloads`, `bindings`, `tags` | Runnable desktop product tree at `directory` |

### Engine build and editor identity

`platform` and `abi` are normalized names such as `macos` and `arm64`.
`simulator` is a boolean. `variant` is `editor`, `template_debug` or
`template_release`. `source` is one bundle and `modules` is an array of
bundles. A bundle has one of these forms.

```json
{"tree": "path/to/tree", "name": "bundle", "files": []}
{"archive": "path/to/archive.tar.gz", "name": "bundle", "files": []}
{"tree": null, "name": "bundle", "files": [{"source": "input.cpp", "destination": "module/input.cpp"}]}
```

Preserve each destination path inside its bundle. The engine bundle has
`SConstruct` and `version.py` at its root. Each module has `SCsub` and
`config.py` at its root. `profile` is a nullable `.gdbuild` input path for
this operation. `options` maps SCons option names to string values. Set
`precision`, `threads` and Web `dlink_enabled` in `options` so Bazel can
derive capabilities and outputs. The profile cannot override these three options.
`jobs` is the maximum worker count reserved for the action by Bazel's local
scheduler. Use that budget for SCons and the Android Gradle packaging phase.
Original requests that omit it have a budget of eight workers.
`scons` is a runnable tool path. With `linux-toolchain-actions`, the
`linux_toolchain` member carries a
nullable `sysroot` path and a `tools` map for `CC`, `CXX` and `LINK`.
Each tool has a `path`, ordered `flags` and an `env` string map from its
resolved C++ toolchain action. If `LINK` supplies an `argument_index`, insert
SCons's arguments at that zero-based position in `flags`. Otherwise, append
SCons's arguments after `flags`. Resolve these paths from the execroot before
running SCons in the staged source directory. The nullable `compiler` member
identifies the C tool for original v1 requests. Explicit toolchain actions
take precedence when supplied.

Apple engine actions use Bazel's selected Xcode and platform SDK. The executor
resolves them to `DEVELOPER_DIR` and `SDKROOT`. Use the resolved SDK for SCons
and carry both variables through to its compiler and linker commands.

The optional `sdk_identity` is the action's nullable SDK identity. SDKs supplied by a
worker use `sha256:<64 lowercase hex characters>`. The pinned worker or
SDK manifest is chosen by the execution operator. Configure immutable
execution platform properties to place the action on the matching worker.

Build the selected product for the configured SDK and return all of its
requested files. Artifact roles include `executable`, `engine_archive`,
`android_aar`, `loader_js` and `wasm`. Additional Web siblings use their
basenames as roles. `macos-link-closure` also supplies an `engine_link_args`
response file with one compiler argument per line. The matching archive
contains exactly one native `main`. The version file is
`{"schema": 1, "version": "4.7.2"}`, using the actual version from the source.

For `inspect`, execute `binary` with its runfiles. Check the expected
`version` against the tool's actual version. When the request supplies
`version_file`, read the expected version from that file. Validate declared
`class:` and `precision:` capabilities against the editor API. Return
`{"schema": 1, "version": "<actual>", "sha256": "<digest>"}`. The digest is
lowercase hex SHA-256 of the UTF-8 encoding of the parsed extension API,
reserialized as ASCII-escaped JSON with recursively sorted keys and compact
separators. The optional
`precision` field comes from the actual editor API's header. The editor
launcher measures precision separately when an original inspector omits it.

### Content payloads and inventories

For the three content operations, `profile` is an object containing
`script_mode` (`text` or `bytecode`), `feature_tags` and
`texture_formats` (arrays of strings). Supported texture format names are
`s3tc`, `bptc`, `s3tc_bptc`, `etc2`, `astc`, and `etc2_astc`.
`requires` is an array of nonblank capability IDs and extension
requirements such as `extension:res://addons/example.gdextension`.

`entries` contains `{file, path, owner}` records with an input path, a
logical URI and a Bazel owner label. Editor views also carry a nullable
`edit` member. Build actions read `file`. `manifests` contains
`{tree, manifest, owner}` records. A tree manifest has integer schema 1 and
`entries` of the form `{file, path, sha256}`. JSON object members must be
unique. Every regular file in the tree must appear once with its matching
lowercase SHA-256 hash and a distinct `res://` URI. Across manifests and
ordinary entries, identical contributions may coalesce. Reject conflicting
logical paths.

`import` and `export-pack` receive the executable at `editor`.
`version` is the nullable expected version string. The nullable paths
`version_file` and `api` supply version metadata and the inspected editor
identity, respectively. If provided, compare these with the editor actually
invoked. `plugins` lists `res://` URIs of `plugin.cfg` in activation
order. `bindings` contains explicit native references described below.
`owner` is the producing rule label.

For `import`, `config` is a nullable `project.godot` source path and
`roots` names the resources to import by URI. The runtime tree contains
each root's real import sidecar and the imported files referenced by it.
Preserve the UID in that sidecar, including an editor-generated UID. Other
compiled resources can already reference it.
Additional files in the input view can affect import without entering the
runtime tree. With `import-sidecar-replacement`, a generated sidecar can
include `replaces: {owners, sha256}` in its manifest entry. This identifies
the precise authored contributions that the import output replaces.

For `export-pack`, `presets` is the declared `export_presets.cfg` file
and `preset` is the exact preset name. Check its effective settings against
the content profile. `extra_inputs` contains `{file, path}` records with
an execroot input and its workspace-relative name. External short paths that
begin with `../` are mapped under `external/` by the supplied driver.
Expose them to export hooks separately through `RULES_GODOT_EXPORT_INPUTS`.
The supplied driver also exposes the selected profile as a JSON string in
`RULES_GODOT_CONTENT_PROFILE` when invoking the editor for an import or export.

When a project uses prepared imports, the optional omitted-when-empty
`imported_manifests` field identifies their runtime trees with
`{tree, manifest, owner, processed_import}` records. The
`export-prepared-imports` capability preserves those outputs and their UID
identities in the exported pack. Hooks can access the prepared resources
by logical path without activating or rerunning the importers. Prepared runtime dependencies remain in the
pack when excluding ordinary authoring files through the preset.

For `pack`, `against` is either null (base) or the path to the released
base inventory (DLC). Compare content profiles, preserve symbol identity and
reject DLC collisions with released paths, UIDs or global classes. Validate
static references against the visible namespace. Use the actual PCK bytes to
compute its inventory hash.

The PCK is an unencrypted Godot standalone pack for the supported engine.
The inventory is a JSON object with these members.

| Member | Meaning |
| --- | --- |
| `schema` | Integer 1 |
| `profile` | Effective content profile |
| `pck_sha256` | SHA-256 of the complete PCK, lowercase hex |
| `entries` | Sorted table of `{path, size, sha256, owners}` for actual packed files |
| `uids` | Map from Godot UID strings to resource URIs |
| `global_classes` | Map from class names to Godot script-class records, including `class`, `base`, `path`, `language`, `icon`, `is_tool` and `is_abstract` |
| `requires` | Required capabilities and extensions |
| `references` | Static references as `{source, path, kind}`. `source` and `path` are URIs and `kind` is `static` |
| `against` | Present for DLC and holds the released base PCK's SHA-256 |

### Linux product staging

`binary` is the runtime input. `executable` is its destination relative to
the product tree and must be runnable there. Place the input PCK beside it
as `game.pck` and verify the bytes against `inventory`. Destination paths in
`data`, `downloads` and bindings are relative to the executable directory.
The Linux release archive is a downstream action over the staging tree.
Native macOS applications are packaged directly by `macos_application`.
The optional `version_file` supplies the source-built engine version.
`data` contains
`{file, dest}` for other declared runtime files. `downloads` contains
`{file, inventory, dest}`. Verify each DLC's digest and its relationship
with the selected base. Reject destination conflicts.

A native binding record contains `descriptor` and `native` input paths,
the descriptor's logical `path`, `entry_symbol`, `mode` and
`target_abi`. Desktop staging can also carry a nullable `version` on
the binding when the runtime version is known. Editor and Linux staging use shared-library bindings. Match the descriptor's real library selector,
version range and native entry symbol before staging it. The desktop
`tags` list supplies the OS, ABI, variant and profile features for selector
validation.

Editor GUI launchers, framework test adapters, desktop startup-marker tests,
and native Apple, Android and Web packaging have their own entry points.
The v1 driver operations above cover the build actions they consume.

## Independent conformance fixture

Use ordinary Bazel toolchain resolution to build a project with an
independent alternate PCK writer and check its actual PCK and inventory.

```sh
bazel test //tests/driver:conformance --extra_toolchains=//tests/driver:alternate
```

Prepare the pinned macOS editor and runtime, and stage the pinned Linux
template with the [Linux example's preparation command](../examples/linux/README.md).
The macOS host can build the Linux archive because staging consumes the
declared ELF bytes. The archive build does not run that binary.

```sh
tests/driver/check.sh --spawn_strategy=local
```

The original driver writes the small `pack` project using a separate PCK writer
with no rules_godot implementation imports. For other original operations it
validates the envelope and invokes the shipped executable as a black box. The
script exercises real import and export products and Linux `stage`, then
checks old-driver rejection and new-driver success for a Mac link closure and
an import that replaces a checked-in sidecar. The newer fixture implements its
own capability advertisement.

On a Linux x86-64 executor, check N03 with the fixture that distinguishes the
C and C++ tools and requires a sysroot header.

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
