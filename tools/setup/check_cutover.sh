#!/usr/bin/env bash
# Check that the root and add-on consumers use the tracked ruleset snapshot.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../.."

graph=$(bazel mod graph --color=no)
if [[ $graph =~ (^|[^[:alnum:]_.-])rules_godot@ ]]; then
    printf '%s\n' 'The root module graph contains the separate rules_godot module.' >&2
    exit 1
fi

location=$(bazel query '@autoload_rules_godot//:MODULE.bazel' --output=location)
if [[ ! -f rules_godot/UPSTREAM_REVISION || ! ${location%%:*} -ef rules_godot/MODULE.bazel ]]; then
    printf '%s\n' '@autoload_rules_godot must resolve to the tracked snapshot in rules_godot/.' >&2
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
