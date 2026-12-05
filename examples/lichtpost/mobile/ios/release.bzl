"""Configure the x86_64 stock Simulator release and retain its matching dSYM."""

load("@rules_apple//apple:providers.bzl", "AppleBundleInfo")

_RELEASE = {
    "//command_line_option:apple_generate_dsym": True,
    "//command_line_option:compilation_mode": "opt",
    "//command_line_option:ios_multi_cpus": ["x86_64"],
    "//command_line_option:objc_enable_binary_stripping": True,
}

def _release_settings(_settings, _attrs):
    return _RELEASE

_release_transition = transition(
    implementation = _release_settings,
    inputs = [],
    outputs = _RELEASE.keys(),
)

def _release_impl(ctx):
    app = ctx.attr.app[0]
    return [
        DefaultInfo(files = app[DefaultInfo].files),
        app[AppleBundleInfo],
        app[OutputGroupInfo],
    ]

ios_simulator_release = rule(
    implementation = _release_impl,
    attrs = {
        "app": attr.label(cfg = _release_transition, mandatory = True, providers = [AppleBundleInfo]),
        "_allowlist_function_transition": attr.label(
            default = "@bazel_tools//tools/allowlists/function_transition_allowlist",
        ),
    },
)
