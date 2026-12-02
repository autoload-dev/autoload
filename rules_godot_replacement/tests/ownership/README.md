# Editor source ownership smoke test

Run this script from a committed checkout on macOS ARM64 after preparing the
stock editor bundle:

```sh
tests/ownership/check.sh
```

Set `BAZEL` to a Bazel executable or a local wrapper if needed; further
arguments go to each `bazel run`. The test copies committed sources and
the local editor bundle into a disposable workspace. It does not change
this checkout's sources or copy a UID back into it. Logs and the staged
workspace are kept under the printed temporary directory for inspection.

It runs the stock editor as a game, edits one source in the retained view,
independently changes that source in the workspace, and proves copy-back
fails without writing the generated UID. After restoring the workspace
source, the same view copies back the edit and the genuine Godot-generated
UID; the UID's bytes must match the one in the view.
