"""Validate SCons build options and derive the capabilities of a source engine."""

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

def _scons_bool(option, value):
    value_lower = value.lower()
    if value_lower in ["y", "yes", "true", "t", "1", "on", "all"]:
        return "yes"
    if value_lower in ["n", "no", "false", "f", "0", "off", "none"]:
        return "no"
    fail("invalid SCons boolean %s: %r" % (option, value))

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

def engine_options(ctx, platform):
    """
    Return the validated options and capabilities shared by both engine drivers.

    Args:
        ctx: Source engine rule context.
        platform: Godot build platform.

    Returns:
        A pair of the SCons options and the capabilities inferred and declared for them.
    """
    options = _source_options(ctx, platform)
    return options, _source_capabilities(ctx, platform, options)
