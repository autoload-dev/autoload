# simulation

Petri uses Godot 4.7.2 built with the `reaction_diffusion` module, which adds
`GrayScottField`. The module has Godot's usual `config.py`, `SCsub` and
`register_types` files. [Petri](../../petri/README.md) uses that class to step
its reaction-diffusion field.

Build the desktop editor and release runtime from the repository root on macOS
or Linux with [Bazelisk and a host C/C++ toolchain](../../README.md#getting-started):

```sh
bazel build //examples/engines/simulation:editor //examples/engines/simulation:runtime
```

The editor opens Petri and validates its GDScript. The runtime supplies the
engine for each native product. See the [engine targets](BUILD.bazel) and the
[Godot source pin](../../../engines.MODULE.bazel).
