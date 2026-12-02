"""Archive extraction for the pinned, test-only framework examples."""

def _addon(ctx):
    tree = ctx.actions.declare_directory(ctx.label.name + ".files")
    manifest = ctx.outputs.manifest
    ctx.actions.run(
        executable = ctx.executable._tool,
        arguments = [ctx.file.archive.path, tree.path, manifest.path, ctx.attr.addon],
        inputs = [ctx.file.archive],
        outputs = [tree, manifest],
        mnemonic = "GodotExampleFramework",
    )
    return [DefaultInfo(files = depset([tree]))]

addon = rule(implementation = _addon, attrs = {
    "archive": attr.label(allow_single_file = True, mandatory = True),
    "addon": attr.string(mandatory = True),
    "manifest": attr.output(mandatory = True),
    "_tool": attr.label(default = ":extract_addon", executable = True, cfg = "exec"),
})
