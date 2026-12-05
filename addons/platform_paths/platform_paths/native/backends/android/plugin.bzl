"""Declare the Android plugin against the Godot API selected by the application."""

load("@rules_android//rules:rules.bzl", "android_library")

def _platform_paths_android_plugin(name, visibility, godot_api, tags):
    android_library(
        name = name,
        srcs = [Label(":org/example/platformpaths/PlatformPathsAndroidPlugin.java")],
        custom_package = "org.example.platformpaths",
        exports_manifest = 1,
        manifest = Label(":AndroidManifest.xml"),
        proguard_specs = [Label(":consumer-rules.pro")],
        tags = tags,
        target_compatible_with = [Label("@platforms//os:android")],
        visibility = visibility,
        deps = [godot_api],
    )

platform_paths_android_plugin = macro(
    doc = "Package the platform paths Android plugin with the application's runtime.",
    attrs = {
        "godot_api": attr.label(configurable = False, doc = "The target supplying the application's Godot Java API.", mandatory = True),
        "tags": attr.string_list(doc = "Bazel tags forwarded to the generated Android library.", configurable = False),
    },
    implementation = _platform_paths_android_plugin,
)
