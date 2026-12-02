# simulation

The engine `simulation`: Godot 4.7.2 from its release sources with the
`reaction_diffusion` module, whose `GrayScottField` class steps a Gray-Scott
reaction-diffusion field. [Petri](../../petri/README.md) runs on it. The native
products use the `:runtime` target in [`BUILD.bazel`](BUILD.bazel). The `:editor`
and `:runtime` targets build the module from the pinned release sources in
[`MODULE.bazel`](../../../MODULE.bazel).

The embedded ruleset still provides Petri's legacy app, packaged run, metadata
sync and GdUnit suites through the `simulation` engine extension in `MODULE.bazel`.

| Part | Where | Role |
| --- | --- | --- |
| Module | [`modules/reaction_diffusion/`](modules/reaction_diffusion) | Godot's usual module layout: `config.py`, `SCsub`, `register_types` and the class |
| Embedded engine | `godot_engines.engine(name = "simulation")` and its `build` tag in [`MODULE.bazel`](../../../MODULE.bazel) | Every slot built from the release sources, with `gdscript`, `text_server_fb`, `freetype`, `zip` and the module, Compatibility renderer only |
| Lock file | [`simulation.lock.json`](simulation.lock.json) | The build graph of every recipe; on a Mac, `bazel run @simulation//:pin --config=buildbuddy` rewrites them, configuring the Linux recipes on BuildBuddy's executors and the others on the Mac |

A change to the module other than to its C++ code, such as to `SCsub`, `config.py` or its
documentation, or an added or removed file, needs those repins; until then the engine's
recipes fail with the command.
