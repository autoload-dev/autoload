# SQLite add-on

Link SQLite's C amalgamation into a Godot GDExtension and use parameterized SQL
from GDScript. The add-on builds its own SQLite library; it does not use a system
installation. Its small `SQLiteDatabase` class owns one in-memory connection:

```gdscript
var database = SQLiteDatabase.new()
database.open()
database.execute("CREATE TABLE messages (text TEXT)")
database.execute("INSERT INTO messages VALUES (?)", ["Hello from SQLite"])
var rows: Array = database.query("SELECT text FROM messages")
database.close()
```

## Getting started

1. From the repository root, open the desktop project with the pinned editor.

   ```sh
   bazel run //examples/addons/sqlite:edit
   ```

2. Press F6 from the demo scene, or F5 to run the project. The window displays **SQLite says: Hello from SQLite**.
3. Check that the production content packs with its declared descriptor.

   ```sh
   bazel test //examples/addons/sqlite/tests:pack_build_test
   ```

## Reuse the add-on

Add `@autoload_sqlite//sqlite:content` to the `godot_project` or `godot_content`
deps. The descriptor is mounted at `res://addons/sqlite/sqlite.gdextension`.
Select `:shared_binding` for macOS, Linux or Android, or `:ios_binding` for
a static iOS link. The browser build requires a WebAssembly side module and a
dynamic-linking Godot template.

`open()` creates a new in-memory database and returns a boolean. It rejects an
already open connection. `execute(sql, parameters)` returns a boolean;
`query(sql, parameters)` returns an array of dictionaries, keyed by column name.
Use `execute` for statements without result columns and `query` for statements
that return rows. A mismatched call fails. Both accept one SQL statement with
no trailing SQL comments and an optional array of bound values: null,
boolean, integer, float, string or `PackedByteArray`. Parameters bind values,
not SQL identifiers. A failed call sets `get_last_error()`; a failed query returns
an empty array. `close()` releases the connection, as does object destruction.
The class deliberately exposes no filesystem database or extension-loading API.

## Develop and package

The demo's `:pack` builds the production PCK. A native product adds a Godot
runtime and the binding for its target platform.

The extension's C++ code is in [`database.cc`](sqlite/database.cc). The
[module](MODULE.bazel) depends on the Bazel Central Registry's `sqlite3` module, whose
`cc_library` compiles the official [SQLite amalgamation](https://www.sqlite.org/amalgamation.html)
apart from the C++ binding. SQLite's extension loader stays compiled in but disabled, since
the add-on never enables it. GdUnit and the add-on's end-to-end suites are absent from
production packs.
