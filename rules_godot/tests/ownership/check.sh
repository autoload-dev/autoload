#!/bin/bash
# Exercise real Bazel-launcher copy-back in a disposable copy of committed sources.
set -euo pipefail

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd -P)
sandbox=$(mktemp -d "${TMPDIR:-/tmp}/rules-godot-ownership.XXXXXX")
trap 'echo "Ownership probe workspace and logs: $sandbox"' EXIT
cd "$root"
git archive --format=tar HEAD | tar -xf - -C "$sandbox"
cp -R examples/stock/upstream/Godot.app "$sandbox/examples/stock/upstream/Godot.app"
cd "$sandbox"

launcher=${BAZEL:-bazel}
src=examples/editor/project/score.gd
view="$sandbox/view"
"$launcher" run "$@" //examples/editor:edit -- --view "$view" --game --headless -- --once > initial.log 2>&1
grep -F 'EDITOR_EXAMPLE_GAME=42' initial.log

cp "$src" original.gd
printf '\n# edited in the retained view\n' >> "$view/project/project/score.gd"
printf '\n# independent workspace edit\n' >> "$src"

if "$launcher" run "$@" //examples/editor:edit -- --apply-edits "$view" > conflict.log 2>&1; then
    echo "Unexpectedly applied conflicting edits." >&2
    exit 1
fi
grep -F 'changed in workspace after staging' conflict.log
grep -F 'independent workspace edit' "$src"
test ! -e "$src.uid"

cp original.gd "$src"
"$launcher" run "$@" //examples/editor:edit -- --apply-edits "$view" > apply.log 2>&1
grep -F 'edited in the retained view' "$src"
cmp "$src.uid" "$view/project/project/score.gd.uid"
echo 'Verified conflict-safe copy-back of both a Godot source and the UID produced by the editor.'
