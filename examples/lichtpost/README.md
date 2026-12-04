# Lichtpost

A one-button courier runner across floating gardens. Bring the last light to
the greenhouse and collect light groups for a higher score.

Press **Space** or tap the playfield to jump; hold briefly to jump higher.
Avoid gaps and striped pipes. **Esc** or **Pause** pauses the run. After a fall
or delivery, retry the same route or choose **New route**.

Choose **Options** to mute sound or reduce motion. Reduced motion removes shake,
particle bursts and bouncing animation while keeping the same controls and route.

Run these commands from the repository root on macOS or Linux:

1. `bazel run //examples/lichtpost:edit -- --game` previews the game. Choose **Let's go** to play.
   The preview uses a temporary save directory, so options and best scores reset
   on the next launch. Run the packaged game in step 6 to keep them between runs.
2. Open a retained project view to edit in Godot. After closing Godot, apply the edits.

   ```sh
   bazel run //examples/lichtpost:edit -- --view /tmp/lichtpost-edit
   bazel run //examples/lichtpost:edit -- --apply-edits /tmp/lichtpost-edit
   ```

   Choose a new directory for the view. Bare `:edit` opens a temporary view
   and discards edits on exit. Writeback copies changes to declared workspace
   sources and new `.uid` files next to tracked scripts or shaders. Copy new
   scenes and scripts from the retained view and declare their inputs in Bazel.
   Use `bazel run //examples/lichtpost:test_edit` to inspect GdUnit and the
   suites. Keep test-only plugin settings out of the shared `project.godot`.
3. `bazel run //examples/lichtpost:edit -- --sidecars write` creates missing
   `.uid` and `.import` files. Declare them in the BUILD packages that own
   their sources. `bazel test //examples/lichtpost/tests:sidecars_test` checks the
   production project. Use `:test_edit -- --sidecars write` to update the suites.
4. `bazel test //examples/lichtpost/tests` runs the gameplay and input suites.
   Run the replay recorder with
   `bazel test //examples/lichtpost/tests:record --test_output=all`.
5. `bazel build //examples/lichtpost:pack` builds the production PCK with the
   textures and font imported by the pinned stock editor.
6. `bazel build //examples/lichtpost:desktop_app` packages the stock release
   runtime and the PCK. Find the macOS or Linux archive under `bazel-bin/examples/lichtpost/`.
   `bazel run //examples/lichtpost:desktop_app` opens the packaged game.
7. `bazel build //examples/lichtpost:slim_app` builds the same desktop app with a runtime
   cut to what the game uses. The `slim_runtime` target compiles Godot's release sources
   with the checked-in [`runtime.gdbuild`](runtime.gdbuild). Use Godot's
   Build Profile editor for intentional size reviews and commit the updated
   file. After a profile change, start the packaged game and play a route.
   On Linux, add `--output_groups=distribution,debug_symbols` to build both
   the release and the matching engine DWARF archive. Keep the two
   TAR.GZ files together for [symbolication](../../rules_godot/examples/linux/README.md#separate-debug-symbols).

The host workflow needs no mobile SDK. The macOS app is ad-hoc signed for local
use; distribution signing is a separate step. Game tests and their data live
alongside their execution targets in `tests/`. They are not dependencies
of the production project.

## Android

1. Set up the [Android prerequisites](../../rules_godot/examples/platforms/README.md).
2. Build the APK for a local arm64 device, or build the unsigned release AAB and its
   debug-symbol sidecar for arm64-v8a and x86_64.

   ```sh
   aspect exec -- bazel build //examples/lichtpost/mobile/android:apk --config=android \
     --android_platforms=@rules_android//:arm64-v8a
   aspect exec -- bazel build //examples/lichtpost/mobile/android:release --config=android \
     //examples/lichtpost/mobile/android:release_debug_symbols
   ```

3. Find `apk.apk` and `lichtpost_debug_symbols.zip` under
   `bazel-bin/examples/lichtpost/mobile/android/`. To locate the configured release
   AAB, run `aspect exec -- bazel cquery //examples/lichtpost/mobile/android:release --config=android --output=files`.
   The symbol ZIP is empty because Lichtpost uses the stripped stock Godot AAR
   and has no native extensions. The `android_release_test` in
   `//examples/lichtpost/tests` verifies the shipped PCK and the two ELF build IDs.

## iOS

1. Select Xcode and build the stock x86_64 Simulator release and its dSYM.

   ```sh
   bazel build //examples/lichtpost/mobile/ios:release \
     //examples/lichtpost/mobile/ios:release_dsyms
   bazel test //examples/lichtpost/tests:ios_release_test
   ```

   The test inspects the IPA and matches its executable to the dSYM by UUID.

2. To build for a Simulator on Apple silicon, select the arm64 slice. Bazel builds
   that Godot runtime from the pinned sources.

   ```sh
   bazel build //examples/lichtpost/mobile/ios:app --ios_multi_cpus=sim_arm64
   ```

3. To build for a device, put a provisioning profile for
   `org.example.rulesgodot.lichtpost` at
   `examples/lichtpost/mobile/ios/signing/lichtpost.mobileprovision` and make its
   matching signing identity available to Xcode. Select the local profile and
   the device slice.

   ```sh
   bazel build //examples/lichtpost/mobile/ios:app \
     --ios_multi_cpus=arm64 --define=ios_signing=local
   ```

   Find `app.ipa` under `bazel-bin/examples/lichtpost/mobile/ios/`.

Lichtpost plays in portrait on phones and opens a portrait window on desktop; a landscape window
shows more of the route ahead. Mobile uses the same playfield tap and hold controls; tap **Pause**
to pause. The buttons and score stay clear of notches and system bars.

`main/game.tscn` composes the screen flow and `main/run/run.tscn`, the reusable round.
Each scene component in `main/components/` and `main/ui/` has its own folder and script.
`main/levels/level_01/level_01.tres` supplies integer route data, patterns, palette
and background assets. To add a level, create another LevelDefinition resource
and assign it to the game scene; the round and controls are shared. Shared
palette materials, UI theme and font live in `main/shared/`.
Levels must finish within 7,200 ticks (120 seconds) to fit the replay input budget.

## Credits

Game code, geometry and UI use the repository [license](../../LICENSE).
[Atkinson Hyperlegible](https://fonts.google.com/specimen/Atkinson+Hyperlegible)
by Braille Institute is included under the [SIL Open Font License](main/shared/ui/OFL.txt).
The six sound cues are original synthesized tones, included with the game code.

The three parallax textures in `main/levels/level_01/` were generated with OpenAI's built-in
image generation on 2026-10-28; the tool does not identify the exact model.
They follow the project's original Lichtpost concept and were selected for
this game, with no third-party image inputs. Transparency came from generation;
the PNGs have no crop, resize or alpha post-processing. Tinting and mirrored
repetition happen in the game. They are distributed under the
repository license; AI-generated output carries no claim of exclusivity (see
[OpenAI's output terms](https://openai.com/policies/terms-of-use/#content)).
