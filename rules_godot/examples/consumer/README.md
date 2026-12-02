# Use autoload_rules_godot from another module

This example resolves the repository with a relative Bzlmod override.
The art package generates a directory and an inventory of its contents.
Two contributions map the same palette to the same URI and depend on the
same generated model. The resulting pack records both palette owners.

Run from this directory using Bazel 9.3.3.

```sh
bazel build //game:base //game:inventory
python3 check.py bazel-bin/game/base.pck bazel-bin/game/base.inventory.json
```

Files from another package can be placed with `remap`. A generated tree
uses `godot_asset_set` with its two output groups exposed as separate labels.
The consumer can also query the pack file and the inventory independently.

```sh
bazel cquery //game:base --output=files
bazel cquery //game:inventory --output=files
bazel aquery 'mnemonic("GodotPack", //game:base)'
```

## Archive consumer with a GDExtension companion

On Linux x86-64, prepare the pinned 4.7.2 stock runtime and its matching
generated C API header. Run from this Bzlmod workspace:

```sh
native/prepare.sh /path/to/godot /path/to/directory-containing-gdextension_interface.gen.h
bazel test //native:startup_test --test_output=all
bazel test //native:wrong_pack_test
```

The public binding ships the companion library through `companions`. The
GDExtension needs that library through `$ORIGIN` and uses its result at
initialization. The test extracts the Linux distribution, verifies the
explicit `pack`, and starts Godot. Its fresh marker confirms the extension
loaded. The negative target passes a different pack and fails analysis.
