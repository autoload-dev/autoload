# Public Starlark API entrypoints

Maintain the ruleset's APIs in `rules_godot/` in the Autoload repository. The public
Starlark definitions and their documentation live at the published load paths below.
The [API guide](api.md) describes how to compose them.

| Load path | Purpose |
| --- | --- |
| `@autoload_rules_godot//godot:defs.bzl` | Projects, content, editors, engines, tests and platform bindings |
| `@autoload_rules_godot//godot:providers.bzl` | Values passed between rules |
| `@autoload_rules_godot//godot:cpp.bzl` | Pinned godot-cpp dependencies |
| `@autoload_rules_godot//godot:stock.bzl` | Pinned stock editor repositories |
| `@autoload_rules_godot//godot:licenses.bzl` | License metadata for Godot products |
| `@autoload_rules_godot//android:defs.bzl` | Native Android packaging inputs |
| `@autoload_rules_godot//apple:defs.bzl` | Native Apple linking and packaging inputs |
| `@autoload_rules_godot//toolchains:defs.bzl` | Godot build-driver toolchains |

The ruleset's API contract test reads the public definitions in its own workspace.
From the Autoload root, use `aspect work ruleset:fast`. From the ruleset workspace,
run the `//tests/api:contract_test` target with Bazel.
