"""Base and add-on packs."""

load("//godot:providers.bzl", "GodotBindingInfo", "GodotContentInfo", "GodotEditorInfo", "GodotPackInfo", "GodotProfileInfo", "GodotProjectInfo")
load(":content.bzl", "DRIVER", "PROFILE", "action", "content", "description", "editor_binding_spec", "inherit", "inputs", "profile_json", "requirements", "single", "validation_spec")

visibility("//godot/...")

EDITOR_BUILD = "editor_build"
EDITOR_EXEC = config.exec(exec_group = EDITOR_BUILD)

def pack_outputs(ctx):
    return ctx.actions.declare_file(ctx.label.name + ".pck"), ctx.actions.declare_file(ctx.label.name + ".inventory.json")

def pack_result(pck, inventory, profile, requires):
    return [DefaultInfo(files = depset([pck])), OutputGroupInfo(inventory = depset([inventory])), GodotPackInfo(pck = pck, inventory = inventory, profile = profile, requirements = requires)]

def validate_import_profiles(ctx, closure, profile):
    """Require every import in the closure to use the pack profile.

    Args:
        ctx: Context of the pack rule.
        closure: Content provider with the import profiles.
        profile: Profile selected for the pack.
    """
    expected = (profile.script_mode, profile.feature_tags, profile.texture_formats)
    for imported in closure.profiles.to_list():
        actual = (imported.script_mode, list(imported.feature_tags), list(imported.texture_formats))
        if actual != expected:
            fail("%s: import %s uses %s, expected %s" % (ctx.label, imported.owner, imported.profile, ctx.attr.profile.label))

def _pack_parts(ctx):
    if ctx.attr.project:
        if ctx.attr.deps or ctx.attr.against:
            fail("choose project for a base pack, or deps and against for DLC")
        return [ctx.attr.project[0][GodotProjectInfo].content]
    if not ctx.attr.deps or not ctx.attr.against:
        fail("choose project for a base pack, or deps and against for DLC")
    return [t[GodotContentInfo] for t in ctx.attr.deps]

def _against(ctx):
    target = ctx.attr.against
    base_pck = ctx.file.validation_base
    if not target:
        if base_pck:
            fail("%s: validation_base requires an archived against inventory." % ctx.label)
        return None, None
    if GodotPackInfo not in target:
        return single(target), base_pck
    if base_pck:
        fail("%s: against already supplies the base PCK. Remove validation_base." % ctx.label)
    pack = target[GodotPackInfo]
    return pack.inventory, pack.pck

def _exec_path(f):
    return f.path

def _validation_bindings(ctx, editor, validation):
    bindings, files = editor_binding_spec([t[GodotBindingInfo] for t in ctx.attr.extensions], _exec_path)
    target = ctx.attr.editor
    version_files = getattr(target[OutputGroupInfo], "engine_version", depset()).to_list() if OutputGroupInfo in target else []
    if len(version_files) > 1:
        fail("%s: editor supplies multiple engine version files." % target.label)
    version_file = version_files[0] if version_files else None
    validation.update(
        bindings = bindings,
        version = editor.version,
        version_file = version_file.path if version_file else None,
        api = editor.api_digest.path if editor.api_digest else None,
    )
    return files + version_files + ([editor.api_digest] if editor.api_digest else [])

def _validate_editor_capabilities(ctx, spec, editor):
    missing = [c for c in spec["requires"] if c.startswith("class:") and c not in editor.capabilities]
    if not missing:
        return
    message = "%s: editor %s lacks %s. Set editor to a Godot editor that provides those classes." % (ctx.label, ctx.attr.editor.label, ", ".join(missing))
    if any([e["path"].endswith(".gd") for e in spec["entries"]]):
        fail(message)
    spec["validation"]["editor_capability_error"] = message

def _needs_editor(ctx, spec):
    if not spec["validation"] or ctx.attr.gdscript_errors == "off":
        return False
    if spec["manifests"]:
        return True
    return any([e["path"].endswith((".gd", ".tscn", ".tres")) for e in spec["entries"]])

def _validation_editor(ctx, spec):
    editor = ctx.attr.editor[GodotEditorInfo]
    _validate_editor_capabilities(ctx, spec, editor)
    if not editor.tool or not editor.tool.executable:
        fail("%s: editor %s must provide an executable GodotEditorInfo.tool." % (ctx.label, ctx.attr.editor.label))
    return editor

