"""Pinned Emscripten SDK repositories for the stock Godot 4.7 Web template."""

_VERSION = "4.0.20"
_REVISION = "c387d7a7e9537d0041d2c3ae71b7538cc978104e"
_URL = "https://storage.googleapis.com/webassembly/emscripten-releases-builds/{os}/{revision}/wasm-binaries{suffix}.tar.xz"

# The Emscripten SDK release table (bazel/revisions.bzl) pins one archive per host.
_HOSTS = {
    "linux_x86_64": struct(
        os = "linux",
        cpu = "x86_64",
        suffix = "",
        sha256 = "a06e7ddda0c168f7ad52e6e0509c98db3545dcb254d3b9052e9e6b8423eaee7d",
    ),
    "linux_arm64": struct(
        os = "linux",
        cpu = "aarch64",
        suffix = "-arm64",
        sha256 = "a42862782c1d23330d2f55936e451f54ed4a630f9d7430ffd1936dc6967a29d1",
    ),
    "macos_x86_64": struct(
        os = "macos",
        cpu = "x86_64",
        suffix = "",
        sha256 = "6c4e8445a8e47e55fcd99789ec023d614c8dbd916afe64e9feb7a292c5070cd2",
    ),
    "macos_arm64": struct(
        os = "macos",
        cpu = "aarch64",
        suffix = "-arm64",
        sha256 = "144433e905ec1db726df9128e99624b9b4a3716e96dfb37dde22e2294a675c07",
    ),
}

def _sdk_impl(ctx):
    host = _HOSTS[ctx.attr.host]
    url = _URL.format(
        os = "mac" if host.os == "macos" else host.os,
        revision = _REVISION,
        suffix = host.suffix,
    )
    ctx.download_and_extract(url = url, sha256 = host.sha256, stripPrefix = "install")

    clang_dirs = ctx.path("lib/clang").readdir()
    if len(clang_dirs) != 1:
        fail("expected one Clang resource directory in Emscripten %s, found %s" % (
            _VERSION,
            clang_dirs,
        ))

    root = "external/" + ctx.name
    for tool in ["emcc", "emar"]:
        ctx.template(tool + ".sh", ctx.attr._wrapper, {
            "{SDK_ROOT}": root,
            "{TOOL}": tool,
        }, executable = True)
    ctx.template("emscripten_config", ctx.attr._config)
    ctx.file("javascript_check.sh", "#!/bin/sh\ncat > /dev/null\n", executable = True)
    ctx.template("BUILD.bazel", ctx.attr._build, {
        "{CLANG_MAJOR}": repr(clang_dirs[0].basename),
        "{EXECUTION_CONSTRAINTS}": repr([
            "@platforms//os:" + host.os,
            "@platforms//cpu:" + host.cpu,
        ]),
        "{SDK_ROOT}": repr(root),
        "{TOOLCHAIN_BZL}": repr(str(ctx.attr._toolchain_bzl)),
        "{VERSION}": repr(_VERSION),
    })
    ctx.file("REPO.bazel", "")
    return ctx.repo_metadata(reproducible = True)

_sdk = repository_rule(
    implementation = _sdk_impl,
    attrs = {
        "host": attr.string(mandatory = True, values = _HOSTS.keys()),
        "_build": attr.label(default = Label(":sdk.BUILD.tpl")),
        "_config": attr.label(default = Label(":emscripten_config.tpl")),
        "_toolchain_bzl": attr.label(default = Label(":toolchain_config.bzl")),
        "_wrapper": attr.label(default = Label(":emcc.sh.tpl")),
    },
)

def _toolchains_impl(_ctx):
    for host in _HOSTS:
        _sdk(name = "godot_web_emscripten_" + host, host = host)

toolchains = module_extension(implementation = _toolchains_impl)
