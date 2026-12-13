"""Godot build driver toolchain, protocol version 1."""

def _impl(ctx):
    if ctx.attr.api_version != 1:
        fail("unsupported driver protocol: %s" % ctx.attr.api_version)
    return [platform_common.ToolchainInfo(
        incremental_engine = ctx.attr.incremental_engine,
        tool = ctx.attr.tool[DefaultInfo].files_to_run,
        api_version = 1,
        guard = ctx.attr._guard[DefaultInfo].files_to_run,
    )]

godot_tools_toolchain = rule(
    doc = """
    Supply a custom Godot build driver through ToolchainInfo. Wrap this target in a
    Bazel toolchain for @autoload_rules_godot//toolchains:tools_type and register that
    toolchain for the execution platforms which can run the driver.
    """,
    implementation = _impl,
    attrs = {
        "incremental_engine": attr.bool(
            doc = "Use engine-scan, engine-prepare, engine-compile, engine-archive and engine-link for Linux and macOS source engines. The default uses engine-build.",
        ),
        "tool": attr.label(
            doc = "Executable implementing the build driver protocol, with its runfiles. Bazel builds it for the execution platform.",
            executable = True,
            cfg = "exec",
            mandatory = True,
        ),
        "api_version": attr.int(
            doc = "Driver protocol version. Only 1 is supported.",
            default = 1,
        ),
        "_guard": attr.label(default = Label("//tools:driver_guard"), executable = True, cfg = "exec"),
    },
)
