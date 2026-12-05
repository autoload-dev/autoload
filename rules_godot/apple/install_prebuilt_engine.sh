#!/bin/bash
set -euo pipefail

fail() {
    printf 'install_prebuilt_engine: %s\n' "$*" >&2
    exit 1
}

root=${TREE_ARTIFACT_OUTPUT:-${1:?expected the expanded archive directory}}
shopt -s nullglob
apps=("$root"/*.app)
if ((${#apps[@]} == 0)) && [[ "$root" == *.app && -d "$root/Contents" ]]; then
    apps=("$root")
fi
((${#apps[@]} == 1)) || fail "expected exactly one macOS application in $root"
contents="${apps[0]}/Contents"
basename=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleExecutable' "$contents/Info.plist")
[[ "$basename" != */* && "$basename" != "." && "$basename" != ".." && -n "$basename" ]] ||
    fail "invalid CFBundleExecutable"
linked="$contents/MacOS/$basename"
payload="$contents/Resources/engine.payload"
[[ -f "$linked" && ! -L "$linked" && -f "$payload" && ! -L "$payload" ]] ||
    fail "expected the packaging executable and the engine.payload resource"

slices() {
    xcrun lipo -archs "$1" | tr ' ' '\n' | sort -u
}
expected=$(slices "$linked")
actual=$(slices "$payload")
[[ -n "$expected" && "$expected" == "$actual" ]] ||
    fail "prebuilt engine slices [$(echo "$actual" | paste -sd ' ' -)] do not match packaging slices [$(echo "$expected" | paste -sd ' ' -)]"

for abi in $actual; do
    xcrun otool -arch "$abi" -hv "$payload" | awk '$0 ~ /(^|[[:space:]])EXECUTE([[:space:]]|$)/ {found=1} END {exit !found}' ||
        fail "$abi payload slice is not an executable"
    platform=$(xcrun otool -arch "$abi" -l "$payload" | awk '
        /cmd LC_VERSION_MIN_MACOSX/ {print "macOS"}
        /cmd LC_BUILD_VERSION/ {version=1}
        version && $1=="platform" {print $2; version=0}
    ')
    [[ "$platform" == "1" || "$platform" == "macOS" ]] ||
        fail "$abi payload slice is not a macOS executable (platform $platform)"
done

chmod u+w "$linked"
cp "$payload" "$linked"
chmod 0755 "$linked"
rm "$payload"
