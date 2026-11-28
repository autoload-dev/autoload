"""
What a godot_app for the web export platform provides, and what it rejects.

It provides GodotWebAppInfo, whose page is index.html and which needs no cross-origin
isolation without threads, the host's headers with threads, or the service worker of a
progressive web app that ensures them; its variant is Bazel's, so a pack that authors thread support or
extension support fails, and so does a pack with C#. An application whose loadable pack has
an extension takes the template with extension support and delivers the side module.
"""

load("@rules_testing//lib:analysis_test.bzl", "analysis_test")
load("@rules_testing//lib:test_suite.bzl", "test_suite")
load("@rules_testing//lib:truth.bzl", "matching")
load("//godot:app.bzl", "godot_app")
load("//godot:defs.bzl", "godot_pack", "godot_resources")
load("//godot:providers.bzl", "GodotWebAppInfo")
load("//godot/extension:defs.bzl", "godot_extension")
load("//godot/platforms/private:web.bzl", "emscripten_version")
load("//godot/private/engine:profiles.bzl", "emscripten_release", "engine_profile")
load("//godot/private/tests:fixture_files.bzl", "fixture_file")
load(":web_fixtures.bzl", "CcToolchainIdInfo", "cc_toolchain_id", "linked_side_module")

visibility("private")

_PARITY = "//godot/platforms/private/tests/web/fixtures/parity:"
_EXTENSION = "//godot/platforms/private/tests/web/fixtures/extension:"

_WEB = {"//command_line_option:platforms": str(Label("//godot/platforms:web_wasm32"))}

_SMALL = {"size": "small"}

# For the tests that resolve the Emscripten toolchain, whose SDK the fast tier never fetches.
_EMSCRIPTEN = _SMALL | {"tags": ["emscripten"]}

def _test_web_app_provides_its_page(name):
    analysis_test(
        name = name,
        target = _PARITY + "app",
        impl = _web_app_provides_its_page,
        config_settings = _WEB,
        attr_values = _SMALL,
    )

def _web_app_provides_its_page(env, target):
    app = target[GodotWebAppInfo]
    env.expect.that_str(app.entry_point).equals("index.html")
    env.expect.that_str(app.cross_origin_isolation).equals("none")
    env.expect.that_str(app.archive.basename).equals("app.zip")
    env.expect.that_collection([file.basename for file in target[OutputGroupInfo].bundle.to_list()]).contains_exactly(["app"])

def _app(name, export_options = {}, deps = [_PARITY + "main"]):
    godot_pack(
        name = name + "_pack",
        export_options = export_options,
        project = _PARITY + "parity",
        tags = ["manual"],
        deps = deps,
    )
    godot_app(name = name + "_app", pack = ":" + name + "_pack", tags = ["manual"])
    return name + "_app"

def _failure_test(name, cases):
    """Declare one application per (export options, deps, message) case and expect each to fail with its message."""
    targets = {}
    for index, (options, deps, _) in enumerate(cases):
        targets["case_%d" % index] = _app("%s_%d" % (name, index), options, deps)
    analysis_test(
        name = name,
        targets = targets,
        impl = _fails_with_messages,
        attrs = {"messages": attr.string_list()},
        attr_values = _SMALL | {"messages": [message for _, _, message in cases]},
        config_settings = _WEB,
        expect_failure = True,
    )

def _fails_with_messages(env, targets):
    for index, message in enumerate(env.ctx.attr.messages):
        env.expect.that_target(getattr(targets, "case_%d" % index)).failures().contains_predicate(
            matching.contains(message),
        )

def _test_variant_and_pwa_are_bazels(name):
    main = [_PARITY + "main"]
    _failure_test(name, [
        ({"variant/thread_support": "true"}, main, "variant/thread_support"),
        ({"variant/extensions_support": "true"}, main, "variant/extensions_support"),
        ({"custom_template/release": '"web.zip"'}, main, "custom_template/release"),
    ])

_THREADS = {"//command_line_option:platforms": str(Label("//godot/platforms:web_wasm32_threads"))}

def _test_threads_need_isolation(name):
    for case, target, expected in [
        ("headers", "app", "headers"),
        ("service_worker", "pwa_app", "service_worker"),
    ]:
        analysis_test(
            name = name + "_" + case,
            target = _PARITY + target,
            impl = _isolation_is,
            attrs = {"expected": attr.string()},
            attr_values = _SMALL | {"expected": expected},
            config_settings = _THREADS,
        )
    native.test_suite(name = name, tests = [name + "_headers", name + "_service_worker"])

