"""Logical content and build-driver actions."""

load("//godot:providers.bzl", "GodotContentInfo", "GodotProfileInfo", "GodotProjectInfo")

visibility(["//android", "//apple", "//godot/...", "//web"])

DRIVER = Label("//toolchains:tools_type")
PROFILE = Label("//profiles:portable")
SETTING = str(Label("//profiles:inherited"))
_UNSET_PROFILE = Label("//profiles:unset")
_TEXTURE_FORMATS = ["astc", "bptc", "etc2", "etc2_astc", "s3tc", "s3tc_bptc"]

# Match Python str.strip() for blank capability IDs. Bazel's string.strip()
# alone only handles ASCII whitespace. Decode explicit escapes so the additional
# separators are visible in source.
_EXTRA_CAPABILITY_WHITESPACE = json.decode(
    '["\\u001c","\\u001d","\\u001e","\\u001f","\\u0085","\\u00a0","\\u1680",' +
    '"\\u2000","\\u2001","\\u2002","\\u2003","\\u2004","\\u2005","\\u2006","\\u2007","\\u2008","\\u2009","\\u200a",' +
    '"\\u2028","\\u2029","\\u202f","\\u205f","\\u3000"]',
)

def _inherit(_settings, attr):
    return {SETTING: str(_UNSET_PROFILE if attr.profile == PROFILE else attr.profile)}

inherit = transition(implementation = _inherit, inputs = [], outputs = [SETTING])

def path(value):
    """Validate a normalized package-relative resource path.

    Args:
        value: Path to validate.

    Returns:
        The validated path.
    """
    problem = "invalid relative path: %r" % value
    if "\\" in value or ":" in value:
        fail(problem)
    if any([p in ["", ".", ".."] for p in value.split("/")]):
        fail(problem)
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

def editor_binding_spec(bindings, file_path):
    """Describe shared editor bindings and enumerate the files in the request.

    Args:
        bindings: Configured GodotBindingInfo providers.
        file_path: Function mapping a declared File to its request path.

    Returns:
        A pair of binding records and the Files those records name.
    """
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

def local(ctx, f):
    """Find a source file within its owning Bazel package.

    Args:
        ctx: Context of the rule that owns the file.
        f: Regular file to locate.

    Returns:
        The package-relative file path.
    """
    foreign_package = f.owner.package != ctx.label.package
    foreign_workspace = f.owner.workspace_name != ctx.label.workspace_name
    if any([foreign_package, foreign_workspace, f.is_directory]):
        fail("%s: use remap for foreign files, or godot_asset_set for trees: %s" % (ctx.label, f))
    prefix = f.owner.workspace_root + "/" if f.owner.workspace_root else ""
    pkg = ctx.label.package + "/" if ctx.label.package else ""
    return f.path.removeprefix(f.root.path + "/" if f.root.path else "").removeprefix(prefix + pkg)

def entry(ctx, f, dest):
    return struct(file = f, path = uri(dest), owner = str(ctx.label))

def entries(ctx, files, prefix = "", strip = "", remap = {}):
    """Map files and explicit remaps to content entries.

    Args:
        ctx: Context of the target contributing content.
        files: Files with paths relative to their owning package.
        prefix: Resource path added before the remaining file path.
        strip: Package-relative prefix stripped from each file path.
        remap: Explicit single-file targets mapped to resource URIs.

    Returns:
        The resulting content entry records.
    """
    prefix = path(prefix) + "/" if prefix else ""
    strip = path(strip) + "/" if strip else ""
    result = []
    for f in files:
        name = local(ctx, f)
        if not name.startswith(strip):
            fail("%s: %s outside strip_prefix %s" % (ctx.label, name, strip))
        result.append(entry(ctx, f, "res://" + prefix + name[len(strip):]))
    return result + [entry(ctx, single(t), dest) for t, dest in remap.items()]

def _dependency_nodes(parts, node):
    children = [getattr(p, "dependency_nodes", depset()) for p in parts]
    return depset([node] if node else [], transitive = children)

def _merge_content(parts, field, direct):
    return depset(direct, transitive = [getattr(p, field) for p in parts])

def content(parts = [], direct = [], manifests = [], authoring = None, requirements = [], profiles = [], node = None):
    payload_files = [e.file for e in direct] + [m.tree for m in manifests]
    return GodotContentInfo(
        entries = _merge_content(parts, "entries", direct),
        payloads = _merge_content(parts, "payloads", payload_files),
        manifests = _merge_content(parts, "manifests", manifests),
        authoring = _merge_content(parts, "authoring", direct if authoring == None else authoring),
        requirements = _merge_content(parts, "requirements", requirements),
        profiles = _merge_content(parts, "profiles", profiles),
        dependency_node = node,
        dependency_nodes = _dependency_nodes(parts, node),
    )

def parts(ctx):
    return [t[GodotContentInfo] for t in ctx.attr.deps + ctx.attr.runtime_deps]

