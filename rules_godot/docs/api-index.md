# Public Starlark API entrypoints

Use these load paths in your Bazel project. The declarations describe each
entry point's inputs, defaults and results. The [composition guide](api.md)
shows how to use them together.

## Project and runtime rules

Load these rules and macros from
[`@autoload_rules_godot//godot:defs.bzl`](../godot/defs.bzl). Their declarations
describe each rule's attributes and return values.

| Task | Declarations |
| --- | --- |
| Declare a project, content, asset set, or content profile | [Project and content](../godot/private/content.bzl) |
| Write a base pack or DLC | [`godot_pack`](../godot/private/pack.bzl) |
| Run the editor or tests, import assets, or export a pack | [Editor, import, export and test rules](../godot/private/editor.bzl) |
| Build a source engine | [`godot_engine`](../godot/private/engine_source.bzl) |
| Adapt a prebuilt engine or select native extension bindings | [Prebuilt engines, GDExtensions and bindings](../godot/private/engine.bzl) |
| Produce a Linux archive, test a packaged application, or build a Web distribution | [Desktop rules](../godot/private/desktop.bzl), [Web distribution](../web/defs.bzl) |

## Providers, Bzlmod and platforms

| Task | Load path |
| --- | --- |
| Read values passed between rules | [`@autoload_rules_godot//godot:providers.bzl`](../godot/providers.bzl) |
| Declare godot-cpp classes in `MODULE.bazel` | [`@autoload_rules_godot//godot:cpp.bzl`](../godot/cpp.bzl) |
| Fetch an official editor in `MODULE.bazel` | [`@autoload_rules_godot//godot:stock.bzl`](../godot/stock.bzl) |
| Generate Godot license metadata in `MODULE.bazel` | [`@autoload_rules_godot//godot:licenses.bzl`](../godot/licenses.bzl) |
| Supply the runtime and pack to an Android host | [`@autoload_rules_godot//android:defs.bzl`](../android/defs.bzl) |
| Link Godot into a native Apple host | [`@autoload_rules_godot//apple:defs.bzl`](../apple/defs.bzl) |
| Register a custom build driver | [`@autoload_rules_godot//toolchains:defs.bzl`](../toolchains/defs.bzl) |

A non-Starlark consumer can use support labels directly. The composition guide
describes the [portable pack profile](api.md#build-packs-and-choose-a-profile)
and [macOS packaging helpers](api.md#resource-names-and-product-files).
The [driver protocol](driver.md) describes the driver toolchain type and
registration. The [C++ setup](api.md#c-bindings) and
[stock editor setup](stock-editors.md) show how to generate their repository labels.
