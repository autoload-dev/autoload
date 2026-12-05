# Firebase

Firebase Core, Analytics and Cloud Firestore for Godot applications built with Bazel, on
Android and iOS. The module provides project content, native bindings and SDK dependencies.

| Add-on | Label | GDScript API | Platforms |
| --- | --- | --- | --- |
| Firebase Core | `@autoload_firebase//core` | autoload `Firebase`, class `FirebaseCore` | Android, iOS; the editor and desktop do nothing |
| Analytics | `@autoload_firebase//analytics` | class `FirebaseAnalytics` | Android, iOS; the editor and desktop do nothing |
| Cloud Firestore | `@autoload_firebase//firestore` | classes `FirebaseFirestore`, `FirestoreTask` | Android, iOS; tasks fail in the editor and on desktop |

## Setup

In `MODULE.bazel`, declare the Firebase module and Maven dependencies. Use
the `archive_override` in the [matching release notes](https://github.com/autoload-dev/autoload/releases)
if that version is outside your registry.

```starlark
bazel_dep(name = "autoload_firebase", version = "0.1.0")
bazel_dep(name = "rules_jvm_external", version = "7.2")  # or later

maven = use_extension("@rules_jvm_external//:extensions.bzl", "maven")
maven.install(
    name = "maven",
    # The add-ons add their Android libraries to the application's Maven graph.
    known_contributing_modules = ["autoload_firebase", "protobuf"],
    lock_file = "//third_party/maven:maven_install.json",
    resolver = "gradle",
)
```

`BUILD.bazel`:

```starlark
load("@autoload_firebase//config:defs.bzl", "firebase_config")
load("@autoload_rules_godot//godot:defs.bzl", "godot_content")

firebase_config(
    name = "firebase_config",
    application_id = "com.example.game",
    google_services_json = "google-services.json",
    google_service_info_plist = "GoogleService-Info.plist",
)

godot_content(
    name = "main",
    srcs = ["main.gd"],
    deps = ["@autoload_firebase//analytics"],
)
```

Declare the Firebase autoload in `project.godot`.

```ini
[autoload]
Firebase="*res://addons/firebase_core/firebase.gd"
```

Pass `:shared_binding` from Core and each selected Firebase service to the editor
or Android runtime. The corresponding `firebase_<service>_android_plugin` macros
take the application's Godot Java API. The Android product adds the resulting
plugins and the platform resources from `:firebase_config`.

GDScript:

```gdscript
FirebaseAnalytics.log_event("level_start", {"level": 3})

# Firestore operations return a FirestoreTask; await its `completed` signal, then read
# `error` (empty on success) and `result`.
var task := FirebaseFirestore.set_document("players/alice", {"level": 3}, true)  # merge
await task.completed
task = FirebaseFirestore.get_document("players/alice")
await task.completed
print(task.result)  # {"level": 3, ...}, or null when the document does not exist
task = FirebaseFirestore.query("players", [["level", ">=", 2]], "level", true, 10)
await task.completed
for document in task.result:  # [{"id": ..., "path": ..., "data": {...}}, ...]
    print(document.id)
```

## Design

- Each add-on contributes a descriptor and content. Its shared binding selects
  an Android JNI backend or a desktop stub. The native Android product adds
  the corresponding Java plugins. The iOS backends use Objective-C++.
- Analytics and Firestore need Core (`deps`), whose autoload `Firebase` initializes the
  default app before game code runs.
- `FirebaseAnalytics.log_event` logs the same parameters on Android and iOS: string keys,
  and booleans (as 0 or 1), integers, floats and strings as values. Other values become their
  Godot string form; null values are left out, since Firebase has no null parameter.
- Firestore is asynchronous: every operation returns a `FirestoreTask` whose `completed`
  signal is deferred, so it fires after the caller awaits it, even for a task that failed at
  once (a malformed path, an unsupported platform). Firestore values map to Godot as maps to
  dictionaries, lists to arrays, timestamps to seconds since the epoch, references to paths,
  geo points to dictionaries with latitude and longitude, and blobs to byte arrays; the same
  mapping applies on Android and iOS. Written Godot values other than null, booleans,
  numbers, strings, arrays and dictionaries are stored in their Godot string form.
- Android dependencies come from Maven: the module's `maven.install(name = "maven")` merges
  into the root module's `@maven`, which pins the merged graph.
- iOS dependencies come from Firebase's binary distribution, `Firebase.zip`, as static
  XCFrameworks (`third_party/firebase_ios.BUILD.bazel`), not from SwiftPM, so an application
  needs no Swift package setup of its own.
- On iOS the Firebase SDK is one dynamic framework per product, as CocoaPods builds it with
  `use_frameworks! :linkage => :dynamic` (`third_party/ios/`): `FirebaseCore.framework` holds the core
  libraries (FirebaseCore, FirebaseCoreInternal, FirebaseInstallations, GoogleUtilities,
  FBLPromises, nanopb) and the application's one FIRApp; `FirebaseAnalytics.framework` holds
  the rest of Analytics and links `FirebaseCore`; `FirebaseFirestore.framework` holds
  Firestore with gRPC, BoringSSL and LevelDB, and its code compiles against the headers of
  FirebaseFirestoreInternal, which it holds too (`header_libraries`). Firebase publishes no
  dynamic frameworks, so `third_party/ios/` links them from the static XCFrameworks and copies their
  headers, modules and privacy bundles into them.
  Native iOS packaging still needs to embed the extensions and shared SDK
  frameworks. Linking a copy of the Firebase SDK into every extension would
  duplicate Objective-C classes and Firebase app state.
- `firebase_config` (`config/`) replaces the google-services Gradle plugin: it turns
  google-services.json into Android string resources for the client of the application ID
  and checks GoogleService-Info.plist against the bundle identifier. The application passes
  the generated resources to the platform packaging rule.
- The add-ons share one Firebase SDK and FIRApp, so they are one module with one version.
- C++ headers are included as `firebase/<add-on>/native/...` (`include_prefix`), so they
  never clash with headers of the application or of other modules.

## Development

```sh
bazel test //examples/addons/firebase/tests:pack_build_test
bazel run //examples/addons/firebase:edit
```

The desktop backends register the Firebase classes for editing and report the
services unavailable. The iOS native product still needs separately embedded
extension frameworks so each extension retains its library identity.

## Limits

- **Maven resolution for Android.** The gradle resolver of rules_jvm_external resolves for
  the JVM, so `MODULE.bazel` selects the Android modules of androidx.datastore and pins
  Guava's JRE flavor by hand.
