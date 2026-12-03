# Public Starlark API

Load the rules in the first table from `@autoload_rules_godot//godot:defs.bzl`.
All entries also accept the Bazel common attributes appropriate to their
role. Both engine macros read `variant` during expansion. To vary
the role by configuration, select between complete engine labels at the
consumer.

Set `args` on an editor variant to supply default arguments to its runnable
target. The template variants are packaging inputs.

| Entry | Godot-specific attributes | Result |
| --- | --- | --- |
| `godot_asset_set` | **`directory`**, **`manifest`** | GodotContentInfo |
| `godot_content` | `deps`, `prefix`, `remap`, `runtime_deps`, `srcs`, `strip_prefix` | GodotContentInfo |
| `godot_content_profile` | `feature_tags`, `script_mode`, `texture_formats` | GodotProfileInfo |
| `godot_linux_distribution` | **`pack`**, **`template`**, `downloads`, `extensions`, `split_debug_symbols` | GodotDesktopInfo |
| `godot_editor` | **`editor`**, **`project`**, `extensions`, `plugins` | DefaultInfo |
| `godot_editor_plugin` | **`config`**, **`root`**, `deps`, `extensions`, `runtime_deps`, `srcs` | GodotEditorPluginInfo |
| `godot_engine` | **`source`**, **`variant`**, `build_options`, `build_profile`, `capabilities`, `modules` | GodotEditorInfo or GodotTemplateInfo |
| `godot_export_pack` | **`editor`**, **`preset`**, **`presets`**, **`project`**, `extensions`, `inputs`, `plugins`, `profile`, `gdscript_errors`, `indirect_deps`, `unused_deps` | GodotPackInfo |
| `godot_extension_binding` | **`extension`**, **`mode`**, **`native`**, `companions` | GodotBindingInfo |
| `godot_gdextension` | **`descriptor`**, **`entry_symbol`**, `path` | GodotContentInfo + GodotExtensionInfo |
| `godot_import` | **`editor`**, **`srcs`**, `config`, `deps`, `extensions`, `inputs`, `plugins`, `prefix`, `profile`, `remap`, `requires_capabilities`, `runtime_deps`, `strip_prefix` | GodotContentInfo |
| `godot_pack` | `against`, `deps`, `editor`, `extensions`, `profile`, `project`, `requires_capabilities`, `validation_base`, `gdscript_errors`, `indirect_deps`, `unused_deps` | GodotPackInfo |
| `godot_pack_test` | **`app`**, **`expect`**, `pack` | TestResult |
| `godot_prebuilt_engine` | **`artifact`**, **`variant`**, **`version`**, `capabilities`, `data` | GodotEditorInfo or GodotTemplateInfo |
| `godot_project` | `config`, `deps`, `requires_capabilities`, `runtime_deps`, `srcs` | GodotProjectInfo |
| `godot_test` | **`adapter`**, **`editor`**, **`project`**, **`suites`**, `extensions`, `adapter_manages_selection` | TestResult |
| `godot_web_distribution` | **`pack`**, **`template`**, `downloads`, `extensions`, `shell` | DefaultInfo |

Load from `@autoload_rules_godot//apple:defs.bzl`.

| Entry | Godot-specific attributes | Result |
| --- | --- | --- |
| `godot_apple_link` | **`template`**, `extensions`, `pack`, `bundle_name` | CcInfo |

For an iOS game, set `pack` and `bundle_name` on `godot_apple_link`. Use the
same bundle name on `ios_application` and include the link target in its
`deps`. The PCK is delivered as `<bundle_name>.pck` through the native Apple
resource graph. Use the app's `resources` for other files, such as a privacy
manifest. A link-only host or macOS app can omit both attributes.

Load from `@autoload_rules_godot//android:defs.bzl`.

| Entry | Godot-specific attributes | Result |
| --- | --- | --- |
| `godot_android_assets` | **`pack`**, `assets_dir` | Files |
| `godot_android_runtime` | **`template`**, `extensions`, `pack` | AndroidLibrary |

`godot_android_runtime` supplies the generated `aar` and forwards the standard
`aar_import` attributes, including `deps`, `exports`, `has_lint_jar`, `package`
and `srcjar`. Use the Android app's packaging attributes for additional
files. Both the AAR staging target and the public `aar_import` receive
`exec_compatible_with`. Pass execution properties for AAR staging through
`staging_exec_properties` and for the public import through
`exec_properties`. Both property dictionaries support `select()`.

