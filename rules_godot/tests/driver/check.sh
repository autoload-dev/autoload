#!/bin/sh
set -eu

bazel=${BAZEL:-bazel}
alternate=--extra_toolchains=//tests/driver:alternate
compatible=--extra_toolchains=//tests/driver:compatible

# The alternate driver handles requests that need no advertised capabilities.
"$bazel" test "$alternate" --nocache_test_results \
    //tests/driver:conformance \
    //tests/driver:runtime_test \
    //examples/editor:import_product_test \
    //examples/editor:hook_product_test \
    "$@"
"$bazel" build "$alternate" --output_groups=editor_api @godot_stock//:editor "$@"
"$bazel" build "$alternate" //examples/engine:probe_editor "$@"
"$bazel" build "$alternate" --platforms=//examples/linux:linux_x86_64 //examples/linux:game "$@"

reject() {
    capability=$1
    shift
    log=$(mktemp)
    if "$bazel" "$@" >"$log" 2>&1 ||
        ! grep -F "selected Godot driver lacks required capabilities: $capability" "$log"; then
        cat "$log"
        rm -f "$log"
        return 1
    fi
    rm -f "$log"
}

reject macos-link-closure build "$alternate" //examples/engine:probe_template "$@"
reject import-sidecar-replacement build "$alternate" //examples/editor/sidecar:full_pack "$@"

"$bazel" test "$compatible" --nocache_test_results \
    //examples/engine/product:probe_test \
    //examples/editor/sidecar:full_test \
    "$@"
