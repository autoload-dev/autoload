# Platform Paths

A small Godot application displays five storage locations supplied by operating-system APIs.
The reusable extension exposes the same typed API on macOS, Linux, iOS and Android:

```gdscript
var paths := PlatformPaths.new()
var result: PlatformPathResult = paths.resolve(PlatformPaths.DOCUMENTS)
if result.status == PlatformPathResult.OK:
    print(result.path)
else:
    print(result.message)
```

## Run the example

1. From the repository root, open the desktop project with the pinned editor.

   ```sh
   bazel run //examples/addons/platform_paths:edit
   ```

2. Press F6 from the demo scene, or F5 to run the project. The window displays five storage categories and the resolved path or an explanation.
3. Check that the production content packs with its declared descriptor.

   ```sh
   bazel test //examples/addons/platform_paths/tests:pack_build_test
   ```

Bazel runs use isolated runtime directories. Their paths can differ from those of an
installed application. A successful lookup describes a location; it does not guarantee
that the directory exists or is writable. Temporary and cache data is disposable, and
both categories may resolve to the same directory. The demo does not write sample files,
request broad storage access, use the network or save paths between launches.

## Reuse the add-on

Add `@autoload_platform_paths//platform_paths:content` to the project deps.
The editor and desktop runtime select `:shared_binding`. On Android, select
the same binding under the Android platform and add the native plugin created
by `platform_paths_android_plugin`, passing the application's Godot Java API.
An iOS product can link `:ios_binding` and its Foundation dependency.

On desktop, configure your own stable identity in `project.godot`:

```ini
[platform_paths]
application_id="org.example.myapp"
```

Use lowercase letters/digits separated by single dots or hyphens, starting with a letter.
This scopes macOS/Linux support and cache directories to your application rather than the
Godot editor executable. Invalid identity affects only those two lookups. Mobile uses the
running application's actual container/context.

`PlatformPathResult` is an immutable RefCounted snapshot with getter-only `category`,
`status`, `path`, `message` and `scope` properties. Keep it through normal Godot references.
Statuses are `OK`, `UNAVAILABLE`, `INTEGRATION_UNAVAILABLE` and `ERROR`; scopes are `NONE`,
`APPLICATION`, `USER_DOMAIN` and `TEMPORARY`. Failed results have an empty path and a reason.
New calls resolve current state without changing earlier results. Call on Godot's main
thread after engine initialization.

## Operating-system facilities and scope

| Category | macOS | iOS | Android | Linux |
|---|---|---|---|---|
| Temporary | NSTemporaryDirectory | NSTemporaryDirectory | Context.getCacheDir | Absolute TMPDIR or /tmp |
| Application Support | Foundation Application Support + project ID | Container Application Support | Context.getFilesDir | XDG_DATA_HOME or HOME/.local/share + project ID |
| Application Cache | Foundation Caches + project ID | Container Caches | Context.getCacheDir | XDG_CACHE_HOME or HOME/.cache + project ID |
| Documents | Foundation user-domain Documents | Container Documents | Context.getDir("documents", MODE_PRIVATE) | XDG_DOCUMENTS_DIR in user-dirs.dirs |
| Downloads | Foundation user-domain Downloads | Container Downloads | Context.getExternalFilesDir(DIRECTORY_DOWNLOADS) | XDG_DOWNLOAD_DIR in user-dirs.dirs |

Apple uses a shared Objective-C++ Foundation backend. Linux reads the process environment and
XDG configuration on every call, without a shell or helper executable; missing user-dir
configuration is unavailable, while malformed relevant configuration is an error. Absolute
XDG overrides take precedence; relative overrides use the documented HOME-based defaults.
A configured HOME value is preserved. Android uses a small internal Godot Android plugin,
called by the extension's C++ code. Godot registers it automatically from v2 metadata.
macOS/iOS call the operating system's APIs directly, without Godot iOS plugin hooks.

Documents and Downloads on mobile are application locations. Resolving them grants no
access to shared public folders. Desktop user-domain locations remain subject to operating
system sandbox restrictions. Android external Downloads can be unavailable independently
of the other categories.

## Mobile builds

Use the Android binding and plugin together. For iOS, pass the static binding
to `godot_apple_link` for the selected device or simulator template.
See `rules_godot/examples/platforms/README.md` in the
[Autoload source checkout](https://github.com/autoload-dev/autoload) for SDK setup.
