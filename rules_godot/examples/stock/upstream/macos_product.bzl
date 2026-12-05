"""Shared stock macOS product plumbing for the examples."""

load("@rules_apple//apple:macos.bzl", "macos_application")

MACOS = ["@platforms//os:osx"]

def _named_file(name, source, destination):
    native.genrule(
        name = name,
        srcs = [source],
        outs = [destination],
        cmd = "cp $< $@",
        target_compatible_with = MACOS,
    )
    return ":" + name

def macos_pack_file(name, pack):
    return _named_file(name + "_pack_resource", pack, name + "_contents/game.pck")

def stock_macos_product(
        name,
        pack,
        additional_contents = {},
        downloads = {},
        payload = "//examples/stock/upstream:stock_payload",
        target_compatible_with = MACOS,
        **kwargs):
    """Package one stock example using the native Apple product rule.

    Args:
        name: Application target name.
        pack: Base Godot PCK target.
        additional_contents: Extra labels mapped to bundle directories.
        downloads: Download packs mapped to paths relative to Resources.
        payload: Prebuilt macOS engine payload.
        target_compatible_with: Platform constraints of the application.
        **kwargs: Additional arguments for macos_application.
    """
    contents = dict(additional_contents)

    # Example downloads already have the desired basenames. rules_apple also
    # preserves each file's path relative to its producing package.
    for source, destination in downloads.items():
        dirname = destination.rsplit("/", 1)[0] if "/" in destination else ""
        contents[source] = "Resources/" + dirname if dirname else "Resources"
    pack_resource = macos_pack_file(name, pack)
    macos_application(
        name = name,
        additional_contents = contents,
        bundle_id = "org.example.rulesgodot." + name.replace("_", "-"),
        executable_name = "game",
        ipa_post_processor = "//apple:install_prebuilt_engine",
        minimum_os_version = "13.0",
        resources = [pack_resource, payload],
        target_compatible_with = target_compatible_with,
        deps = ["//apple:packaging_main"],
        **kwargs
    )
