"""Dart scripts for a Godot project, compiled ahead of time into the project's extension."""

load("@autoload_rules_godot//godot:defs.bzl", "godot_extension_binding", "godot_gdextension")
load("@bazel_skylib//rules:copy_file.bzl", "copy_file")
load("@bazel_skylib//rules:write_file.bzl", "write_file")
load("@rules_cc//cc:cc_binary.bzl", "cc_binary")
load("@rules_cc//cc:cc_library.bzl", "cc_library")
load("@rules_dart//dart:defs.bzl", "dart_binary")
load("//dart/private:mobile_snapshot.bzl", "mobile_snapshot")

def _script_registry_impl(ctx):
    root = ctx.label.package + "/" if ctx.label.package else ""
    imports = []
    entries = []
    for index, script in enumerate(ctx.files.srcs):
        if not script.short_path.startswith(root):
            fail("%s is not below %s, the package of project.godot" % (script.short_path, ctx.label.package))
        path = script.short_path[len(root):]
        imports.append("import '%s' as script%d;" % (path, index))
        entries.append("    'res://%s': script%d.script," % (path, index))
    ctx.actions.write(ctx.outputs.out, "\n".join([
        "// The project's Dart scripts by resource path, written by godot_dart_extension.",
        "import 'package:godot/src/embedder.dart';",
        "",
    ] + imports + [
        "",
        "@pragma('vm:entry-point')",
        "void main() => registerScripts({",
    ] + entries + [
        "});",
        "",
    ]))

_script_registry = rule(
    implementation = _script_registry_impl,
    attrs = {
        "out": attr.output(mandatory = True),
        "srcs": attr.label_list(allow_files = [".dart"], mandatory = True),
    },
)

_ENTRY = "dart_language_init"
_ANDROID = Label("@platforms//os:android")
_MACOS = Label("@platforms//os:macos")
_LINUX = Label("@platforms//os:linux")
_IOS = Label("@platforms//os:ios")
_ARM64 = Label("@platforms//cpu:arm64")

def _compile_snapshot(name, visibility, srcs, deps):
    _script_registry(
        name = name + "_registry",
        srcs = srcs,
        out = name + "_scripts.dart",
    )
    dart_binary(
        name = name + "_scripts",
        compile_mode = "aot-snapshot",
        main = name + "_scripts.dart",
        srcs = srcs,
        deps = [Label("//dart/godot")] + deps,
    )
    snapshot = name + "_snapshot"
    copy_file(
        name = snapshot,
        src = name + "_scripts",
        out = name + "_snapshot/libdart_scripts.so",
        visibility = visibility,
    )
    return snapshot

def _compile_mobile_snapshots(name, srcs, deps):
    android_snapshot_name = name + "_android_snapshot"
    mobile_snapshot(
        name = android_snapshot_name,
        gen_snapshot = Label("@dart_android_gen_snapshot//:gen_snapshot"),
        platform = "android",
        main = ":" + name + "_scripts.dart",
        srcs = srcs,
        deps = [Label("//dart/godot")] + deps,
        exec_compatible_with = [_MACOS, _ARM64],
        target_compatible_with = [_ANDROID, _ARM64],
    )
    ios_snapshot = name + "_ios_snapshot"
    mobile_snapshot(
        name = ios_snapshot,
        gen_snapshot = Label("@dart_ios_gen_snapshot//:gen_snapshot_arm64"),
        platform = "ios",
        main = ":" + name + "_scripts.dart",
        srcs = srcs,
        deps = [Label("//dart/godot")] + deps,
        exec_compatible_with = [_MACOS, _ARM64],
        target_compatible_with = [_IOS, _ARM64],
    )
    return android_snapshot_name, ios_snapshot

def _declare_descriptor(name, visibility, so, dylib):
    directory = "addons/" + name
    descriptor = name + ".gdextension"
    write_file(
        name = name + "_descriptor",
        out = descriptor,
        content = [
            "[configuration]",
            'entry_symbol = "%s"' % _ENTRY,
            'compatibility_minimum = "4.7.2"',
            "",
            "[libraries]",
            'android.arm64 = "%s"' % so,
            'ios = "lib%s.a"' % name,
            'linux = "%s"' % so,
            'macos = "%s"' % dylib,
            "",
        ],
    )
    godot_gdextension(
        name = name,
        descriptor = ":" + descriptor,
        entry_symbol = _ENTRY,
        path = "res://" + directory + "/" + descriptor,
        visibility = visibility,
    )