For an Android game, set `pack` on `godot_android_runtime` and depend on the
runtime through the Android host. The generated Android library contributes
`assets/assets.sparsepck` transitively. Hosts that load their own content
can omit `pack`.

Both integrations check the selected platform and ABI's template capabilities
and GDExtension binding paths during analysis. Build actions check the
descriptor bytes against the pack inventory and verify the delivered PCK
against that inventory. The pack is evaluated in the staging execution
configuration so the same content can be used across native ABI splits.
For platform-specific content, declare a pack target for each product.
Supply the game's PCK through the runtime dependency alone.

For custom asset-only composition, `godot_android_assets` writes `<name>/<assets_dir>/assets.sparsepck`.
With the default staging directory, an Android rule in the same package
using `assets = [":game_assets"]` sets `assets_dir = "game_assets/assets"`.
The APK or Android App Bundle contains the pack at `assets/assets.sparsepck`
within its app module.

Load from `@autoload_rules_godot//toolchains:defs.bzl`.

| Entry | Godot-specific attributes | Result |
| --- | --- | --- |
| `godot_tools_toolchain` | **`tool`**, `api_version` | ToolchainInfo |

Bold attributes are required. When `godot_project` omits `config`, it uses
`:project.godot` from the package declaring the target. An explicit `config`
can select another settings file.

`godot_pack` has two valid modes.
Supply `project` for a base. Supply nonempty `deps` and `against` for a DLC.
The latter accepts either a pack target or one archived schema-1 inventory.
The effective profile defaults to `@autoload_rules_godot//profiles:portable` (text
scripts, empty feature and texture lists). Bytecode compilation from source
uses `godot_export_pack` and a matching editor preset. A controlled base pack
exposes profile feature tags to the game through `OS.has_feature()`. The
writer checks pre-existing custom feature declarations for consistency.

Set `profile` on a pack or export to configure its imports. A direct
`godot_import` build uses its explicit `profile` or the portable default.
When the pack selects a custom profile, imports inherit it and any explicit
import profile must agree with it. `texture_formats` accepts `s3tc`,
`bptc`, `s3tc_bptc`, `etc2`, `astc`, and `etc2_astc`. Each combined
name allows either of its two formats. The selected names appear in the
inventory and are compared for profile matching.

`requires_capabilities` takes nonblank capability IDs, for example
`requires_capabilities = ["class:CustomNode"]`. An empty list means no
additional requirements. An entry such as `" "` fails during analysis.

## Use one pack with several engines

Declare the portable content once. The platform example defines
`//examples/platforms:base` with `godot_pack(project = ":project")`. Each
product chooses a runtime when it packages that pack.

| Product | Pack input | Engine selection |
|---|---|---|
| Android | `pack = "//examples/platforms:base"` on `godot_android_runtime` | `template = ":engine"` supplies the runtime to the Android host. |
| iOS | `pack = "//examples/platforms:base"` and `bundle_name = "base"` on `godot_apple_link` | `template = ":engine"` supplies the runtime to the iOS app. |
| Web with the official template | `godot_web_distribution(name = "game", pack = "//examples/platforms:base", …)` | `template = ":web_template"` selects the prebuilt Web runtime. |
| Web with a custom engine | The `source_game` distribution takes the same `//examples/platforms:base`. | `template = "//examples/engine/ports:web_runtime"` selects the source-built runtime and the distribution supplies its matching extension binding. |

Build the product label for the variant you want. Give a separate pack a
name when its content actually differs, for example when it uses a different
content profile. If content generation runs Godot, select the compatible
editor on `godot_import` or `godot_export_pack`. A platform `select()` in
content dependencies can still change the bytes produced by one pack label.
The stock Android and Web examples shipped byte-identical copies.
[Shared project and pack](../examples/platforms/BUILD.bazel) ·
[Android host](../examples/platforms/android/BUILD.bazel) ·
[Web variants](../examples/platforms/web/BUILD.bazel) ·
[Recorded artifact digests](verification.md)

## Resource names and product files

- `srcs` maps ordinary source and generated files in the current package
  to package-relative names. `strip_prefix` removes whole segments and
  `prefix` adds relative segments. A child package contributes its own
  `godot_content` target with an explicit logical prefix as needed.
