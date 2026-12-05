"""Isolated import and export producers, and workstation/test project views."""

load("//godot:providers.bzl", "GodotBindingInfo", "GodotContentInfo", "GodotEditorInfo", "GodotEditorPluginInfo", "GodotProfileInfo", "GodotProjectInfo")
load(":content.bzl", "DRIVER", "PROFILE", "common", "content", "dependency_node", "description", "driver_command", "editor_binding_spec", "entries", "entry", "inherit", "local", "mapping", "parts", "profile_json", "requirements", "uri", "validation_spec")
load(":pack.bzl", "EDITOR_BUILD", "EDITOR_EXEC", "pack_attrs", "pack_outputs", "pack_result", "validate_import_profiles")

visibility("//godot/...")

def _plugin(ctx):
    root = uri(ctx.attr.root)
    if not root.startswith("res://addons/"):
        fail("editor plugin root must be under res://addons/: %s" % root)
    config = entry(ctx, ctx.file.config, root + "/plugin.cfg")
    direct = [entry(ctx, f, root + "/" + local(ctx, f)) for f in ctx.files.srcs]
    return [GodotEditorPluginInfo(root = root, config = ctx.file.config, content = content(parts(ctx), direct + [config], node = dependency_node(ctx)), extensions = [e[GodotBindingInfo] for e in ctx.attr.extensions])]

godot_editor_plugin = rule(
    doc = """
    Declare the editor-only inputs for a Godot plugin. Provides
    `GodotEditorPluginInfo` without creating files. The consuming editor
    view stages the settings at `<root>/plugin.cfg` and places local
    source files underneath `root`.
    """,
    implementation = _plugin,
    attrs = dict(
        common,
        root = attr.string(mandatory = True, doc = "Normalized resource URI under `res://addons/`. Other roots fail analysis."),
        config = attr.label(mandatory = True, allow_single_file = True, doc = "One plugin settings File, staged as `plugin.cfg` at the plugin root."),
        extensions = attr.label_list(providers = [GodotBindingInfo], doc = "Shared bindings for the editor platform. Defaults to an empty list."),
    ),
)

def _resolve_editor(ctx, inputs):
    ed = ctx.attr.editor[GodotEditorInfo]
    missing = [c for c in inputs.requirements.to_list() if not c.startswith("extension:") and c not in ed.capabilities]
    if missing:
        fail("%s: editor %s lacks capabilities %s" % (ctx.label, ctx.attr.editor.label, missing))
    if not ed.tool or not ed.tool.executable:
        fail("%s: editor %s must provide an executable GodotEditorInfo.tool" % (ctx.label, ctx.attr.editor.label))
    groups = ctx.attr.editor[OutputGroupInfo] if OutputGroupInfo in ctx.attr.editor else None
    versions = getattr(groups, "engine_version", depset()).to_list()
    if len(versions) > 1:
        fail("%s: editor supplies multiple engine version files" % ctx.attr.editor.label)
    api = ed.api_digest if any([c.startswith("class:") for c in inputs.requirements.to_list()]) else None
    return struct(version = ed.version, version_file = versions[0] if versions else None, api = api, tool = ed.tool)

def _identity(editor, file_path):
    return dict(
        version = editor.version,
        version_file = file_path(editor.version_file) if editor.version_file else None,
        api = file_path(editor.api) if editor.api else None,
    )

def _identity_files(editor):
    return [f for f in [editor.version_file, editor.api] if f]

def _needs_guard(spec):
    if any([spec["manifests"], spec.get("imported_manifests"), spec.get("validation")]):
        return True
    sidecars = {root + ".import": True for root in spec.get("roots", [])}
    return any([entry["path"] in sidecars for entry in spec["entries"]])

def _editor_action(ctx, op, request, outputs):
    req = ctx.actions.declare_file(ctx.label.name + "." + op + ".request.json")
    ctx.actions.write(req, json.encode(dict(request.spec, schema = 1)))
    command = driver_command(ctx.exec_groups[EDITOR_BUILD].toolchains[DRIVER], op, req, guard = _needs_guard(request.spec))
    ctx.actions.run(
        executable = command.executable,
        arguments = command.arguments,
        inputs = depset([req] + request.files + _identity_files(request.editor)),
        tools = [request.editor.tool] + command.tools,
        outputs = outputs,
        mnemonic = "Godot" + "".join([v.capitalize() for v in op.split("-")]),
        exec_group = EDITOR_BUILD,
        toolchain = DRIVER,
    )

