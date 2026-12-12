"""Shared providers, platform resolution and facade for source and prebuilt engines."""

load("//godot:providers.bzl", "GodotEditorInfo")
load(":content.bzl", "DRIVER", "action")
load(":features.bzl", "TARGET_CPU_ATTRS", "target_abi")

EditorBuildInfo = provider("Editor build identity used by the inspection action.", fields = ["version", "capabilities"])
VARIANTS = ["editor", "template_debug", "template_release"]

_OPERATING_SYSTEMS = {
    "android": "android",
    "emscripten": "web",
    "ios": "ios",
    "linux": "linux",
    "osx": "macos",
    "tvos": "tvos",
    "visionos": "visionos",
    "windows": "windows",
}

def engine_platform(ctx):
    """
    Resolve the Godot platform from Bazel target constraints.

    Args:
        ctx: Analysis context for the target that supplies the engine.

    Returns:
        The Godot platform name used by templates and the build request.
    """
    for constraint, platform in _OPERATING_SYSTEMS.items():
        if ctx.target_platform_has_constraint(getattr(ctx.attr, "_os_" + constraint)[platform_common.ConstraintValueInfo]):
            return platform
    if target_abi(ctx) in ["wasm32", "wasm64"]:
        return "web"
    fail("%s: unsupported Godot target platform" % ctx.label)

def engine_runfiles(ctx, direct, targets = []):
    return ctx.runfiles(files = direct, transitive_files = depset(transitive = [target.files for target in targets])).merge_all([
        target[DefaultInfo].default_runfiles
        for target in targets
    ])

def _editor_facade(ctx):
    runner = ctx.attr.tool[DefaultInfo]
    metadata = ctx.attr.tool[EditorBuildInfo]
    tool = runner.files_to_run
    executable = ctx.actions.declare_file(ctx.label.name + (".exe" if tool.executable.extension == "exe" else ""))
    ctx.actions.symlink(output = executable, target_file = tool.executable, is_executable = True)
    identity = ctx.actions.declare_file(ctx.label.name + ".api.json")
    version_files = getattr(ctx.attr.tool[OutputGroupInfo], "engine_version", depset())
    version_file = version_files.to_list()[0] if version_files else None
    action(
        ctx,
        "inspect",
        dict(
            binary = tool.executable.path,
            version = metadata.version,
            version_file = version_file.path if version_file else None,
            capabilities = metadata.capabilities,
            output = identity.path,
        ),
        [identity],
        version_files,
        tools = [tool],
    )
    return [
        DefaultInfo(executable = executable, runfiles = engine_runfiles(ctx, [tool.executable], [ctx.attr.tool])),
        GodotEditorInfo(version = metadata.version, capabilities = metadata.capabilities, tool = tool, api_digest = identity),
        OutputGroupInfo(
            editor_api = depset([identity]),
            engine_version = version_files,
            engine_plan = getattr(ctx.attr.tool[OutputGroupInfo], "engine_plan", depset()),
        ),
    ]

_editor_rule = rule(
    implementation = _editor_facade,
    executable = True,
    attrs = {
        "tool": attr.label(executable = True, cfg = "target", mandatory = True, providers = [EditorBuildInfo]),
    },
    toolchains = [DRIVER],
)

def make_editor(implementation, name, kwargs):
    runner = name + "__tool"
    implementation(name = runner, **dict(kwargs, visibility = ["//visibility:private"]))

    # The configured tool provides FilesToRunProvider to the public facade.
    facade_attrs = [
        "args",
        "aspect_hints",
        "compatible_with",
        "deprecation",
        "exec_compatible_with",
        "exec_group_compatible_with",
        "exec_properties",
        "output_licenses",
        "package_metadata",
        "restricted_to",
        "tags",
        "target_compatible_with",
        "testonly",
        "visibility",
    ]
    _editor_rule(
        name = name,
        tool = ":" + runner,
        **{key: kwargs[key] for key in facade_attrs if key in kwargs}
    )

PLATFORM_ATTRS = dict(
    {"_os_" + name: attr.label(default = Label("@platforms//os:" + name)) for name in _OPERATING_SYSTEMS},
    **TARGET_CPU_ATTRS
)
VARIANT_ATTRS = {"variant": attr.string(mandatory = True, values = VARIANTS), "capabilities": attr.string_list()}

def make_template(implementation, name, kwargs):
    for editor_attr in ["args", "output_licenses"]:
        if kwargs.pop(editor_attr, None) != None:
            fail("%s: %s is only supported for the editor variant" % (name, editor_attr))
    implementation(name = name, **kwargs)

MACRO_VARIANT_DOC = """
Choose `editor`, `template_debug`, or `template_release`. To select
between different roles, use `select()` on the consuming target's attribute.
"""

MACRO_CAPABILITIES_DOC = "Capability IDs exposed to consumers of the selected editor or template."

def template_result(template, runfiles):
    return [
        DefaultInfo(files = depset(template.artifacts.values()), runfiles = runfiles),
        template,
    ]
