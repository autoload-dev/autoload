# Dart scripts add-on

Write Godot scripts in [Dart](https://dart.dev). A `.dart` file attaches to a node as a
`.gd` file does; Godot calls its lifecycle callbacks and its methods, and the script reaches
its node, other objects and Godot singletons. The build compiles a project's scripts ahead of
time with the Dart SDK and embeds the Dart VM in the project's extension:

```dart
import 'package:godot/godot.dart';

class Spinner extends Node2D with Process {
  Spinner(super.handle);

  @override
  void process(double delta) => rotation += delta;
}

final script = Script(Spinner.new);
```

## Getting started

1. From the repository root, open the desktop project with the pinned editor.

   ```sh
   bazel run //examples/addons/dart:edit
   ```

2. Press F6 from the demo scene, or F5 to run the project. The Dart scene displays a greeting, a counter and a turning square. The first editor build also compiles the embedded Dart runtime.
3. Check that the production content packs with its declared descriptor.

   ```sh
   bazel test //examples/addons/dart/tests:pack_build_test
   ```

### Run on Android

Build the arm64 demo on an Apple Silicon Mac with the Android SDK and NDK r29 installed.
With an arm64 device or emulator connected, run these commands from the repository root.

```sh
export ANDROID_NDK_HOME="$ANDROID_HOME/ndk/29.0.14206865"
bazel build --config=android //examples/addons/dart:android_apk
adb install -r bazel-bin/examples/addons/dart/android_apk.apk
adb shell am start -n org.example.dart/dev.autoload.demo.DemoActivity
```

The greeting and counter should appear in the app. `adb logcat -s godot` shows
`DART_DEMO_OK` when the Dart greeting runs.

### Run in the iOS Simulator

Use Xcode on an Apple Silicon Mac with an arm64 iOS Simulator booted. The first
build compiles Godot's arm64 Simulator template if it is missing from the cache.

```sh
bazel build --config=simulator //examples/addons/dart:ios_simulator
unzip -o bazel-bin/examples/addons/dart/ios_simulator.ipa -d /tmp/autoload-dart-simulator
xcrun simctl install booted /tmp/autoload-dart-simulator/Payload/DartDemo.app
xcrun simctl launch booted org.example.dart
```

The app displays `Dart says: Hello, Godot`, a button and a turning square.

## Write scripts

A script file declares a class that extends the Godot class it attaches to and a top-level
`script`, a `Script` whose first argument is the class's constructor. `package:godot` provides views of `Node`, `CanvasItem`, `Node2D`, `Control`, `Label`,
`BaseButton`, `Button` and `SceneTree`, with `Input` and `DisplayServer` for singletons.
Every object answers Godot's names through `call`, `get` and `set`:

```dart
class Greeting extends Label with Ready {
  Greeting(super.handle);

  @override
  void ready() => text = greet('Godot');

  String greet(String name) => 'Dart says: Hello, $name';
}

final script = Script(
  Greeting.new,
  methods: {'greet': (Greeting greeting) => greeting.greet},
);
```

- **Callbacks.** Godot calls `_ready`, `_enter_tree`, `_exit_tree`, `_process`,
  `_physics_process` and `_input` only for a class that mixes in `Ready`, `EnterTree`,
  `ExitTree`, `Process`, `PhysicsProcess` or `InputHandler`, as it calls them only for a
  GDScript that defines them. `Process` and `PhysicsProcess` turn processing on.
- **Methods.** `methods` names what GDScript, scenes and signals may call, such as
  `greeting.call("greet", "Bazel")`. The map is explicit because AOT-compiled Dart has no
  reflection.
- **Values.** `null`, `bool`, `int`, `double`, `String`, `List`, `Map`, `Vector2`, `Color`
  and objects cross in both directions; a `StringName` or `NodePath` arrives as `String`.
  An object whose script is Dart arrives as that script's object, any other as a view of
  its most derived class with a view. A Dart function becomes a `Callable`, so `connect('pressed', () => ...)`
  connects a closure.
- **One object per instance.** Godot creates a script's Dart object when it instantiates
  the script, passing the constructor a `GodotHandle` that only `package:godot` issues and
  that serves one object, so Dart code cannot create a second object with its own state.
  Every way the Godot object reaches Dart, the constructor's own calls included, yields
  that object, and views of the same Godot object compare equal to it. When Godot frees
  the object or replaces its script, the Dart object stops working: its calls throw a
  `StateError`.
- **Output.** `print` writes to Godot's output; an uncaught exception is a Godot error
  with the Dart stack.

## Reuse the add-on

Declare a project's scripts with `godot_dart_extension` in the package of its
`project.godot`, and list the extension in the `deps` of the `godot_content` targets whose scenes
use the scripts. A script's resource path is its path below that package, so declare the
scripts' resources with the `prefix` of their directory:

```starlark
load("@autoload_dart//dart:defs.bzl", "godot_dart_extension")

godot_dart_extension(
    name = "dart",
    srcs = ["//examples/addons/dart/main:scripts"],
)
```

The macro generates the descriptor and an AOT snapshot. Pass `:dart_binding` to the
editor, Linux distribution or `godot_android_runtime`. On Android the runtime delivers
`libdart_scripts.so` in the same JNI directory as the extension. For arm64 iOS,
pass `:dart_ios_binding` to `godot_apple_link`; the snapshot is linked into the
app's executable. `deps` adds Dart
libraries imported by the scripts. Each project declares one Dart extension.

## How it works

Dart does not distribute its VM as a library. The [module](MODULE.bazel) fetches the
Dart SDK sources of the release that rules_dart compiles with, and
[`dart_sdk.BUILD.bazel`](third_party/dart_sdk.BUILD.bazel) builds the SDK's precompiled
runtime and its `dart_engine.h` embedding API with rules_cc, from the source lists of the
SDK's own GN build. Mobile uses Flutter's pinned Dart 3.14.0 front end and
platform-specific `gen_snapshot` with the Dart 3.14.1 runtime. The Android runtime uses
compressed pointers. The runtime
checks the snapshot version and VM features when the isolate starts. [`dart_sdk.patch`](third_party/dart_sdk.patch) drops an
unused BoringSSL include, so `dart:io` has no `SecureSocket`, and corrects the macOS
version the runtime reads on Darwin 25 and newer.

The extension's C++ code in [`native/`](dart/native) registers the script language, its
resource loader and saver, and script instances that forward Godot's calls to the Dart
objects; [`package:godot`](dart/godot/lib/godot.dart) holds the Dart side and the natives Dart
code calls Godot through.

## Limits

- Mobile targets use arm64 and compile on an Apple Silicon Mac. The iOS example targets
  the Simulator.
- The editor shows Dart scripts as placeholders, as it does any script that is not a tool
  script, and offers no completion, errors or debugging; the build compiles the scripts and
  reports their errors. A script change takes effect after the next build.
- Scripts declare no exported properties or signals for Godot to list.

## Develop and package

Run from the repository root:

```sh
bazel run //examples/addons/dart:edit
bazel build //examples/addons/dart:pack
```

The demo lives in `examples/addons/dart/` in the
[Autoload source checkout](https://github.com/autoload-dev/autoload).