# Threads need cross-origin isolation: from the host's headers, or from the progressive web
# app's service worker where it ensures them.
def _isolation_is(env, target):
    env.expect.that_str(target[GodotWebAppInfo].cross_origin_isolation).equals(env.ctx.attr.expected)

def _test_threads_take_only_their_template(name):
    analysis_test(
        name = name,
        target = _PARITY + "app",
        impl = _threads_take_only_their_template,
        attr_values = _SMALL,
        config_settings = _THREADS,
    )

# The packager reads only the files of the threaded template, and the engine check its
# godot.wasm, not those of the template without threads.
def _threads_take_only_their_template(env, target):
    for mnemonic in ["GodotWebPackage", "GodotEngineVersion"]:
        action = env.expect.that_target(target).action_named(mnemonic)
        action.inputs().contains_predicate(matching.file_path_matches("*/web_release/godot.wasm"))
        action.inputs().not_contains_predicate(matching.file_path_matches("*web_nothreads_*"))

def _test_csharp_project_fails(name):
    godot_resources(
        name = name + "_scripts",
        srcs = ["fixtures/csharp/Player.cs"],
        strip_prefix = "fixtures/csharp",
        tags = ["manual"],
    )
    _failure_test(name, [({}, [":" + name + "_scripts"], "Godot exports no C# project for the web")])

def _test_pwa_disabled_is_accepted(name):
    analysis_test(
        name = name,
        target = _app(name, {"progressive_web_app/enabled": "false"}),
        impl = _analyzes,
        config_settings = _WEB,
        attr_values = _SMALL,
    )

def _test_loadable_pack_extensions_reach_the_page(name):
    # The start pack has no extension; the pack the application may load later has one.
    godot_app(
        name = name + "_app",
        loadable_packs = [_EXTENSION + "pack"],
        pack = _PARITY + "pack",
        tags = ["manual"],
        testonly = True,
    )
    analysis_test(
        name = name,
        target = name + "_app",
        impl = _loadable_pack_extensions_reach_the_page,
        config_settings = _WEB,
        attr_values = _EMSCRIPTEN,
    )

def _loadable_pack_extensions_reach_the_page(env, target):
    package = env.expect.that_target(target).action_named("GodotWebPackage")
    package.argv().contains_at_least(["--extension"])
    package.argv().contains_predicate(matching.str_matches("*web_dlink_nothreads_*"))
    package.inputs().contains_predicate(matching.file_basename_equals("libhello.wasm"))

def _side_module_extension(name, out, toolchain_id):
    """An extension whose web library is a side module that toolchain_id linked; its resources target."""
    fixture_file(name = name + "_file", out = out)
    linked_side_module(name = name + "_module", library = ":" + name + "_file", toolchain_id = toolchain_id, tags = ["manual"])
    godot_extension(
        name = name + "_extension",
        library = select({
            "//godot/platforms:is_web": ":" + name + "_module",
            "//conditions:default": None,
        }),
        resource_path = "%s/native.gdextension" % name.rpartition("_")[2],
        tags = ["manual"],
    )
    godot_resources(name = name, deps = [":" + name + "_extension"], tags = ["manual"])
    return ":" + name

def _test_emscripten_mismatch_and_name_collision_fail(name):
    # The ruleset's stable engine ships Emscripten 4.0.20 in its web templates.
    other = _side_module_extension(name + "_other", name + "/other/libother.wasm", "emscripten-1.2.3")
    first = _side_module_extension(name + "_first", name + "/first/libsame.wasm", "emscripten-4.0.20")
    second = _side_module_extension(name + "_second", name + "/second/libsame.wasm", "")
    _failure_test(name, [
        ({}, [_PARITY + "main", other], "is built with Emscripten 1.2.3, but the runtime of Godot 4.7.2 for web_wasm32 with 4.0.20."),
        ({}, [_PARITY + "main", first, second], "are both named libsame.wasm"),
    ])

def _test_side_modules_the_library_loads_reach_the_page(name):
    fixture_file(name = name + "_library_file", out = name + "/libmain.wasm")
    fixture_file(name = name + "_dependency_file", out = name + "/libhelper.wasm")
    godot_extension(
        name = name + "_extension",
        data = select({
            "//godot/platforms:is_web": [":" + name + "_dependency_file"],
            "//conditions:default": [],
        }),
        entry_symbol = "main_init",
        library = select({
            "//godot/platforms:is_web": ":" + name + "_library_file",
            "//conditions:default": None,
        }),
        resource_path = "deps/native.gdextension",
        tags = ["manual"],
    )
    godot_resources(name = name + "_resources", deps = [":" + name + "_extension"], tags = ["manual"])
    analysis_test(
        name = name,
        target = _app(name, {}, deps = [_PARITY + "main", ":" + name + "_resources"]),
        impl = _side_modules_the_library_loads_reach_the_page,
        config_settings = _WEB,
        attr_values = _SMALL,
    )