def _declare_ios_binding(name, visibility, ios_snapshot):
    ios = name + "_ios"
    cc_library(
        name = ios,
        srcs = [":" + ios_snapshot],
        tags = ["manual"],
        target_compatible_with = [_IOS, _ARM64],
        deps = [Label("//dart")],
    )
    godot_extension_binding(
        name = name + "_ios_binding",
        extension = ":" + name,
        mode = "static",
        native = ":" + ios,
        tags = ["manual"],
        target_compatible_with = [_IOS, _ARM64],
        visibility = visibility,
    )

def _dart_extension_impl(name, visibility, srcs, deps):
    snapshot = _compile_snapshot(name, visibility, srcs, deps)
    android_snapshot_name, ios_snapshot = _compile_mobile_snapshots(name, srcs, deps)
    dylib = "lib" + name + ".dylib"
    so = "lib" + name + ".so"
    _declare_descriptor(name, visibility, so, dylib)

    directory = "addons/" + name
    exports = name + ".exports.lds"
    write_file(
        name = name + "_exports",
        out = exports,
        content = ["{ global: %s; local: *; };" % _ENTRY],
    )
    linux = name + "_native/" + so
    cc_binary(
        name = linux,
        additional_linker_inputs = [":" + exports],
        linkopts = ["-Wl,--undefined=" + _ENTRY, "-Wl,--version-script,$(execpath :%s)" % exports],
        linkshared = True,
        linkstatic = True,
        tags = ["manual"],
        target_compatible_with = [_LINUX],
        deps = [Label("//dart")],
    )
    android = name + "_android/" + so
    cc_binary(
        name = android,
        additional_linker_inputs = [":" + exports],
        linkopts = ["-Wl,--undefined=" + _ENTRY, "-Wl,--version-script,$(execpath :%s)" % exports],
        linkshared = True,
        linkstatic = True,
        tags = ["manual"],
        target_compatible_with = [_ANDROID, _ARM64],
        deps = [Label("//dart")],
    )
    macos = name + "_native/" + dylib
    cc_binary(
        name = macos,
        linkopts = ["-Wl,-u,_" + _ENTRY, "-Wl,-exported_symbol,_" + _ENTRY],
        linkshared = True,
        linkstatic = True,
        tags = ["manual"],
        target_compatible_with = [_MACOS],
        visibility = visibility,
        deps = [Label("//dart")],
    )
    godot_extension_binding(
        name = name + "_binding",
        companions = select({
            _ANDROID: {":" + android_snapshot_name: "libdart_scripts.so"},
            "//conditions:default": {":" + snapshot: directory + "/libdart_scripts.so"},
        }),
        extension = ":" + name,
        mode = "shared",
        native = select({_ANDROID: ":" + android, _LINUX: ":" + linux, _MACOS: ":" + macos}),
        tags = ["manual"],
        target_compatible_with = select({
            _ANDROID: [_ARM64],
            _LINUX: [],
            _MACOS: [],
            "//conditions:default": [Label("@platforms//:incompatible")],
        }),
        visibility = visibility,
    )
    _declare_ios_binding(name, visibility, ios_snapshot)

godot_dart_extension = macro(
    doc = """
    Compile a project's Dart scripts ahead of time and declare their GDExtension.

    Put the target in the package containing project.godot. It contributes the
    descriptor to the project. Each src must also appear as a Godot resource at its
    path relative to that package and expose a top-level package:godot Script named
    script. Give the editor, Linux distribution or Android runtime <name>_binding.
    Android builds target arm64-v8a with a macOS arm64 execution platform and require
    NDK r29 or newer. The Android app must extract its JNI libraries so Dart can
    load the snapshot beside the extension. The macOS application
    embeds <name>_native/lib<name>.dylib and <name>_snapshot beside each other.
    For arm64 iOS, give <name>_ios_binding to godot_apple_link. The snapshot
    links into the app executable and compiles on a macOS arm64 execution platform.
    """,
    implementation = _dart_extension_impl,
    attrs = {
        "srcs": attr.label_list(
            doc = "The project's Dart scripts, with paths relative to project.godot.",
            allow_files = [".dart"],
            mandatory = True,
        ),
        "deps": attr.label_list(doc = "Dart libraries the scripts import besides package:godot."),
    },
)
