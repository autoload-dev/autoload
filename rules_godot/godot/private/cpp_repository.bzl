"""The pinned godot-cpp source and its generated Bazel build."""

load("@package_metadata//purl:purl.bzl", "purl")
load(":cpp_api.bzl", "binding_outputs", "included_classes")

visibility(["//godot"])

_COMMIT = "507ed9d840c01a3c5b2a39af8bb4000bfac30bf5"
_SHA256 = "30da4ac295997061a6af81ae531510efd4e6a86e506eb4466edc0898ef3fe048"
_API = "gdextension/extension_api-4-7.json"

def _repository(ctx):
    ctx.download_and_extract(
        url = "https://codeload.github.com/godotengine/godot-cpp/tar.gz/" + _COMMIT,
        sha256 = _SHA256,
        stripPrefix = "godot-cpp-" + _COMMIT,
        type = "tar.gz",
    )
    api = json.decode(ctx.read(_API))
    classes = ctx.attr.classes
    enabled = included_classes(api, classes, fail)

    # OS is needed by handwritten upstream sources and by the output declaration.
    ctx.file("profile.json", json.encode({"enabled_classes": classes + ["OS"]}), executable = False)
    identifier = purl.builder().type("generic").name("godot-cpp").version(_COMMIT)
    identifier.add_qualifier("checksum", "sha256:" + _SHA256)
    ctx.template("BUILD.bazel", ctx.attr._template, substitutions = {
        "{AARCH32}": repr(str(Label("@platforms//cpu:aarch32"))),
        "{API}": repr(_API),
        "{ARMV7}": repr(str(Label("@platforms//cpu:armv7"))),
        "{BINDINGS_BZL}": repr(str(Label(":cpp_bindings.bzl"))),
        "{CC_LIBRARY_BZL}": repr(str(Label("@rules_cc//cc:cc_library.bzl"))),
        "{LICENSE_BZL}": repr(str(Label("@package_metadata//licenses/rules:license.bzl"))),
        "{METADATA_BZL}": repr(str(Label("@package_metadata//rules:package_metadata.bzl"))),
        "{MIT}": repr(str(Label("@package_metadata//licenses/spdx:MIT"))),
        "{OUTS}": repr(sorted(binding_outputs(api, enabled))),
        "{PROFILE}": repr("profile.json"),
        "{PROFILE_GENERATOR}": repr("build_profile.py"),
        "{PURL}": repr(identifier.build()),
        "{WASM32}": repr(str(Label("@platforms//cpu:wasm32"))),
        "{WEB}": repr(str(Label("@platforms//os:emscripten"))),
        "{WINDOWS}": repr(str(Label("@platforms//os:windows"))),
        "{X86_32}": repr(str(Label("@platforms//cpu:x86_32"))),
    }, executable = False)
    ctx.file("REPO.bazel", 'repo(default_package_metadata = ["//:package_metadata"])\n', executable = False)
    return ctx.repo_metadata(reproducible = True)

cpp_repository = repository_rule(
    implementation = _repository,
    attrs = {
        "classes": attr.string_list(allow_empty = False, mandatory = True),
        "_template": attr.label(default = Label(":cpp.BUILD.tpl")),
    },
)
