# Qualify a jointly mountable DLC set

This native macOS app makes an application-level promise that Alpha and Beta
can be mounted together. It verifies the byte digests and Base relationship
of the packaged downloads. Before either mount it checks the combined
runtime paths, UIDs, and global classes. The two engine indices are handled
separately because each ordinary DLC contains its own Base-extended index.
After loading both packs, the app installs a metadata-only overlay built
from the validated union. Godot then loads both UID-addressed scripts and
reports both global classes.

~~~sh
bazel test //examples/stock/coexistence:ordered_test \
  //examples/stock/coexistence:reverse_test \
  //examples/stock/coexistence:conflict_test
~~~

Both mount orders must succeed in the actual release engine. The third DLC
is individually compatible with the same Base but supplies different bytes
at Alpha's common path. It can be offered as a separate download. The
application rejects the Alpha-plus-conflict set with the logical resource
path and confirms that Alpha was never mounted.

The policy belongs to this application. A collection of downloads may also
represent mutually exclusive alternatives. The label of a single DLC's
Base relationship qualifies only that pair.
