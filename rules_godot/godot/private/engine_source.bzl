"""Source-engine targets, their SCons actions, and the resulting link metadata."""

load("@apple_support//lib:apple_support.bzl", "apple_support")
load("@rules_cc//cc:action_names.bzl", "ACTION_NAMES")
load("@rules_cc//cc:find_cc_toolchain.bzl", "find_cc_toolchain", "use_cc_toolchain")
load("@rules_cc//cc/common:cc_common.bzl", "cc_common")
load("@rules_cc//cc/common:cc_info.bzl", "CcInfo")
load("//engine_support:jobs.bzl", "EngineJobsInfo")
load("//godot:providers.bzl", "GodotTemplateInfo")
load(":content.bzl", "DRIVER", "driver_command")
load(":engine_runtime.bzl", "EditorBuildInfo", "MACRO_CAPABILITIES_DOC", "MACRO_VARIANT_DOC", "PLATFORM_ATTRS", "VARIANTS", "VARIANT_ATTRS", "engine_platform", "engine_runfiles", "make_editor", "make_template", "template_result")
load(":features.bzl", "target_abi")

_APPLE_PLATFORMS = ["ios", "macos", "tvos", "visionos"]
_APPLE_TOOL_OVERRIDES = [
    "MACOS_SDK_PATH",
    "TVOS_SDK_PATH",
    "VISIONOS_SDK_PATH",
    "accesskit_sdk_path",
    "angle_libs",
    "vulkan_sdk_path",
]

_RESERVED_OPTIONS = [
    "ANDROID_HOME",
    "ANDROID_NDK_ROOT",
    "APPLE_SDK_PATH",
    "APPLE_TOOLCHAIN_PATH",
    "AR",
    "CC",
    "CXX",
    "IOS_SDK_PATH",
    "IOS_TOOLCHAIN_PATH",
    "LINK",
    "RANLIB",
    "SWIFT_FRONTEND",
    "apple_target_triple",
    "arch",
    "build_profile",
    "c_compiler_launcher",
    "cache_path",
    "cpp_compiler_launcher",
    "custom_modules",
    "custom_modules_recursive",
    "extra_suffix",
    "generate_android_binaries",
    "generate_apk",
    "generate_bundle",
    "import_env_vars",
    "ios_simulator",
    "ios_triple",
    "ninja_file",
    "num_jobs",
    "object_prefix",
    "platform",
    "profile",
    "redirect_build_objects",
    "sdk_path",
    "simulator",
    "target",
]

def _loose_files(target, marker, files):
    roots = [f for f in files if f.basename == marker and not f.is_directory]
    if not roots:
        fail("%s must provide a tree, an archive, or files with a %s at the bundle root" % (target.label, marker))
    root = sorted([f.dirname for f in roots], key = len)[0]
    if root and any([not f.path.startswith(root + "/") for f in files]):
        fail("%s: bundle must place every file under %s" % (target.label, root))
    offset = len(root) + 1 if root else 0
    return struct(
        tree = None,
        files = [struct(source = f.path, destination = f.path[offset:]) for f in files],
        name = root.rsplit("/", 1)[-1] or target.label.name,
    )

def _bundle(target, marker):
    files = target.files.to_list()
    if len(files) == 1:
        file = files[0]
        if file.is_directory:
            return struct(tree = file.path, files = [], name = file.basename)
        if file.extension in ["tar", "gz", "xz", "zip", "tgz"]:
            return struct(archive = file.path, files = [], name = target.label.name)
    return _loose_files(target, marker, files)

def _scons_bool(option, value):
    value_lower = value.lower()
    if value_lower in ["y", "yes", "true", "t", "1", "on", "all"]:
        return "yes"
    if value_lower in ["n", "no", "false", "f", "0", "off", "none"]:
        return "no"
    fail("invalid SCons boolean %s: %r" % (option, value))

def _source_outputs(ctx, platform, options):
    prefix = ctx.label.name + "/"
    if platform == "web":
        roles = {
            "loader_js": "godot.js",
            "wasm": "godot.wasm",
            "godot.audio.worklet.js": "godot.audio.worklet.js",
            "godot.audio.position.worklet.js": "godot.audio.position.worklet.js",
            "godot.html": "godot.html",
            "godot.offline.html": "godot.offline.html",
            "godot.service.worker.js": "godot.service.worker.js",
        }
        if options.get("dlink_enabled") == "yes":
            roles["godot.side.wasm"] = "godot.side.wasm"
        return {key: ctx.actions.declare_file(prefix + value) for key, value in roles.items()}
    if platform in ["ios", "tvos", "visionos"]:
        return {"engine_archive": ctx.actions.declare_file(prefix + "libgodot.a")}
    if platform == "android":
        return {"android_aar": ctx.actions.declare_file(prefix + "godot.aar")}
    executable = ctx.actions.declare_file(ctx.label.name + (".exe" if platform == "windows" else ""))
    if platform == "macos" and ctx.attr.variant != "editor":
        return {
            "executable": executable,
            "engine_archive": ctx.actions.declare_file(ctx.label.name + ".link/libgodot.a"),
            "engine_link_args": ctx.actions.declare_file(ctx.label.name + ".link/link.rsp"),
        }
    return {"executable": executable}

