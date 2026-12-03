"""Logical content and build-driver actions."""

load("//godot:providers.bzl", "GodotContentInfo", "GodotProfileInfo", "GodotProjectInfo")

DRIVER = Label("//toolchains:tools_type")
PROFILE = Label("//profiles:portable")
SETTING = str(Label("//profiles:inherited"))
_UNSET_PROFILE = Label("//profiles:unset")

def _inherit(settings, attr):
    return {SETTING: str(_UNSET_PROFILE if attr.profile == PROFILE else attr.profile)}

inherit = transition(implementation = _inherit, inputs = [], outputs = [SETTING])

def path(value):
    if not value or "\\" in value or ":" in value or any([p in ["", ".", ".."] for p in value.split("/")]):
        fail("invalid relative path: %r" % value)
    return value

def uri(value):
    if not value.startswith("res://"):
        fail("expected res:// URI: " + value)
    return "res://" + path(value[6:])

def single(target):
    files = target.files.to_list()
    if len(files) != 1 or files[0].is_directory:
        fail("%s must provide one regular file" % target.label)
    return files[0]

def local(ctx, f):
    if f.owner.package != ctx.label.package or f.owner.workspace_name != ctx.label.workspace_name or f.is_directory:
        fail("%s: use remap for foreign files, or godot_asset_set for trees: %s" % (ctx.label, f))
    prefix = f.owner.workspace_root + "/" if f.owner.workspace_root else ""
    pkg = ctx.label.package + "/" if ctx.label.package else ""
    return f.path.removeprefix(f.root.path + "/" if f.root.path else "").removeprefix(prefix + pkg)

def entry(ctx, f, dest):
    return struct(file = f, path = uri(dest), owner = str(ctx.label))

def entries(ctx, files, prefix = "", strip = "", remap = {}):
    prefix = path(prefix) + "/" if prefix else ""
    strip = path(strip) + "/" if strip else ""
    result = []
    for f in files:
        name = local(ctx, f)
        if not name.startswith(strip):
            fail("%s: %s outside strip_prefix %s" % (ctx.label, name, strip))
        result.append(entry(ctx, f, "res://" + prefix + name[len(strip):]))
    return result + [entry(ctx, single(t), dest) for t, dest in remap.items()]

def content(parts = [], direct = [], manifests = [], authoring = None, requirements = [], profiles = []):
    return GodotContentInfo(
        entries = depset(direct, transitive = [p.entries for p in parts]),
        payloads = depset([e.file for e in direct] + [m.tree for m in manifests], transitive = [p.payloads for p in parts]),
        manifests = depset(manifests, transitive = [p.manifests for p in parts]),
        authoring = depset(direct if authoring == None else authoring, transitive = [p.authoring for p in parts]),
        requirements = depset(requirements, transitive = [p.requirements for p in parts]),
        profiles = depset(profiles, transitive = [p.profiles for p in parts]),
    )

def parts(ctx):
    return [t[GodotContentInfo] for t in ctx.attr.deps]

def profile_json(p):
    return {"script_mode": p.script_mode, "feature_tags": p.feature_tags, "texture_formats": p.texture_formats}

def _profile(ctx):
    return [GodotProfileInfo(script_mode = ctx.attr.script_mode, feature_tags = sorted(depset(ctx.attr.feature_tags).to_list()), texture_formats = sorted(depset(ctx.attr.texture_formats).to_list()))]

godot_content_profile = rule(implementation = _profile, attrs = {
    "script_mode": attr.string(default = "text", values = ["text", "bytecode"]),
    "feature_tags": attr.string_list(),
    "texture_formats": attr.string_list(),
})

common = {"srcs": attr.label_list(allow_files = True), "deps": attr.label_list(providers = [GodotContentInfo])}
mapping = {"prefix": attr.string(), "strip_prefix": attr.string(), "remap": attr.label_keyed_string_dict(allow_files = True)}

