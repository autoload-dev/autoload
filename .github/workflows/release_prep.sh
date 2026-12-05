#!/usr/bin/env bash
# Builds the release archive of the module a tag `<module>-v<version>` releases and prints
# the release notes, called by bazel-contrib's release_ruleset workflow with the tag.
set -o errexit -o nounset -o pipefail

TAG=$1
MODULE="$(cd "$(dirname "$0")/../.." && python3 -m tools.ci.release_module "$TAG")"
field() { sed -n "s/^$1=//p" <<<"$MODULE"; }
NAME="$(field name)"
VERSION="$(field version)"
ROOT="$(field root)"
PREFIX="${NAME}-${VERSION}"
REPOSITORY="${GITHUB_REPOSITORY:-autoload-dev/autoload}"
ARCHIVE="${PREFIX}.tar.gz"

# The archive holds the module's directory at its root, with its copy of the repository's
# license. The module's .gitattributes keeps development-only directories out of it.
git archive --format=tar --prefix="${PREFIX}/" "${TAG}:${ROOT}" |
    gzip >"$ARCHIVE"

SETUP=""
# A module that is not on the Bazel Central Registry resolves from this release's archive.
if [ "$(field bcr)" != true ]; then
    INTEGRITY="sha256-$(openssl dgst -sha256 -binary "$ARCHIVE" | openssl base64 -A)"
    SETUP="${SETUP}
archive_override(
    module_name = \"${NAME}\",
    integrity = \"${INTEGRITY}\",
    strip_prefix = \"${PREFIX}\",
    urls = [\"https://github.com/${REPOSITORY}/releases/download/${TAG}/${ARCHIVE}\"],
)"
fi

cat <<NOTES
## Bzlmod

Add to your \`MODULE.bazel\` file:

\`\`\`starlark
bazel_dep(name = "${NAME}", version = "${VERSION}")${SETUP}
\`\`\`

See the module's README for its setup:
https://github.com/${REPOSITORY}/blob/${TAG}/${ROOT}/README.md
NOTES
