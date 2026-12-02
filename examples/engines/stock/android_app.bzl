"""Compose stock Android demo APKs and App Bundles with their native dependencies."""

load("@autoload_rules_godot//android:defs.bzl", "godot_android_assets", "godot_android_runtime")
load("@rules_android//rules:rules.bzl", "android_application", "android_binary", "android_library")
load("//examples:android_java_deps.bzl", "GODOT_ANDROID_JAVA_DEPS")

def stock_android_app(name, application_id, display_name, pack, extensions, plugins = [], resources = [], manifest_values = {}):
    """
    Build an APK and bundle with the stock Godot Java host and selected extensions.

    Args:
        name: Prefix of the generated runtime, APK and bundle labels.
        application_id: Package name of the installed app.
        display_name: Name shown by the Android launcher.
        pack: The project PCK.
        extensions: Native bindings to stage in the Godot runtime AAR.
        plugins: Plugin targets. Compile those using the generated <name>_runtime target.
        resources: Android resource files supplied by the demo.
        manifest_values: Additional placeholders for Android manifest merging.
    """
    runtime = name + "_runtime"
    assets = name + "_assets"
    host = name + "_host"
    android = [Label("@platforms//os:android")]
    godot_android_runtime(
        name = runtime,
        extensions = extensions,
        tags = ["manual"],
        target_compatible_with = android,
        template = Label("//examples/engines/stock:android_template"),
    )
    godot_android_assets(
        name = assets,
        pack = pack,
        tags = ["manual"],
    )
    android_library(
        name = host,
        srcs = [Label("//examples/engines/android_host:DemoActivity.java")],
        manifest = Label("//examples/engines/android_host:LibraryManifest.xml"),
        resource_files = resources,
        tags = ["manual"],
        target_compatible_with = android,
        deps = [":" + runtime] + GODOT_ANDROID_JAVA_DEPS,
    )
    common = dict(
        assets = [":" + assets],
        assets_dir = "assets",
        custom_package = application_id,
        manifest = Label("//examples/engines/android_host:AndroidManifest.xml"),
        manifest_values = dict(manifest_values, applicationId = application_id, demoName = display_name),
        nocompress_extensions = [".sparsepck"],
        tags = ["manual"],
        target_compatible_with = android,
        deps = [":" + host] + plugins,
    )
    android_binary(name = name + "_apk", **common)
    android_application(
        name = name + "_bundle",
        bundle_config_file = Label("//examples/engines/android_host:BundleConfig.pb.json"),
        **common
    )
