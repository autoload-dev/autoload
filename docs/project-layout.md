# Projects, add-ons and their tests

A Godot application owns its `project.godot`, the BUILD target that declares its
`godot_project` and the content that ships with it. Each module under `addons/<module>/`
provides one or more add-ons. Autoload keeps that module's examples under
`examples/addons/<module>/` and its integration tests under `e2e/addons/<module>/`.

## BUILD files and package boundaries

Give a directory its own BUILD package when it owns a distinct responsibility,
dependencies or visibility. Keep an application's config at its root and group its
scenes, scripts and exclusively used assets under `main/`. Put shared resources in
the package that provides them. Keep custom engine recipes, patches and modules under
`engines/`, separate from any one project.

## Target ownership and project context

Use `godot_content` for files with a common owner and `godot_import` for assets whose
tracked import settings produce runtime resources. Declare content dependencies on
the target that uses them. A project's pack contains the closure reachable from
`godot_project`. Give native product targets the pack and a compatible engine.
See the [public API](../rules_godot/docs/api.md) for composition examples.

## Package and target names

Name each package's primary target after that package where the short label makes
its purpose clear. Use role names such as `pack`, `edit` and `content` for the
other targets. Give distinct platform products names that match the artifact or
workflow the README teaches.

## Test ownership

Keep each application's behavior tests, fixtures and replays in its `tests/` package.
The package tests the shipped product by depending on it. Put an add-on's native
unit tests beside the implementation and its Godot integration suites in its
`e2e/addons/<module>/` project. Ruleset packaging and integration regressions belong
with the ruleset's tests or in `e2e/rules_godot/` when the test needs an Autoload
consumer. Let the test own the platform tags and dependencies that it needs.
