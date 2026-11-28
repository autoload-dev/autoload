"""
The web tests' fixtures: the host's editor of the build's engine, as a test runs it beside
the files it built, and a side module a named toolchain linked.
"""

load("//godot/extension/private:extension_library.bzl", "GodotExtensionLibraryInfo")
load("//godot/private:execution.bzl", "RUN_EXEC_GROUPS", "exec_group_editor")

visibility("private")

def _host_editor_impl(ctx):
    tc = exec_group_editor(ctx, "run")
    return [DefaultInfo(
        files = depset([tc.editor.executable]),
        runfiles = ctx.runfiles(transitive_files = tc.files),
    )]

host_editor = rule(
    doc = "The editor of the build's engine on this host, with its runfiles.",
    implementation = _host_editor_impl,
    exec_groups = RUN_EXEC_GROUPS,
)

def _linked_side_module_impl(ctx):
    return [
        ctx.attr.library[DefaultInfo],
        GodotExtensionLibraryInfo(
            entry_symbol = "fixture_init",
            library = ctx.attr.library,
            frameworks = [],
            toolchain_id = ctx.attr.toolchain_id,
        ),
    ]

linked_side_module = rule(
    doc = "A side module, as a toolchain of the given identifier linked it.",
    implementation = _linked_side_module_impl,
    attrs = {
        "library": attr.label(doc = "The side module's .wasm file.", allow_files = [".wasm"], mandatory = True),
        "toolchain_id": attr.string(doc = "The identifier of the toolchain that linked it.", mandatory = True),
    },
)
