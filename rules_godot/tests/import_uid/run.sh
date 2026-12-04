#!/bin/bash
set -eu
runtime="$PWD/$1"
pack="$PWD/$2"
export HOME="$TEST_TMPDIR"
cd "$TEST_TMPDIR"
"$runtime" --headless --main-pack "$pack" --quit-after 120 >runtime.log 2>&1 || {
    cat runtime.log
    exit 1
}
cat runtime.log
grep -Fq 'Compiled scene resolved its atlas by UID' runtime.log
