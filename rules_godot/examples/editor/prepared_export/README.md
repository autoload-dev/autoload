# Export a prepared import without its authoring plugin

This pipeline multiplies source value seven by a project setting from the
import-only configuration and by a second value from a native import-only
GDExtension. The import action produces a pinned UID and stores the result
as an ordinary Godot Resource. The export only activates an independent
export hook.

~~~sh
bazel test //examples/editor/prepared_export:prepared_test
bazel test //examples/editor/prepared_export:missing_test
~~~

The first native macOS product loads the prepared resource by its UID and
reports 42. The hook loads the same prepared resource using its res:// path
and writes an independent marker, also 42. The native import library is
absent from the release. The second test removes the import from the BUILD
graph and fails the runtime gate for the missing value. The fixture keeps
the scene in text format so that separate Apple build configurations agree
on the exported PCK digest.

The export stages declared prepared imports for the Editor and its hooks.
The raw import sources cannot trigger a second import during export.
The produced pack retains the prepared payloads and merged UID index.
A collision with different bytes from the exporter is an error. Preset
filtering still governs ordinary authoring content. Prepared imports are
explicit runtime dependencies of the project and are kept in the output.
