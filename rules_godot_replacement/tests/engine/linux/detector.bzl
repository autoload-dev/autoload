"""Build the compiler probe with the exact upstream platform detector."""

_UPSTREAM = [
    "methods.py",
    "misc/utility/color.py",
    "platform/linuxbsd/detect.py",
    "platform_methods.py",
]

def _source(ctx):
    out = ctx.actions.declare_directory(ctx.label.name)
    files = {f.basename: f for f in ctx.files.probe}
    upstream = ctx.attr.godot.files.to_list()
    for path in _UPSTREAM:
        files[path] = [f for f in upstream if f.short_path.endswith("/" + path)][0]
    args = ctx.actions.args()
    args.add(out.path)
    for path, file in sorted(files.items()):
        args.add(path)
        args.add(file.path)
    ctx.actions.run_shell(
        arguments = [args],
        inputs = files.values(),
        outputs = [out],
        command = """root=$1
shift
while [ "$#" -gt 0 ]; do
  mkdir -p "$(dirname "$root/$1")"
  cp "$2" "$root/$1"
  shift 2
done
""",
    )
    return DefaultInfo(files = depset([out]))

detector_source = rule(
    implementation = _source,
    attrs = {
        "godot": attr.label(mandatory = True),
        "probe": attr.label_list(allow_files = True),
    },
)
