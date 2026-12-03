"""The module's third-party archives, which MODULE.bazel fetches through `archives`."""

load(":archive.bzl", "archives_extension", "github_archive")

# Flutter's mobile front end and platform-specific gen_snapshot are released together.
_FLUTTER_ENGINE = "371f77202a73e8dff57a8b3bff75bca55c090aee"
_FLUTTER_ARTIFACTS = "https://storage.googleapis.com/flutter_infra_release/flutter/{version}/"

ARCHIVES = {
    "dart_mobile_sdk": github_archive(
        owner = "flutter",
        repository = "flutter",
        version = _FLUTTER_ENGINE,
        urls = [_FLUTTER_ARTIFACTS + "dart-sdk-darwin-arm64.zip"],
        strip_prefix = "dart-sdk",
        sha256 = "d96bf733da6ede46f003524b593a2143c7e1cbb5052eab10ffbe789888e09a1c",
        build_file_content = """
exports_files([
    "bin/dartaotruntime",
    "bin/snapshots/gen_kernel_aot.dart.snapshot",
    "lib/_internal/vm_platform_product.dill",
])
""",
    ),
    "dart_android_gen_snapshot": github_archive(
        owner = "flutter",
        repository = "flutter",
        version = _FLUTTER_ENGINE,
        urls = [_FLUTTER_ARTIFACTS + "android-arm64-release/darwin-x64.zip"],
        sha256 = "ceac280a4db0f0adee577332e6bcbd2670a39d3bcfa73c2944b93f0d6f737790",
        build_file_content = 'exports_files(["gen_snapshot"])',
    ),
    "dart_ios_gen_snapshot": github_archive(
        owner = "flutter",
        repository = "flutter",
        version = _FLUTTER_ENGINE,
        urls = [_FLUTTER_ARTIFACTS + "ios-release/artifacts.zip"],
        sha256 = "22d4b68f7d87bbb570f0297e2c81a681df765b30e07ba908a5c8c77c2aee5e7e",
        build_file_content = 'exports_files(["gen_snapshot_arm64"])',
    ),
    # The Dart SDK's sources, which build the add-on's embedded runtime. Bazel loads the
    # runtime's source lists from .bzl copies of GN's *_sources.gni files. The patch drops
    # the embedder API's unused SecureSocket include, which needs BoringSSL, and corrects
    # the macOS version the runtime derives from Darwin 25 and newer, which it compares
    # with the deployment target before it starts an isolate.
    "dart_sdk_source": github_archive(
        owner = "dart-lang",
        repository = "sdk",
        version = "3.14.1",
        urls = [
            "https://github.com/dart-lang/sdk/archive/refs/tags/{version}.tar.gz",
        ],
        strip_prefix = "sdk-{version}",
        sha256 = "eb16c29569bc8ebe9e88add7387cbc2d7dcfb0e0edec855b8b758575c0a7c4cc",
        build_file = Label("//third_party:dart_sdk.BUILD.bazel"),
        patch_cmds = [
            "for f in $(find runtime -name '*_sources.gni'); do cp \"$f\" \"${f%.gni}.bzl\"; done",
        ],
        patch_strip = 1,
        patches = [Label("//third_party:dart_sdk.patch")],
    ),
}

archives = archives_extension(ARCHIVES)