def _content(ctx):
    if not (ctx.files.srcs or ctx.attr.deps or ctx.attr.remap):
        fail("godot_content requires a contribution through srcs, remap or deps")
    return [content(parts(ctx), entries(ctx, ctx.files.srcs, ctx.attr.prefix, ctx.attr.strip_prefix, ctx.attr.remap))]

godot_content = rule(implementation = _content, attrs = dict(common, **mapping))

def _assets(ctx):
    files = ctx.attr.directory.files.to_list()
    if len(files) != 1 or not files[0].is_directory:
        fail("directory must provide one TreeArtifact")
    m = struct(tree = files[0], manifest = ctx.file.manifest, owner = str(ctx.label))
    return [content(manifests = [m])]

godot_asset_set = rule(implementation = _assets, attrs = {"directory": attr.label(mandatory = True), "manifest": attr.label(mandatory = True, allow_single_file = True)})

def _project(ctx):
    config = ctx.file.config
    if config == None:
        fail(
            "%s: config must resolve to a project settings file." % ctx.label,
            "Use a file label in each select() branch, or omit config to use :project.godot.",
        )
    c = content(parts(ctx), entries(ctx, ctx.files.srcs) + [entry(ctx, config, "res://project.godot")], requirements = ctx.attr.requires_capabilities)
    return [GodotProjectInfo(config = config, content = c, requirements = c.requirements)]

def _project_defaults(name, config = None, **_kwargs):
    if config == None:
        return {"config": native.package_relative_label(":project.godot")}
    return {}

godot_project = rule(
    doc = """
    Declare a Godot project and its content for packs, editor sessions, and tests.

    The target provides `GodotProjectInfo`. See the
    [base pack example](https://github.com/autoload-dev/autoload/blob/main/rules_godot/docs/api.md#content-dependencies-between-packages).
    """,
    implementation = _project,
    initializer = _project_defaults,
    attrs = {
        "config": attr.label(
            doc = "One project settings file, staged as `res://project.godot`. Defaults to `:project.godot` in the package declaring this target.",
            allow_single_file = True,
        ),
        "deps": attr.label_list(
            doc = "Content targets whose files and capability requirements are included transitively.",
            providers = [GodotContentInfo],
        ),
        "requires_capabilities": attr.string_list(
            doc = "Capability IDs required by this project, such as `class:CustomNode` for an engine module's class.",
        ),
        "srcs": attr.label_list(
            doc = "Files from this package, staged at their package-relative `res://` paths.",
            allow_files = True,
        ),
    },
)

def description(c, authoring = False):
    es = (c.authoring if authoring else c.entries).to_list()
    return {
        "entries": [dict(file = e.file.path, path = e.path, owner = e.owner) for e in es],
        "manifests": [dict(tree = m.tree.path, manifest = m.manifest.path, owner = m.owner, **({"processed_import": True} if not getattr(m, "authored", True) else {})) for m in c.manifests.to_list() if not authoring or getattr(m, "authored", True)],
        "requires": sorted(c.requirements.to_list()),
    }

def inputs(c, authoring = False):
    return depset([e.file for e in c.authoring.to_list()] if authoring else [], transitive = [c.payloads, depset([m.manifest for m in c.manifests.to_list()])])

def driver_command(driver, op, request_file, guard = False):
    arguments = [op, "--request", request_file.path]
    if guard:
        return struct(executable = driver.guard, arguments = [driver.tool.executable.path] + arguments, tools = [driver.tool])
    return struct(executable = driver.tool, arguments = arguments, tools = [])

def action(ctx, op, request, outputs, files, tools = []):
    spec = ctx.actions.declare_file(ctx.label.name + "." + op + ".request.json")
    ctx.actions.write(spec, json.encode(dict(request, schema = 1)))
    command = driver_command(ctx.toolchains[DRIVER], op, spec, guard = op == "pack" and bool(request["manifests"]))
    ctx.actions.run(executable = command.executable, arguments = command.arguments, inputs = depset([spec], transitive = [files]), tools = tools + command.tools, outputs = outputs, mnemonic = "Godot" + "".join([v.capitalize() for v in op.split("-")]), toolchain = DRIVER)