def _linux_toolchain(ctx, cc):
    features = cc_common.configure_features(ctx = ctx, cc_toolchain = cc, requested_features = ctx.features, unsupported_features = ctx.disabled_features)
    compile_variables = cc_common.create_compile_variables(cc_toolchain = cc, feature_configuration = features)

    # Keep default libraries (including their linker state flags) after SCons's objects.
    link_arguments = "__rules_godot_scons_link_arguments__"
    link_variables = cc_common.create_link_variables(cc_toolchain = cc, feature_configuration = features, user_link_flags = [link_arguments])
    tools = {}
    for key, action_name, variables in [
        ("CC", ACTION_NAMES.c_compile, compile_variables),
        ("CXX", ACTION_NAMES.cpp_compile, compile_variables),
        ("LINK", ACTION_NAMES.cpp_link_executable, link_variables),
    ]:
        flags = cc_common.get_memory_inefficient_command_line(feature_configuration = features, action_name = action_name, variables = variables)
        action = dict(
            path = cc_common.get_tool_for_action(feature_configuration = features, action_name = action_name),
            flags = flags,
            env = cc_common.get_environment_variables(feature_configuration = features, action_name = action_name, variables = variables),
        )
        if key == "LINK" and link_arguments in flags:
            argument_index = flags.index(link_arguments)
            action["flags"] = flags[:argument_index] + flags[argument_index + 1:]
            if link_arguments in action["flags"]:
                fail("Linux C++ toolchain expanded user_link_flags more than once for the Godot executable link")
            if argument_index < len(action["flags"]):
                action["argument_index"] = argument_index
        tools[key] = action
    return dict(tools = tools, sysroot = cc.sysroot)

def _web_capabilities(threaded, options):
    known = ["web:threads"] if threaded else []
    if options["dlink_enabled"] == "yes":
        known.append("web:dlink")
    return known

def _build_capability(capability):
    return capability.startswith("precision:") or capability in ["feature:threads", "feature:nothreads", "web:threads", "web:dlink"]

def _source_capabilities(ctx, platform, options):
    threaded = options["threads"] == "yes"
    known = ["precision:" + options["precision"], "feature:threads" if threaded else "feature:nothreads"]
    if platform == "web":
        known.extend(_web_capabilities(threaded, options))
    declared = [cap for cap in ctx.attr.capabilities if _build_capability(cap)]
    for cap in declared:
        if cap not in known:
            fail("%s: %s conflicts with engine build_options" % (ctx.label, cap))
    return sorted(depset(known + ctx.attr.capabilities).to_list())

def _remote_capable(ctx, platform, build):
    if build.sdk_identity:
        return True
    if platform not in _APPLE_PLATFORMS:
        return False
    xcode_config = ctx.attr._xcode_config[apple_common.XcodeVersionConfig]
    options = build.options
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

def _is_scons_option(option):
    return option and all([
        ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_"
        for ch in option.elems()
    ])

def _check_build_options(options):
    for option in sorted(options):
        if option in _RESERVED_OPTIONS:
            fail("build_options cannot override %r" % option)
        if not _is_scons_option(option):
            fail("not an SCons option name: %r" % option)

def _source_options(ctx, platform):
    _check_build_options(ctx.attr.build_options)
    options = dict({"precision": "single", "threads": "yes"}, **ctx.attr.build_options)
    options["precision"] = options["precision"].lower()
    if options["precision"] not in ["single", "double"]:
        fail("%s: build_options precision must be single or double, got %r" % (ctx.label, options["precision"]))
    if platform == "web":
        options.setdefault("dlink_enabled", "no")
    for name in ["dlink_enabled", "threads", "use_llvm"]:
        if name in options:
            options[name] = _scons_bool(name, options[name])
    return options

def _is_sdk_identity(value):
    if not value.startswith("sha256:") or len(value) != 71:
        return False
    return all([character in "0123456789abcdef" for character in value[7:].elems()])

def _sdk_identity(ctx):
    value = ctx.configuration.default_shell_env.get("RULES_GODOT_SDK_ID", "")
    if value and not _is_sdk_identity(value):
        fail("RULES_GODOT_SDK_ID must be an immutable sha256:<64 lowercase hex characters> identity")
    return value

