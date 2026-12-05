"""Declare Firebase firestore against the application's Godot Java API."""

load("@rules_android//rules:rules.bzl", "android_library")

def _plugin(name, visibility, godot_api):
    android_library(
        name = name,
        srcs = [Label(":dev/autoload/firebase/firestore/FirebaseFirestorePlugin.java")],
        custom_package = "dev.autoload.firebase.firestore",
        exports_manifest = 1,
        manifest = Label(":AndroidManifest.xml"),
        proguard_specs = [Label(":consumer-rules.pro")],
        target_compatible_with = [Label("@platforms//os:android")],
        visibility = visibility,
        deps = [
            godot_api,
            Label("@maven//:com_google_android_gms_play_services_tasks"),
            Label("@maven//:com_google_firebase_firebase_common"),
            Label("@maven//:com_google_firebase_firebase_firestore"),
        ],
    )

firebase_firestore_android_plugin = macro(
    doc = "Package the Firebase firestore plugin using the application's Godot Java API.",
    attrs = {
        "godot_api": attr.label(
            doc = "Target supplying the application's Godot Java API.",
            configurable = False,
            mandatory = True,
        ),
    },
    implementation = _plugin,
)
