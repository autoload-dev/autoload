# Public API release check

The authored API rows in the canonical design SQLite database are the source
of `contract.json`. The exporter reads `design_rule`, `design_public_attr`,
`design_provider`, and `design_public_target` in a deterministic order.
Bazel's own common attributes are outside this authored snapshot.

```sh
python3 tests/api/export_contract.py /path/to/godot-bazel.sqlite --check
bazel test //tests/api:contract_test
python3 tests/api/check_mutations.py
```

Omit `--check` to regenerate the snapshot after an agreed design change.
The test compares the exported rule and macro names, explicit attribute names
and defaults, types, and provider fields with the actual entry points.
Stardoc supplies the rule types and defaults and the macro signatures.
The test checks the attribute declarations backing untyped macro parameters.
For the Android entry points it reads the Starlark definitions directly
because their upstream implementation library is private.

The configured-target check compares both directions for every expected return
role. It checks executable targets, test targets, default PCK files and their
inventory output groups, Linux archive groups, the Web tree, and native
platform providers. The support-label check queries the actual public rules in
the support packages, accounting for four known implementation targets used
by the Bzlmod and profile machinery.

Prepare the [stock](../../examples/stock/README.md),
[editor](../../docs/editor.md),
[Linux](../../examples/linux/README.md) and
[platform](../../examples/platforms/README.md) fixtures and configure
`JAVA_HOME`, `ANDROID_HOME` and `ANDROID_NDK_HOME` before running it.

```sh
python3 tests/api/check_analysis.py
```

The current snapshot covers 21 entry points, 91 attributes, 10 providers
and four support labels. The actual configured targets matched all return
roles and support labels. The mutation test changed `script_mode` from
`text` to `bytecode` and removed `GodotDesktopInfo.distribution` in separate
runs in a temporary workspace. The ordinary contract test rejected both.

The [foreign Bzlmod consumer](../../examples/consumer/README.md) verifies
`companions` and explicit `pack` in a shipped Linux archive. Its actual
runtime loaded the dependent extension. A different pack failed analysis.
