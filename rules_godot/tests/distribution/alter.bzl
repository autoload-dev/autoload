"""A consumer supplying a damaged archive while keeping the original runfiles."""

load("//godot:providers.bzl", "GodotDesktopInfo")

def _alter(ctx):
    app = ctx.attr.app[GodotDesktopInfo]
    archive = ctx.actions.declare_file(ctx.label.name + ".tar.gz")
    ctx.actions.run(
        executable = ctx.executable._tool,
        arguments = [app.distribution.path, archive.path, ctx.attr.damage],
        inputs = [app.distribution],
        outputs = [archive],
    )
    return [GodotDesktopInfo(executable = app.executable, pack = app.pack, runtime_files = app.runtime_files, distribution = archive)]

alter_distribution = rule(
    implementation = _alter,
    attrs = {
        "app": attr.label(providers = [GodotDesktopInfo], mandatory = True),
        "damage": attr.string(values = ["mode", "pck"], mandatory = True),
        "_tool": attr.label(default = ":alter_tar", executable = True, cfg = "exec"),
    },
)
