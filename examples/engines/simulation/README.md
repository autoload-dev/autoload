# simulation

Petri uses Godot 4.7.2 built with the `reaction_diffusion` module, which adds
`GrayScottField`. The module has Godot's usual `config.py`, `SCsub` and
`register_types` files. [Petri](../../petri/README.md) uses that class to step
its reaction-diffusion field.

The `:editor` and `:runtime` targets build the module and the pinned Godot
sources. The `:runtime` target supplies each native product.
[Engine BUILD declarations](BUILD.bazel) · [Godot source pin](../../../MODULE.bazel)
