"""Expose the iOS templates nested in Godot's pinned release archive."""

def _ios_templates(ctx):
    ctx.extract(ctx.attr.archive)
    ctx.file("BUILD.bazel", ctx.read(ctx.attr.build_file), executable = False)
    return ctx.repo_metadata(reproducible = True)

ios_templates = repository_rule(
    implementation = _ios_templates,
    attrs = {
        "archive": attr.label(allow_single_file = [".zip"], mandatory = True),
        "build_file": attr.label(allow_single_file = True, mandatory = True),
    },
)
