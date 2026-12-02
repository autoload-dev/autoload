#!/usr/bin/env bash
# Run from any directory after the last consumers have switched to rules_godot.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../.."

graph=$(bazel mod graph --color=no)
if [[ $graph =~ autoload_rules_godot@ ]]; then
    printf '%s\n' 'The root module graph still contains autoload_rules_godot.' >&2
    exit 1
fi

# Load the same root and add-on target patterns used by Aspect.
query=
while IFS= read -r pattern; do
    case "$pattern" in
        '' | \#*) continue ;;
    esac
    query="${query:+$query + }$pattern"
done <root.targets
bazel query "$query" >/dev/null

bazel test --test_output=errors \
    //tools/addons:new_test \
    //tools/android:requirements_test \
    //tools/android:sdk_test \
    //tools/ci:released_modules_carry_the_license_test \
    //tools/conventions:documented_targets_exist_test \
    //tools/conventions:godot_process_tests_tagged_test \
    //tools/conventions:shared_module_files_as_generated_test \
    //tools/generate:generate_test \
    //tools/setup:checkout_test \
    //tools/setup:pins_test