def _dependency_owners(targets, opaque):
    owners = []
    for target in targets:
        dep = target[GodotContentInfo]
        node = getattr(dep, "dependency_node", None)
        if node:
            owners.append(node.owner)
        else:
            # Custom providers can supply content without declaring their
            # internal edges. Keep that boundary usable and opaque.
            opaque.extend([e.owner for e in dep.entries.to_list() + dep.authoring.to_list()])
            opaque.extend([m.owner for m in dep.manifests.to_list()])
    return owners

def _owner_tuple(owners):
    return tuple(sorted({label: True for label in owners}))

def dependency_node(ctx):
    """Describe the target's direct, runtime-only and opaque dependency edges.

    Args:
        ctx: Context of the target whose dependencies are being checked.

    Returns:
        A dependency graph node with the owner and known edges.
    """
    opaque = []
    direct = _dependency_owners(ctx.attr.deps, opaque)
    runtime = _dependency_owners(ctx.attr.runtime_deps, opaque)
    return struct(
        owner = str(ctx.label),
        direct = _owner_tuple(direct),
        runtime = _owner_tuple(runtime),
        opaque = _owner_tuple(opaque),
    )

def leaf_node(ctx):
    return struct(owner = str(ctx.label), direct = (), runtime = (), opaque = ())

def profile_json(p):
    return {"script_mode": p.script_mode, "feature_tags": p.feature_tags, "texture_formats": p.texture_formats}

def requirements(ctx):
    """Read capability requirements and reject blank IDs.

    Args:
        ctx: Context of the target declaring requirements.

    Returns:
        The declared capability IDs.
    """
    values = ctx.attr.requires_capabilities
    for value in values:
        stripped = value
        for space in _EXTRA_CAPABILITY_WHITESPACE:
            stripped = stripped.replace(space, "")
        if not stripped.strip():
            fail("%s: requires_capabilities contains a blank ID %r. Remove it or supply a capability ID." % (ctx.label, value))
    return values

def _profile(ctx):
    unknown = sorted({value: True for value in ctx.attr.texture_formats if value not in _TEXTURE_FORMATS})
    if unknown:
        fail("%s: unsupported texture_formats %r. Choose from %s." % (ctx.label, unknown, ", ".join(_TEXTURE_FORMATS)))
    return [GodotProfileInfo(script_mode = ctx.attr.script_mode, feature_tags = sorted(depset(ctx.attr.feature_tags).to_list()), texture_formats = sorted(depset(ctx.attr.texture_formats).to_list()))]

godot_content_profile = rule(
    doc = "Declare a `GodotProfileInfo` for import, pack, and export. The profile target produces no files.",
    implementation = _profile,
    attrs = {
        "script_mode": attr.string(
            default = "text",
            values = ["text", "bytecode"],
            doc = "Pack scripts as text (the default) or compiled bytecode. The controlled pack writer requires precompiled inputs for bytecode.",
        ),
        "feature_tags": attr.string_list(doc = "Custom feature tags. Defaults to an empty list. Deduplicated and sorted in the provider."),
        "texture_formats": attr.string_list(doc = "Texture format families, empty by default. Choose from `astc`, `bptc`, `etc2`, `etc2_astc`, `s3tc` and `s3tc_bptc`. Unknown values fail analysis."),
    },
)

common = {
    "srcs": attr.label_list(
        allow_files = True,
        doc = "Regular files from this package, empty by default. Place them at package-relative resource paths.",
    ),
    "deps": attr.label_list(
        providers = [GodotContentInfo],
        doc = "Direct dependencies for statically referenced content. Their transitive files and requirements are included in the output.",
    ),
    "runtime_deps": attr.label_list(
        providers = [GodotContentInfo],
        doc = "Direct dependencies to ship for runtime discovery or side effects. These edges are exempt from the unused dependency check.",
    ),
}
mapping = {
    "prefix": attr.string(doc = "Optional normalized relative path prepended to the resource paths of package-local files."),
    "strip_prefix": attr.string(doc = "Optional normalized relative prefix removed from each package-relative file path before applying `prefix`. A file outside this prefix fails analysis."),
    "remap": attr.label_keyed_string_dict(
        allow_files = True,
        doc = "Optional mapping from labels yielding one regular file each to exact `res://` URIs. Use it for foreign files or explicit destinations.",
    ),
}

def _content(ctx):
    if not any([ctx.files.srcs, ctx.attr.deps, ctx.attr.runtime_deps, ctx.attr.remap]):
        fail("godot_content requires a contribution through srcs, remap, deps or runtime_deps")
    return [content(parts(ctx), entries(ctx, ctx.files.srcs, ctx.attr.prefix, ctx.attr.strip_prefix, ctx.attr.remap), node = dependency_node(ctx))]

