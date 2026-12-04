# Petri

A petri dish on a phone screen. Tap it to drop a culture of a Gray-Scott
reaction-diffusion field and watch the culture grow into corals, fingerprints,
rings or dividing spots. Petri shows an application on a **source-built engine with a C++
module**: the simulation is `GrayScottField`, a class that the `reaction_diffusion` module of
the engine `simulation` adds, and the application packages that engine instead of the
official build. The engine lives apart from Petri, in
[`examples/engines/simulation/`](../engines/simulation), where any application can name it.

```gdscript
var field := GrayScottField.new()
field.setup(270, 480, 7)         # a deterministic, empty dish
field.set_rates(0.0545, 0.062)   # feed and kill: coral
field.seed_disc(Vector2(135, 240), 14.0)
field.step(8)                    # once per frame
texture.update(field.get_image())
```

Petri fits when you want to see how a module, an engine recipe and an application
connect in rules_godot. It does not show native code as a GDExtension; the
[SQLite](../../addons/sqlite/README.md) and [Platform Paths](../../addons/platform_paths/README.md)
add-ons do that.

Tap or drag the dish to drop a culture. The chips switch between **Coral**,
**Fingerprints**, **Rings** and **Spots**, which are feed and kill rates of the
model. **Pause** freezes the dish and **Clear dish** empties it. The panel at the
top right shows the field size, the steps per frame and the frame rate.

## Getting started

Run these commands from the repository root on macOS or Linux. The checkout
contains the ruleset. The pack imports its two fonts with the pinned stock
Godot 4.7.2 editor. The first editor or desktop application build compiles
its `simulation` binary and Bazel reuses it on subsequent builds.

1. `bazel run //examples/petri:edit -- --game` opens the dish from sources. Tap to drop a culture.
2. `bazel build //examples/petri:pack` writes `pack.pck` to `bazel-bin/examples/petri/`.
   The `inventory` output group lists the packed resources.
3. `bazel build //examples/petri:desktop_app` packages the source-built runtime. Find
   the macOS or Linux archive under `bazel-bin/examples/petri/`.
   `bazel run //examples/petri:desktop_app` opens the packaged game.
4. `bazel run //examples/petri:edit` previews the project in the source-built editor.
   To keep edits, use a new retained view and apply edits after closing Godot.

   ```sh
   bazel run //examples/petri:edit -- --view /tmp/petri-edit
   bazel run //examples/petri:edit -- --apply-edits /tmp/petri-edit
   ```

   Copy newly created scenes and scripts from the view into the checkout and declare
   them in Bazel before building changes that refer to them. See the
   [writeback contract](../../rules_godot/docs/editor.md#editor-workflow-and-source-ownership).
5. `bazel test //examples/petri/tests:tests` runs the field, dish, layout and scene suites
   through the existing GdUnit adapter. `:test_edit` opens the GdUnit test context.
   Keep test-only plugin settings out of the shared `project.godot`.

Use `bazel run //examples/petri:edit -- --sidecars write` to create missing
`.uid` and `.import` files. Declare the new files in the BUILD packages that
own their sources. `bazel test //examples/petri/tests:sidecars_test` checks the
production project. Use the same `--sidecars write` option on `:test_edit`
for the suites. `bazel test //examples/petri/tests:test_sidecars_test` checks them.

## Build for Android and iOS

The native mobile products use the same `:pack` and `simulation:runtime` targets as the desktop products.

1. For Android, set `JAVA_HOME` to a JDK 17. The source engine uses Android SDK 36, NDK
   29.0.14206865 and the Gradle wrapper from Godot. Set `GRADLE_USER_HOME` to a cache with the
   wrapper distribution and its Maven dependencies when building offline.

   ```sh
   aspect exec -- bazel build //examples/petri/mobile/android:apk --config=android \
     --android_platforms=@rules_android//:arm64-v8a \
     --java_language_version=17 --tool_java_language_version=17 \
     --java_runtime_version=remotejdk_17 --tool_java_runtime_version=remotejdk_17 \
     --action_env=ANDROID_HOME --action_env=ANDROID_NDK_ROOT \
     --action_env=JAVA_HOME --action_env=GRADLE_USER_HOME
   ```

   Install the APK on an arm64 device or emulator with
   `adb install -r bazel-bin/examples/petri/mobile/android/apk.apk`.
   To produce an unsigned App Bundle, build `//examples/petri/mobile/android:bundle` with
   `--config=android --android_platforms=@rules_android//:arm64-v8a,@rules_android//:x86_64` and look for
   `bundle_unsigned.aab` in the same directory.

2. For the iOS Simulator on an Apple silicon Mac with Xcode, build the app and unpack its IPA.
   Boot a simulator before running the install and launch commands.

   ```sh
   bazel build //examples/petri/mobile/ios:app --ios_multi_cpus=sim_arm64
   petri_sim_dir=$(mktemp -d)
   unzip -q bazel-bin/examples/petri/mobile/ios/app.ipa -d "$petri_sim_dir"
   xcrun simctl install booted "$petri_sim_dir/Payload/Petri.app"
   xcrun simctl launch booted org.example.rulesgodot.petri
   ```

   The native iOS rule requires a provisioning profile for a physical device.

3. Open Petri and tap the dish to see the culture grow.

## How the parts connect

| Part | Where | Role |
| --- | --- | --- |
| Module | [`examples/engines/simulation/modules/reaction_diffusion/`](../engines/simulation/modules/reaction_diffusion) | Godot's usual module layout: `config.py`, `SCsub`, `register_types` and the `GrayScottField` class |
| Engine | [`examples/engines/simulation/BUILD.bazel`](../engines/simulation/BUILD.bazel) | Separate `godot_engine` targets for the editor and release runtime compile the same C++ module. |
| Project and pack | [`BUILD.bazel`](BUILD.bazel) | The project requires `class:GrayScottField`. The pack includes the two HUD fonts through two `godot_import` targets. |
| Desktop product | [`BUILD.bazel`](BUILD.bazel) | `desktop_app` selects a native `macos_application` with `godot_apple_link`, or a `godot_linux_distribution`. |
| Mobile products | [Android](mobile/android/BUILD.bazel) and [iOS](mobile/ios/BUILD.bazel) | Native APK, App Bundle and Simulator app targets package the simulation runtime with the main PCK. |
| Dish | `main/dish/` | The only scripts that name the module's class: steps the field, maps taps into it, paints the texture |
| HUD | `main/hud/` | Chips, buttons and stats inside the display's safe area |
| Tests | `tests/` | GdUnit suites for the field, the dish, the layout and the composed scene |

`GrayScottField` keeps the field on the CPU: the same seed and steps give the same
`checksum()` on every platform, the suites run without a GPU, and the dish works on
the Compatibility renderer. `get_image()` returns one RGBA8 `Image`, repainted on
each call with a fixed palette, so a script only updates an `ImageTexture`.
`get_value(x, y)` reads the second chemical of one cell.

## Working on Petri

- `bazel test --config=source-engine //examples/petri/...` from the repository root selects
  the GdUnit suites, the sidecar checks and the desktop build test. The tests use the
  source-built Simulation Engine.
- `main/petri.tscn` composes the dish, the scrims that keep the HUD legible over a
  full dish, and the HUD; `main/petri.gd` wires the HUD's requests to the dish.
- Change the module's code under `examples/engines/simulation/modules/reaction_diffusion/`.
  The editor and native products declare those files as build inputs.
  See the [simulation engine setup](../engines/simulation/README.md).
- Add a preset in `main/dish/dish.gd`; the HUD builds its chips from that list.
- For target placement, read the [project layout guide](../../docs/project-layout.md).
