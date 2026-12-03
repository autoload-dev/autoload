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
| `godot_content` | `deps`, `prefix`, `remap`, `srcs`, `strip_prefix` | GodotContentInfo |
| `godot_content_profile` | `feature_tags`, `script_mode`, `texture_formats` | GodotProfileInfo |
| `godot_linux_distribution` | **`pack`**, **`template`**, `downloads`, `extensions` | GodotDesktopInfo |
| `godot_editor` | **`editor`**, **`project`**, `extensions`, `plugins` | DefaultInfo |
| `godot_editor_plugin` | **`config`**, **`root`**, `deps`, `extensions`, `srcs` | GodotEditorPluginInfo |
| `godot_engine` | **`source`**, **`variant`**, `build_options`, `build_profile`, `capabilities`, `modules` | GodotEditorInfo or GodotTemplateInfo |
| `godot_export_pack` | **`editor`**, **`preset`**, **`presets`**, **`project`**, `extensions`, `inputs`, `plugins`, `profile` | GodotPackInfo |
| `godot_extension_binding` | **`extension`**, **`mode`**, **`native`**, `companions` | GodotBindingInfo |
| `godot_gdextension` | **`descriptor`**, **`entry_symbol`**, `path` | GodotContentInfo + GodotExtensionInfo |
| `godot_import` | **`editor`**, **`srcs`**, `config`, `deps`, `extensions`, `inputs`, `plugins`, `prefix`, `profile`, `remap`, `requires_capabilities`, `strip_prefix` | GodotContentInfo |
| `godot_pack` | `against`, `deps`, `profile`, `project`, `requires_capabilities` | GodotPackInfo |
| `godot_pack_test` | **`app`**, **`expect`**, `data`, `pack` | TestResult |
| `godot_prebuilt_engine` | **`artifact`**, **`variant`**, **`version`**, `capabilities`, `data` | GodotEditorInfo or GodotTemplateInfo |
| `godot_project` | `config`, `deps`, `requires_capabilities`, `srcs` | GodotProjectInfo |
| `godot_test` | **`adapter`**, **`editor`**, **`project`**, **`suites`**, `extensions`, `adapter_manages_selection` | TestResult |
| `godot_web_distribution` | **`pack`**, **`template`**, `downloads`, `extensions`, `shell` | DefaultInfo |

Load from `@autoload_rules_godot//apple:defs.bzl`.

| Entry | Godot-specific attributes | Result |
| --- | --- | --- |
| `godot_apple_link` | **`template`**, `extensions` | CcInfo |

Load from `@autoload_rules_godot//android:defs.bzl`.

| Entry | Godot-specific attributes | Result |
| --- | --- | --- |
| `godot_android_assets` | **`pack`**, `assets_dir` | Files |
| `godot_android_runtime` | **`template`**, `extensions` | AndroidLibrary |

`godot_android_runtime` supplies the generated `aar` and forwards the standard
`aar_import` attributes, including `data`, `deps`, `exports`, `has_lint_jar`,
`package` and `srcjar`.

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

## Use one pack with several engines

Declare the portable content once. The platform example defines
`//examples/platforms:base` with `godot_pack(project = ":project")`. Each
product chooses a runtime when it packages that pack.

| Product | Pack input | Engine selection |
|---|---|---|
| Android | `godot_android_assets(name = "game_assets", pack = "//examples/platforms:base")` | `godot_android_runtime(name = "runtime", template = ":engine", …)` supplies the runtime to the Android host. |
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
  `sha256`. The pack action checks completeness and hashes.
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
  library and rejects conflicting destinations. With a native macOS app,
  declare extra libraries and frameworks on the Apple rule. A Web
  distribution exposes the deployable tree as its default output.
- An editor and a template have different provider types. Bind a logical
  descriptor to its implementation independently on each host. Available
  library tags, ABI, native export, installed destination and declared
  version range are checked where the relevant artifacts meet.

## Content dependencies between packages

If `game/main.tscn` has an `ext_resource` at `res://themes/ui.tres`, declare
the target that provides it in the `deps` of the target that owns the scene.
Use the same declaration for resources selected at runtime. In this example,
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
    deps = ["//themes:ui", "//themes:night"],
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
| `GodotProjectInfo` | `config`, `content`, `requirements` | Settings file, content provider and transitive requirements. |
| `GodotTemplateInfo` | `version`, `variant`, `platform`, `capabilities`, `abi`, `artifacts`, `link_info` | Configured ABI, platform and product roles mapped to files. Apple link products also supply CcInfo. |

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
`godot_prebuilt_engine` target. This filegroup carries package metadata and
adds zero payload files. A supply-chain aspect can follow the edge from the
final distribution to Godot and to each library listed by the release.
License alternatives and multi-license expressions come from the upstream
copyright file. This inventory covers the source release. Determining the
subset compiled into a particular custom binary requires its build graph.
