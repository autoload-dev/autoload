"""Run a signed official macOS editor at its location inside Godot.app."""

def _bundle_runner(ctx):
    binary = ctx.file.binary
    if binary not in ctx.files.bundle:
        fail("%s: binary %s must be included in bundle. Include the executable from the signed Godot.app." % (ctx.label, ctx.attr.binary.label), attr = "bundle")
    runner = ctx.actions.declare_file(ctx.label.name)

    # This helper lives in the downloaded editor repository. short_path starts
    # with ../ followed by its canonical repo name, as in the runfiles tree.
    key = binary.short_path.removeprefix("../")
    ctx.actions.write(runner, """#!/bin/bash
set -eu
binary='%s'
key='%s'
for root in "${RUNFILES_DIR:-}" "${TEST_SRCDIR:-}" "$0.runfiles"; do
    if [[ -n "$root" && -x "$root/$key" ]]; then exec "$root/$key" "$@"; fi
done
if [[ -x "$binary" ]]; then exec "$binary" "$@"; fi
if [[ -f "${RUNFILES_MANIFEST_FILE:-}" ]]; then
    binary=$(awk -v prefix="$key " 'index($0, prefix) == 1 {print substr($0, length(prefix)+1); exit}' "$RUNFILES_MANIFEST_FILE")
    if [[ -x "$binary" ]]; then exec "$binary" "$@"; fi
fi
echo "Cannot locate the signed Godot editor bundle at $key" >&2
exit 1
""" % (binary.path, key), is_executable = True)
    return [DefaultInfo(executable = runner, runfiles = ctx.runfiles(files = ctx.files.bundle))]

bundle_runner = rule(
    implementation = _bundle_runner,
    executable = True,
    attrs = {
        "binary": attr.label(allow_single_file = True, mandatory = True),
        "bundle": attr.label_list(allow_files = True, mandatory = True, doc = "Files in the signed Godot.app, including binary."),
    },
)
