# Native and Web product examples

All products use the same Bazel-built base PCK and GDExtension descriptor. The Web product also serves a separately qualified DLC PCK. The example packages keep platform inputs in ignored `inputs/` directories. Choose the documented local fixtures or equivalent upstream artifacts. The Android and iOS products build through the upstream platform rules.

## Web

Use the Godot 4.7.2 `web_dlink_nothreads_release.zip` Web export template, SHA-256 `555acaddcfde759a431f326a244cb7e20209ef534f7d221b3e2f10879821d8ee`, and the corresponding generated Godot C interface header. The independent platform study uses Emscripten 4.0.20 for this template family.

```sh
mkdir -p examples/platforms/web/inputs
unzip /path/to/web_dlink_nothreads_release.zip -d examples/platforms/web/inputs
emcc -O2 -sSIDE_MODULE=1 -I/path/to/headers examples/platforms/extension.c \
  -o examples/platforms/web/inputs/liblab.wasm
bazel build --platforms=//examples/platforms/web:wasm \
  //examples/platforms/web:game //examples/platforms/web:stock_shell
python3 examples/platforms/web/check.py bazel-bin/examples/platforms/web/game \
  --chromium "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
```

The independent study's built `liblab.wasm` can also supply the `wasm_side_module` binding. The product test uses that prebuilt byte stream. It serves the action's TreeArtifact over HTTP, and expects Chromium to report `{"dlc": true, "extension": true, "os": "Web"}`. The output contains `packs/winter.pck` at its own URL. The shell preloads that file, then the game explicitly mounts it.

The distribution creates `index.html`, the loader and matching WASM, a base PCK sharing the loader's basename, `godot-config.js`, and the declared side modules and downloads. An explicit shell supplies one HTML entry point and can read `globalThis.GODOT_CONFIG` before calling `new Engine(...)`. The adapter injects the configuration script and preserves relative paths of accompanying shell files under the HTML entry point. The stock template path fills the standard Godot placeholders. Threaded templates declare `web:threads`; the HTTP host supplies the browser isolation headers. The test server supports those headers with `--isolated`.

Building `//examples/platforms/web:missing_binding` with the same platform fails analysis and names the unbound descriptor.

### WebAssembly exception tags

