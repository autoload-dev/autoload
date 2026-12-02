"""Declare GdUnit4 tests using rules_godot's executable adapter protocol."""

load("@autoload_rules_godot//godot:defs.bzl", "godot_content", "godot_test")
load("@autoload_rules_godot//godot:providers.bzl", "GodotContentInfo")

visibility("//...")

def _suite_list_impl(ctx):
    output = ctx.actions.declare_file(ctx.label.name + ".txt")
    ctx.actions.write(output, "".join([path + "\n" for path in ctx.attr.paths]))
    return [DefaultInfo(files = depset([output]))]

_suite_list = rule(
    implementation = _suite_list_impl,
    attrs = {"paths": attr.string_list()},
)

def _is_suite_path(path):
    if not path.startswith("res://"):
        return False
    relative = path[6:]
    if not relative.endswith(".gd"):
        return False
    if any([part in ["", ".", ".."] for part in relative.split("/")]):
        return False
    return not any([char in relative for char in ["\n", "\r", "\\", ":"]])

def _gdunit_test_impl(name, visibility, suites, suite_paths, args, tags, **kwargs):
    for path in suite_paths:
        if not _is_suite_path(path):
            fail("%s: suite_paths must name GDScript suites by res:// path, got %r" % (name, path))

    if "smoke" not in tags and "godot_process" not in tags:
        tags = tags + ["godot_process"]
    helpers = {"testonly": True, "tags": tags, "visibility": ["//visibility:private"]}
    _suite_list(
        name = name + ".suite_list",
        paths = sorted({path: True for path in suite_paths}),
        **helpers
    )
    godot_content(
        name = name + ".adapter_content",
        remap = {
            ":" + name + ".suite_list": "res://addons/autoload_gdunit/suites.txt",
            Label("//gdunit/private:run.gd"): "res://addons/autoload_gdunit/run.gd",
        },
        deps = [
            Label("//gdunit"),
            Label("//gdunit:report_templates"),
        ],
        **helpers
    )
    godot_test(
        name = name,
        visibility = visibility,
        adapter = Label("//gdunit/private:adapter"),
        adapter_manages_selection = True,
        args = args if "--" in args else args + ["--"],
        suites = suites + [":" + name + ".adapter_content"],
        tags = tags,
        **kwargs
    )

gdunit_test = macro(
    doc = """
    Run named GdUnit4 suites as a Bazel test using a Godot editor and project.

    The test view combines the project, the suites' content and the test-only framework.
    Generated suite scripts are supported. Bazel's --test_filter matches a substring of
    each res:// suite path, then shard_count divides the selected paths in sorted
    round-robin order. A filter or shard that selects no suite succeeds. The test fails
    when GdUnit fails or runs no cases, including if all cases are skipped. Orphan nodes
    produce a warning naming the affected tests. The test supplies GdUnit's JUnit XML to
    Bazel and saves the framework reports under gdunit/ in the undeclared outputs.

    Every godot_test attribute except adapter and adapter_manages_selection is available.
    The target is test-only and carries the godot_process tag unless tagged smoke. See
    bcr/smoke/BUILD.bazel for a consumer using the pinned stock editor.
    """,
    implementation = _gdunit_test_impl,
    inherit_attrs = godot_test,
    attrs = {
        "adapter": None,
        "adapter_manages_selection": None,
        "args": attr.string_list(
            doc = """
            Godot command-line options followed by -- and any GdUnit options. The macro
            appends -- when omitted so Bazel's --test_arg values reach GdUnit.
            """,
            configurable = False,
        ),
        "suite_paths": attr.string_list(
            doc = """
            res:// paths of the GDScript suites to run. Each script must be in the staged
            content and extend GdUnitTestSuite. List paths after content remapping.
            """,
            mandatory = True,
            allow_empty = False,
            configurable = False,
        ),
        "suites": attr.label_list(
            doc = """
            Test content targets providing the named suite scripts, helpers and fixtures.
            Their dependencies supply any extra code under test. The macro adds GdUnit4.
            """,
            providers = [GodotContentInfo],
            mandatory = True,
            allow_empty = False,
        ),
        "tags": attr.string_list(
            doc = "Bazel test tags. Add smoke for a test that should run in the fast tier.",
            configurable = False,
        ),
    },
)
