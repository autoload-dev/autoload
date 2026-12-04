"""Engine variants and native GDExtension bindings."""

load("@apple_support//lib:apple_support.bzl", "apple_support")
load("@rules_cc//cc:action_names.bzl", "ACTION_NAMES")
load("@rules_cc//cc:find_cc_toolchain.bzl", "find_cc_toolchain", "use_cc_toolchain")
load("@rules_cc//cc/common:cc_common.bzl", "cc_common")
load("@rules_cc//cc/common:cc_info.bzl", "CcInfo")
load("//godot:providers.bzl", "GodotBindingInfo", "GodotEditorInfo", "GodotExtensionInfo", "GodotTemplateInfo")
load(":content.bzl", "DRIVER", "action", "content", "driver_command", "entry", "leaf_node", "local", "path", "single")
load(":features.bzl", "TARGET_CPU_ATTRS", "target_abi")

LinuxTemplateDataInfo = provider("Supporting files of a prebuilt Linux template.", fields = {"files": "Explicit runtime files from godot_prebuilt_engine.data."})
_EditorBuildInfo = provider("Editor build identity used by the inspection action.", fields = ["version", "capabilities"])

_ENGINE_JOBS = 8

_VARIANTS = ["editor", "template_debug", "template_release"]
_APPLE_PLATFORMS = ["ios", "macos", "tvos", "visionos"]
_APPLE_TOOL_OVERRIDES = [
    "MACOS_SDK_PATH",
    "TVOS_SDK_PATH",
    "VISIONOS_SDK_PATH",
    "accesskit_sdk_path",
    "angle_libs",
    "vulkan_sdk_path",
]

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

def _platform(ctx):
    for constraint, platform in _OPERATING_SYSTEMS.items():
        if ctx.target_platform_has_constraint(getattr(ctx.attr, "_os_" + constraint)[platform_common.ConstraintValueInfo]):
            return platform
    if target_abi(ctx) in ["wasm32", "wasm64"]:
        return "web"
    fail("%s: unsupported Godot target platform" % ctx.label)

def _runfiles(ctx, direct, targets = []):
    return ctx.runfiles(files = direct, transitive_files = depset(transitive = [target.files for target in targets])).merge_all([
        target[DefaultInfo].default_runfiles
        for target in targets
    ])

def _editor_facade(ctx):
    runner = ctx.attr.tool[DefaultInfo]
    metadata = ctx.attr.tool[_EditorBuildInfo]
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
        DefaultInfo(executable = executable, runfiles = _runfiles(ctx, [tool.executable], [ctx.attr.tool])),
        GodotEditorInfo(version = metadata.version, capabilities = metadata.capabilities, tool = tool, api_digest = identity),
        OutputGroupInfo(editor_api = depset([identity]), engine_version = version_files),
    ]

_editor_rule = rule(
    implementation = _editor_facade,
    executable = True,
    attrs = {
        "tool": attr.label(executable = True, cfg = "target", mandatory = True, providers = [_EditorBuildInfo]),
    },
    toolchains = [DRIVER],
)

def _make_editor(implementation, name, variant, version = None, **kwargs):
    runner = name + "__tool"
    if version != None:
        kwargs["version"] = version
    implementation(name = runner, variant = variant, **dict(kwargs, visibility = ["//visibility:private"]))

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

def _prebuilt_editor(ctx):
    version = _pinned_version(ctx)
    target = ctx.attr.deps
    binary = target[DefaultInfo].files_to_run.executable or single(target)
    executable = ctx.actions.declare_file(ctx.label.name + (".exe" if _platform(ctx) == "windows" else ""))
    ctx.actions.symlink(output = executable, target_file = binary, is_executable = True)
    return [
        DefaultInfo(executable = executable, runfiles = _runfiles(ctx, [binary], [target] + ctx.attr.data)),
        _EditorBuildInfo(version = version, capabilities = ctx.attr.capabilities),
        OutputGroupInfo(),
    ]

