#!/bin/bash
# Keep the signed executable in its original Godot.app directory.
set -eu

suffix=examples/stock/upstream/Godot.app/Contents/MacOS/Godot
for root in "${RUNFILES_DIR:-}" "$0.runfiles" "${TEST_SRCDIR:-}"; do
    if [[ -d "$root" ]]; then
        for editor in "$root"/*/"$suffix"; do
            if [[ -x "$editor" ]]; then
                exec "$editor" "$@"
            fi
        done
    fi
done
# Bazel actions use the execroot, with declared data inputs at source paths.
for editor in "$PWD/$suffix" "$PWD"/external/*/"$suffix"; do
    if [[ -x "$editor" ]]; then
        exec "$editor" "$@"
    fi
done
echo "Stock Godot editor bundle not prepared; see examples/stock/prepare.py." >&2
exit 1
