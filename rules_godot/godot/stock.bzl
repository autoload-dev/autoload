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
    editors = {}
    for mod in ctx.modules:
        for tag in mod.tags.editors:
            if tag.version != "4.7.2":
                fail("No stock editor pins for Godot %s. Use godot_prebuilt_engine with your pinned artifact." % tag.version)
            editors[tag.name] = tag.version

    repositories = {name: name for name in editors}
    archives = {}
    for name in editors:
        for platform in _EDITORS:
            archive = name + "_" + platform.replace(".", "_")
            if archive in repositories:
                fail("stock.editors names %r and %r both generate repository %r. Give one editor a different name." % (repositories[archive], name, archive))
            repositories[archive] = name
            archives[archive] = (name, platform)

    for archive, (name, platform) in archives.items():
        version = editors[name]
        stem = "Godot_v%s-stable_%s" % (version, platform)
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
            name = archive,
            urls = ["https://github.com/godotengine/godot-builds/releases/download/%s-stable/%s.zip" % (version, stem)],
            integrity = _EDITORS[platform],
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
""" % (str(Label("//godot:defs.bzl")), bundle, ":signed_editor" if macos else binary, version),
        )
    for name in editors:
        _editor_hub(name = name, prefix = name)
    return ctx.extension_metadata(reproducible = True)

stock = module_extension(
    doc = """
    Fetch official, integrity-pinned editor binaries for macOS (universal) and Linux
    (x86_64 or arm64). Declare stock.editors and call use_repo with its name. Pass
    @<name>//:editor to a rule that needs the editor for its configured platform.
    Repeat a name across Bzlmod modules to share its editor repository.
    """,
    implementation = _stock,
    tag_classes = {
        "editors": tag_class(
            doc = "Expose one pinned editor version behind a repository name used by use_repo.",
            attrs = {
                "name": attr.string(
                    doc = "Name of the generated repository providing :editor. Names must not collide with any generated <name>_macos_universal, <name>_linux_x86_64 or <name>_linux_arm64 repository.",
                    mandatory = True,
                ),
                "version": attr.string(
                    doc = "Godot editor release to fetch. This ruleset pins 4.7.2. For other releases, supply an artifact to godot_prebuilt_engine.",
                    mandatory = True,
                ),
            },
        ),
    },
)
