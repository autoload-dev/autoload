"""
The web tests' fixtures: the host's editor of the build's engine, as a test runs it beside
the files it built, a side module a named toolchain linked, and the C/C++ toolchain a
platform resolves to.
"""

load("//godot/extension/private:extension_library.bzl", "GodotExtensionLibraryInfo")
load("//godot/private:execution.bzl", "RUN_EXEC_GROUPS", "exec_group_editor")

visibility("private")

def _host_editor_impl(ctx):
    tc = exec_group_editor(ctx, "run")
    return [DefaultInfo(
        files = depset([tc.editor.executable]),
        runfiles = ctx.runfiles(transitive_files = tc.files),
    )]

host_editor = rule(
    doc = "The editor of the build's engine on this host, with its runfiles.",
    implementation = _host_editor_impl,
    exec_groups = RUN_EXEC_GROUPS,
)

def _linked_side_module_impl(ctx):
    return [
        ctx.attr.library[DefaultInfo],
        GodotExtensionLibraryInfo(
            entry_symbol = "fixture_init",
            library = ctx.attr.library,
            frameworks = [],
            toolchain_id = ctx.attr.toolchain_id,
        ),
    ]

linked_side_module = rule(
    doc = "A side module, as a toolchain of the given identifier linked it.",
    implementation = _linked_side_module_impl,
    attrs = {
        "library": attr.label(doc = "The side module's .wasm file.", allow_files = [".wasm"], mandatory = True),
        "toolchain_id": attr.string(doc = "The identifier of the toolchain that linked it.", mandatory = True),
    },
)

_CC_TOOLCHAIN_TYPE = "@bazel_tools//tools/cpp:toolchain_type"

CcToolchainIdInfo = provider(
    doc = "The identifier of the C/C++ toolchain a target's platform resolved to.",
    fields = {"toolchain_id": "string: the identifier, or empty without a toolchain"},
)

def _cc_toolchain_id_impl(ctx):
    toolchain = ctx.toolchains[_CC_TOOLCHAIN_TYPE]
    return [CcToolchainIdInfo(toolchain_id = toolchain.cc.toolchain_id if toolchain else "")]

cc_toolchain_id = rule(
    doc = "Report the C/C++ toolchain the target platform resolves to, if any.",
    implementation = _cc_toolchain_id_impl,
    toolchains = [config_common.toolchain_type(_CC_TOOLCHAIN_TYPE, mandatory = False)],
)
