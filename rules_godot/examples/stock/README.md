# Stock macOS product

Prepare the pinned Godot editor and export template with `prepare.py` as described in the [root README](../../README.md). The example uses an ordinary `macos_application` for the Bundle ID, pack resource and signing. The exported `@autoload_rules_godot//apple:packaging_main` target supplies the packaging link. `@autoload_rules_godot//apple:install_prebuilt_engine` is the native pre-signing hook and expects exactly one resource named `engine.payload`. The hook verifies that each slice is a macOS executable and that its architecture set matches the packaging link. It installs the payload using `CFBundleExecutable` and removes the consumed resource. The engine's existing Mach-O UUIDs are retained. For symbolication, use dSYMs with those same UUIDs.

```sh
bazel test //examples/stock:startup_test //examples/stock:dlc_test
bazel build --macos_cpus=arm64,x86_64 //examples/stock:universal
python3 examples/stock/check_macos.py bazel-bin/examples/stock/universal.zip \
  examples/stock/upstream/template --bundle-id org.example.rulesgodot.universal
```

The check unpacks the real signed ZIP, verifies the code signature and matches both engine UUIDs by architecture. It checks the registered Bundle ID in Launch Services, opens the extracted app and expects the Godot scene to write a fresh marker in an isolated user directory. The host-native examples use the pinned template's slice matching the selected host architecture.

The same universal product with `--macos_cpus=arm64` fails during the hook with a slice mismatch. The consumer workspace can build both public helper labels directly.

```sh
cd examples/consumer
bazel build @autoload_rules_godot//apple:packaging_main @autoload_rules_godot//apple:install_prebuilt_engine
```