# Godot's export lists an extension's dependencies as side modules of the page too.
def _side_modules_the_library_loads_reach_the_page(env, target):
    package = env.expect.that_target(target).action_named("GodotWebPackage")
    package.inputs().contains_predicate(matching.file_basename_equals("libmain.wasm"))
    package.inputs().contains_predicate(matching.file_basename_equals("libhelper.wasm"))

def _test_data_the_web_cannot_deliver_fails(name):
    fixture_file(name = name + "_library_file", out = name + "/libmain.wasm")
    fixture_file(name = name + "_notes", out = name + "/notes.txt")
    godot_extension(
        name = name + "_extension",
        data = select({
            "//godot/platforms:is_web": [":" + name + "_notes"],
            "//conditions:default": [],
        }),
        entry_symbol = "main_init",
        library = select({
            "//godot/platforms:is_web": ":" + name + "_library_file",
            "//conditions:default": None,
        }),
        resource_path = "lost/native.gdextension",
        tags = ["manual"],
    )
    analysis_test(
        name = name,
        target = name + "_extension",
        impl = _data_the_web_cannot_deliver_fails,
        config_settings = _WEB,
        attr_values = _SMALL,
        expect_failure = True,
    )

def _data_the_web_cannot_deliver_fails(env, target):
    env.expect.that_target(target).failures().contains_predicate(
        matching.contains("web applications deliver only side modules beside an extension library"),
    )

# Each Godot minor pins its own Emscripten release beside, not in, its profile, so a
# profile copied from the previous minor's inherits none.
def _test_each_minor_pins_its_own_emscripten(env):
    env.expect.that_str(emscripten_release("4.7.2")["version"]).equals("4.0.20")
    env.expect.that_str(emscripten_release("4.8.0-beta1")["version"]).equals("6.0.12")
    for version in ["4.7.2", "4.8.0-beta1"]:
        env.expect.where(version = version).that_bool("emscripten" in engine_profile(version)).equals(False)

def _test_only_export_platforms_get_the_web_toolchain(name):
    cc_toolchain_id(name = name + "_toolchain", tags = ["manual"])
    tests = []
    for case, platform, expected in [
        ("export_platform", "//godot/platforms:web_wasm32", "emscripten-4.0.20"),
        ("plain_platform", "//godot/platforms/private/tests/web:plain_emscripten", ""),
    ]:
        analysis_test(
            name = name + "_" + case,
            target = name + "_toolchain",
            impl = _toolchain_id_is,
            attrs = {"expected": attr.string()},
            attr_values = _EMSCRIPTEN | {"expected": expected},
            config_settings = {"//command_line_option:platforms": str(Label(platform))},
        )
        tests.append(name + "_" + case)
    native.test_suite(name = name, tests = tests)

# The hub's Emscripten toolchains serve the ruleset's web export platforms; a consumer's own
# Emscripten platform resolves to none of them.
def _toolchain_id_is(env, target):
    env.expect.that_str(target[CcToolchainIdInfo].toolchain_id).equals(env.ctx.attr.expected)

def _test_emscripten_versions_are_named_strictly(env):
    env.expect.that_str(emscripten_version("emscripten-4.0.20")).equals("4.0.20")
    for identifier in ["emscripten-wasm", "emscripten-4.0", "emscripten-4.0.x", "clang-4.0.20", ""]:
        env.expect.where(identifier = identifier).that_bool(emscripten_version(identifier) == None).equals(True)

def _analyzes(env, target):
    _ = (env, target)  # @unused

def web_test_suite(name):
    test_suite(
        name = name,
        basic_tests = [
            _test_emscripten_versions_are_named_strictly,
            _test_each_minor_pins_its_own_emscripten,
        ],
        tests = [
            _test_web_app_provides_its_page,
            _test_variant_and_pwa_are_bazels,
            _test_csharp_project_fails,
            _test_threads_need_isolation,
            _test_threads_take_only_their_template,
            _test_pwa_disabled_is_accepted,
            _test_loadable_pack_extensions_reach_the_page,
            _test_emscripten_mismatch_and_name_collision_fail,
            _test_side_modules_the_library_loads_reach_the_page,
            _test_data_the_web_cannot_deliver_fails,
            _test_only_export_platforms_get_the_web_toolchain,
        ],
    )