def _extras(ctx, c):
    plugins = [t[GodotEditorPluginInfo] for t in ctx.attr.plugins] if hasattr(ctx.attr, "plugins") else []
    bindings = [t[GodotBindingInfo] for t in ctx.attr.extensions] if hasattr(ctx.attr, "extensions") else []
    for p in plugins:
        bindings.extend(p.extensions)
    return content([c] + [p.content for p in plugins]), [p.root + "/plugin.cfg" for p in plugins], bindings

def _exec_path(f):
    return f.path

def _edit_path(f):
    if f.is_source and not f.short_path.startswith("../"):
        return f.short_path
    return None

def _view_spec(c, file_path, editable = False):
    spec = description(c, authoring = True)
    source = {(e.path, e.file.path): e.file for e in c.authoring.to_list()}
    trees = {m.tree.path: m.tree for m in c.manifests.to_list()}
    manifests = {m.manifest.path: m.manifest for m in c.manifests.to_list()}
    files = []
    entries_spec = []
    for e in spec["entries"]:
        f = source[(e["path"], e["file"])]
        files.append(f)
        edit = _edit_path(f) if editable else None
        entries_spec.append(dict(e, file = file_path(f), edit = edit))
    manifests_spec = []
    for m in spec["manifests"]:
        tree = trees[m["tree"]]
        manifest = manifests[m["manifest"]]
        files.extend([tree, manifest])
        manifests_spec.append(dict(m, tree = file_path(tree), manifest = file_path(manifest)))
    return dict(spec, entries = entries_spec, manifests = manifests_spec), files

def _import(ctx):
    roots = entries(ctx, ctx.files.srcs, ctx.attr.prefix, ctx.attr.strip_prefix)
    if not roots:
        fail("%s: godot_import requires at least one regular source import root" % ctx.label)
    extra = entries(ctx, ctx.files.inputs, ctx.attr.prefix, ctx.attr.strip_prefix, ctx.attr.remap)
    required = requirements(ctx)
    c = content(parts(ctx), roots + extra, requirements = required)
    view, plugins, bindings = _extras(ctx, c)
    editor = _resolve_editor(ctx, view)
    pinned = ctx.attr.profile
    inherited = ctx.attr._inherited
    p = (pinned or ctx.attr._portable)[GodotProfileInfo]
    profile_label = (pinned or ctx.attr._portable).label
    if GodotProfileInfo in inherited:
        i = inherited[GodotProfileInfo]
        if pinned and profile_json(p) != profile_json(i):
            fail("%s: import profile %s (%s) conflicts with inherited pack profile %s (%s)" % (ctx.label, pinned.label, profile_json(p), inherited.label, profile_json(i)))
        p = i
        profile_label = inherited.label
    tree = ctx.actions.declare_directory(ctx.label.name + ".imported")
    manifest = ctx.actions.declare_file(ctx.label.name + ".imported.json")
    spec, files = _view_spec(view, _exec_path)
    native, native_files = editor_binding_spec(bindings, _exec_path)
    config = ctx.file.config
    spec = dict(
        spec,
        profile = profile_json(p),
        plugins = plugins,
        bindings = native,
        roots = [r.path for r in roots],
        config = config.path if config else None,
        editor = editor.tool.executable.path,
        owner = str(ctx.label),
        tree = tree.path,
        manifest = manifest.path,
        **_identity(editor, _exec_path)
    )
    request = struct(spec = spec, editor = editor, files = files + native_files + ([config] if config else []))
    _editor_action(ctx, "import", request, [tree, manifest])
    payload = struct(tree = tree, manifest = manifest, owner = str(ctx.label), authored = False)
    selected_profile = struct(
        owner = str(ctx.label),
        profile = str(profile_label),
        script_mode = p.script_mode,
        feature_tags = tuple(p.feature_tags),
        texture_formats = tuple(p.texture_formats),
    )
    return [DefaultInfo(files = depset([tree, manifest])), content(parts(ctx), manifests = [payload], authoring = roots + extra, requirements = required, profiles = [selected_profile], node = dependency_node(ctx))]

