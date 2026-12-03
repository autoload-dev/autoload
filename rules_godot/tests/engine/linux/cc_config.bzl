"""A Linux C++ toolchain with independently named action tools."""

load("@rules_cc//cc:action_names.bzl", "ACTION_NAMES")
load("@rules_cc//cc:cc_toolchain_config_lib.bzl", "action_config", "feature", "flag_group", "flag_set", "tool")
load("@rules_cc//cc/common:cc_common.bzl", "cc_common")

def _config(ctx):
    c = ACTION_NAMES.c_compile
    cxx = ACTION_NAMES.cpp_compile
    link = ACTION_NAMES.cpp_link_executable
    return cc_common.create_cc_toolchain_config_info(
        ctx = ctx,
        toolchain_identifier = "rules-godot-linux-probe",
        host_system_name = "linux",
        target_system_name = "linux",
        target_cpu = "k8",
        target_libc = "none",
        compiler = "gcc",
        abi_version = "none",
        abi_libc_version = "none",
        builtin_sysroot = "tests/engine/linux/sysroot",
        action_configs = [
            action_config(action_name = c, enabled = True, tools = [tool(path = "first_driver")]),
            action_config(action_name = cxx, enabled = True, tools = [tool(path = "second_driver")]),
            action_config(action_name = link, enabled = True, tools = [tool(path = "second_driver")]),
        ],
        features = [
            feature(name = "probe_flags", enabled = True, flag_sets = [
                flag_set(actions = [c, cxx], flag_groups = [
                    flag_group(flags = ["-m64", "-isystem", "tests/engine/linux/sysroot/include"]),
                ]),
                flag_set(actions = [link], flag_groups = [
                    flag_group(flags = ["-m64", "-nostdlib", "-static", "-Wl,-e,_start"]),
                ]),
            ]),
            feature(name = "user_link_flags", enabled = True, flag_sets = [flag_set(actions = [link], flag_groups = [
                flag_group(flags = ["%{user_link_flags}"], iterate_over = "user_link_flags", expand_if_available = "user_link_flags"),
            ])]),
            feature(name = "probe_link_libs", enabled = True, flag_sets = [flag_set(actions = [link], flag_groups = [
                flag_group(flags = ["-Wl,--defsym,ordered_link_probe=1"]),
            ])]),
        ],
    )

linux_config = rule(implementation = _config)
