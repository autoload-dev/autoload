"""Select wasm32 for a stock browser product that a host-side test serves."""

def _select_web(_settings, attr):
    return {"//command_line_option:platforms": [str(attr.platform)]}

_web = transition(
    implementation = _select_web,
    inputs = [],
    outputs = ["//command_line_option:platforms"],
)

def _configured_web(ctx):
    return [DefaultInfo(files = ctx.attr.product[0][DefaultInfo].files)]

configured_web = rule(
    implementation = _configured_web,
    attrs = {
        "product": attr.label(cfg = _web, mandatory = True),
        "platform": attr.label(default = Label("//e2e/rules_godot/smoke/web:wasm32")),
        "_allowlist_function_transition": attr.label(default = "@bazel_tools//tools/allowlists/function_transition_allowlist"),
    },
)
