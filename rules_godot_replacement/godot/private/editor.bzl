"""Isolated import and export producers, and workstation/test project views."""

load("//godot:providers.bzl", "GodotBindingInfo", "GodotContentInfo", "GodotEditorInfo", "GodotEditorPluginInfo", "GodotProfileInfo", "GodotProjectInfo")
load(":content.bzl", "DRIVER", "PROFILE", "common", "content", "description", "driver_command", "entries", "entry", "inherit", "local", "mapping", "parts", "profile_json", "single", "uri")
load(":pack.bzl", "pack_attrs", "pack_outputs", "pack_result", "validate_import_profiles")

def _plugin(ctx):
    root = uri(ctx.attr.root)
    if not root.startswith("res://addons/"):
        fail("editor plugin root must be under res://addons/: %s" % root)
    config = entry(ctx, ctx.file.config, root + "/plugin.cfg")
    direct = [entry(ctx, f, root + "/" + local(ctx, f)) for f in ctx.files.srcs]
    return [GodotEditorPluginInfo(root = root, config = ctx.file.config, content = content(parts(ctx), direct + [config]), extensions = [e[GodotBindingInfo] for e in ctx.attr.extensions])]

godot_editor_plugin = rule(implementation = _plugin, attrs = dict(
    common,
    root = attr.string(mandatory = True),
    config = attr.label(mandatory = True, allow_single_file = True),
    extensions = attr.label_list(providers = [GodotBindingInfo]),
))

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

_BUILD_GROUP = "editor_build"
_BUILD_EXEC = config.exec(exec_group = _BUILD_GROUP)

def _editor_action(ctx, op, spec, outputs, files, editor):
    req = ctx.actions.declare_file(ctx.label.name + "." + op + ".request.json")
    ctx.actions.write(req, json.encode(dict(spec, schema = 1)))
    sidecars = {root + ".import": True for root in spec.get("roots", [])}
    guard = bool(spec["manifests"] or spec.get("imported_manifests")) or any([entry["path"] in sidecars for entry in spec["entries"]])
    command = driver_command(ctx.exec_groups[_BUILD_GROUP].toolchains[DRIVER], op, req, guard = guard)
    ctx.actions.run(
        executable = command.executable,
        arguments = command.arguments,
        inputs = depset([req] + files + _identity_files(editor)),
        tools = [editor.tool] + command.tools,
        outputs = outputs,
        mnemonic = "Godot" + "".join([v.capitalize() for v in op.split("-")]),
        exec_group = _BUILD_GROUP,
        toolchain = DRIVER,
    )

def _extras(ctx, c):
    plugins = [t[GodotEditorPluginInfo] for t in ctx.attr.plugins] if hasattr(ctx.attr, "plugins") else []
    bindings = [t[GodotBindingInfo] for t in ctx.attr.extensions] if hasattr(ctx.attr, "extensions") else []
    for p in plugins:
        bindings.extend(p.extensions)
    return content([c] + [p.content for p in plugins]), [p.root + "/plugin.cfg" for p in plugins], bindings

def _binding_spec(bindings, file_path):
    result = []
    files = []
    for b in bindings:
        if b.mode != "shared":
            fail("the editor host requires a shared binding for %s, got %s" % (b.extension.path, b.mode))
        native = single(b.native)
        result.append(dict(
            companions = {file_path(f): dest for f, dest in b.companions.items()},
            descriptor = file_path(b.extension.descriptor),
            path = b.extension.path,
            entry_symbol = b.extension.entry_symbol,
            mode = b.mode,
            native = file_path(native),
            target_abi = b.target_abi,
        ))
        files.extend([b.extension.descriptor, native] + b.companions.keys())
    return result, files

def _exec_path(f):
    return f.path

def _view_spec(c, file_path, workspace = None):
    spec = description(c, authoring = True)
    source = {(e.path, e.file.path): e.file for e in c.authoring.to_list()}
    trees = {m.tree.path: m.tree for m in c.manifests.to_list()}
    manifests = {m.manifest.path: m.manifest for m in c.manifests.to_list()}
    files = []
    entries_spec = []
    for e in spec["entries"]:
        f = source[(e["path"], e["file"])]
        files.append(f)
        edit = f.short_path if workspace and f.is_source and not f.short_path.startswith("../") else None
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
    c = content(parts(ctx), roots + extra, requirements = ctx.attr.requires_capabilities)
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
    native, native_files = _binding_spec(bindings, _exec_path)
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
    _editor_action(ctx, "import", spec, [tree, manifest], files + native_files + ([config] if config else []), editor)
    payload = struct(tree = tree, manifest = manifest, owner = str(ctx.label), authored = False)
    selected_profile = struct(
        owner = str(ctx.label),
        profile = str(profile_label),
        script_mode = p.script_mode,
        feature_tags = tuple(p.feature_tags),
        texture_formats = tuple(p.texture_formats),
    )
    return [DefaultInfo(files = depset([tree, manifest])), content(parts(ctx), manifests = [payload], authoring = roots + extra, requirements = ctx.attr.requires_capabilities, profiles = [selected_profile])]

def _exec_attrs():
    return dict(
        editor = attr.label(mandatory = True, providers = [GodotEditorInfo], cfg = _BUILD_EXEC),
        plugins = attr.label_list(providers = [GodotEditorPluginInfo], cfg = _BUILD_EXEC),
        extensions = attr.label_list(providers = [GodotBindingInfo], cfg = _BUILD_EXEC),
        inputs = attr.label_list(allow_files = True),
    )

