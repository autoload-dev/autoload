# Public API release check

`contract.json` records the reviewed public API. Change it in the same commit
as an intentional change to a rule, macro or provider. The original snapshot
came from the design study's SQLite database. To compare that historical
design with the current API, export it separately:

```sh
python3 tests/api/export_contract.py /path/to/godot-bazel.sqlite --output /tmp/godot-design-contract.json
diff -u /tmp/godot-design-contract.json tests/api/contract.json
```

Check the current contract with:

```sh
bazel test //tests/api:contract_test
```

The test compares the reviewed rule and macro names, explicit attribute names
and defaults, types, and provider fields with the actual entry points.
Stardoc supplies the types and defaults of rules and symbolic macros. The
test checks API and attribute annotations on extracted rules and macros,
provider fields, and the stock editor extension and its tag. Bazel's own
common attributes use Bazel's documentation. The test also checks which
engine attributes may use `select()`. It reads the Android definitions
directly because their upstream implementation library is private. It checks
local annotations and that the runtime macro inherits `aar_import` with the
managed `aar` and unused `data` attributes excluded.

The configured-target check compares both directions for every expected return
role. It checks executable targets, test targets, default PCK files and their
inventory output groups, Linux archive groups, the Web tree, and native
platform providers. It also checks the `godot_project` Rule class reported
by query and the caller-package `project.godot` supplied by its initializer.
The support-label check queries the actual public rules in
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

The original release check covered 21 entry points, 91 attributes, 10 providers
and four support labels. The actual configured targets matched all return
roles and support labels. The mutation test changed `script_mode` from
`text` to `bytecode` and removed `GodotDesktopInfo.distribution` in separate
runs in a temporary workspace. The ordinary contract test rejected both.

The [foreign Bzlmod consumer](../../examples/consumer/README.md) verifies
`companions` and explicit `pack` in a shipped Linux archive. Its actual
runtime loaded the dependent extension. A different pack failed analysis.