def _template_result(ctx, artifacts, platform, abi, version, runfiles, link_info, capabilities):
    return [
        DefaultInfo(files = depset(artifacts.values()), runfiles = runfiles),
        GodotTemplateInfo(
            version = version,
            variant = ctx.attr.variant,
            platform = platform,
            capabilities = capabilities,
            abi = abi,
            artifacts = artifacts,
            link_info = link_info,
        ),
    ]

def _web_artifacts(primary, siblings):
    if primary.extension not in ["js", "wasm"] or primary.basename.endswith(".side.wasm"):
        fail("Web artifact must be the main loader .js or main .wasm")
    stem = primary.basename.removesuffix("." + primary.extension)
    roles = {stem + ".js": "loader_js", stem + ".wasm": "wasm"}
    artifacts = {}
    for file in [primary] + siblings:
        role = roles.get(file.basename, file.basename)
        if role in artifacts or file.is_directory:
            fail("ambiguous Web product role %s" % role)
        artifacts[role] = file
    if not all([role in artifacts for role in ["wasm", "loader_js"]]):
        fail("Web engine product needs one loader .js and matching .wasm across artifact and data")
    return artifacts

def _prebuilt_template(ctx):
    version = _pinned_version(ctx)
    platform = _platform(ctx)
    abi = target_abi(ctx)
    capabilities = ctx.attr.capabilities
    if platform in ["linux", "android", "ios", "tvos", "visionos"]:
        if "feature:threads" in capabilities and "feature:nothreads" in capabilities:
            fail("%s: declare only one of feature:threads and feature:nothreads" % ctx.label)
        if "feature:threads" not in capabilities and "feature:nothreads" not in capabilities:
            capabilities = capabilities + ["feature:threads"]
    target = ctx.attr.deps
    link = None
    if platform == "ios" or platform == "tvos" or platform == "visionos":
        if CcInfo not in target:
            fail("%s: Apple engine artifact must supply CcInfo with its archive and link dependencies" % target.label)
        link = target[CcInfo]
        archives = [file for file in target.files.to_list() if file.extension == "a"]
        if not archives:
            archives = depset([
                library.static_library or library.pic_static_library
                for linker_input in link.linking_context.linker_inputs.to_list()
                if linker_input.owner == target.label
                for library in linker_input.libraries
                if library.static_library or library.pic_static_library
            ]).to_list()
        if len(archives) != 1:
            fail("%s: Apple engine artifact must expose one direct static archive through DefaultInfo or CcInfo" % target.label)
        artifacts = {"engine_archive": archives[0]}
    elif platform == "android":
        aar = single(target)
        if aar.extension != "aar":
            fail("%s: Android engine artifact must be an unpacked .aar file" % target.label)
        artifacts = {"android_aar": aar}
    elif platform == "web":
        artifacts = _web_artifacts(single(target), ctx.files.data)
    else:
        artifacts = {"executable": target[DefaultInfo].files_to_run.executable or single(target)}
    result = _template_result(ctx, artifacts, platform, abi, version, _runfiles(ctx, artifacts.values(), [target] + ctx.attr.data), link, capabilities)
    if platform == "linux":
        result.append(LinuxTemplateDataInfo(files = depset(ctx.files.data)))
    return result

_PLATFORM_ATTRS = dict(
    {"_os_" + name: attr.label(default = Label("@platforms//os:" + name)) for name in _OPERATING_SYSTEMS},
    **TARGET_CPU_ATTRS
)
_VARIANT_ATTRS = {"variant": attr.string(mandatory = True, values = _VARIANTS), "capabilities": attr.string_list()}
_PREBUILT_ATTRS = dict(_PLATFORM_ATTRS, **dict(
    _VARIANT_ATTRS,
    deps = attr.label(mandatory = True, allow_files = True),
    data = attr.label_list(allow_files = True),
    version = attr.string(mandatory = True),
))

_prebuilt_editor_rule = rule(implementation = _prebuilt_editor, executable = True, attrs = _PREBUILT_ATTRS)
_prebuilt_template_rule = rule(implementation = _prebuilt_template, attrs = _PREBUILT_ATTRS)