The distribution reads tag imports from each side module. The main WASM
can import a tag from its loader or export one itself. The Godot engine
side module loads next, then extensions in BUILD order. A module may
consume tags already available at that point. A function export with the
same name cannot satisfy a tag import. The first definition of a symbol
remains visible to subsequent modules. [Emscripten dynamic loader](https://github.com/emscripten-core/emscripten/blob/4.0.20/src/lib/libdylink.js#L561-L594)

This check covers the presence,
namespace and external kind of tags. The WebAssembly runtime checks their
parameter types during instantiation.

A custom JavaScript loader may supply a tag that the main WASM does not
reference. Advertise the loader's actual import binding on the template
as `web:js-tag:<module>:<name>`. For example,
`web:js-tag:env:__cpp_exception` declares a JavaScript-provided C++ exception
tag. Providing the corresponding WebAssembly.Tag is the loader's responsibility.

The fixture uses the stock template inputs above. It links an extension
with a real wasm `throw` instruction and prepares a second copy of the
loader that binds the required tag. The first build below launches in the
browser with the extension and the DLC. The last build must fail at
`GodotWebDistribution` with `liblab.wasm` and `env.__cpp_exception`.

```sh
python3 examples/platforms/web/prepare_tag_probe.py /path/to/emsdk /path/to/headers
bazel build --platforms=//examples/platforms/web:wasm //examples/platforms/web:exception_game
python3 examples/platforms/web/check.py bazel-bin/examples/platforms/web/exception_game \
  --chromium "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
bazel build --platforms=//examples/platforms/web:wasm //examples/platforms/web:missing_exception_tag
```

## iOS Simulator

Stage these four arm64 archives under `examples/platforms/ios/inputs`:

| Path | Input |
| --- | --- |
| `simulator/libgodot.a` | Godot 4.7.2 iPhone Simulator release archive |
| `device/libgodot.a` | Godot 4.7.2 iPhone device release archive |
| `simulator/libMoltenVK.a` | iPhone Simulator MoltenVK archive matching the template |
| `device/libMoltenVK.a` | iPhone device MoltenVK archive matching the template |

Put the matching `gdextension_interface.gen.h` in the same `inputs` directory. The simulator test used the independently built Godot 4.7.2 simulator slice and the matching MoltenVK slice from the platform study. The simulator archive is arm64. When provisioning a universal archive, stage the arm64 slice with `xcrun lipo ... -thin arm64 -output ...`.

```sh
bazel build --ios_multi_cpus=sim_arm64 \
  //examples/platforms/ios:base //examples/platforms/ios:direct
SIMULATOR_UDID=replace-with-simulator-udid
xcrun simctl boot "$SIMULATOR_UDID"
xcrun simctl bootstatus "$SIMULATOR_UDID" -b
python3 examples/platforms/ios/check.py bazel-bin/examples/platforms/ios/base.ipa \
  --device "$SIMULATOR_UDID"
python3 examples/platforms/ios/check.py bazel-bin/examples/platforms/ios/direct.ipa \
  --device "$SIMULATOR_UDID" --package org.example.rulesgodot.platform.direct
```

The adapter registers the static extension on the Godot host's initialization callback and retains its entry point through a native link input. It keeps native extension `deps` visible to the `rules_apple` resource aspect. The comparison app uses the same native libraries and resources directly and registers its entry point in host code. The adapter delivers the validated PCK through its native dependency. The comparison app lists the PCK in `ios_application.resources`. The native host reads `Probe.bundle/marker.txt` at startup. The product test verifies the extension marker, checks the app-owned URL scheme in Info.plist, and compares `Probe.bundle/PrivacyInfo.xcprivacy` between the IPA and the installed app. The manifest comes through the extension's native resource dependency. The simulator and device archive selection uses the platform constraints assigned by `rules_apple`.

### Device arm64 link

```sh
for archive in libgodot.a libMoltenVK.a; do
  for slice in device simulator; do
    xcrun otool -arch arm64 -l "examples/platforms/ios/inputs/$slice/$archive" |
      awk '/cmd LC_BUILD_VERSION/{build=1} build && $1=="platform"{print $2; build=0}' |
      sort -u
  done
done
bazel build --ios_multi_cpus=arm64 --features=disable_legacy_signing \
  //examples/platforms/ios:device_link
binary=bazel-bin/examples/platforms/ios/device_link_lipobin
xcrun vtool -show-build "$binary"
xcrun lipo -archs "$binary"
xcrun nm -gU "$binary" | grep ' _lab_entry$'
```

The archive checks yielded platform `2` for both Device archives and platform `7` for their Simulator counterparts. The link-only target uses the same host and `godot_apple_link` runtime as `:base`. Xcode linked an unsigned arm64 Mach-O with `LC_BUILD_VERSION` platform `IOS`, SDK 27.2, minimum iOS 16.0 and the linked `_lab_entry` symbol. The native `ios_application` rule requires a provisioning profile to produce its Device IPA, including when legacy signing is disabled. The Device check covers linking and Mach-O metadata.

## Android APK, AAB, and installed splits

Set `ANDROID_HOME` and `ANDROID_NDK_HOME`. The example uses Android API 35 compile-only stubs for AndroidX references. The Android SDK currently selected by the native rules can be newer. The device/emulator must be running to test the installed product.

```sh
python3 examples/platforms/android/prepare.py --godot-aar /path/to/godot.aar \
  --gdextension-header /path/to/gdextension_interface.gen.h
bazel build --config=android \
  --android_platforms=@rules_android//:arm64-v8a,@rules_android//:x86_64 \
  --java_language_version=17 --tool_java_language_version=17 \
  --java_runtime_version=remotejdk_17 --tool_java_runtime_version=remotejdk_17 \
  --merge_android_manifest_permissions \
  //examples/platforms/android:apk //examples/platforms/android:play
python3 examples/platforms/android/check.py \
  bazel-bin/examples/platforms/android/play_unsigned.aab \
  --pack bazel-bin/examples/platforms/base.pck --android-home "$ANDROID_HOME" \
  --bundletool /path/to/bundletool.jar --java /path/to/jdk/bin/java --device emulator-5554
```

If the configuration has multiple content output directories, use the `base.pck` from the configuration used by the build. Its SHA-256 must match the installed asset. The preparation command accepts the stock Godot 4.7.2 AAR and pins the rest of the AAR/JAR closure by digest. Local copies of the independent study's pinned dependencies are also valid inputs.

`godot_android_runtime` stages the engine AAR and the matching JNI extension libraries for each native Android split. The Android SDK consumer owns the Java dependencies of the prebuilt Godot AAR, platform resources, manifest merging and packaging. The app supplies the AppAuth scheme. A native Android bridge contributes AppAuth and the Godot plugin declaration transitively.

To package a JNI library that the extension loads, add it to the shared
`godot_extension_binding`, for example
`companions = {":libsupport.so": "libsupport.so"}`. The label must produce
one shared library for the same ABI as the extension, and the destination
must be a plain `lib*.so` filename. The runtime stages it under
`jni/<abi>/` in the AAR. For other files, use the app's Android packaging
rules. For example, an `android_library` in the app's `deps` can contribute
its own `assets` and `assets_dir`.

The runtime's `pack` attribute selects the PCK that is checked against each
configured template and extension binding. A generated Android library stages
the verified PCK at `assets/assets.sparsepck` within the app module, where the
Godot 4.7.2 Android host opens it by default.

The product check validates the AAB, inspects the merged manifest, extracts both ARM64 and x86-64 APK sets, and checks their PCK and JNI libraries. It replaces only the probe app, installs the emulator's ABI split set with an ephemeral signing key, and requires a fresh Godot marker. The marker covers the loaded native extension and resolution of the AppAuth callback to the SDK's receiver.

## Verification scope

The local platform run used the independent Godot 4.7.2 fixtures, Chromium with software WebGL, the iOS 27.2 Simulator, and Android API 37 arm64. The x86-64 Android split contents were inspected. The Android check resolves the AppAuth receiver on the installed product. The iOS check verifies the URL declaration in the packaged Info.plist. Callback delivery, device signing, and physical device launch require their own verification.

The native descriptor exercises platform-specific selectors. The Android
arm64-v8a split and the iOS Simulator both use the single-precision
release selector. Each platform has a deliberately invalid generic
fallback, so a build using only its OS name fails before packaging.
Android's x86_64 split is checked during extraction. The runtime smoke
test installs the arm64-v8a splits.