- `remap` takes a target producing one regular file as the key and an
  absolute `res://` URI as the value. `downloads` maps a pack target to a
  relative distribution path. Both preserve label dependencies for Bazel.
- Entries are case sensitive. Converging paths to one file preserve their
  owners. Different files at the same URI cause an error even if they have
  equal bytes. `godot_asset_set` pairs one TreeArtifact with its independently
  declared schema-1 manifest. Each record supplies `file`, `path` and
  `sha256`. Editor views and packs validate the same manifest, including
  unique JSON members, one entry per regular tree file, distinct resource
  URIs, and matching SHA-256 hashes.
  Producers must supply regular files. The driver accepts Bazel's own
  sandbox links to their corresponding declared files with either the
  default sandbox base or a separate `--sandbox_base`.
- The PCK uses the Godot 4.7 unencrypted standalone format. The base contains
  project settings, resource IDs, global GDScript classes and an extension
  list when needed. The inventory includes per-entry hashes and owners, the
  full PCK digest, effective profile, references, UIDs, classes and external
  requirements. Export-hook inventories describe the bytes actually emitted.
- DLC permits new resource paths and symbols. For Godot 4.7 the writer merges
  an extended UID or class index using the shipped base inventory. Add-on
  payload and metadata ship in the separate PCK. Mount-time compatibility
  depends on the installed base and the downloaded release artifacts. The
  stock example checks both PCK digests and the qualified base identity.
  Each `against` covers one base/add-on pair. An application can publish
  alternatives at different download paths. A product promising simultaneous
  mounts must qualify that combination, including runtime paths, UIDs and
  global classes. [Two mount orders and conflict probe](../examples/stock/coexistence/README.md)
