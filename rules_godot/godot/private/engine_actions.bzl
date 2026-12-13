"""Register a single SCons action or expand its configured object graph."""

load("@apple_support//lib:apple_support.bzl", "apple_support")
load(":content.bzl", "DRIVER", "driver_command")
load(":engine_bundle.bzl", "source_bundle")
load(":engine_incremental.bzl", "incremental_engine")

_ENGINE_JOBS = 8
_APPLE_PLATFORMS = ["ios", "macos", "tvos", "visionos"]
_APPLE_TOOL_OVERRIDES = [
    "MACOS_SDK_PATH",
    "TVOS_SDK_PATH",
    "VISIONOS_SDK_PATH",
    "accesskit_sdk_path",
    "angle_libs",
    "vulkan_sdk_path",
]

def _is_sdk_identity(value):
    if not value.startswith("sha256:") or len(value) != 71:
        return False
    return all([character in "0123456789abcdef" for character in value[7:].elems()])

def _sdk_identity(ctx):
    value = ctx.configuration.default_shell_env.get("RULES_GODOT_SDK_ID", "")
    if value and not _is_sdk_identity(value):
        fail("RULES_GODOT_SDK_ID must be an immutable sha256:<64 lowercase hex characters> identity")
    return value

def _build_request(ctx, build, outputs):
    modules = [source_bundle(module, "SCsub") for module in ctx.attr.modules]
    source = source_bundle(ctx.attr.source, "SConstruct")
    profile = ctx.file.build_profile
    return dict(
        schema = 1,
        platform = build.platform,
        abi = build.abi,
        simulator = ctx.target_platform_has_constraint(ctx.attr._simulator[platform_common.ConstraintValueInfo]),
        variant = ctx.attr.variant,
        source = source,
        modules = modules,
        profile = profile.path if profile else None,
        options = build.options,
        jobs = _ENGINE_JOBS,
        compiler = build.cc_spec["tools"]["CC"]["path"] if build.cc_spec else None,
        linux_toolchain = build.cc_spec,
        sdk_identity = _sdk_identity(ctx) or None,
        scons = ctx.executable._scons.path,
        version_file = outputs.version.path,
        artifacts = {key: value.path for key, value in outputs.artifacts.items()},
    )

def _remote_capable(ctx, request):
    if request["sdk_identity"] or request["platform"] not in _APPLE_PLATFORMS:
        return bool(request["sdk_identity"])
    xcode_config = ctx.attr._xcode_config[apple_common.XcodeVersionConfig]
    options = request["options"]
    custom_tools = options.get("macports_clang", "no").lower() != "no" or any([options.get(name) for name in _APPLE_TOOL_OVERRIDES])
    return not custom_tools and xcode_config.availability() in ["both", "remote"]

def _run_source_engine(ctx, platform, **action_args):
    if platform not in _APPLE_PLATFORMS:
        ctx.actions.run(**action_args)
        return
    apple_support.run(
        actions = ctx.actions,
        apple_platform_info = apple_support.platform_info_from_rule_ctx(ctx),
        xcode_config = ctx.attr._xcode_config[apple_common.XcodeVersionConfig],
        **action_args
    )

def register_engine_actions(ctx, build, outputs):
    """
    Register the engine actions selected by the driver toolchain.

    Args:
        ctx: The source engine rule context.
        build: Target platform, SCons options and C++ toolchain.
        outputs: Declared products and version file.

    Returns:
        The plan tree for the engine_plan output group, empty for a single action.
    """
    request = _build_request(ctx, build, outputs)
    remote = _remote_capable(ctx, request)
    spec = ctx.actions.declare_file(ctx.label.name + ".engine.request.json")
    inputs = depset(
        [spec] + ctx.files.build_profile,
        transitive = [ctx.attr.source.files] + ([build.cc.all_files] if build.cc else []) + [t.files for t in ctx.attr.modules],
    )
    requirements = {} if remote else {"no-remote": "1"}
    driver = ctx.toolchains[DRIVER]
    if driver.incremental_engine and build.platform in ["macos", "linux"]:
        return incremental_engine(ctx, build, outputs, struct(
            inputs = inputs,
            requirements = requirements,
            spec = spec,
            request = request,
        ))
    ctx.actions.write(spec, json.encode(request))
    command = driver_command(driver, "engine-build", spec, guard = build.cc_spec != None or "engine_link_args" in outputs.artifacts)
    _run_source_engine(
        ctx,
        build.platform,
        executable = command.executable,
        arguments = command.arguments,
        inputs = inputs,
        tools = [ctx.attr._scons[DefaultInfo].files_to_run] + command.tools,
        outputs = outputs.artifacts.values() + [outputs.version],
        use_default_shell_env = True,
        mnemonic = "GodotEngineBuild",
        execution_requirements = requirements,
        resource_set = {"cpu": _ENGINE_JOBS},
        toolchain = DRIVER,
    )

    return depset()
