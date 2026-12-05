# Sentry

[Sentry for Godot](https://github.com/getsentry/sentry-godot) for Godot applications built
with Bazel: crash and error reporting on Android, iOS, Linux and macOS.

| Add-on | Label | Platforms |
| --- | --- | --- |
| Sentry | `@autoload_sentry//sentry` | Android, iOS, Linux, macOS; the editor on Linux and macOS |

## Setup

Depend on the module, let it add the Sentry Android SDK to the application's Maven graph, and
add the add-on to a project's resources:

```starlark
bazel_dep(name = "autoload_sentry", version = "0.1.0")

maven = use_extension("@rules_jvm_external//:extensions.bzl", "maven")
maven.install(
    name = "maven",
    known_contributing_modules = ["autoload_sentry", "protobuf"],
    lock_file = "//third_party/maven:maven_install.json",
    ...
)
```

```starlark
godot_content(
    name = "main",
    srcs = ["main.gd"],
    deps = ["@autoload_sentry//sentry"],
)
```

Configure Sentry with the `sentry/*` settings in `project.godot`, at least `options/dsn`.
GDScript then calls the class `SentrySDK`:

```gdscript
SentrySDK.capture_message("Hello from Godot")
```

## Runtime bindings

Choose `:debug_binding` for the editor and debug runtimes, or
`:release_binding` for a release runtime. Both use the pinned vendor
descriptor. The Linux binding carries its Crashpad handler. The macOS binding
carries the adjacent Sentry Cocoa dylib. The Linux library also requires
`libcurl.so.4`.

Android products add `:android_plugin_debug` or `:android_plugin_release` with
the selected Godot runtime. iOS products embed the selected Sentry extension
framework and `:ios_sdk` through the native Apple rules.

A project using the feedback UI also includes `:user_feedback` and imports
`:feedback_logo` at `res://addons/sentry/user_feedback/logo.svg`.

## Run the example

1. From the repository root, open the desktop project with the pinned editor.

   ```sh
   bazel run //examples/addons/sentry:edit
   ```

2. Press F6 from the demo scene, or F5 to run the project. The scene displays the Sentry test controls.
3. Check that the production content packs with its declared descriptor.

   ```sh
   bazel test //examples/addons/sentry/tests:pack_build_test
   ```
