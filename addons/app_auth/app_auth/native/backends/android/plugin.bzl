"""Declare the Android plugin against the Godot API selected by the application."""

load("@rules_android//rules:rules.bzl", "android_library")

def _app_auth_android_plugin(name, visibility, godot_api, tags):
    android_library(
        name = name,
        srcs = [Label(":org/example/appauth/AppAuthAndroidPlugin.java")],
        custom_package = "org.example.appauth",
        exports_manifest = 1,
        manifest = Label(":AndroidManifest.xml"),
        proguard_specs = [Label(":consumer-rules.pro")],
        tags = tags,
        target_compatible_with = [Label("@platforms//os:android")],
        visibility = visibility,
        deps = [godot_api, Label("@maven//:net_openid_appauth")],
    )

app_auth_android_plugin = macro(
    doc = "Package the app auth Android plugin with the application's runtime.",
    attrs = {
        "godot_api": attr.label(configurable = False, doc = "The target supplying the application's Godot Java API.", mandatory = True),
        "tags": attr.string_list(doc = "Bazel tags forwarded to the generated Android library.", configurable = False),
    },
    implementation = _app_auth_android_plugin,
)