godot_import = rule(implementation = _import, exec_groups = {_BUILD_GROUP: exec_group(toolchains = [DRIVER])}, attrs = dict(
    mapping,
    srcs = attr.label_list(mandatory = True, allow_empty = False, allow_files = True),
    deps = common["deps"],
    config = attr.label(allow_single_file = True),
    profile = attr.label(providers = [GodotProfileInfo]),
    requires_capabilities = attr.string_list(),
    _portable = attr.label(default = PROFILE),
    _inherited = attr.label(default = Label("//profiles:inherited")),
    **_exec_attrs()
))

def _export(ctx):
    project = ctx.attr.project[0][GodotProjectInfo]
    profile = ctx.attr.profile[GodotProfileInfo]
    validate_import_profiles(ctx, project.content, profile)
    view, plugins, bindings = _extras(ctx, project.content)
    editor = _resolve_editor(ctx, view)
    pck, inventory = pack_outputs(ctx)
    spec, files = _view_spec(view, _exec_path)
    native, native_files = _binding_spec(bindings, _exec_path)
    spec = dict(
        spec,
        profile = profile_json(profile),
        plugins = plugins,
        bindings = native,
        requires = sorted(project.requirements.to_list()),
        editor = editor.tool.executable.path,
        owner = str(ctx.label),
        presets = ctx.file.presets.path,
        preset = ctx.attr.preset,
        extra_inputs = [dict(file = f.path, path = f.short_path) for f in ctx.files.inputs],
        pck = pck.path,
        inventory = inventory.path,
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
    _editor_action(ctx, "export-pack", spec, [pck, inventory], files + native_files + ctx.files.inputs + [ctx.file.presets], editor)
    return pack_result(pck, inventory, profile, project.requirements)

godot_export_pack = rule(implementation = _export, exec_groups = {_BUILD_GROUP: exec_group(toolchains = [DRIVER])}, attrs = dict(
    pack_attrs,
    project = attr.label(mandatory = True, providers = [GodotProjectInfo], cfg = inherit),
    presets = attr.label(mandatory = True, allow_single_file = True),
    preset = attr.string(mandatory = True),
    **_exec_attrs()
))

def _launch(ctx, op, c, adapter = None):
    view, plugins, bindings = _extras(ctx, c)
    editor = _resolve_editor(ctx, view)

    # A runfiles name starts with the canonical repository (or _main).
    launcher = ctx.executable._launcher

    # ctx.workspace_name is the main runfiles root, including under bzlmod.
    runpaths = _runpaths(ctx, view, editor, bindings, adapter)
    spec = ctx.actions.declare_file(ctx.label.name + ".launch.json")
    request = dict(runpaths.spec, schema = 1, plugins = plugins)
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
    runfiles = ctx.runfiles(files = runpaths.files + [launcher, spec, editor.tool.executable])
    targets = [ctx.attr.editor, ctx.attr._launcher] + ([adapter] if adapter else [])
    return [DefaultInfo(executable = out, runfiles = runfiles.merge_all([t[DefaultInfo].default_runfiles for t in targets]))]

def _runfile_name(ctx, f):
    if f.short_path.startswith("../"):
        return f.short_path[3:]
    return ctx.workspace_name + "/" + f.short_path

def _runpaths(ctx, c, editor, bindings, adapter):
    # Reuse the common action manifest before translating physical path fields
    # to the Bazel runfiles namespace. res:// paths are never translated.
    spec, files = _view_spec(c, _exec_path, workspace = ctx.workspace_name)
    native, native_files = _binding_spec(bindings, _exec_path)
    files.extend(native_files + [editor.tool.executable] + _identity_files(editor))
    a = adapter[DefaultInfo].files_to_run.executable if adapter else None
    if a:
        files.append(a)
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
        adapter = physical[a.path] if a else None,
        version = identity["version"],
        version_file = physical[identity["version_file"]] if identity["version_file"] else None,
        api = physical[identity["api"]] if identity["api"] else None,
    ))

def _project_editor(ctx):
    return _launch(ctx, "run", ctx.attr.project[GodotProjectInfo].content)

def _test(ctx):
    project = ctx.attr.project[GodotProjectInfo]
    c = content([project.content] + [t[GodotContentInfo] for t in ctx.attr.suites])
    return _launch(ctx, "test", c, ctx.attr.adapter)

_launcher = attr.label(default = Label("//tools:editor_launcher"), executable = True, cfg = "target")
_project = attr.label(mandatory = True, providers = [GodotProjectInfo])
_test_exec = config.exec(exec_group = "test")

godot_editor = rule(implementation = _project_editor, executable = True, attrs = dict(
    project = _project,
    editor = attr.label(mandatory = True, providers = [GodotEditorInfo]),
    plugins = attr.label_list(providers = [GodotEditorPluginInfo]),
    extensions = attr.label_list(providers = [GodotBindingInfo]),
    _launcher = _launcher,
))
godot_test = rule(implementation = _test, test = True, attrs = dict(
    project = _project,
    editor = attr.label(mandatory = True, providers = [GodotEditorInfo], cfg = _test_exec),
    extensions = attr.label_list(providers = [GodotBindingInfo], cfg = _test_exec),
    adapter = attr.label(mandatory = True, executable = True, cfg = _test_exec),
    adapter_manages_selection = attr.bool(
        doc = """
        Let the adapter handle Bazel shards and signal a filter or shard that intentionally
        selects no tests. The adapter acknowledges sharding through TEST_SHARD_STATUS_FILE
        and can mark the path supplied by --empty-selection when no tests were selected.
        """,
    ),
    suites = attr.label_list(providers = [GodotContentInfo], mandatory = True, allow_empty = False),
    _launcher = attr.label(default = Label("//tools:editor_launcher"), executable = True, cfg = _test_exec),
))