def _pinned_version(ctx):
    version = ctx.attr.version
    parts = version.split(".")
    release_length = 3 if len(parts) > 2 and parts[2].isdigit() else 2
    qualifiers = parts[release_length:]
    if (
        len(parts) < 2 or
        not all([part.isdigit() for part in parts[:release_length]]) or
        (qualifiers and (not qualifiers[0] or not qualifiers[0][0].isalpha())) or
        any([not part or not all([ch.isalnum() or ch in "_-" for ch in part.elems()]) for part in qualifiers])
    ):
        fail("%s: expected a Godot version pin such as 4.7.2 or 4.7.2.rc1, got %r" % (ctx.label, version))
    return version

def _godot_prebuilt_engine(name, visibility, variant, artifact, version, **kwargs):
    if variant == "editor":
        _make_editor(_prebuilt_editor_rule, name, variant, version, deps = artifact, visibility = visibility, **kwargs)
    else:
        _make_template(_prebuilt_template_rule, name, visibility, variant, deps = artifact, version = version, **kwargs)

def _make_template(implementation, name, visibility, variant, **kwargs):
    for editor_attr in ["args", "output_licenses"]:
        if kwargs.pop(editor_attr, None) != None:
            fail("%s: %s is only supported for the editor variant" % (name, editor_attr))
    implementation(name = name, visibility = visibility, variant = variant, **kwargs)

_MACRO_VARIANT_DOC = """
Choose `editor`, `template_debug`, or `template_release`. To select
between different roles, use `select()` on the consuming target's attribute.
"""

_MACRO_CAPABILITIES_DOC = "Capability IDs exposed to consumers of the selected editor or template."

godot_prebuilt_engine = macro(
    doc = """
    Adapt a pinned Godot executable or template artifact to the engine contract.
    The editor variant is runnable and provides `GodotEditorInfo`. Template
    variants provide `GodotTemplateInfo` for platform packaging.
    A native Apple static archive supplies its link context through
    `GodotTemplateInfo.link_info`. Pass the template to `godot_apple_link`
    to expose that context as direct `CcInfo` for an Apple application's deps.
    """,
    inherit_attrs = _prebuilt_editor_rule,
    attrs = {
        "artifact": attr.label(
            doc = "The executable, Android AAR, Apple static library target, or main Web loader/wasm file for this variant.",
            mandatory = True,
            allow_files = True,
        ),
        "capabilities": attr.string_list(doc = _MACRO_CAPABILITIES_DOC + " Linux, Android and Apple mobile templates default to feature:threads. Pass feature:nothreads for a single-threaded artifact."),
        "data": attr.label_list(
            doc = "Additional runtime files, including companion Web files for a Web template or files in an editor bundle.",
            allow_files = True,
        ),
        "deps": None,
        "variant": attr.string(doc = _MACRO_VARIANT_DOC, mandatory = True, configurable = False, values = _VARIANTS),
        "version": attr.string(doc = "Exact Godot release of the supplied engine. Numeric pins select stable releases and an omitted patch means zero. A dotted status and build suffix may narrow the pin.", mandatory = True),
    },
    implementation = _godot_prebuilt_engine,
)

