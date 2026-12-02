# GdUnit

Run an application's GdUnit4 suites as named Bazel tests with test filters, sharding and
JUnit reports.

| Public label | Purpose |
| --- | --- |
| `@autoload_gdunit//gdunit` | Test-only [GdUnit4](https://github.com/godot-gdunit-labs/gdUnit4) runtime content at `res://addons/gdUnit4`. `gdunit_test` adds it to its test view. |
| `@autoload_gdunit//gdunit:editor_plugin` | Test-only editor plugin for a `godot_editor` view used to author suites. |
| `@autoload_gdunit//gdunit:defs.bzl` | Loads `gdunit_test`, the Bazel test macro. |

## Setup

1. In `MODULE.bazel`, add the module and choose the editor that executes the suites.
   The stock extension selects an official editor for macOS or Linux.

   ```starlark
   bazel_dep(name = "autoload_gdunit", version = "0.1.0", dev_dependency = True)
   bazel_dep(name = "autoload_rules_godot", version = "0.2.0")

   stock = use_extension("@autoload_rules_godot//godot:stock.bzl", "stock")
   stock.editors(name = "godot_stock", version = "4.7.2")
   use_repo(stock, "godot_stock")
   ```

2. In `BUILD.bazel`, add test-only Content for the suite files, helpers and code under
   test. Give `gdunit_test` the `res://` path of each script that extends GdUnitTestSuite.
   Use the path after any remapping. The project supplies the base application view.

   ```starlark
   load("@autoload_gdunit//gdunit:defs.bzl", "gdunit_test")
   load("@autoload_rules_godot//godot:defs.bzl", "godot_content")

   godot_content(
       name = "unit_suites",
       testonly = True,
       srcs = ["InventoryTest.gd"],
       prefix = "tests",
   )

   gdunit_test(
       name = "unit_tests",
       editor = "@godot_stock//:editor",
       project = ":project",
       suite_paths = ["res://tests/InventoryTest.gd"],
       suites = [":unit_suites"],
   )
   ```

3. Run `bazel test //path/to:unit_tests --test_filter=InventoryTest`. Bazel should report
   `PASSED` and include the suite's cases in its test XML. In this repository,
   `bazel test //examples/addons/gdunit/...` runs the example's scoreboard suites.

## Results and selection

`--test_filter` matches a substring of each suite's `res://` path. `shard_count` splits
the selected suites round-robin in path order. If a filter or shard selects no suite, the
test passes. When a suite is selected, the test fails if GdUnit fails or executes no
cases, including an all-skipped run. Orphan nodes produce a warning that names the
affected tests. Bazel receives the original JUnit XML and keeps GdUnit's reports among its
undeclared outputs under `gdunit/`. The `godot/` directory holds the editor logs.

Use `args` for Godot options before `--` and GdUnit options after it. Bazel's
`--test_arg` values go to GdUnit. Give separate Bazel test targets to suites you want to
run or cache independently.

## Local ruleset checkout

The checkout resolves the declared ruleset to its local snapshot. Run the independent
registry smoke from the repository root.

```sh
python3 -m tools.ci.release_archive --in-place addons/gdunit
```
