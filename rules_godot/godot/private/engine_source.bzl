"""Source-engine targets, their SCons actions, and the resulting link metadata."""

load("@apple_support//lib:apple_support.bzl", "apple_support")
load("@rules_cc//cc:find_cc_toolchain.bzl", "find_cc_toolchain", "use_cc_toolchain")
load("//engine_support:jobs.bzl", "EngineJobsInfo")
load("//godot:providers.bzl", "GodotTemplateInfo")
load(":content.bzl", "DRIVER")
load(":engine_actions.bzl", "register_engine_actions")
load(":engine_cc.bzl", "engine_link_info", "linux_toolchain")
load(":engine_options.bzl", "engine_options")
load(":engine_runtime.bzl", "EditorBuildInfo", "MACRO_CAPABILITIES_DOC", "MACRO_VARIANT_DOC", "PLATFORM_ATTRS", "VARIANTS", "VARIANT_ATTRS", "engine_platform", "engine_runfiles", "make_editor", "make_template", "template_result")
load(":features.bzl", "target_abi")

_WEB_PRODUCTS = {
    "loader_js": "godot.js",
    "wasm": "godot.wasm",
    "godot.audio.worklet.js": "godot.audio.worklet.js",
    "godot.audio.position.worklet.js": "godot.audio.position.worklet.js",
    "godot.html": "godot.html",
    "godot.offline.html": "godot.offline.html",
    "godot.service.worker.js": "godot.service.worker.js",
}

def _artifact_paths(name, platform, variant, options):
    if platform == "web":
        roles = dict(_WEB_PRODUCTS)
        if options.get("dlink_enabled") == "yes":
            roles["godot.side.wasm"] = "godot.side.wasm"
        return {key: name + "/" + value for key, value in roles.items()}
    if platform in ["ios", "tvos", "visionos"]:
        return {"engine_archive": name + "/libgodot.a"}
    if platform == "android":
        return {"android_aar": name + "/godot.aar"}
    if platform == "macos" and variant != "editor":
        return {
            "executable": name,
            "engine_archive": name + ".link/libgodot.a",
            "engine_link_args": name + ".link/link.rsp",
        }
    return {"executable": name + (".exe" if platform == "windows" else "")}

def _source_result(ctx, build, outputs, plan):
    artifacts = outputs.artifacts
    groups = OutputGroupInfo(engine_version = depset([outputs.version]), engine_plan = plan)
    if ctx.attr.variant == "editor":
        executable = artifacts["executable"]
        return [
            DefaultInfo(executable = executable, runfiles = engine_runfiles(ctx, [executable])),
            EditorBuildInfo(version = None, capabilities = build.capabilities),
            groups,
        ]
    template = GodotTemplateInfo(
        version = None,
        variant = ctx.attr.variant,
        platform = build.platform,
        capabilities = build.capabilities,
        abi = build.abi,
        artifacts = artifacts,
        link_info = engine_link_info(ctx, build.cc, artifacts),
    )
    return template_result(template, engine_runfiles(ctx, artifacts.values())) + [groups]

def _source_engine(ctx):
    platform = engine_platform(ctx)
    abi = target_abi(ctx)
    if ctx.attr.variant == "editor" and platform not in ["linux", "macos", "windows"]:
        fail("godot_engine editor must produce a runnable desktop editor")
    options, capabilities = engine_options(ctx, platform)
    paths = _artifact_paths(ctx.label.name, platform, ctx.attr.variant, options)
    artifacts = {role: ctx.actions.declare_file(path) for role, path in paths.items()}
    version = ctx.actions.declare_file(ctx.label.name + ".version.json")
    needs_cc = platform not in ["android", "web"]
    cc = find_cc_toolchain(ctx, mandatory = needs_cc)
    cc_spec = linux_toolchain(ctx, cc) if platform == "linux" else None
    build = struct(
        platform = platform,
        abi = abi,
        options = options,
        capabilities = capabilities,
        cc = cc,
        cc_spec = cc_spec,
    )
    outputs = struct(artifacts = artifacts, version = version)
    plan = register_engine_actions(ctx, build, outputs)
    return _source_result(ctx, build, outputs, plan)

_SOURCE_ATTRS = apple_support.action_required_attrs() | apple_support.platform_constraint_attrs() | dict(
    PLATFORM_ATTRS,
    **dict(
        VARIANT_ATTRS,
        source = attr.label(mandatory = True, allow_files = True),
        modules = attr.label_list(allow_files = True),
        build_profile = attr.label(allow_single_file = [".gdbuild"]),
        build_options = attr.string_dict(),
        _jobs = attr.label(default = Label("@godot_engine_jobs//:jobs"), providers = [EngineJobsInfo]),
        _scons = attr.label(default = Label("//engine_support:scons"), cfg = "exec", executable = True),
        _simulator = attr.label(default = Label("@apple_support//constraints:simulator")),
    )
)
_SOURCE_TOOLCHAINS = [DRIVER] + use_cc_toolchain(mandatory = False)

_engine_editor_rule = rule(implementation = _source_engine, executable = True, attrs = _SOURCE_ATTRS, toolchains = _SOURCE_TOOLCHAINS, fragments = ["apple", "cpp"])
_engine_template_rule = rule(implementation = _source_engine, attrs = _SOURCE_ATTRS, toolchains = _SOURCE_TOOLCHAINS, fragments = ["apple", "cpp"])

def _godot_engine(name, visibility, variant, **kwargs):
    attrs = dict(kwargs, variant = variant, visibility = visibility)
    if variant == "editor":
        make_editor(_engine_editor_rule, name, attrs)
    else:
        make_template(_engine_template_rule, name, attrs)

godot_engine = macro(
    doc = """
    Build Godot from source for the selected target platform. The incremental
    driver toolchain exposes its Linux or macOS compilation plan through the
    engine_plan output group. The default driver builds in one action.

    The editor variant is runnable and provides `GodotEditorInfo`. Set `args` to pass
    default arguments to Godot when running that target with `bazel run`. The built-in
    `args` and `output_licenses` attributes apply only to the editor variant.
    Template variants provide `GodotTemplateInfo` for platform packaging.
    An Apple template built as a static archive carries its native link
    context in `GodotTemplateInfo.link_info`. Use `godot_apple_link` to
    expose direct `CcInfo` to the Apple application.
    """,
    inherit_attrs = _engine_editor_rule,
    attrs = {
        "build_options": attr.string_dict(doc = "Additional SCons options for the engine build."),
        "build_profile": attr.label(
            doc = "Optional Godot .gdbuild file limiting the classes and features compiled into the engine.",
            allow_single_file = [".gdbuild"],
        ),
        "capabilities": attr.string_list(doc = MACRO_CAPABILITIES_DOC + " Precision, thread support and Web dynamic linking are derived from build_options. Explicit declarations for these capabilities must agree."),
        "modules": attr.label_list(
            doc = "Additional Godot engine module source targets supplied to the engine build.",
            allow_files = True,
        ),
        "source": attr.label(
            doc = "One target supplying the Godot source tree, as a file list or directory.",
            mandatory = True,
            allow_files = True,
        ),
        "variant": attr.string(doc = MACRO_VARIANT_DOC, mandatory = True, configurable = False, values = VARIANTS),
    },
    implementation = _godot_engine,
)
