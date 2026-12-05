"""
C/C++ toolchain for the non-threaded stock Godot Web template's Wasm side modules.

Compile all transitive C/C++ inputs for the Side-Module ABI with WebAssembly longjmp.
Each consumer supplies its Side-Module link options. The SDK runs with Bazel's execution
Python and writes the Wasm file directly.
"""

load("@rules_cc//cc:action_names.bzl", "ACTION_NAMES")
load(
    "@rules_cc//cc:cc_toolchain_config_lib.bzl",
    "env_entry",
    "env_set",
    "feature",
    "flag_group",
    "flag_set",
    "tool_path",
)
load("@rules_cc//cc/common:cc_common.bzl", "cc_common")
load("@rules_cc//cc/toolchains:cc_toolchain_config_info.bzl", "CcToolchainConfigInfo")

visibility("public")

_PYTHON = "@rules_python//python:exec_tools_toolchain_type"

_COMPILE = [
    ACTION_NAMES.c_compile,
    ACTION_NAMES.cpp_compile,
    ACTION_NAMES.cpp_header_parsing,
    ACTION_NAMES.assemble,
    ACTION_NAMES.preprocess_assemble,
]

_SHARED_LINK = [ACTION_NAMES.cpp_link_dynamic_library, ACTION_NAMES.cpp_link_nodeps_dynamic_library]

_LINK = _SHARED_LINK + [ACTION_NAMES.cpp_link_executable]

def _python(ctx):
    return ctx.toolchains[_PYTHON].exec_tools.exec_interpreter[platform_common.ToolchainInfo].py3_runtime

def _flags(actions, flags):
    return flag_set(actions = actions, flag_groups = [flag_group(flags = flags)])

def _impl(ctx):
    root = ctx.attr.sdk_root
    python = _python(ctx)
    features = [
        feature(name = "supports_pic", enabled = True),
        feature(name = "supports_dynamic_linker", enabled = True),
        feature(
            name = "wasm_side_module_compile",
            enabled = True,
            flag_sets = [_flags(_COMPILE, [
                "-sSIDE_MODULE=1",
                "-sSUPPORT_LONGJMP=wasm",
                "-fno-exceptions",
                "-fvisibility=hidden",
                # Keep Clang's resource directory relative to the execution root.
                "-no-canonical-prefixes",
            ])],
        ),
        feature(
            name = "emscripten_environment",
            enabled = True,
            env_sets = [env_set(
                actions = _COMPILE + _LINK + [ACTION_NAMES.cpp_link_static_library],
                env_entries = [env_entry(key = "EMSDK_PYTHON", value = python.interpreter.path)],
            )],
        ),
        # emcc optimizes and strips again when it links, so the link takes the level too.
        feature(name = "opt", flag_sets = [_flags(_COMPILE, ["-O2", "-DNDEBUG"]), _flags(_LINK, ["-O2"])]),
        feature(name = "dbg", flag_sets = [_flags(_COMPILE, ["-O0", "-g"]), _flags(_LINK, ["-O0", "-g"])]),
        feature(name = "fastbuild"),
    ]
    return cc_common.create_cc_toolchain_config_info(
        ctx = ctx,
        features = features,
        cxx_builtin_include_directories = [
            root + "/emscripten/cache/sysroot/include",
            "%s/lib/clang/%s/include" % (root, ctx.attr.clang_major),
        ],
        toolchain_identifier = "emscripten-" + ctx.attr.version,
        host_system_name = "local",
        target_system_name = "wasm32-unknown-emscripten",
        target_cpu = "wasm32",
        target_libc = "musl",
        compiler = "emscripten",
        abi_version = "emscripten-" + ctx.attr.version,
        abi_libc_version = "musl",
        tool_paths = [
            tool_path(name = "gcc", path = "emcc.sh"),
            tool_path(name = "ld", path = "emcc.sh"),
            tool_path(name = "ar", path = "emar.sh"),
            tool_path(name = "cpp", path = "/bin/false"),
            tool_path(name = "gcov", path = "/bin/false"),
            tool_path(name = "nm", path = "/bin/false"),
            tool_path(name = "objdump", path = "/bin/false"),
            tool_path(name = "strip", path = "/bin/false"),
        ],
    )

emscripten_toolchain_config = rule(
    doc = "The configuration of an Emscripten SDK's toolchain for Godot's web extensions.",
    implementation = _impl,
    attrs = {
        "version": attr.string(doc = "The Emscripten version.", mandatory = True),
        "sdk_root": attr.string(doc = "The SDK repository's path in the execution root.", mandatory = True),
        "clang_major": attr.string(doc = "The SDK's clang resource directory.", mandatory = True),
    },
    provides = [CcToolchainConfigInfo],
    toolchains = [_PYTHON],
)

def _python_files_impl(ctx):
    return [DefaultInfo(files = _python(ctx).files)]

python_files = rule(
    doc = "The files of the execution platform's Python, which emcc runs on.",
    implementation = _python_files_impl,
    toolchains = [_PYTHON],
)