def _write_build_request(ctx, build, outputs, jobs):
    modules = [_bundle(module, "SCsub") for module in ctx.attr.modules]
    source = _bundle(ctx.attr.source, "SConstruct")
    profile = ctx.file.build_profile
    spec = ctx.actions.declare_file(ctx.label.name + ".engine.request.json")
    ctx.actions.write(spec, json.encode(dict(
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
        sdk_identity = build.sdk_identity or None,
        scons = ctx.executable._scons.path,
        jobs = jobs,
        version_file = outputs.version.path,
        artifacts = {key: value.path for key, value in outputs.artifacts.items()},
    )))
    return spec

def _register_build(ctx, build, outputs):
    remote = _remote_capable(ctx, build.platform, build)
    budget = ctx.attr._jobs[EngineJobsInfo]
    jobs = budget.remote if remote else budget.local
    spec = _write_build_request(ctx, build, outputs, jobs)
    command = driver_command(ctx.toolchains[DRIVER], "engine-build", spec, guard = build.cc_spec != None or "engine_link_args" in outputs.artifacts)
    _run_source_engine(
        ctx,
        build.platform,
        executable = command.executable,
        arguments = command.arguments,
        inputs = depset([spec] + ctx.files.build_profile, transitive = [ctx.attr.source.files] + ([build.cc.all_files] if build.cc else []) + [t.files for t in ctx.attr.modules]),
        tools = [ctx.attr._scons[DefaultInfo].files_to_run] + command.tools,
        outputs = outputs.artifacts.values() + [outputs.version],
        use_default_shell_env = True,
        mnemonic = "GodotEngineBuild",
        execution_requirements = {} if remote else {"no-remote": "1"},
        resource_set = {"cpu": jobs},
        toolchain = DRIVER,
    )

def _engine_link_info(ctx, cc, artifacts):
    if "engine_archive" not in artifacts:
        return None
    features = cc_common.configure_features(ctx = ctx, cc_toolchain = cc, requested_features = ctx.features, unsupported_features = ctx.disabled_features)
    library = cc_common.create_library_to_link(
        actions = ctx.actions,
        cc_toolchain = cc,
        feature_configuration = features,
        static_library = artifacts["engine_archive"],
    )
    response = artifacts.get("engine_link_args")
    linker_input = cc_common.create_linker_input(
        owner = ctx.label,
        libraries = depset([library]),
        additional_inputs = depset([response] if response else []),
        user_link_flags = depset(["@" + response.path] if response else []),
    )
    return CcInfo(linking_context = cc_common.create_linking_context(linker_inputs = depset([linker_input])))

def _source_result(ctx, build, outputs):
    version = outputs.version
    artifacts = outputs.artifacts
    capabilities = build.capabilities
    if ctx.attr.variant == "editor":
        executable = artifacts["executable"]
        return [
            DefaultInfo(executable = executable, runfiles = engine_runfiles(ctx, [executable])),
            EditorBuildInfo(version = None, capabilities = capabilities),
            OutputGroupInfo(engine_version = depset([version])),
        ]
    template = GodotTemplateInfo(
        version = None,
        variant = ctx.attr.variant,
        platform = build.platform,
        capabilities = capabilities,
        abi = build.abi,
        artifacts = artifacts,
        link_info = _engine_link_info(ctx, build.cc, artifacts),
    )
    return template_result(template, engine_runfiles(ctx, artifacts.values())) + [
        OutputGroupInfo(engine_version = depset([version])),
    ]

def _source_engine(ctx):
    platform = engine_platform(ctx)
    abi = target_abi(ctx)
    if ctx.attr.variant == "editor" and platform not in ["linux", "macos", "windows"]:
        fail("godot_engine editor must produce a runnable desktop editor")
    options = _source_options(ctx, platform)
    capabilities = _source_capabilities(ctx, platform, options)
    artifacts = _source_outputs(ctx, platform, options)
    version = ctx.actions.declare_file(ctx.label.name + ".version.json")
    needs_cc = platform not in ["android", "web"]
    cc = find_cc_toolchain(ctx, mandatory = needs_cc)
    cc_spec = _linux_toolchain(ctx, cc) if platform == "linux" else None
    build = struct(
        platform = platform,
        abi = abi,
        options = options,
        capabilities = capabilities,
        cc = cc,
        cc_spec = cc_spec,
        sdk_identity = _sdk_identity(ctx),
    )
    outputs = struct(artifacts = artifacts, version = version)
    _register_build(ctx, build, outputs)
    return _source_result(ctx, build, outputs)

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
    Build Godot from source for the selected target platform. The editor variant
    is runnable and provides `GodotEditorInfo`. Set `args` to pass default
    arguments to Godot when running that target with `bazel run`. The built-in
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
