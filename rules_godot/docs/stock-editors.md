# Use an official editor from Bzlmod

A consumer can fetch the pinned Godot 4.7.2 editor on demand. In `MODULE.bazel`:

```starlark
stock = use_extension("@autoload_rules_godot//godot:stock.bzl", "stock")
stock.editors(name = "godot_stock", version = "4.7.2")
use_repo(stock, "godot_stock")
```

Pass `editor = "@godot_stock//:editor"` to an import, export, editor or test.
The configured platform selects the macOS universal, Linux x86_64 or Linux
arm64 archive. Bazel downloads the selected ZIP and verifies its digest.
The editor is separate from the game's runtime. Use `godot_prebuilt_engine`
for another pinned distribution or `godot_engine` for a custom engine.
