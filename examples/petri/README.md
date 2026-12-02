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

Run these commands from the repository root on macOS or Linux. For the local
cutover, put this line in the root's `user.bazelrc` and replace the path with
that of the independent `rules_godot` checkout.

```text
common --override_module=rules_godot=/absolute/path/to/rules_godot
```

The first command that uses an engine binary compiles it from Godot 4.7.2 sources.
Bazel reuses the result on subsequent builds.

1. `bazel run //examples/petri:edit -- --game` opens the dish from sources. Tap to drop a culture.
2. `bazel build //examples/petri:pack` writes `pack.pck` to `bazel-bin/examples/petri/`.
   The `inventory` output group lists the packed resources.
3. `bazel build //examples/petri:desktop_app` packages the source-built runtime. Find
   the macOS or Linux archive under `bazel-bin/examples/petri/`.
4. `bazel run //examples/petri:edit` opens the source-built editor. To keep an editing
   view, run `:edit -- --view /path/to/view`. After closing Godot, run
   `:edit -- --apply-edits /path/to/view` to copy changes back to the checkout.
5. `bazel test //examples/petri/tests:tests` runs the field, dish, layout and scene suites
   through the existing GdUnit adapter. `:test_edit` opens the GdUnit test context.

`:app`, `:run`, `:update`, `:test_edit` and `:test_update` use the embedded ruleset.
The mobile platform configurations continue to select the product through `:app`.

## How the parts connect

| Part | Where | Role |
| --- | --- | --- |
| Module | [`examples/engines/simulation/modules/reaction_diffusion/`](../engines/simulation/modules/reaction_diffusion) | Godot's usual module layout: `config.py`, `SCsub`, `register_types` and the `GrayScottField` class |
| Engine | [`examples/engines/simulation/BUILD.bazel`](../engines/simulation/BUILD.bazel) | Separate `godot_engine` targets for the editor and release runtime compile the same C++ module. |
| Project and pack | [`BUILD.bazel`](BUILD.bazel) | The project requires `class:GrayScottField`. The pack includes the two HUD fonts through an explicit `godot_import` target. |
| Desktop product | [`BUILD.bazel`](BUILD.bazel) | `desktop_app` selects a native `macos_application` with `godot_apple_link`, or a `godot_linux_distribution`. |
| Dish | `main/dish/` | The only scripts that name the module's class: steps the field, maps taps into it, paints the texture |
| HUD | `main/hud/` | Chips, buttons and stats inside the display's safe area |
| Tests | `tests/` | GdUnit suites for the field, the dish, the layout and the composed scene |

`GrayScottField` keeps the field on the CPU: the same seed and steps give the same
`checksum()` on every platform, the suites run without a GPU, and the dish works on
the Compatibility renderer. `get_image()` returns one RGBA8 `Image`, repainted on
each call with a fixed palette, so a script only updates an `ImageTexture`.
`get_value(x, y)` reads the second chemical of one cell.

## Working on Petri

- `bazel test --build_tests_only //examples/petri/...` from the repository root validates the scripts and runs the suites.
- `main/petri.tscn` composes the dish, the scrims that keep the HUD legible over a
  full dish, and the HUD; `main/petri.gd` wires the HUD's requests to the dish.
- Change the module's code under `examples/engines/simulation/modules/reaction_diffusion/`.
  The editor and desktop runtime declare those files as build inputs. The embedded
  ruleset still requires a repin when the build configuration or source list changes.
  See the [simulation engine setup](../engines/simulation/README.md).
- Add a preset in `main/dish/dish.gd`; the HUD builds its chips from that list.
- For target placement, read the [project layout guide](../../rules_godot/docs/public/project-layout.md).
