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
    for imported in closure.profiles.to_list():
        if (imported.script_mode != profile.script_mode or
            list(imported.feature_tags) != profile.feature_tags or
            list(imported.texture_formats) != profile.texture_formats):
            fail("%s: import %s uses %s, expected %s" % (ctx.label, imported.owner, imported.profile, ctx.attr.profile.label))

def _pack(ctx):
    base = bool(ctx.attr.project)
    if base == bool(ctx.attr.deps) or base == bool(ctx.attr.against):
        fail("choose project for a base pack, or deps and against for DLC")
    parts = [ctx.attr.project[0][GodotProjectInfo].content] if base else [t[GodotContentInfo] for t in ctx.attr.deps]
    c = content(parts, requirements = requirements(ctx))
    pck, inventory = pack_outputs(ctx)
    profile = ctx.attr.profile[GodotProfileInfo]
    validate_import_profiles(ctx, c, profile)
    prior = None
    base_pck = ctx.file.validation_base
    if base_pck and base:
        fail("%s: validation_base requires an archived against inventory." % ctx.label)
    if not base:
        target = ctx.attr.against
        prior = target[GodotPackInfo].inventory if GodotPackInfo in target else single(target)
        if GodotPackInfo in target:
            if base_pck:
                fail("%s: against already supplies the base PCK. Remove validation_base." % ctx.label)
            base_pck = target[GodotPackInfo].pck
    validation = validation_spec(ctx, c)
    spec = dict(description(c), profile = profile_json(profile), against = prior.path if prior else None, pck = pck.path, inventory = inventory.path, validation = validation)
    files = [prior] if prior else []
    tools = []
    if validation and ctx.attr.gdscript_errors != "off" and (spec["manifests"] or any([e["path"].endswith((".gd", ".tscn", ".tres")) for e in spec["entries"]])):
        ed = ctx.attr.editor[GodotEditorInfo]
        missing = [c for c in spec["requires"] if c.startswith("class:") and c not in ed.capabilities]
        if missing:
            message = "%s: editor %s lacks %s. Set editor to a Godot editor that provides those classes." % (ctx.label, ctx.attr.editor.label, ", ".join(missing))
            if any([e["path"].endswith(".gd") for e in spec["entries"]]):
                fail(message)
            validation["editor_capability_error"] = message
        if not ed.tool or not ed.tool.executable:
            fail("%s: editor %s must provide an executable GodotEditorInfo.tool." % (ctx.label, ctx.attr.editor.label))
        tools.append(ed.tool)
        validation["editor"] = ed.tool.executable.path
        if ctx.attr.extensions:
            bindings, native_files = editor_binding_spec([t[GodotBindingInfo] for t in ctx.attr.extensions], _exec_path)
            version_files = getattr(ctx.attr.editor[OutputGroupInfo], "engine_version", depset()).to_list() if OutputGroupInfo in ctx.attr.editor else []
            if len(version_files) > 1:
                fail("%s: editor supplies multiple engine version files." % ctx.attr.editor.label)
            version_file = version_files[0] if version_files else None
            validation.update(
                bindings = bindings,
                version = ed.version,
                version_file = version_file.path if version_file else None,
                api = ed.api_digest.path if ed.api_digest else None,
            )
            files.extend(native_files + version_files + ([ed.api_digest] if ed.api_digest else []))
        if base_pck:
            files.append(base_pck)
            validation["base_pck"] = base_pck.path
    action(ctx, "pack", spec, [pck, inventory], depset(files, transitive = [inputs(c)]), tools = tools, exec_group = EDITOR_BUILD if tools else None)
    return pack_result(pck, inventory, profile, c.requirements)

def _exec_path(f):
    return f.path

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
