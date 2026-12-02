#!/usr/bin/env bash
set -euo pipefail

if [[ $(dd if="$1" bs=4 count=1 2>/dev/null) != GDPC ]]; then
    echo "$1: expected a Godot PCK header" >&2
    exit 1
fi
if ! grep -aFq 'Autoload registry pack smoke' "$1"; then
    echo "$1: expected the declared GDScript source" >&2
    exit 1
fi
