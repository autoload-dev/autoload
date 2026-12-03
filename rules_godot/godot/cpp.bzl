"""Declare the C++ classes used by Godot 4.7 GDExtensions in this module."""

load("//godot/private:cpp_repository.bzl", "cpp_repository")

_require = tag_class(
    doc = "Contribute the Godot classes referenced by this module's C++ code.",
    attrs = {
        "classes": attr.string_list(
            doc = "Names from the Godot 4.7 extension API. Ancestors and upstream-required classes are included automatically.",
            allow_empty = False,
            mandatory = True,
        ),
    },
)

def _cpp(ctx):
    classes = {
        name: True
        for module in ctx.modules
        for request in module.tags.require
        for name in request.classes
    }
    if not classes:
        fail("cpp.require(classes = [...]) must declare at least one Godot class")
    cpp_repository(name = "godot_cpp", classes = sorted(classes))
    return ctx.extension_metadata(reproducible = True)

cpp = module_extension(
    doc = """
    Resolve one pinned, single-precision godot-cpp library for the module graph.

    Each module declares its own required classes in require tags. The extension generates
    the union and makes it available via use_repo(cpp, "godot_cpp"). Use
    @godot_cpp//:godot_cpp in cc_library deps. The target selects pointer width from the
    target CPU and uses threadless bindings for Emscripten. Shared GDExtensions must keep
    godot-cpp symbols local to their own binary.

    The build defaults to Godot's template_debug variant. Set
    --@godot_cpp//:variant=editor or --@godot_cpp//:variant=template_release to select
    the matching Godot variant independently of Bazel's compilation mode. Enable hot
    reload with --@godot_cpp//:hot_reload=true.
    """,
    implementation = _cpp,
    tag_classes = {"require": _require},
)
