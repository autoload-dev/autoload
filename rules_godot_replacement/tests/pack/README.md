# Pack parser and inventory regressions

Run the focused checks from the repository root.

~~~sh
bazel test //tests/pack:pack_test
~~~

The tests cover declared TreeArtifact members, the real path shape used by
Bazel's sandbox and a producer symlink that attempts a second hop. Manifest
paths must be relative to the tree. Each declared member must have the
expected digest. Its runtime destination has a separate logical URI.

The schema-1 reader checks the profile, file records, owners, UID and global
class maps, and static references. A static edge from an ext_resource
declaration can carry both a path and an optional UID. A released UID can
resolve a moved path. If both addresses resolve and name different resources,
validation reports the conflict. The scanner records literal GDScript preloads
and project configuration edges. Runtime expressions, computed paths and
dependencies inside opaque native or binary resources require product tests.

A DLC validates references against the visible base and add-on namespace.
Its inventory identifies the base digest while listing the add-on's own
symbols. An imported or remapped base file also owns the logical URI
represented by its sidecar. When using an archived base inventory, the
release process supplies the archive corresponding to the distributed PCK.
