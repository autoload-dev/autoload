# Versioned texture import settings

The two variants import the same SVG through the stock Godot texture
importer. The versioned sidecar enters through a content dependency mapped
to the source's logical .import path. The import action carries its UID and
settings into the generated sidecar. The pack gives only the processed
sidecar the runtime path. An independently supplied sidecar for that path
still conflicts.

~~~sh
bazel test //examples/editor/sidecar:full_test //examples/editor/sidecar:reduced_test
bazel build //examples/editor/sidecar:sidecar_conflict
~~~

The native macOS applications resolve the same UID and report widths of
eight and four pixels. The negative build reports the processed import and
independent content target as conflicting owners. Editing the size limit
in full.import from zero to four and rerunning full_test also reruns the
import and causes the product to report four pixels to the eight-pixel gate.
