# Check the geometry loaded by a desktop product

Two independently declared scenes reference the same Godot mesh resource.
The pack contains one `res://models/shared.tres`. At startup, the runtime
checks that both scene instances share the loaded resource and counts the
vertices of each mesh.

Prepare the [stock macOS template](../stock/prepare.py), then run:

```sh
bazel test //examples/model:mesh_test --spawn_strategy=local --test_output=all
bazel test //examples/model:damaged_mesh_test --spawn_strategy=local --test_output=all
```

The positive test reports 24 vertices for each scene instance. The negative
fixture replaces the box with a valid empty `ArrayMesh` at the same resource
path. The pack still builds and the scene writes a fresh marker. The product
test fails with `left_vertices: expected 24, observed 0`.