_EDITOR_BUILD_DOC = """
The driver action uses the `editor_build` execution group. Its execution
platform also configures `editor`, `plugins`, and `extensions`. To select a
registered platform for this group, set
`exec_group_compatible_with = {"editor_build": ["//platforms:constraint"]}`.
The common `exec_compatible_with` attribute constrains the default group.
Use `editor_build.`-prefixed keys in `exec_properties` for group-specific
overrides.
"""

def _exec_attrs(inputs_doc):
    return dict(
        editor = attr.label(mandatory = True, providers = [GodotEditorInfo], cfg = EDITOR_EXEC, doc = "Editor executable and capabilities for the `editor_build` execution platform."),
        plugins = attr.label_list(providers = [GodotEditorPluginInfo], cfg = EDITOR_EXEC, doc = "Plugin targets to stage and activate in the editor. Defaults to an empty list."),
        extensions = attr.label_list(providers = [GodotBindingInfo], cfg = EDITOR_EXEC, doc = "Shared bindings for the editor's execution platform. Defaults to an empty list."),
        inputs = attr.label_list(allow_files = True, doc = inputs_doc),
    )

godot_import = rule(
    doc = """
    Import declared assets with a fresh headless Godot project. The default
    outputs are an imported tree and its path manifest. `GodotContentInfo`
    exposes the runtime import payloads and preserves the original inputs
    for later authoring views. Empty roots, missing editor capabilities, and
    incompatible inherited profiles fail analysis.
    """ + _EDITOR_BUILD_DOC,
    implementation = _import,
    exec_groups = {EDITOR_BUILD: exec_group(toolchains = [DRIVER])},
    attrs = dict(
        mapping,
        srcs = attr.label_list(mandatory = True, allow_empty = False, allow_files = True, doc = "At least one package-local regular file to import, after applying `strip_prefix` and `prefix`."),
        deps = common["deps"],
        runtime_deps = common["runtime_deps"],
        config = attr.label(allow_single_file = True, doc = "Optional project settings File for the import view. With no settings in the view, the driver writes a minimal project."),
        profile = attr.label(providers = [GodotProfileInfo], doc = "Optional content profile pin. An inherited pack profile takes precedence and must agree with the pin. A direct build without a pin uses the portable profile."),
        requires_capabilities = attr.string_list(doc = "Capability IDs required by this import. Defaults to an empty list. Blank IDs fail analysis."),
        _portable = attr.label(default = PROFILE),
        _inherited = attr.label(default = Label("//profiles:inherited")),
        **_exec_attrs("Optional supporting files from this package, mapped by `prefix` and `strip_prefix`. Only `srcs` select import roots.")
    ),
)

def _export(ctx):
    project = ctx.attr.project[0][GodotProjectInfo]
    profile = ctx.attr.profile[GodotProfileInfo]
    validate_import_profiles(ctx, project.content, profile)
    view, plugins, bindings = _extras(ctx, project.content)
    editor = _resolve_editor(ctx, view)
    pck, inventory = pack_outputs(ctx)
    spec, files = _view_spec(view, _exec_path)
    native, native_files = editor_binding_spec(bindings, _exec_path)
    requires = project.content.requirements
    spec = dict(
        spec,
        profile = profile_json(profile),
        plugins = plugins,
        bindings = native,
        requires = sorted(requires.to_list()),
        editor = editor.tool.executable.path,
        owner = str(ctx.label),
        presets = ctx.file.presets.path,
        preset = ctx.attr.preset,
        extra_inputs = [dict(file = f.path, path = f.short_path) for f in ctx.files.inputs],
        pck = pck.path,
        inventory = inventory.path,
        validation = validation_spec(ctx, view),
        **_identity(editor, _exec_path)
    )
    imported = [m for m in project.content.manifests.to_list() if not getattr(m, "authored", True)]
    if imported:
        spec["imported_manifests"] = [
            dict(tree = m.tree.path, manifest = m.manifest.path, owner = m.owner, processed_import = True)
            for m in imported
        ]
        for manifest in imported:
            files.extend([manifest.tree, manifest.manifest])
    request = struct(spec = spec, editor = editor, files = files + native_files + ctx.files.inputs + [ctx.file.presets])
    _editor_action(ctx, "export-pack", request, [pck, inventory])
    return pack_result(pck, inventory, profile, requires)

