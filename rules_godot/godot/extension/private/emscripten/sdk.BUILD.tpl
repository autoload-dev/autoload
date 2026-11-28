load("@rules_cc//cc/toolchains:cc_toolchain.bzl", "cc_toolchain")
load({TOOLCHAIN_BZL}, "emscripten_toolchain_config", "python_files")

package(default_visibility = ["//visibility:public"])

# The SDK's files that compiling, linking and archiving read, as emsdk's own Bazel
# repository groups them.
filegroup(
    name = "emcc_common",
    srcs = [
        "emscripten/cache/sysroot_install.stamp",
        "emscripten/em++.py",
        "emscripten/emcc.py",
        "emscripten/emscripten-version.txt",
        "emscripten/src/settings.js",
        "emscripten/src/settings_internal.js",
    ] + glob(
        [
            "emscripten/third_party/**",
            "emscripten/tools/**",
        ],
        exclude = ["**/__pycache__/**"],
    ),
)

filegroup(
    name = "compiler_files",
    srcs = [
        "bin/clang",
        "bin/clang++",
        ":emcc_common",
    ] + glob([
        "emscripten/cache/sysroot/include/**",
        "lib/clang/**/include/**",
    ]),
)

filegroup(
    name = "linker_files",
    srcs = [
        "bin/clang",
        "bin/llvm-ar",
        "bin/llvm-dwarfdump",
        "bin/llvm-nm",
        "bin/llvm-objcopy",
        "bin/wasm-ctor-eval",
        "bin/wasm-emscripten-finalize",
        "bin/wasm-ld",
        "bin/wasm-metadce",
        "bin/wasm-opt",
        "bin/wasm-split",
        "bin/wasm2js",
        ":emcc_common",
    ] + glob([
        "emscripten/cache/sysroot/lib/**",
        "emscripten/src/**",
    ]),
)

filegroup(
    name = "ar_files",
    srcs = [
        "bin/llvm-ar",
        "emscripten/emar.py",
        "emscripten/emscripten-version.txt",
        "emscripten/src/settings.js",
        "emscripten/src/settings_internal.js",
    ] + glob(
        ["emscripten/tools/**"],
        exclude = ["**/__pycache__/**"],
    ),
)

# What each kind of action reads: the SDK's files for it, the wrappers that run them with
# the toolchain's Python, and the configuration. Node.js is no input: side modules need no
# JavaScript output, and javascript_check.sh stands in for the syntax check emcc runs on
# EM_JS and EM_ASM code.
filegroup(
    name = "compile_inputs",
    srcs = [
        "em++.sh",
        "emcc.sh",
        "emscripten_config",
        ":compiler_files",
        ":start_file_sources",
        ":python",
    ],
)

filegroup(
    name = "link_inputs",
    srcs = [
        "em++.sh",
        "emcc.sh",
        "emscripten_config",
        "javascript_check.sh",
        ":linker_files",
        ":python",
    ],
)

filegroup(
    name = "archive_inputs",
    srcs = [
        "emar.sh",
        "emscripten_config",
        ":ar_files",
        ":python",
    ],
)

filegroup(
    name = "toolchain_files",
    srcs = [
        ":archive_inputs",
        ":compile_inputs",
        ":link_inputs",
    ],
)

# The source of a threaded side module's start file and the headers it includes, which
# @autoload_rules_godot//godot/extension/private/emscripten:start_files compiles.
filegroup(
    name = "start_file_sources",
    srcs = glob([
        "emscripten/system/lib/libc/*.h",
        "emscripten/system/lib/libc/musl/arch/**",
        "emscripten/system/lib/libc/musl/include/**",
        "emscripten/system/lib/libc/musl/src/include/**",
        "emscripten/system/lib/libc/musl/src/internal/**",
        "emscripten/system/lib/pthread/**",
    ]),
)

filegroup(name = "empty")

# The Python emcc runs on, resolved for the execution platform this SDK runs on, as the
# toolchain's configuration resolves it, whatever the build's first execution platform is.
python_files(
    name = "python",
    exec_compatible_with = {EXECUTION_CONSTRAINTS},
)

[
    [
        emscripten_toolchain_config(
            name = "config_" + kind,
            clang_major = {CLANG_MAJOR},
            sdk_root = {SDK_ROOT},
            exec_compatible_with = {EXECUTION_CONSTRAINTS},
            threads = kind == "threads",
            version = {VERSION},
        ),
        cc_toolchain(
            name = "cc_toolchain_" + kind,
            all_files = ":toolchain_files",
            ar_files = ":archive_inputs",
            as_files = ":compile_inputs",
            compiler_files = ":compile_inputs",
            dwp_files = ":empty",
            linker_files = ":link_inputs",
            objcopy_files = ":empty",
            strip_files = ":empty",
            toolchain_config = ":config_" + kind,
        ),
    ]
    for kind in [
        "nothreads",
        "threads",
    ]
]
