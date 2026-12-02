"""Godot build driver toolchain, protocol version 1."""

def _impl(ctx):
    if ctx.attr.api_version != 1:
        fail("unsupported driver protocol: %s" % ctx.attr.api_version)
    return [platform_common.ToolchainInfo(tool = ctx.attr.tool[DefaultInfo].files_to_run, api_version = 1, guard = ctx.attr._guard[DefaultInfo].files_to_run)]

godot_tools_toolchain = rule(
    implementation = _impl,
    attrs = {
        "tool": attr.label(executable = True, cfg = "exec", mandatory = True),
        "api_version": attr.int(default = 1),
        "_guard": attr.label(default = Label("//tools:driver_guard"), executable = True, cfg = "exec"),
    },
)
