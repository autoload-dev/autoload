"""Public providers for Godot build artifacts."""

GodotEditorInfo = provider(
    doc = """
    Editor executable and build identity. The carrier target must expose a
    runnable editor and its transitive runtime files in
    `DefaultInfo(executable = ..., runfiles = ...)` for `godot_editor` and
    `godot_test`. Include the runtime files required by `tool` even if the
    carrier uses a launcher of its own. Use the same editor for both entry
    points. A rule wrapping an executable target can forward its
    `DefaultInfo.files_to_run` as `tool` and merge its default runfiles into
    the carrier.
    """,
    fields = {
        "version": "Godot version pin (string), or None. A source build can supply the version in the carrier's single-file `engine_version` output group.",
        "capabilities": "List of supported capability ID strings, including any Godot classes the editor provides through engine modules.",
        "tool": "Executable FilesToRunProvider with the editor's action runfiles. Import and export declare it as an action tool. Source run and tests launch its executable and merge the carrier's DefaultInfo.default_runfiles.",
        "api_digest": "File with the inspected editor API identity, or None. Consumers that require Godot classes can use this file to track the relevant editor API.",
    },
)

GodotTemplateInfo = provider(
    doc = "Godot runtime template for the configured target platform.",
    fields = {
        "version": "Godot version pin (string), or None for a source build that reports the version in the target's `engine_version` output group.",
        "variant": "Build role string, `template_debug` or `template_release`.",
        "platform": "Godot platform string, such as `linux`, `macos`, `android`, `ios` or `web`.",
        "capabilities": "List of supported capability ID strings, used with the pack and platform's requirements.",
        "abi": "Configured Godot ABI string, such as `arm64`, `x86_64` or `wasm32`.",
        "artifacts": "Dictionary from platform-specific roles to Files, such as `executable`, `android_aar`, `engine_archive` or `wasm`.",
        "link_info": "CcInfo for an Apple engine with a native link contract, or None. Supply the engine as `godot_apple_link(template = ...)` and use that target's direct CcInfo in native deps.",
    },
)

GodotProfileInfo = provider(
    doc = "Effective profile shared by import, pack, and export producers.",
    fields = {
        "script_mode": "Script representation string, `text` or `bytecode`.",
        "feature_tags": "Sorted, deduplicated list of custom feature-tag strings.",
        "texture_formats": "Sorted, deduplicated list of texture-format strings. See `godot_content_profile.texture_formats` for the supported values.",
    },
)

GodotContentInfo = provider(
    doc = """
    Transitive logical content and files. Paths use normalized `res://` URIs.
    Producers must declare each file they contribute to the view or pack.
    """,
    fields = {
        "entries": "Depset of regular-file pack entries, each a struct with `file` (File), `path` (resource URI string), and `owner` (contributing target label string).",
        "manifests": "Depset of structs with `tree` (TreeArtifact), `manifest` (schema-1 JSON File), and `owner` (target label string). Set optional `authored` to False for processed imports to omit the tree from authoring views. Defaults to True.",
        "payloads": "Depset of action input Files containing every entry's file and every manifest's tree. Consumers add the JSON manifests separately.",
        "authoring": "Depset of entry structs with the same shape as `entries`, including original declared import roots and supporting files for project views.",
        "requirements": "Depset of nonblank capability ID strings from this content and its dependencies. Use `extension:res://...` for a GDExtension descriptor required at runtime.",
        "profiles": "Depset of effective import profile structs with `owner` and `profile` label strings, `script_mode` string, and `feature_tags` and `texture_formats` tuples of strings. Pack producers require matching profile values.",
        "dependency_node": "This target's optional dependency graph node with its `owner` label and tuples of owner labels for `direct`, `runtime`, and `opaque` deps.",
        "dependency_nodes": "Optional transitive depset of content dependency graph nodes. Packs and exports use these nodes to check declared direct deps.",
    },
)

GodotExtensionInfo = provider(
    doc = "Logical GDExtension identity shared across configured native bindings.",
    fields = {
        "descriptor": "File containing the authored GDExtension descriptor.",
        "path": "Logical `res://` URI string ending in `.gdextension`.",
        "entry_symbol": "C entry point name (string) to resolve in the native library or link into the engine.",
    },
)

GodotBindingInfo = provider(
    doc = "Configured native implementation of a logical GDExtension.",
    fields = {
        "extension": "GodotExtensionInfo for the descriptor being bound.",
        "mode": "Binding mode string, `shared`, `static`, or `wasm_side_module`.",
        "native": "Configured Target providing one regular shared-library or Wasm File, or CcInfo for a static binding.",
        "target_abi": "Godot ABI string of the configured binding. It must match the runtime host ABI.",
        "companions": "Dictionary from additional shared-runtime Files to normalized relative destination strings. Destinations must be distinct. Static and Wasm side module bindings use an empty dictionary.",
    },
)

GodotEditorPluginInfo = provider(
    doc = "Plugin files and shared bindings for an editor authoring view.",
    fields = {
        "root": "Normalized resource URI string under `res://addons/`.",
        "config": "Plugin settings File. The plugin's content must map it to `<root>/plugin.cfg`.",
        "content": "GodotContentInfo for the plugin configuration, scripts and transitive editor inputs.",
        "extensions": "List of configured GodotBindingInfo values for shared libraries required by the plugin.",
    },
)

GodotProjectInfo = provider(
    doc = "Project settings and content for pack and authoring consumers.",
    fields = {
        "config": "Project settings File. Include it at `res://project.godot` in the content's pack and authoring entries.",
        "content": "GodotContentInfo for the project files. Its `requirements` depset includes both project-level and transitive capability IDs and is authoritative for all project consumers.",
    },
)

GodotPackInfo = provider(
    doc = "Standalone pack and its inventory for product assembly and qualification.",
    fields = {
        "pck": "File containing the base or add-on Godot PCK.",
        "inventory": "JSON inventory File describing this PCK's exact bytes, logical resources, profile, and requirements.",
        "profile": "GodotProfileInfo used to produce the pack.",
        "requirements": "Depset of capability ID strings required to use the pack, including any required runtime extensions.",
    },
)

GodotDesktopInfo = provider(
    doc = "Runnable desktop product and its distributable archive.",
    fields = {
        "executable": "File for the generated launcher used by `bazel run`.",
        "pack": "GodotPackInfo for the base PCK installed in the product.",
        "runtime_files": "Depset of Files used at launch. The Linux producer exposes its staged product TreeArtifact.",
        "distribution": "File containing the product archive. The Linux producer exposes an ABI-specific TAR.GZ.",
    },
)