def _validation_inputs(ctx, spec, base_pck):
    if not _needs_editor(ctx, spec):
        return [], []
    editor = _validation_editor(ctx, spec)
    validation = spec["validation"]
    validation["editor"] = editor.tool.executable.path
    files = _validation_bindings(ctx, editor, validation) if ctx.attr.extensions else []
    if base_pck:
        files.append(base_pck)
        validation["base_pck"] = base_pck.path
    return files, [editor.tool]

def _pack(ctx):
    closure = content(_pack_parts(ctx), requirements = requirements(ctx))
    pck, inventory = pack_outputs(ctx)
    profile = ctx.attr.profile[GodotProfileInfo]
    validate_import_profiles(ctx, closure, profile)
    prior, base_pck = _against(ctx)
    spec = dict(
        description(closure),
        profile = profile_json(profile),
        against = prior.path if prior else None,
        pck = pck.path,
        inventory = inventory.path,
        validation = validation_spec(ctx, closure),
    )
    files, tools = _validation_inputs(ctx, spec, base_pck)
    if prior:
        files = [prior] + files
    action(ctx, "pack", spec, [pck, inventory], depset(files, transitive = [inputs(closure)]), tools = tools, exec_group = EDITOR_BUILD if tools else None)
    return pack_result(pck, inventory, profile, closure.requirements)

def _pack_defaults(name, gdscript_errors = "error", editor = None, **_kwargs):
    if editor == None and gdscript_errors != "off":
        return {"editor": Label("@godot_stock//:editor")}
    return {}

pack_attrs = {
    "profile": attr.label(
        default = PROFILE,
        providers = [GodotProfileInfo],
        doc = "Effective content profile, defaulting to `@autoload_rules_godot//profiles:portable`. Configures project dependencies and must match all imported content.",
    ),
    "_allowlist_function_transition": attr.label(default = "@bazel_tools//tools/allowlists/function_transition_allowlist"),
    "gdscript_errors": attr.string(default = "error", values = ["error", "warn", "off"], doc = "Godot's GDScript parser and compiler diagnostics. Defaults to error. Use warn to report them without failing this check, or off to skip it."),
    "indirect_deps": attr.string(default = "error", values = ["error", "warn", "off"], doc = "Severity for static references to content present only through transitive deps. Defaults to error."),
    "unused_deps": attr.string(default = "error", values = ["error", "warn", "off"], doc = "Severity for direct deps whose content has no established use and whose referring content can be inspected. Defaults to error."),
}
godot_pack = rule(
    doc = """
    Write an unencrypted Godot PCK and its JSON inventory. Set `project`
    for a base pack, or set both `deps` and `against` for an add-on pack.
    Invalid combinations or conflicting import profiles fail analysis.
    The pack action checks logical resources and add-on conflicts against the
    base inventory. Provides `GodotPackInfo`, with the PCK in default
    outputs and the JSON in the `inventory` output group.
    """,
    implementation = _pack,
    initializer = _pack_defaults,
    toolchains = [DRIVER],
    exec_groups = {EDITOR_BUILD: exec_group(toolchains = [DRIVER])},
    attrs = dict(
        pack_attrs,
        project = attr.label(providers = [GodotProjectInfo], cfg = inherit, doc = "Project content for a base pack, including its project settings and capability requirements."),
        deps = attr.label_list(providers = [GodotContentInfo], cfg = inherit, doc = "Content to ship in an add-on pack. Leave empty for a base pack."),
        against = attr.label(allow_files = True, doc = "Base pack target or single base inventory File used to check an add-on pack. Omit for a base pack."),
        validation_base = attr.label(allow_single_file = [".pck"], doc = "Original base PCK for GDScript validation when against is an archived inventory. Unnecessary when against is a pack target."),
        editor = attr.label(
            providers = [GodotEditorInfo],
            cfg = EDITOR_EXEC,
            doc = "Editor used for GDScript validation. Defaults to the pinned stock editor on the editor_build execution platform. Set a matching custom editor when scripts use additional engine classes.",
        ),
        extensions = attr.label_list(
            providers = [GodotBindingInfo],
            cfg = EDITOR_EXEC,
            doc = "Shared GDExtension bindings for GDScript validation on the editor execution platform. The libraries are validation inputs and are not shipped in the PCK.",
        ),
        requires_capabilities = attr.string_list(doc = "Additional capability IDs required by this pack, empty by default. Blank IDs fail analysis."),
    ),
)
