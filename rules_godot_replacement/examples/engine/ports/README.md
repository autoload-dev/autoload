# Source templates for Web, Android, and iOS

The targets in this package use the same pinned Godot 4.7.2 sources and
SCons 4.9.1 launcher as the desktop example. Each produces a
`*.version.json` in the `engine_version` output group. The Web, Android and
Apple host adapters also consume that metadata when validating a binding's
compatibility with the built engine.

## Web dlink

Activate Emscripten 4.0.20. The JavaScript loader, main WASM, Godot side WASM,
audio worklets and standard shell files are declared outputs.

```sh
. /path/to/emsdk/emsdk_env.sh
bazel build //examples/engine/ports:web_runtime \
  --platforms=//examples/engine/ports:web \
  --action_env=PATH --action_env=EM_CONFIG \
  --action_env=EMSDK_NODE --action_env=EMSDK_PYTHON \
  --spawn_strategy=local --output_groups=+engine_version
```

With a matching Godot `gdextension_interface.gen.h`, build the fixture's
separate C side module and run the Chromium check. The HTML shell and
resource packs are shared with the prebuilt template example.

```sh
mkdir -p examples/platforms/web/inputs
emcc -O2 -sSIDE_MODULE=1 -I/path/to/headers examples/platforms/extension.c \
  -o examples/platforms/web/inputs/liblab_source.wasm
bazel build //examples/platforms/web:source_game \
  --platforms=//examples/engine/ports:web \
  --action_env=PATH --action_env=EM_CONFIG \
  --action_env=EMSDK_NODE --action_env=EMSDK_PYTHON --spawn_strategy=local
python3 examples/platforms/web/check.py bazel-bin/examples/platforms/web/source_game \
  --chromium /path/to/chromium
```

## Android AAR

Use JDK 17, Android SDK 36 and Android NDK `29.0.14206865` for the pinned
sources. SCons builds the JNI libraries for the configured ABI. The Gradle
wrapper from the same source bundle then assembles just the requested
template AAR with Gradle 8.11.1. The native application still owns Android
dependencies, manifest merging, signing and packaging. For a build worker
without internet access, provision the pinned Gradle distribution and its
Maven dependencies in the configured Gradle cache.

```sh
bazel build //examples/engine/ports:android_runtime \
  --platforms=//examples/engine/ports:android_arm64 \
  --action_env=ANDROID_HOME --action_env=JAVA_HOME --action_env=GRADLE_USER_HOME \
  --spawn_strategy=local --output_groups=+engine_version
unzip -l bazel-bin/examples/engine/ports/android_runtime/godot.aar
```

## iOS Simulator archive

The source target uses the iOS Simulator constraint from `apple_support`.
The supplied Xcode selects the matching SDK. The engine archive is available
as a File and through the native C++ linking context. The app owns frameworks
and resources.

```sh
bazel build //examples/engine/ports:ios_runtime \
  --platforms=//examples/engine/ports:ios_simulator \
  --spawn_strategy=local --output_groups=+engine_version
bazel build //examples/platforms/ios:source_base --ios_multi_cpus=sim_arm64 --spawn_strategy=local
python3 examples/platforms/ios/check.py bazel-bin/examples/platforms/ios/source_base.ipa \
  --device <simulator-udid> --package org.example.rulesgodot.platform.source
```

The app uses the platform example's interface header, native resources and
SDK link dependencies. See [platform fixture preparation](../../platforms/README.md).

These SDKs come from the execution environment. Use the same versions on the
worker and identify them in its execution platform properties for shared
remote cache use. Set the static action environment to the same pinned
SDK identity on each invocation, for example
`--action_env=RULES_GODOT_SDK_ID="$WORKER_SDK_ID"`. The expected value is
`sha256:` followed by the lowercase digest of an immutable worker image
or SDK manifest.

## Observed products on 2026-12-02

- The Web source template and separately compiled C side module ran through
  the HTTP-hosted Chromium product test. The fresh marker was
  `{"dlc": true, "extension": true, "os": "Web"}`.
- The Android source AAR had Godot 4.7.2 version metadata, a manifest,
  `org/godotengine/godot/Godot.class`, and exactly the arm64-v8a JNI slice
  with `libgodot_android.so` and `libc++_shared.so`. The app split and emulator
  gate use the independent prebuilt Android fixture.
- The iOS Simulator source archive linked into `source_base.ipa`. The app
  launched on the iOS 27.2 Simulator and reported the static GDExtension,
  transitive bundle resource and app URL scheme in its fresh marker.