godot_export_pack = rule(
    doc = """
    Export a declared project with Godot's named export preset and the project
    authoring closure. The preset's script mode, custom features, and texture
    formats must agree with the content profile. The driver requires a readable,
    unencrypted PCK and describes the emitted bytes in the inventory.
    Provides `GodotPackInfo`. The PCK is the default output and the JSON
    inventory is exposed under the `inventory` output group.
    """ + _EDITOR_BUILD_DOC,
    implementation = _export,
    exec_groups = {EDITOR_BUILD: exec_group(toolchains = [DRIVER])},
    attrs = dict(
        pack_attrs,
        project = attr.label(mandatory = True, providers = [GodotProjectInfo], cfg = inherit, doc = "Project authoring content to export. The pack carries the project's `content.requirements`."),
        presets = attr.label(mandatory = True, allow_single_file = True, doc = "One Godot export presets File, staged at `res://export_presets.cfg`. This path is reserved in the project view."),
        preset = attr.string(mandatory = True, doc = "Exact name of the preset to export from `presets`."),
        **_exec_attrs("Optional files made available to export hooks under `RULES_GODOT_EXPORT_INPUTS` at their workspace-relative paths, or under `external/<repo>/` for external files.")
    ),
)

def _launch(ctx, op, c):
    view, plugins, bindings = _extras(ctx, c)
    editor = _resolve_editor(ctx, view)

    # A runfiles name starts with the canonical repository (or _main).
    launcher = ctx.executable._launcher

    runpaths = _runpaths(ctx, view, editor, bindings)
    spec = ctx.actions.declare_file(ctx.label.name + ".launch.json")
    adapter = getattr(ctx.attr, "adapter", None)
    executable = adapter[DefaultInfo].files_to_run.executable if adapter else None
    request = dict(runpaths.spec, schema = 1, plugins = plugins, adapter = _runfile_name(ctx, executable) if executable else None)
    if op == "run" and not ctx.attr.project.label.workspace_root:
        request["new_source_root"] = ctx.attr.project.label.package
    if adapter:
        request["adapter_manages_selection"] = ctx.attr.adapter_manages_selection
    ctx.actions.write(spec, json.encode(request))
    out = ctx.actions.declare_file(ctx.label.name)
    ctx.actions.write(out, """#!/usr/bin/env bash
set -euo pipefail
export RUNFILES_DIR="${RUNFILES_DIR:-$0.runfiles}"
if [[ ! -d "$RUNFILES_DIR" ]]; then
  export RUNFILES_MANIFEST_FILE="${RUNFILES_MANIFEST_FILE:-$0.runfiles_manifest}"
fi
rlocation() {
  if [[ -d "$RUNFILES_DIR" ]]; then printf '%%s\n' "$RUNFILES_DIR/$1"
  else awk -v key="$1 " 'index($0, key) == 1 {print substr($0, length(key)+1); exit}' "$RUNFILES_MANIFEST_FILE"; fi
}
exec "$(rlocation '%s')" '%s' "$(rlocation '%s')" "$@"
""" % (_runfile_name(ctx, launcher), op, _runfile_name(ctx, spec)), is_executable = True)
    runfiles = ctx.runfiles(files = runpaths.files + [launcher, spec] + ([executable] if executable else []))
    targets = [ctx.attr.editor, ctx.attr._launcher] + ([adapter] if adapter else [])
    return [DefaultInfo(executable = out, runfiles = runfiles.merge_all([t[DefaultInfo].default_runfiles for t in targets]))]

def _runfile_name(ctx, f):
    if f.short_path.startswith("../"):
        return f.short_path[3:]

    # ctx.workspace_name is the main runfiles root, including under bzlmod.
    return ctx.workspace_name + "/" + f.short_path

def _runpaths(ctx, c, editor, bindings):
    # Reuse the common action manifest before translating physical path fields
    # to the Bazel runfiles namespace. res:// paths are never translated.
    spec, files = _view_spec(c, _exec_path, editable = bool(ctx.workspace_name))
    native, native_files = editor_binding_spec(bindings, _exec_path)
    files.extend(native_files + [editor.tool.executable] + _identity_files(editor))
    physical = {f.path: _runfile_name(ctx, f) for f in files}
    identity = _identity(editor, _exec_path)
    return struct(files = files, spec = dict(
        spec,
        entries = [dict(e, file = physical[e["file"]]) for e in spec["entries"]],
        manifests = [dict(m, tree = physical[m["tree"]], manifest = physical[m["manifest"]]) for m in spec["manifests"]],
        bindings = [dict(
            b,
            companions = {physical[f]: dest for f, dest in b["companions"].items()},
            descriptor = physical[b["descriptor"]],
            native = physical[b["native"]],
        ) for b in native],
        editor = physical[editor.tool.executable.path],
        version = identity["version"],
        version_file = physical[identity["version_file"]] if identity["version_file"] else None,
        api = physical[identity["api"]] if identity["api"] else None,
    ))

