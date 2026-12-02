"""Bzlmod repositories for official Godot editors."""

load("@bazel_tools//tools/build_defs/repo:http.bzl", "http_archive")

# Official Godot 4.7.2 stable release assets, pinned by SHA-512.
_EDITORS = {
    "macos.universal": "sha512-OKoW5buiCDlB/Fs+VL4Aib1Mw14yQV9bn9mopqe5gYJV1EUy6o75S1rvVsS0B8LWNPpPZX5Ovmgeu/Wbe6xpyg==",
    "linux.x86_64": "sha512-mqAPemBSAJQLzjAnpWe3gvSb2OlA3Qaunph71lruGxRn7dVu2E/Ny91ENUv2E727Tl0pE+klhQNo4VDFntVMZQ==",
    "linux.arm64": "sha512-3VmRjaCGvUm94vVFC15Wf/hlDL3pq717j0yhGX/4xgm6o4g0Zm0DLer7RwmQeNeCInnioOBuVmV0VGjyZTPn4g==",
}

def _hub(ctx):
    ctx.file("BUILD.bazel", """
package(default_visibility = ["//visibility:public"])

config_setting(name = "linux_x86_64", constraint_values = ["@platforms//os:linux", "@platforms//cpu:x86_64"])
config_setting(name = "linux_arm64", constraint_values = ["@platforms//os:linux", "@platforms//cpu:aarch64"])

alias(
    name = "editor",
    actual = select({
        "@platforms//os:osx": "@{prefix}_macos_universal//:editor",
        ":linux_x86_64": "@{prefix}_linux_x86_64//:editor",
        ":linux_arm64": "@{prefix}_linux_arm64//:editor",
    }, no_match_error = "The pinned stock editor requires macOS or Linux x86_64/arm64."),
)
""".replace("{prefix}", ctx.attr.prefix))
    return ctx.repo_metadata(reproducible = True)

_editor_hub = repository_rule(implementation = _hub, attrs = {"prefix": attr.string(mandatory = True)})

def _stock(ctx):
    declared = {}
    for mod in ctx.modules:
        for tag in mod.tags.editors:
            if tag.version != "4.7.2":
                fail("No stock editor pins for Godot %s. Use godot_prebuilt_engine with your pinned artifact." % tag.version)
            if tag.name in declared:
                continue
            declared[tag.name] = True
            for platform, integrity in _EDITORS.items():
                stem = "Godot_v%s-stable_%s" % (tag.version, platform)
                macos = platform == "macos.universal"
                binary = "Godot.app/Contents/MacOS/Godot" if macos else stem
                bundle = ""
                if macos:
                    bundle = """
load(%r, "bundle_runner")
bundle_runner(
    name = "signed_editor",
    binary = %r,
    bundle = glob(["Godot.app/**"]),
)
""" % (str(Label("//engine_support:stock_editor.bzl")), binary)
                http_archive(
                    name = tag.name + "_" + platform.replace(".", "_"),
                    urls = ["https://github.com/godotengine/godot-builds/releases/download/%s-stable/%s.zip" % (tag.version, stem)],
                    integrity = integrity,
                    build_file_content = """
load(%r, "godot_prebuilt_engine")
%s
godot_prebuilt_engine(
    name = "editor",
    artifact = %r,
    variant = "editor",
    version = %r,
    visibility = ["//visibility:public"],
)
""" % (str(Label("//godot:defs.bzl")), bundle, ":signed_editor" if macos else binary, tag.version),
                )
            _editor_hub(name = tag.name, prefix = tag.name)
    return ctx.extension_metadata(reproducible = True)

stock = module_extension(
    doc = "Expose official, integrity-pinned editor archives using a platform-selected editor label.",
    implementation = _stock,
    tag_classes = {
        "editors": tag_class(attrs = {
            "name": attr.string(mandatory = True),
            "version": attr.string(mandatory = True),
        }),
    },
)
