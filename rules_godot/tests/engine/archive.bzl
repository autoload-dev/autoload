"""Repack the same pinned upstream source files in both supported archive formats."""

def _source_archive(ctx):
    output = ctx.outputs.out
    files = ctx.attr.source.files
    roots = [f.dirname for f in files.to_list() if f.basename == "SConstruct"]
    root = sorted(roots, key = len)[0]
    entries = ctx.actions.declare_file(ctx.label.name + ".paths")
    args = ctx.actions.args()
    args.add_all(files)
    args.set_param_file_format("multiline")
    ctx.actions.write(entries, args)
    ctx.actions.run(
        executable = ctx.executable._pack,
        arguments = [root, entries.path, output.path] + (["--invalid-path"] if ctx.attr.invalid_path else []),
        inputs = depset([entries], transitive = [files]),
        outputs = [output],
        mnemonic = "RepackGodotSource",
    )
    return DefaultInfo(files = depset([output]))

source_archive = rule(
    implementation = _source_archive,
    attrs = {
        "invalid_path": attr.bool(),
        "out": attr.output(mandatory = True),
        "source": attr.label(mandatory = True),
        "_pack": attr.label(default = ":pack_archive", cfg = "exec", executable = True),
    },
)
