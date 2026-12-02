# Lichtpost

A one-button courier runner across floating gardens. Bring the last light to
the greenhouse and collect light groups for a higher score.

Press **Space** or tap the playfield to jump; hold briefly to jump higher.
Avoid gaps and striped pipes. **Esc** or **Pause** pauses the run. After a fall
or delivery, retry the same route or choose **New route**.

Choose **Options** to mute sound or reduce motion. Options and your best score
are saved locally. Reduced motion removes shake, particle bursts and bouncing
animation while keeping the same controls and route.

Run these commands from the repository root on macOS or Linux:

1. `bazel run //examples/lichtpost:edit -- --game` opens the game. Choose **Let's go** to play.
2. `bazel run //examples/lichtpost:edit` opens the project in Godot for editing.
   Use `bazel run //examples/lichtpost:test_edit` for the test context with GdUnit and suites.
3. `bazel run //examples/lichtpost:edit -- --sidecars write` creates missing
   `.uid` and `.import` files. Declare them in the BUILD packages that own
   their sources. `bazel test //examples/lichtpost:sidecars_test` checks the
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

The host workflow needs no mobile SDK. The macOS app is ad-hoc signed for local
use; distribution signing is a separate step. Game tests and their data live
alongside their execution targets in `tests/`. They are not dependencies
of the production project.

For Android, use the [Android prerequisites](../../rules_godot/docs/public/platforms.md)
and build the native APK or AAB from the repository root:

```sh
aspect exec -- bazel build //examples/lichtpost/mobile/android:apk \
  --android_platforms=@rules_android//:arm64-v8a
aspect exec -- bazel build //examples/lichtpost/mobile/android:bundle \
  --android_platforms=@rules_android//:arm64-v8a,@rules_android//:x86_64
```

Find `apk.apk` and the unsigned `bundle_unsigned.aab` under
`bazel-bin/examples/lichtpost/mobile/android/`.

For the stock x86_64 iOS Simulator runtime, build the native app and its dSYM:

```sh
bazel build //examples/lichtpost/mobile/ios:stock_simulator \
  --ios_multi_cpus=x86_64 --apple_generate_dsym --output_groups=+dsyms
```

The embedded ruleset still supplies the arm64 Simulator path, device signing
and the existing release wrappers, including Android's unstripped symbols ZIP.
Build the arm64 Simulator app with
`bazel build //examples/lichtpost:app --config=simulator`.
[iOS device signing](../../rules_godot/docs/public/platforms.md#ios)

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
