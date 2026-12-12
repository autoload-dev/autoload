"""Register a single SCons action or expand its configured object graph."""

load("@apple_support//lib:apple_support.bzl", "apple_support")
load("//engine_support:jobs.bzl", "EngineJobsInfo")
load(":content.bzl", "DRIVER", "driver_command")

_APPLE_PLATFORMS = ["ios", "macos", "tvos", "visionos"]
_APPLE_TOOL_OVERRIDES = [
    "MACOS_SDK_PATH",
    "TVOS_SDK_PATH",
    "VISIONOS_SDK_PATH",
    "accesskit_sdk_path",
    "angle_libs",
    "vulkan_sdk_path",
]

def _loose_files(target, marker, files):
    roots = [f.dirname for f in files if f.basename == marker and not f.is_directory]
    if not roots:
        fail("%s must provide a tree, an archive, or files with a %s at the bundle root" % (target.label, marker))
    root = sorted(roots, key = len)[0]
    prefix = root + "/" if root else ""
    if not all([f.path.startswith(prefix) for f in files]):
        fail("%s: bundle must place every file under %s" % (target.label, root))
    return struct(
        tree = None,
        files = [struct(source = f.path, destination = f.path.removeprefix(prefix)) for f in files],
        name = root.rsplit("/", 1)[-1] or target.label.name,
    )

def _bundle(target, marker):
    files = target.files.to_list()
    if len(files) != 1:
        return _loose_files(target, marker, files)
    file = files[0]
    if file.is_directory:
        return struct(tree = file.path, files = [], name = file.basename)
    if file.extension in ["tar", "gz", "xz", "zip", "tgz"]:
        return struct(archive = file.path, files = [], name = target.label.name)
    return _loose_files(target, marker, files)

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
    modules = [_bundle(module, "SCsub") for module in ctx.attr.modules]
    source = _bundle(ctx.attr.source, "SConstruct")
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
        compiler = build.cc_spec["tools"]["CC"]["path"] if build.cc_spec else None,
        linux_toolchain = build.cc_spec,
        sdk_identity = _sdk_identity(ctx) or None,
        scons = ctx.executable._scons.path,
        version_file = outputs.version.path,
        artifacts = {key: value.path for key, value in outputs.artifacts.items()},
    )

def _remote_capable(ctx, request):
    if request["sdk_identity"]:
        return True
    if request["platform"] not in _APPLE_PLATFORMS:
        return False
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

def _read_plan(entries):
    files = {}
    commands = {}
    dependencies = {}
    for entry in entries:
        kind, path = entry.tree_relative_path.split("/", 1)
        if kind == "files":
            files[path] = entry
        elif kind == "commands":
            commands[path.removesuffix(".json")] = entry
        elif kind == "inputs":
            obj, indices = path.rsplit("/", 1)
            dependencies.setdefault(obj, []).extend(indices.split(","))
        else:
            fail("Unknown engine plan entry: " + entry.path)

    # map_directory exposes paths, not file contents. The preparation action
    # numbers the staged files in path order and emits the input indices in
    # marker names. The markers themselves stay out of the compile cache key.
    ordered = [files[path] for path in sorted(files)]
    return ordered, commands, dependencies

def _compile(template_ctx, **kwargs):
    ordered, commands, dependencies = _read_plan(kwargs["input_directories"]["plan"].children)
    for obj, command in commands.items():
        inputs = [ordered[int(index)] for index in sorted(dependencies[obj])]
        output = template_ctx.declare_file(obj, directory = kwargs["output_directories"]["objects"])
        template_ctx.run(
            executable = kwargs["tools"]["driver"],
            inputs = depset([command] + inputs, transitive = [kwargs["additional_inputs"]["cc"]]),
            outputs = [output],
            arguments = ["engine-compile", "--request", command.path],
            progress_message = "Compiling Godot " + obj,
        )

def _apple_env(ctx, requirements):
    config = ctx.attr._xcode_config[apple_common.XcodeVersionConfig]
    platform = apple_support.platform_info_from_rule_ctx(ctx).platform
    requirements.update(config.execution_info())
    return apple_common.apple_host_system_env(config) | apple_common.target_apple_env(config, platform)

def _incremental_engine(ctx, build, outputs, action):
    driver = ctx.toolchains[DRIVER]
    plan = ctx.actions.declare_directory(ctx.label.name + ".plan")
    objects = ctx.actions.declare_directory(ctx.label.name + ".objects")
    spec = action.spec
    request = dict(action.request, plan = plan.path, objects = objects.path)
    ctx.actions.write(spec, json.encode(request))
    requirements = dict(action.requirements)
    env = _apple_env(ctx, requirements) if build.platform == "macos" else {}
    common = dict(
        env = env,
        execution_requirements = requirements,
        toolchain = DRIVER,
        use_default_shell_env = True,
    )
    prepare = driver_command(driver, "engine-prepare", spec, guard = True)
    scons = ctx.attr._scons[DefaultInfo].files_to_run
    ctx.actions.run(
        executable = prepare.executable,
        arguments = prepare.arguments,
        tools = [scons] + prepare.tools,
        inputs = action.inputs,
        outputs = [plan],
        resource_set = {"cpu": request["jobs"]},
        mnemonic = "GodotEnginePrepare",
        **common
    )
    ctx.actions.map_directory(
        input_directories = {"plan": plan},
        output_directories = {"objects": objects},
        additional_inputs = {"cc": build.cc.all_files},
        tools = {"driver": driver.tool},
        implementation = _compile,
        mnemonic = "GodotEngineCompile",
        resource_set = {"cpu": 1},
        **common
    )
    link = driver_command(driver, "engine-link", spec)
    ctx.actions.run(
        executable = link.executable,
        arguments = link.arguments,
        tools = [scons],
        inputs = depset([objects], transitive = [action.inputs]),
        outputs = outputs.artifacts.values() + [outputs.version],
        resource_set = {"cpu": request["jobs"]},
        mnemonic = "GodotEngineLink",
        **common
    )
    return depset([plan])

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
    budget = ctx.attr._jobs[EngineJobsInfo]
    jobs = budget.remote if remote else budget.local
    spec = ctx.actions.declare_file(ctx.label.name + ".engine.request.json")
    request = dict(request, jobs = jobs)
    inputs = depset(
        [spec] + ctx.files.build_profile,
        transitive = [ctx.attr.source.files] + ([build.cc.all_files] if build.cc else []) + [t.files for t in ctx.attr.modules],
    )
    requirements = {} if remote else {"no-remote": "1"}
    driver = ctx.toolchains[DRIVER]
    if driver.incremental_engine and build.platform in ["macos", "linux"]:
        return _incremental_engine(ctx, build, outputs, struct(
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
        resource_set = {"cpu": jobs},
        toolchain = DRIVER,
    )

    return depset()
