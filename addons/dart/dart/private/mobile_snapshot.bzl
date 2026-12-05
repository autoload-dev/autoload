"""Compile AOT snapshots for Android and iOS with the pinned mobile Dart SDK."""

load("@rules_dart//dart:providers.bzl", "DartInfo")
load(
    "@rules_dart//dart:utils.bzl",
    "add_kernel_roots",
    "collect_packages",
    "collect_transitive_srcs",
    "kernel_package_config",
)

visibility("//dart")

_SCHEME = "org-dartlang-root"

def _mobile_snapshot_impl(ctx):
    main = ctx.file.main
    sources = depset([main] + ctx.files.srcs, transitive = [collect_transitive_srcs(ctx.attr.deps)])
    package_config = ctx.actions.declare_file(ctx.label.name + ".packages.json")
    ctx.actions.write(package_config, kernel_package_config(collect_packages(ctx.attr.deps), _SCHEME))

    kernel = ctx.actions.declare_file(ctx.label.name + ".dill")
    frontend = ctx.file._frontend
    platform = ctx.file._platform
    args = ctx.actions.args()
    args.add(frontend)
    args.add("--platform", platform)
    args.add("--packages", package_config)
    args.add("--aot")
    args.add("--target-os", ctx.attr.platform)
    args.add("--filesystem-scheme", _SCHEME)
    add_kernel_roots(args, "--filesystem-root", sources)
    args.add("-o", kernel)
    args.add(_SCHEME + ":///" + main.short_path)
    ctx.actions.run(
        executable = ctx.file._dart,
        arguments = [args],
        inputs = depset([frontend, platform, package_config], transitive = [sources]),
        outputs = [kernel],
        mnemonic = "GodotDartMobileKernel",
    )

    if ctx.attr.platform == "ios":
        output = ctx.actions.declare_file(ctx.label.name + "/snapshot.S")
        flags = ["--snapshot_kind=app-aot-assembly", "--assembly=" + output.path]
    else:
        output = ctx.actions.declare_file(ctx.label.name + "/libdart_scripts.so")
        flags = ["--snapshot_kind=app-aot-elf", "--elf=" + output.path]
    ctx.actions.run(
        executable = ctx.file.gen_snapshot,
        arguments = flags + [kernel.path],
        inputs = [kernel],
        outputs = [output],
        mnemonic = "GodotDartMobileSnapshot",
    )
    return [DefaultInfo(files = depset([output]))]

mobile_snapshot = rule(
    implementation = _mobile_snapshot_impl,
    attrs = {
        "main": attr.label(allow_single_file = [".dart"], mandatory = True),
        "srcs": attr.label_list(allow_files = [".dart"]),
        "deps": attr.label_list(providers = [DartInfo]),
        "_dart": attr.label(default = "@dart_mobile_sdk//:bin/dartaotruntime", allow_single_file = True, cfg = "exec"),
        "_frontend": attr.label(default = "@dart_mobile_sdk//:bin/snapshots/gen_kernel_aot.dart.snapshot", allow_single_file = True, cfg = "exec"),
        "_platform": attr.label(default = "@dart_mobile_sdk//:lib/_internal/vm_platform_product.dill", allow_single_file = True, cfg = "exec"),
        "gen_snapshot": attr.label(allow_single_file = True, cfg = "exec", mandatory = True),
        "platform": attr.string(values = ["android", "ios"], mandatory = True),
    },
)
