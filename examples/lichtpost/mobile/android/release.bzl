"""Configure the two-ABI AAB used by the Lichtpost release test."""

load("@rules_android//providers:providers.bzl", "AndroidBundleInfo")

_RELEASE = {
    "//command_line_option:android_platforms": [
        "@rules_android//:arm64-v8a",
        "@rules_android//:x86_64",
    ],
    "//command_line_option:compilation_mode": "opt",
    "//command_line_option:strip": "always",
}

def _release_settings(_settings, _attrs):
    return _RELEASE

_release_transition = transition(
    implementation = _release_settings,
    inputs = [],
    outputs = _RELEASE.keys(),
)

def _release_impl(ctx):
    bundle = ctx.attr.bundle[0][AndroidBundleInfo]
    return [DefaultInfo(files = depset([bundle.unsigned_aab])), bundle]

android_app_bundle_release = rule(
    implementation = _release_impl,
    attrs = {
        "bundle": attr.label(cfg = _release_transition, mandatory = True, providers = [AndroidBundleInfo]),
        "_allowlist_function_transition": attr.label(
            default = "@bazel_tools//tools/allowlists/function_transition_allowlist",
        ),
    },
)