def _extension(ctx):
    descriptor = ctx.file.descriptor
    if not ctx.attr.path and not descriptor.is_source:
        fail("a generated GDExtension descriptor requires an explicit path")
    uri = ctx.attr.path or "res://" + local(ctx, descriptor)
    if not uri.endswith(".gdextension"):
        fail("GDExtension path must end in .gdextension: %s" % uri)
    symbol = ctx.attr.entry_symbol
    if not symbol or symbol[0].isdigit() or any([not (ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_") for ch in symbol.elems()]):
        fail("invalid GDExtension entry_symbol: %r" % symbol)
    return [
        content(direct = [entry(ctx, descriptor, uri)], requirements = ["extension:" + uri], node = leaf_node(ctx)),
        GodotExtensionInfo(descriptor = descriptor, path = uri, entry_symbol = symbol),
    ]

godot_gdextension = rule(implementation = _extension, attrs = {
    "descriptor": attr.label(mandatory = True, allow_single_file = [".gdextension"]),
    "path": attr.string(),
    "entry_symbol": attr.string(mandatory = True),
})

def _binding(ctx):
    native = ctx.attr.deps[0]
    mode = ctx.attr.mode
    if mode == "static":
        if CcInfo not in native:
            fail("%s: a static GDExtension requires CcInfo" % native.label)
    else:
        file = single(native)
        if mode == "wasm_side_module" and file.extension != "wasm":
            fail("%s: wasm_side_module requires a .wasm file" % native.label)
        if mode == "shared" and file.extension not in ["dylib", "dll", "so"] and ".so." not in file.basename:
            fail("%s: shared binding requires a dynamic library" % native.label)
    companions = {}
    seen_destinations = {}
    for target, destination in ctx.attr.companions.items():
        file = single(target)
        destination = path(destination)
        if destination in seen_destinations:
            fail("%s: duplicate companion destination %s for %s and %s" % (ctx.label, destination, seen_destinations[destination], target.label))
        if file in companions:
            fail("%s: companion aliases resolve to %s for both %s and %s" % (ctx.label, file, companions[file], destination))
        companions[file] = destination
        seen_destinations[destination] = target.label
    if companions and mode != "shared":
        fail("companions require a shared binding")
    return [GodotBindingInfo(companions = companions, extension = ctx.attr.extension[GodotExtensionInfo], mode = mode, native = native, target_abi = target_abi(ctx))]

_binding_rule = rule(implementation = _binding, attrs = dict(
    _PLATFORM_ATTRS,
    extension = attr.label(mandatory = True, providers = [GodotExtensionInfo]),
    mode = attr.string(mandatory = True, values = ["shared", "static", "wasm_side_module"]),
    companions = attr.label_keyed_string_dict(allow_files = True),
    deps = attr.label_list(mandatory = True, allow_files = True),
))

_native_alias = native.alias

def _godot_extension_binding(name, visibility, native, **kwargs):
    # The selectable native label resolves behind an alias on the list-valued
    # deps edge traversed by rules_apple's resource aspects.
    alias = name + "__native"
    _native_alias(
        name = alias,
        actual = native,
        tags = ["manual"],
        target_compatible_with = kwargs.get("target_compatible_with"),
        testonly = kwargs.get("testonly"),
    )
    _binding_rule(name = name, visibility = visibility, deps = [":" + alias], **kwargs)

godot_extension_binding = macro(
    doc = "Bind a logical GDExtension to one native target for this configuration. Provides `GodotBindingInfo`.",
    inherit_attrs = _binding_rule,
    attrs = {
        "companions": attr.label_keyed_string_dict(
            doc = "Additional shared-library files mapped to relative installation paths. Only valid for shared bindings.",
            allow_files = True,
        ),
        "deps": None,
        "extension": attr.label(
            doc = "The logical GDExtension descriptor target.",
            mandatory = True,
            providers = [GodotExtensionInfo],
        ),
        "mode": attr.string(
            doc = "Native linkage for the consuming product: shared, static, or wasm_side_module.",
            mandatory = True,
            values = ["shared", "static", "wasm_side_module"],
        ),
        "native": attr.label(
            doc = "One shared library or WebAssembly side module file, or a target supplying CcInfo for static linkage.",
            mandatory = True,
            allow_files = True,
        ),
    },
    implementation = _godot_extension_binding,
)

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

def _bundle(target, marker):
    files = target.files.to_list()
    if len(files) == 1 and files[0].is_directory:
        return struct(tree = files[0].path, files = [], name = files[0].basename)
    if len(files) == 1 and files[0].extension in ["tar", "gz", "xz", "zip", "tgz"]:
        return struct(archive = files[0].path, files = [], name = target.label.name)
    roots = [f for f in files if f.basename == marker and not f.is_directory]
    if not roots:
        fail("%s must provide a tree, an archive, or files with a %s at the bundle root" % (target.label, marker))
    root = sorted([f.dirname for f in roots], key = len)[0]
    if any([not f.path.startswith(root + "/") for f in files]) and root:
        fail("%s: bundle must place every file under %s" % (target.label, root))
    offset = len(root) + 1 if root else 0
    return struct(
        tree = None,
        files = [struct(source = f.path, destination = f.path[offset:]) for f in files],
        name = root.rsplit("/", 1)[-1] or target.label.name,
    )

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

def _source_capabilities(ctx, platform, options):
    threaded = options["threads"] == "yes"
    known = ["precision:" + options["precision"], "feature:threads" if threaded else "feature:nothreads"]
    if platform == "web":
        if threaded:
            known.append("web:threads")
        if options["dlink_enabled"] == "yes":
            known.append("web:dlink")
    for cap in ctx.attr.capabilities:
        if (cap.startswith("precision:") or cap in ["feature:threads", "feature:nothreads", "web:threads", "web:dlink"]) and cap not in known:
            fail("%s: %s conflicts with engine build_options" % (ctx.label, cap))
    return sorted(depset(known + ctx.attr.capabilities).to_list())

def _engine_resources(_os, _inputs):
    return {"cpu": _ENGINE_JOBS}

def _run_source_engine(ctx, platform, options, sdk_identity, **action_args):
    execution_requirements = {} if sdk_identity else {"no-remote": "1"}
    if platform not in _APPLE_PLATFORMS:
        ctx.actions.run(execution_requirements = execution_requirements, **action_args)
        return

    xcode_config = ctx.attr._xcode_config[apple_common.XcodeVersionConfig]
    custom_tools = options.get("macports_clang", "no").lower() != "no" or any([options.get(name) for name in _APPLE_TOOL_OVERRIDES])
    if not custom_tools and xcode_config.availability() in ["both", "remote"]:
        execution_requirements = {}
    apple_support.run(
        actions = ctx.actions,
        apple_platform_info = apple_support.platform_info_from_rule_ctx(ctx),
        xcode_config = xcode_config,
        execution_requirements = execution_requirements,
        **action_args
    )

def _source_engine(ctx):
    platform = _platform(ctx)
    abi = target_abi(ctx)
    if ctx.attr.variant == "editor" and platform not in ["linux", "macos", "windows"]:
        fail("godot_engine editor must produce a runnable desktop editor")
    for option in sorted(ctx.attr.build_options):
        if option in _RESERVED_OPTIONS:
            fail("build_options cannot override %r" % option)
        if not option or any([not (ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_") for ch in option.elems()]):
            fail("not an SCons option name: %r" % option)

    options = dict({"precision": "single", "threads": "yes"}, **ctx.attr.build_options)
    options["precision"] = options["precision"].lower()
    if options["precision"] not in ["single", "double"]:
        fail("%s: build_options precision must be single or double, got %r" % (ctx.label, options["precision"]))
    if platform == "web" and "dlink_enabled" not in options:
        options["dlink_enabled"] = "no"
    for name in ["dlink_enabled", "threads", "use_llvm"]:
        if name in options:
            options[name] = _scons_bool(name, options[name])
    capabilities = _source_capabilities(ctx, platform, options)
    artifacts = _source_outputs(ctx, platform, options)
    version = ctx.actions.declare_file(ctx.label.name + ".version.json")
    needs_cc = platform not in ["android", "web"]
    cc = find_cc_toolchain(ctx, mandatory = needs_cc)
    cc_spec = _linux_toolchain(ctx, cc) if platform == "linux" else None
    sdk_identity = ctx.configuration.default_shell_env.get("RULES_GODOT_SDK_ID", "")
    if sdk_identity and (
        not sdk_identity.startswith("sha256:") or
        len(sdk_identity) != 71 or
        any([character not in "0123456789abcdef" for character in sdk_identity[7:].elems()])
    ):
        fail("RULES_GODOT_SDK_ID must be an immutable sha256:<64 lowercase hex characters> identity")

    modules = [_bundle(target, "SCsub") for target in ctx.attr.modules]
    source = _bundle(ctx.attr.source, "SConstruct")
    profile = ctx.file.build_profile
    spec = ctx.actions.declare_file(ctx.label.name + ".engine.request.json")
    ctx.actions.write(spec, json.encode(dict(
        schema = 1,
        platform = platform,
        abi = abi,
        simulator = ctx.target_platform_has_constraint(ctx.attr._simulator[platform_common.ConstraintValueInfo]),
        variant = ctx.attr.variant,
        source = source,
        modules = modules,
        profile = profile.path if profile else None,
        options = options,
        compiler = cc_spec["tools"]["CC"]["path"] if cc_spec else None,
        linux_toolchain = cc_spec,
        sdk_identity = sdk_identity or None,
        scons = ctx.executable._scons.path,
        jobs = _ENGINE_JOBS,
        version_file = version.path,
        artifacts = {key: value.path for key, value in artifacts.items()},
    )))
    command = driver_command(ctx.toolchains[DRIVER], "engine-build", spec, guard = cc_spec != None or "engine_link_args" in artifacts)
    _run_source_engine(
        ctx,
        platform,
        options,
        sdk_identity,
        executable = command.executable,
        arguments = command.arguments,
        inputs = depset([spec] + ctx.files.build_profile, transitive = [ctx.attr.source.files] + ([cc.all_files] if cc else []) + [t.files for t in ctx.attr.modules]),
        tools = [ctx.attr._scons[DefaultInfo].files_to_run] + command.tools,
        outputs = artifacts.values() + [version],
        use_default_shell_env = True,
        mnemonic = "GodotEngineBuild",
        resource_set = _engine_resources,
        toolchain = DRIVER,
    )
    if ctx.attr.variant == "editor":
        executable = artifacts["executable"]
        return [
            DefaultInfo(executable = executable, runfiles = _runfiles(ctx, [executable])),
            _EditorBuildInfo(version = None, capabilities = capabilities),
            OutputGroupInfo(engine_version = depset([version])),
        ]
    link_info = None
    if "engine_archive" in artifacts:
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
        link_info = CcInfo(linking_context = cc_common.create_linking_context(linker_inputs = depset([linker_input])))
    return _template_result(ctx, artifacts, platform, abi, None, _runfiles(ctx, artifacts.values()), link_info, capabilities) + [
        OutputGroupInfo(engine_version = depset([version])),
    ]

_SOURCE_ATTRS = apple_support.action_required_attrs() | apple_support.platform_constraint_attrs() | dict(
    _PLATFORM_ATTRS,
    **dict(
        _VARIANT_ATTRS,
        source = attr.label(mandatory = True, allow_files = True),
        modules = attr.label_list(allow_files = True),
        build_profile = attr.label(allow_single_file = [".gdbuild"]),
        build_options = attr.string_dict(),
        _scons = attr.label(default = Label("//engine_support:scons"), cfg = "exec", executable = True),
        _simulator = attr.label(default = Label("@apple_support//constraints:simulator")),
    )
)
_SOURCE_TOOLCHAINS = [DRIVER] + use_cc_toolchain(mandatory = False)

_engine_editor_rule = rule(implementation = _source_engine, executable = True, attrs = _SOURCE_ATTRS, toolchains = _SOURCE_TOOLCHAINS, fragments = ["apple", "cpp"])
_engine_template_rule = rule(implementation = _source_engine, attrs = _SOURCE_ATTRS, toolchains = _SOURCE_TOOLCHAINS, fragments = ["apple", "cpp"])

def _godot_engine(name, visibility, variant, **kwargs):
    if variant == "editor":
        _make_editor(_engine_editor_rule, name, variant, visibility = visibility, **kwargs)
    else:
        _make_template(_engine_template_rule, name, visibility, variant, **kwargs)

godot_engine = macro(
    doc = """
    Build Godot from source for the selected target platform. The editor variant
    is runnable and provides `GodotEditorInfo`. Template variants provide
    `GodotTemplateInfo` for platform packaging.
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
        "capabilities": attr.string_list(doc = _MACRO_CAPABILITIES_DOC + " Precision, thread support and Web dynamic linking are derived from build_options. Explicit declarations for these capabilities must agree."),
        "modules": attr.label_list(
            doc = "Additional Godot engine module source targets supplied to the engine build.",
            allow_files = True,
        ),
        "source": attr.label(
            doc = "One target supplying the Godot source tree, as a file list or directory.",
            mandatory = True,
            allow_files = True,
        ),
        "variant": attr.string(doc = _MACRO_VARIANT_DOC, mandatory = True, configurable = False, values = _VARIANTS),
    },
    implementation = _godot_engine,
)