godot_content = rule(
    doc = """
    Map regular files to logical resource paths and compose transitive
    `GodotContentInfo`. At least one of `srcs`, `remap`, `deps`, or `runtime_deps` must
    contribute content. Use explicit remaps for files from other packages
    and `godot_asset_set` for directory outputs. The rule creates no files.
    """,
    implementation = _content,
    attrs = dict(common, **mapping),
)

def _assets(ctx):
    files = ctx.attr.directory.files.to_list()
    if len(files) != 1 or not files[0].is_directory:
        fail("directory must provide one TreeArtifact")
    m = struct(tree = files[0], manifest = ctx.file.manifest, owner = str(ctx.label))
    return [content(manifests = [m], node = leaf_node(ctx))]

godot_asset_set = rule(
    doc = """
    Expose a generated directory and manifest through `GodotContentInfo`.
    The rule creates no files. The consuming editor or pack action validates
    that the manifest describes every tree file with a unique resource path
    and matching SHA-256 digest.
    """,
    implementation = _assets,
    attrs = {
        "directory": attr.label(mandatory = True, doc = "Target whose default files contain exactly one directory declared as a TreeArtifact."),
        "manifest": attr.label(
            mandatory = True,
            allow_single_file = True,
            doc = "Schema-1 JSON manifest File. Each entry supplies the tree-relative `file`, the destination `path` as a `res://` URI, and `sha256`.",
        ),
    },
)

def _project(ctx):
    config = ctx.file.config
    if config == None:
        fail(
            "%s: config must resolve to a project settings file." % ctx.label,
            "Use a file label in each select() branch, or omit config to use :project.godot.",
        )
    c = content(parts(ctx), entries(ctx, ctx.files.srcs) + [entry(ctx, config, "res://project.godot")], requirements = requirements(ctx), node = dependency_node(ctx))
    return [GodotProjectInfo(config = config, content = c)]

def _project_defaults(name, config = None, **_kwargs):
    if config == None:
        return {"config": native.package_relative_label(":project.godot")}
    return {}

godot_project = rule(
    doc = """
    Declare a Godot project and its content for packs, editor sessions, and tests.

    The target provides `GodotProjectInfo`, with project and transitive
    capabilities in `content.requirements`. See the
    [base pack example](https://github.com/autoload-dev/autoload/blob/main/rules_godot/docs/api.md#content-dependencies-between-packages).
    """,
    implementation = _project,
    initializer = _project_defaults,
    attrs = {
        "config": attr.label(
            doc = "One project settings file, staged as `res://project.godot`. Defaults to `:project.godot` in the package declaring this target.",
            allow_single_file = True,
        ),
        "deps": common["deps"],
        "runtime_deps": common["runtime_deps"],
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

def validation_spec(ctx, c):
    """Prepare the content validation request.

    Args:
        ctx: Context of the target declaring validation modes.
        c: Content provider describing the inputs and their dependency graph.

    Returns:
        The validation modes and graph, or None if every check is disabled.
    """
    modes = dict(gdscript_errors = ctx.attr.gdscript_errors, indirect_deps = ctx.attr.indirect_deps, unused_deps = ctx.attr.unused_deps)
    if all([m == "off" for m in modes.values()]):
        return None
    graph = [] if modes["indirect_deps"] == "off" and modes["unused_deps"] == "off" else c.dependency_nodes.to_list()
    return dict(modes = modes, graph = graph, owner = str(ctx.label))

def driver_arguments(op, request_file):
    return [op, "--request", request_file.path]

def driver_command(driver, op, request_file, guard = False):
    arguments = driver_arguments(op, request_file)
    if guard:
        return struct(executable = driver.guard, arguments = [driver.tool.executable.path] + arguments, tools = [driver.tool])
    return struct(executable = driver.tool, arguments = arguments, tools = [])

def action(ctx, op, request, outputs, files, tools = [], exec_group = None):
    """Register a build driver action for the supplied operation.

    Args:
        ctx: Context of the rule that owns the action.
        op: Build driver operation.
        request: Operation parameters serialized with the protocol version.
        outputs: Files the driver writes.
        files: Depset of declared input files.
        tools: Extra executable inputs and their runfiles.
        exec_group: Optional execution group for the selected driver.
    """
    spec = ctx.actions.declare_file(ctx.label.name + "." + op + ".request.json")
    ctx.actions.write(spec, json.encode(dict(request, schema = 1)))
    toolchains = ctx.exec_groups[exec_group].toolchains if exec_group else ctx.toolchains
    command = driver_command(toolchains[DRIVER], op, spec, guard = op == "pack" and bool(request["manifests"] or request.get("validation")))
    ctx.actions.run(executable = command.executable, arguments = command.arguments, inputs = depset([spec], transitive = [files]), tools = tools + command.tools, outputs = outputs, mnemonic = "Godot" + "".join([v.capitalize() for v in op.split("-")]), toolchain = DRIVER, exec_group = exec_group)
