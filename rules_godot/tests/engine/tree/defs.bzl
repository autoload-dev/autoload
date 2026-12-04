"""Create a read-only source tree for the engine staging fixture."""

def _tree(ctx):
    out = ctx.actions.declare_directory(ctx.label.name)
    prefix = ctx.label.package + "/src/"
    cmds = ["mkdir -p %s" % out.path]
    for f in ctx.files.srcs:
        rel = f.short_path.removeprefix(prefix)
        cmds.append("mkdir -p $(dirname %s/%s) && cp %s %s/%s" % (out.path, rel, f.path, out.path, rel))
    ctx.actions.run_shell(outputs = [out], inputs = ctx.files.srcs, command = " && ".join(cmds + ["chmod -R a-w " + out.path]))
    return [DefaultInfo(files = depset([out]))]

make_tree = rule(implementation = _tree, attrs = {"srcs": attr.label_list(allow_files = True)})
