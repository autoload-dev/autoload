# SPDX-License-Identifier: MPL-2.0
# Adapted from autoload-dev/autoload, rules_godot/godot/private.
"""Expose the licenses of a pinned Godot source release as Bazel package metadata."""

load("@package_metadata//purl:purl.bzl", "purl")
load("//godot/private:copyright.bzl", "bundled_libraries")

_BUNDLED_HEADER = """\
load({license_bzl}, "license")
load({license_kind_bzl}, "license_kind")
load({package_metadata_bzl}, "package_metadata")

package(default_package_metadata = [])

filegroup(
    name = "packages",
    srcs = {packages},
    package_metadata = [":godot_metadata"],
    visibility = ["//visibility:public"],
)
"""

# A bundled library: the target that carries its package metadata, the metadata and its
# license, whose text is the library's part of COPYRIGHT.txt.
_LIBRARY = """
filegroup(
    name = "{name}",
    package_metadata = [":{name}.metadata"],
)

package_metadata(
    name = "{name}.metadata",
    attributes = [":{name}.license"],
    purl = {purl},
)

license(
    name = "{name}.license",
    kind = {kind},
    text = "{name}.txt",
)
"""

# Temporary exception: the license rule of package_metadata 0.0.15 takes one license kind,
# not an SPDX expression, so a library under several licenses gets a kind whose identifier
# is the expression, which the SPDX tools write as its declared license verbatim. Remove it
# once a package_metadata release on the registry has license(expression = ...). A license
# on no SPDX list is a LicenseRef kind, which needs a license_kind of its own anyway.
_LICENSE_KIND = """
license_kind(
    name = "{name}.kind",
    full_name = {full_name},
    identifier = {identifier},
)
"""

def _library(repository_ctx, library, name):
    """Write the license text of a library Godot bundles and return its declarations."""
    repository_ctx.file(name + ".txt", library.text, executable = False)
    if library.kind:
        kind = repr(str(Label("@package_metadata//licenses/spdx:" + library.kind)))
        kind_declaration = ""
    else:
        kind = repr(":%s.kind" % name)
        kind_declaration = _LICENSE_KIND.format(
            name = name,
            full_name = repr(library.license),
            identifier = repr(library.spdx),
        )
    return _LIBRARY.format(
        name = name,
        purl = repr(purl.builder().type("generic").namespace("godot").name(library.name).build()),
        kind = kind,
    ) + kind_declaration

_ENGINE = """
package_metadata(
    name = "godot_metadata",
    attributes = [":godot_license"],
    purl = {purl},
)
license(
    name = "godot_license",
    kind = {kind},
    text = {text},
)
"""

def _licenses(ctx):
    if not ctx.attr.version.strip():
        fail("%s: version must be nonempty; pin the Godot source release used for COPYRIGHT.txt and LICENSE.txt" % ctx.name)
    libraries = bundled_libraries(ctx.read(ctx.attr.copyright))
    if not libraries:
        fail("%s: %s contains no bundled libraries; use COPYRIGHT.txt from the pinned Godot source" % (ctx.name, ctx.attr.copyright))
    targets = ["component_%d" % i for i in range(len(libraries))]
    declarations = [_library(ctx, lib, name) for lib, name in zip(libraries, targets)]
    ctx.file("BUILD.bazel", _BUNDLED_HEADER.format(
        license_bzl = repr(str(Label("@package_metadata//licenses/rules:license.bzl"))),
        license_kind_bzl = repr(str(Label("@package_metadata//licenses/rules:license_kind.bzl"))),
        package_metadata_bzl = repr(str(Label("@package_metadata//rules:package_metadata.bzl"))),
        packages = repr([":" + name for name in targets]),
    ) + _ENGINE.format(
        purl = repr(purl.builder().type("generic").name("godot").version(ctx.attr.version).build()),
        kind = repr(str(Label("@package_metadata//licenses/spdx:MIT"))),
        text = repr(str(ctx.attr.license_file)),
    ) + "".join(declarations), executable = False)
    return ctx.repo_metadata(reproducible = True)

godot_licenses = repository_rule(
    doc = """
    Generate a :packages target carrying package metadata for an upstream Godot
    release and the libraries it bundles. Pass it as data to godot_prebuilt_engine
    so an SBOM can follow the dependency. It adds no files to a product.
    """,
    implementation = _licenses,
    attrs = {
        "copyright": attr.label(
            doc = "COPYRIGHT.txt from the pinned Godot source archive. It supplies the bundled libraries' names, licenses and license texts.",
            mandatory = True,
            allow_single_file = True,
        ),
        "license_file": attr.label(
            doc = "LICENSE.txt from the same Godot source archive, for the engine's own license.",
            mandatory = True,
            allow_single_file = True,
        ),
        "version": attr.string(
            doc = "The nonempty version of the Godot source release that supplies the license files.",
            mandatory = True,
        ),
    },
)