def _project_editor(ctx):
    return _launch(ctx, "run", ctx.attr.project[GodotProjectInfo].content)

def _test(ctx):
    if ctx.attr.shard_count > 1 and not ctx.attr.adapter_manages_selection:
        fail("%s: shard_count > 1 requires an adapter that implements sharding with adapter_manages_selection = True. For this adapter, use a single shard or separate godot_test targets." % ctx.label, attr = "shard_count")
    project = ctx.attr.project[GodotProjectInfo]
    c = content([project.content] + [t[GodotContentInfo] for t in ctx.attr.suites])
    return _launch(ctx, "test", c)

_launcher = attr.label(default = Label("//autoload_rules_godot_tools:editor_launcher"), executable = True, cfg = "target")
_project = attr.label(mandatory = True, providers = [GodotProjectInfo], doc = "Project whose authoring content is staged for the session.")
_test_exec = config.exec(exec_group = "test")

godot_editor = rule(
    doc = """
    Edit declared worktree sources live in Godot with `bazel run`. New scenes
    and scripts saved by the editor land under the project's Bazel package.
    Use `--game` for an isolated source preview or `--view DIR` to retain an
    isolated editor view and apply edits later. Set `--state-scope` to
    `branch`, `local`, `global`, or `session` to choose where Godot keeps
    `user://` files and Editor Settings for the launch. The editor defaults
    to `global`. With `bazel run`, `--game` defaults to `branch` on a named
    Git branch and `local` otherwise.
    Produces a POSIX launcher and its runfiles. The editor and shared bindings
    are selected in the target configuration. Editing and sidecar writeback
    require one editable resource path per worktree source.
    """,
    implementation = _project_editor,
    executable = True,
    attrs = dict(
        project = _project,
        editor = attr.label(mandatory = True, providers = [GodotEditorInfo], doc = "Runnable editor in the target configuration, with its runtime files in the carrier target's default runfiles."),
        plugins = attr.label_list(providers = [GodotEditorPluginInfo], doc = "Editor plugins to activate in the staged project, empty by default. Include all plugins already enabled in the project settings."),
        extensions = attr.label_list(providers = [GodotBindingInfo], doc = "Shared GDExtension bindings for the editor. Defaults to an empty list."),
        _launcher = _launcher,
    ),
)

godot_test = rule(
    doc = """
    Run a test adapter against the project and suite content in an isolated
    view. Produces a test launcher and its runfiles. The editor, adapter, and
    shared bindings are configured for Bazel's `test` execution group.
    The adapter runs the framework and writes JUnit XML. A successful test
    needs a passing report or an acknowledged empty selection.
    """,
    implementation = _test,
    test = True,
    attrs = dict(
        project = _project,
        editor = attr.label(mandatory = True, providers = [GodotEditorInfo], cfg = _test_exec, doc = "Runnable editor for the test execution platform, with the carrier's default runfiles."),
        extensions = attr.label_list(providers = [GodotBindingInfo], cfg = _test_exec, doc = "Shared bindings for descriptors in the project or suite content. Defaults to an empty list."),
        adapter = attr.label(mandatory = True, executable = True, cfg = _test_exec, doc = "Executable implementing the framework adapter protocol, including `--project`, `--editor`, `--reports`, and `--junit`."),
        adapter_manages_selection = attr.bool(
            doc = """
            Defaults to False. Enable for adapters that handle Bazel shards
            and acknowledge sharding through `TEST_SHARD_STATUS_FILE`.
            Required when `shard_count` is greater than one. The adapter
            can mark the path supplied by `--empty-selection` for a
            filter or shard that intentionally selects no tests.
            """,
        ),
        suites = attr.label_list(providers = [GodotContentInfo], mandatory = True, allow_empty = False, doc = "One or more suite content targets staged with the project's authoring files."),
        _launcher = attr.label(default = Label("//autoload_rules_godot_tools:editor_launcher"), executable = True, cfg = _test_exec),
    ),
)
