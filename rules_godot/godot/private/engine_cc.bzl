"""Native compile and link interfaces of source-built engines."""

load("@rules_cc//cc:action_names.bzl", "ACTION_NAMES")
load("@rules_cc//cc/common:cc_common.bzl", "cc_common")
load("@rules_cc//cc/common:cc_info.bzl", "CcInfo")

def linux_toolchain(ctx, cc):
    """
    Resolve the Linux compiler and linker commands used by the build driver.

    Args:
        ctx: The source engine rule context.
        cc: The selected C++ toolchain.

    Returns:
        Driver descriptions for CC, CXX and LINK, and the sysroot.
    """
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

def engine_link_info(ctx, cc, artifacts):
    """
    Expose the source template's archive to native consumers.

    Args:
        ctx: The source engine rule context.
        cc: The selected C++ toolchain.
        artifacts: Declared outputs by artifact role.

    Returns:
        CcInfo for an archive, or None for other products.
    """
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
