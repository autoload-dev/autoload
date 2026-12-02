"""Bundle one static add-on with the stock Godot iOS Simulator engine."""

load("@autoload_rules_godot//apple:defs.bzl", "godot_apple_link")
load("@rules_apple//apple:ios.bzl", "ios_application")

def stock_ios_simulator_app(name, bundle_id, bundle_name, pack, extension):
    """
    Build the x86_64 Simulator application with one statically registered extension.

    Args:
        name: Application target name.
        bundle_id: Identifier to store in Info.plist.
        bundle_name: Name of the executable and its adjacent PCK.
        pack: The base PCK target.
        extension: Static binding that the engine registers.
    """
    runtime = name + "_runtime"
    resource = name + "_pack_resource"
    godot_apple_link(
        name = runtime,
        extensions = [extension],
        tags = ["manual"],
        template = Label("//examples/engines/stock:ios_simulator_template"),
    )
    native.genrule(
        name = resource,
        srcs = [pack],
        outs = [bundle_name + ".pck"],
        cmd = "cp $< $@",
        tags = ["manual"],
    )
    ios_application(
        name = name,
        bundle_id = bundle_id,
        bundle_name = bundle_name,
        families = ["iphone", "ipad"],
        infoplists = [Label("//examples/engines/ios_host:Info.plist")],
        minimum_os_version = "15.0",
        resources = [":" + resource, Label("@godot_stock_ios//:PrivacyInfo.xcprivacy")],
        tags = ["manual"],
        deps = [":" + runtime, Label("//examples/engines/ios_host:host")],
    )
