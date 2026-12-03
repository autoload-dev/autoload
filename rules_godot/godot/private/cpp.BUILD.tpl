# SPDX-License-Identifier: MPL-2.0
# https://mozilla.org/MPL/2.0/

load({CC_LIBRARY_BZL}, "cc_library")
load({BINDINGS_BZL}, "cpp_hot_reload_flag", "cpp_variant_flag", "godot_cpp_bindings")
load({LICENSE_BZL}, "license")
load({METADATA_BZL}, "package_metadata")

package(default_visibility = ["//visibility:public"])

package_metadata(
    name = "package_metadata",
    attributes = [":license"],
    purl = {PURL},
)

license(
    name = "license",
    kind = {MIT},
    text = "LICENSE.md",
)

exports_files([
    {API},
    "LICENSE.md",
])

godot_cpp_bindings(
    name = "bindings",
    visibility = ["//visibility:private"],
    outs = {OUTS},
    api = {API},
    bits = select({
        {WASM32}: "32",
        {AARCH32}: "32",
        {ARMV7}: "32",
        {X86_32}: "32",
        "//conditions:default": "64",
    }),
    generator = "binding_generator.py",
    interface = "gdextension/gdextension_interface.json",
    interface_generator = "make_interface_header.py",
    precision = "single",
    profile = {PROFILE},
    profile_generator = {PROFILE_GENERATOR},
)

filegroup(
    name = "bindings.headers",
    srcs = [":bindings"],
    output_group = "headers",
    visibility = ["//visibility:private"],
)

filegroup(
    name = "bindings.sources",
    srcs = [":bindings"],
    output_group = "sources",
    visibility = ["//visibility:private"],
)

cpp_variant_flag(
    name = "variant",
    build_setting_default = "template_debug",
)

cpp_hot_reload_flag(
    name = "hot_reload",
    build_setting_default = False,
)

config_setting(
    name = "editor",
    flag_values = {":variant": "editor"},
    visibility = ["//visibility:private"],
)

config_setting(
    name = "template_release",
    flag_values = {":variant": "template_release"},
    visibility = ["//visibility:private"],
)

config_setting(
    name = "hot_reload_enabled",
    flag_values = {":hot_reload": "true"},
    visibility = ["//visibility:private"],
)

cc_library(
    name = "godot_cpp",
    srcs = glob(["src/**/*.cpp"]) + [":bindings.sources"],
    hdrs = glob(
        [
            "include/**/*.hpp",
            "include/**/*.h",
            "include/**/*.inc",
        ],
        allow_empty = True,
    ) + [":bindings.headers"],
    # Hidden visibility matches upstream's symbols_visibility=hidden; the extension
    # library's export list is what keeps extensions apart.
    copts = select({
        {WINDOWS}: ["/std:c++17"],
        "//conditions:default": [
            "-std=c++17",
            "-fno-exceptions",
            "-fvisibility=hidden",
        ],
    }),
    # Propagate the same upstream build defines to headers compiled by dependents.
    defines = ["GDEXTENSION"] + select({
        ":editor": ["DEBUG_ENABLED", "TOOLS_ENABLED"],
        ":template_release": [],
        "//conditions:default": ["DEBUG_ENABLED"],
    }) + select({
        ":hot_reload_enabled": ["HOT_RELOAD_ENABLED"],
        "//conditions:default": [],
    }) + select({
        {WEB}: [],
        "//conditions:default": ["THREADS_ENABLED"],
    }),
    # Upstream's header search order; do not sort.
    includes = [
        "include",
        "gen/include",
    ],
    linkstatic = True,
)
