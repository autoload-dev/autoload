"""Bundle a pack with the stock Godot macOS executable and explicit dylibs."""

load("@rules_apple//apple:macos.bzl", "macos_application")

def stock_macos_app(name, bundle_id, pack, additional_contents):
    """
    Build a stock Godot application using the native Apple packaging rule.

    Args:
        name: Application target name.
        bundle_id: Identifier to store in Info.plist.
        pack: The base PCK target to bundle as game.pck.
        additional_contents: Native library and companion labels with bundle-relative directories.
    """
    macos = ["@platforms//os:macos"]
    resource = name + "_pack_resource"
    native.genrule(
        name = resource,
        srcs = [pack],
        outs = [name + "_resources/game.pck"],
        cmd = "cp $< $@",
        tags = ["manual"],
        target_compatible_with = macos,
    )
    macos_application(
        name = name,
        additional_contents = additional_contents,
        bundle_id = bundle_id,
        executable_name = "game",
        ipa_post_processor = Label("@autoload_rules_godot//apple:install_prebuilt_engine"),
        minimum_os_version = "12.0",
        resources = [":" + resource, Label("//examples/engines/stock:macos_payload")],
        tags = ["manual"],
        target_compatible_with = macos,
        deps = [Label("@autoload_rules_godot//apple:packaging_main")],
    )
