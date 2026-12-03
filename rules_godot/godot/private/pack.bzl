"""Base and add-on packs."""

load("//godot:providers.bzl", "GodotContentInfo", "GodotPackInfo", "GodotProfileInfo", "GodotProjectInfo")
load(":content.bzl", "DRIVER", "PROFILE", "action", "content", "description", "inherit", "inputs", "profile_json", "requirements", "single")

visibility("//godot/...")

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
    if not base:
        target = ctx.attr.against
        prior = target[GodotPackInfo].inventory if GodotPackInfo in target else single(target)
    spec = dict(description(c), profile = profile_json(profile), against = prior.path if prior else None, pck = pck.path, inventory = inventory.path)
    action(ctx, "pack", spec, [pck, inventory], depset([prior] if prior else [], transitive = [inputs(c)]))
    return pack_result(pck, inventory, profile, c.requirements)

pack_attrs = {
    "profile": attr.label(
        default = PROFILE,
        providers = [GodotProfileInfo],
        doc = "Effective content profile, defaulting to `@autoload_rules_godot//profiles:portable`. Configures project dependencies and must match all imported content.",
    ),
    "_allowlist_function_transition": attr.label(default = "@bazel_tools//tools/allowlists/function_transition_allowlist"),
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
    toolchains = [DRIVER],
    attrs = dict(
        pack_attrs,
        project = attr.label(providers = [GodotProjectInfo], cfg = inherit, doc = "Project content for a base pack, including its project settings and capability requirements."),
        deps = attr.label_list(providers = [GodotContentInfo], cfg = inherit, doc = "Content to ship in an add-on pack. Leave empty for a base pack."),
        against = attr.label(allow_files = True, doc = "Base pack target or single base inventory File used to check an add-on pack. Omit for a base pack."),
        requires_capabilities = attr.string_list(doc = "Additional capability IDs required by this pack, empty by default. Blank IDs fail analysis."),
    ),
)