- Each Linux distribution builds one TAR.GZ for its target ABI.
  `GodotDesktopInfo.distribution`, the default files, and the `distribution`
  output group expose the same archive. `bazel run` starts the staged tree.
  `godot_pack_test` extracts the TAR.GZ into a fresh directory, checks
  `game.pck` against the inventory, and starts the archived `game` from an
  unrelated working directory. An optional explicit `pack` must match.
  Enable `split_debug_symbols` to ship ELF files with separate debug
  information and fetch the matching symbols via the `debug_symbols`
  output group. [Build and use Linux debug symbols](../examples/linux/README.md#separate-debug-symbols)
- Stock and custom macOS products use the native `macos_application`.
  It owns the bundle ID, `infoplists`, resources and signing. For stock,
  use `@autoload_rules_godot//apple:packaging_main` as a dependency and set
  `ipa_post_processor` to `@autoload_rules_godot//apple:install_prebuilt_engine`.
  Supply the pinned executable as a resource named `engine.payload`. The
  hook checks its Mach-O slices and preserves the engine UUIDs. For custom
  builds, use `godot_apple_link` as a native dependency. The macOS
  `godot_pack_test` requires `pack`, unpacks `AppleBundleInfo.archive`,
  reads `CFBundleExecutable` and verifies the matching PCK in
  `Contents/Resources` before launch. [Stock BUILD and Launch Services check](../examples/stock/README.md) · [Custom link](../examples/engine/README.md)
- With a shared extension, `companions` maps single-file targets to relative
  installation paths. The Linux host installs these alongside the primary
  library and rejects conflicting destinations. For Android, add shared
  libraries for the binding's selected ABI and use plain `lib*.so`
  filenames. `godot_android_runtime` puts them in the matching `jni/<abi>/`
  directory of its AAR. Add other files through the Android app's packaging
  rules, for example as Android assets. With a native macOS app, declare
  extra libraries and frameworks on the Apple rule. A Web distribution
  exposes the deployable tree as its default output.
- An editor and a template have different provider types. Bind a logical
  descriptor to its implementation independently on each host. Available
  library tags, ABI, native export, installed destination and declared
  version range are checked where the relevant artifacts meet.

### Pack test expectations

Include any files the game needs for the startup test in the packaged content.

The `expect` file for `godot_pack_test` contains a JSON object with integer
`schema` equal to 1 and a `marker` path under `user://`. The shipped runtime
must write one fresh marker at that path containing a JSON object. The
optional `equals` object maps marker fields to JSON scalars, including
`null`. Each field must match in type and value. The optional `at_least`
object maps marker fields to numeric lower bounds. The runner validates the
expectation file before launch and rejects unknown fields.

```json
{"schema": 1, "marker": "user://startup.json", "equals": {"greeting": "Hello"}, "at_least": {"length": 5}}
```

## Content dependencies between packages

If `game/main.tscn` has an `ext_resource` at `res://themes/ui.tres`, declare
the target that provides it in the `deps` of the target that owns the scene.
Use `runtime_deps` for resources that must ship for runtime selection. Here,
`main.gd` can call `load("res://themes/%s.tres" % theme_name)` with `"night"`.

```starlark
# themes/BUILD.bazel
load("@autoload_rules_godot//godot:defs.bzl", "godot_content")

package(default_visibility = ["//game:__pkg__"])

godot_content(name = "ui", srcs = ["ui.tres"], prefix = "themes")
godot_content(name = "night", srcs = ["night.tres"], prefix = "themes")
```

```starlark
# game/BUILD.bazel
load("@autoload_rules_godot//godot:defs.bzl", "godot_content", "godot_pack", "godot_project")

godot_content(
    name = "main",
    srcs = ["main.gd", "main.tscn"],
    deps = ["//themes:ui"],
    runtime_deps = ["//themes:night"],
)
godot_project(name = "game", deps = [":main"])
godot_pack(name = "base", project = ":game")
```

`game/project.godot` can set `run/main_scene="res://main.tscn"` in its
`[application]` section. Bazel visibility allows `//game` to name the theme
targets. The `deps` edges include their resources in the pack. If the static
theme is absent from the pack, the diagnostic names `//game:main`,
`res://main.tscn` and `res://themes/ui.tres`. Pack validation checks known
static references in the assembled namespace. Exercise runtime selections
such as `"night"` in a `godot_pack_test` to catch a missing variant.

## Content build checks

`godot_pack` and `godot_export_pack` run three checks when built directly or
consumed by a product. Each attribute accepts `error` (default), `warn`,
or `off`.

| Attribute | Reports | Fix |
| --- | --- | --- |
| `gdscript_errors` | GDScript parser and compiler errors with the resource path, line and owning target | Fix the script. Supply a matching `editor` if the project uses engine module classes. |
| `indirect_deps` | Static references to a resource that is present in the pack but belongs to another target outside the referring target's direct deps | Add the resource owner to the referring target's `deps`. |
| `unused_deps` | Direct deps with no established use in content the check can inspect | Remove the edge or use `runtime_deps` to keep content intentionally shipped or discovered at runtime. |

Dependency checks use text scene/resource links, project main-scene and
autoload settings, shader includes, literal GDScript load/preload paths,
and GDScript inheritance and unambiguous type annotations. Other occurrences
of global class names and resource strings can establish a possible use
without proving a direct edge.
Computed paths, opaque resources, and scripts that use recognized runtime
lookup APIs can make unused edges indeterminate. Content-only bundles keep
their shipping edges. The existing missing-resource check still applies.

The controlled pack uses the pinned stock editor on the `editor_build`
execution platform unless you set `editor`. Supply editor-platform shared
`extensions` when scripts use GDExtension classes. Godot's compiler
checks source files in an isolated editor project. It resolves global classes and autoload types without starting the
game. The editor's own project plugins and GDScript tool callbacks are disabled
in this validation view. For a DLC against an archived inventory, give
`validation_base` the matching released PCK when checking its scripts.
The export path uses its selected editor and prepared project view. The
checks cover standalone GDScript files and GDScript embedded in text
`.tscn` and `.tres` resources. Embedded diagnostics include the resource
path, the subresource ID when present and the line in the script. Scripts
available only in binary resources fall outside the check. Godot's own import
and export errors can also prevent a pack from being produced.

Build [the strict content example](../examples/strict_content/BUILD.bazel)
with `bazel build //examples/strict_content:strict`. Its `:broken` variant
reports all three problems and fails. `:warnings` reports them and emits a
pack. `:type_only` and `:deps_only` show independent settings.
The [embedded-only example](../examples/strict_content/embedded/BUILD.bazel)
has the equivalent type-check variants for text scenes and resources.

For a Gazelle-managed target, regenerate its `deps` after changing static
references. In Autoload's `examples/` and `e2e/`, run
`bazel run //tools/gazelle:root_check` to see the diff and
`bazel run //tools/gazelle:root` to apply it. Use `runtime_deps` for
intentionally shipped content and resolve ambiguous references explicitly.
Gazelle's `# keep` preserves a manual edge during generation. The pack still
checks that edge according to the selected severity.

## Public providers

Load these ten providers from `@autoload_rules_godot//godot:providers.bzl`.

| Provider | Fields | Meaning |
| --- | --- | --- |
| `GodotBindingInfo` | `extension`, `mode`, `native`, `target_abi`, `companions` | The descriptor provider, binding mode, configured native target, ABI and companion file destinations. |
| `GodotContentInfo` | `entries`, `manifests`, `payloads`, `authoring`, `requirements`, `profiles` | Transitive depsets of path/file/owner records, tree/manifest records, payload files, authoring originals, requirements and import profiles. |
| `GodotDesktopInfo` | `executable`, `pack`, `runtime_files`, `distribution` | Linux launcher, pack provider, staging runfiles and the release TAR.GZ. |
| `GodotEditorInfo` | `version`, `capabilities`, `tool`, `api_digest` | An executable FilesToRunProvider and an identity output from the actual editor API. |
| `GodotEditorPluginInfo` | `root`, `config`, `content`, `extensions` | Plugin root, config file, content provider and native bindings. |
| `GodotExtensionInfo` | `descriptor`, `path`, `entry_symbol` | A logical descriptor file, its absolute resource URI and native entry symbol. |
| `GodotPackInfo` | `pck`, `inventory`, `profile`, `requirements` | PCK file, inventory file, effective profile provider and requirement depset. |
| `GodotProfileInfo` | `script_mode`, `feature_tags`, `texture_formats` | Normalized import and script settings. |
| `GodotProjectInfo` | `config`, `content` | Settings file and content provider. Project and transitive capability IDs are in `content.requirements`. |
| `GodotTemplateInfo` | `version`, `variant`, `platform`, `capabilities`, `abi`, `artifacts`, `link_info` | Configured ABI, platform and product roles mapped to files. Apple engine templates with a native link contract carry CcInfo in `link_info`. Pass the template to `godot_apple_link` to obtain a target with direct CcInfo for native deps. |

Source builds determine the actual engine version from the source bundle.
Consequently `version` can be unset in analysis. The `engine_version` output
group supplies the version artifact. A prebuilt product carries its pinned
version string. An editor exposes its API identity in `editor_api`.

The machine-readable contract lists attribute types, defaults and output
roles. Its accompanying test compares the exported API to the reviewed design.
[Contract snapshot](../tests/api/contract.json) · [API check](../tests/api/compare.py)

## C++ bindings

Each module that compiles a GDExtension can contribute the Godot classes its C++
code references. All modules in a Bzlmod graph use the same generated repository.
The pin selects the Godot 4.7 API with single-precision bindings.

```starlark
# MODULE.bazel
cpp = use_extension("@autoload_rules_godot//godot:cpp.bzl", "cpp")
cpp.require(classes = ["Engine", "RefCounted"])
use_repo(cpp, "godot_cpp")
```

Add `@godot_cpp//:godot_cpp` to the extension's `cc_library.deps`. Export only
the entry symbol from each shared GDExtension so each binary keeps its own
godot-cpp state. Independently registered extensions can use one generated
library in separate shared binaries. Statically linking those extensions into
one executable requires a separate plan for their initialization and library
identity.

## Engine packages in an SPDX report

A consumer can attach the upstream release's package metadata to its engine
target. Expose `COPYRIGHT.txt` and `LICENSE.txt` from the exact pinned Godot
source archive. In the consumer's `MODULE.bazel`:

```starlark
godot_licenses = use_repo_rule("@autoload_rules_godot//godot:licenses.bzl", "godot_licenses")
godot_licenses(
    name = "engine_licenses",
    copyright = "@godot_source//:COPYRIGHT.txt",
    license_file = "@godot_source//:LICENSE.txt",
    version = "4.7.2",
)
```

Add `data = ["@engine_licenses//:packages"]` to a
`godot_prebuilt_engine` target. The `version` must identify the pinned source
release and must contain a non-whitespace character. The generated repository
exposes `:packages` as its public target. This filegroup carries package
metadata and adds zero payload files. A supply-chain aspect can follow the
edge from the final distribution to Godot and to each library listed by the release.
License alternatives and multi-license expressions come from the upstream
copyright file. This inventory covers the source release. Determining the
subset compiled into a particular custom binary requires its build graph.
