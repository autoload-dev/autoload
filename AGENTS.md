# Working in Autoload

This repository is the Autoload monorepo: tooling and support for the Godot ecosystem. Each
component lives in its own directory with its own Bazel module and releases:
`rules_godot/` holds the Bazel rules for Godot projects, extensions and application packaging,
and `addons/` the Godot add-on modules. The root module, which is never published, holds the
repository's own tooling in `tools/`: the named CI work, add-on scaffolding, setup checks,
formatting, linting and the conventions check. It also holds the consumers of the components,
which it reaches through `local_path_override`: the Godot applications of `examples/` and the
ruleset's consumer scenarios in `e2e/rules_godot/`. A component's builds never load files from
the root module; the components reach its linters, and the ruleset's tests its artifact test
rules (`tools/artifact_tests/`), only through a development dependency.

The tracked `rules_godot/` snapshot owns the Bazel rules, build driver and standalone
fixtures. Its `UPSTREAM_REVISION` records the source revision. Autoload consumers in
`examples/` and `e2e/` build against public `@autoload_rules_godot` labels from the repository root.
Use the [public ruleset guide](rules_godot/README.md) for its API and
[Autoload's internal reference](docs/internal/README.md) for repository maintenance.

Read linked sections when their stated condition applies; links are not a request to load
every referenced document. For examples, read [example guidance](examples/AGENTS.md).
For documentation and every README, read [documentation guidance](docs/AGENTS.md).
For ruleset regression work under `e2e/rules_godot/`, read [the test-area map](e2e/rules_godot/AGENTS.md).
For the add-on modules under `addons/`, read [add-on guidance](addons/AGENTS.md).

Use English for code, game/example UI, documentation, commits and pull requests.
Use the terms of the [glossary](docs/internal/glossary.md) in code, documentation and
conversation, and follow its naming rules when naming fields, attributes and targets.
Never print the complete environment, tokens or credentials; read only needed non-secret values.
Report conflicting instructions or scope changes before implementation. Record temporary
exceptions beside their owning rule, with the reason and removal condition; remove them when
that condition is met.

# Checks

For implementation and review, follow the short [verification policy](docs/internal/verification.md),
including TDD and evidence reuse. Commands below are entry points, not a checklist for every turn.
The Git hooks run `aspect pre-commit` and `aspect pre-push`; do not run them by hand before a
commit or push.
From the repository root:

```sh
./bootstrap.sh                            # once per clone: install bazel and aspect, the Git hooks and Android SDK packages
aspect doctor                             # check the setup and say what is missing
aspect check                              # every check and the fast tests, as the pre-push hook runs them (--all as CI)
aspect tests                              # the fast tests of the root module and the ruleset (--tier=all for every test)
aspect fix                                # format the changed files, regenerate BUILD declarations and what the checks compare
aspect ci linux                           # what CI's Linux job runs (macos for the macOS job's)
aspect format                             # format changed files (Python, Starlark, C/C++/ObjC, shell, Markdown) and lint Starlark (--scope=all for the whole tree)
bazel build --config=lint -- //...        # lint Python, in the root module (with @autoload_<module>//... for the add-ons) and in rules_godot/
bazel run //tools/lint:files              # lint the changed files without targets: GDScript, Markdown, shell, per-file conventions (-- --scope=all for every file)
aspect lint --fix                         # apply Ruff's fixes in the current module, an add-on module's in its directory
aspect generate                           # regenerate MODULE.bazel.lock, the add-on declarations and shared module files
bazel run //tools/gazelle:root             # regenerate the root module's Godot declarations
bash tools/setup/check_cutover.sh         # check the local ruleset graph and focused setup tests
aspect code-health                        # Code Health of the change since origin/main
aspect code-health --survey               # Code Health of the whole checkout, to find refactoring targets
AUTOLOAD_BAZEL_FLAGS=--config=buildbuddy aspect work <name>  # offload a large task to BuildBuddy
```

`aspect help` lists the tasks. Use `aspect exec --` before direct commands that need the
repository environment (the Android variables, Bazel's Python as `python3`). For the tools a
checkout needs and for missing prerequisites, read [toolchain
setup](docs/internal/verification-recipes.md#toolchains). For the host jobs and review readiness,
read [verification hosts](docs/internal/verification-platforms.md). BuildBuddy is a regular
option for builds and tests; choose between local and remote runs with [when remote
execution pays off](docs/internal/verification-recipes.md#when-remote-execution-pays-off).
For its configs, Bazel flags per task and a personal `user.bazelrc`, read [remote
execution](docs/internal/verification-recipes.md#remote-execution-with-buildbuddy).

<a id="worktrees"></a>

# Worktrees

Take worktrees from the Aspect CLI's pool, which keeps a warm Bazel server and output base
per worktree slot: `aspect worktree add <branch> --create=origin/main`, and `aspect worktree
release <branch>` when done. Claude Code's and Codex's worktrees do so through hooks; how is in
[agent setup](docs/internal/agent-setup.md#worktrees). Give every branch, each pull request of
a stack included, a worktree of its own and do not switch branches in one: each switch
invalidates the warm Bazel server's analysis caches and makes checks and pushes slow.

<a id="bazel-package-boundaries"></a>

# Design and review decisions

rules_godot and the add-on modules are released but early, with few users: breaking changes
are fine, so add no compatibility shims, aliases or migration layers.

When weighing design options, look at how mature Bazel rulesets solve the problem, especially
those of aspect-build, and read their code rather than guessing.

When adding or moving packages, targets or Godot tests, use the relevant
[layout section](docs/project-layout.md): [package boundaries](docs/project-layout.md#build-files-and-package-boundaries),
[target ownership](docs/project-layout.md#target-ownership-and-project-context) or
[test ownership](docs/project-layout.md#test-ownership). Choose boundaries for meaningful
responsibilities, dependencies, reuse or visibility; neither directory count nor coverage
counts are design goals. Naming/layout checks do not make those choices for you.

When a convention check reports a finding or incomplete coverage, consult the named rule in
[the catalogue](docs/internal/conventions.md). Fix findings in source. Reserve `# noqa`,
`# ty: ignore` and `# buildifier: disable=...` for intentional exceptions with a reason.
Computed macro names need a recorded decision in the owning rule, not an assumption that a
passing run checked them.

For convention-checker changes, read
[the rule framework](docs/internal/conventions.md#rule-framework). Rules own their metadata,
applicability, predicates, exceptions and adjacent regression tests; shared evidence tools and
the checker remain independent of individual rules. A rule is identified by its name, such as
`no-claude-md`, which states its claim in the glossary's terms; use it for selection,
diagnostics and references to the rule.

For public Bazel API changes, use the
[bazel-api-docs skill](.agents/skills/bazel-api-docs/SKILL.md).

# Issues, pull requests and CI changes

- GitHub Issues stay conceptual unless the user asks otherwise: the goal, the problem and its
  context, without attribute names, rule shapes or implementation steps.
- Several dependent pull requests of one feature form one `gh stack`; a green,
  self-contained lower layer may merge alone. Push each branch while it is checked out with a
  clean working tree, which the pre-push hook requires.
- Validate and debug CI changes in a temporary job that runs only what the change needs, and
  remove it afterwards; do not run the whole CI for every attempt.
- Claude Code only: before every pull request, follow-ups included, run `/simplify` and apply
  its cleanups, then `/code-health` and apply what it selects, then `/code-review` and fix its
  findings, running the relevant tests after each.

# Source and generation conventions

Formatters handle routine source layout. In Starlark, keep long calls and collections easy to
scan, aiming for about 90 columns without splitting labels or URLs. Put `doc` first among named
arguments. For Python/Starlark multiline docstrings and API `doc` strings, put triple quotes on
separate lines and align prose with the closing quotes; retain indentation for lists and fields.
Keep short docstrings on one line. Generated source templates and multiline data retain their
required layout.

For generated documents, keep `*.tpl` files beside their generator. Use Bazel template actions
or replace the same `{NAME}` placeholders in a build-time tool. Short optional/repeated blocks
may be produced in code; a placeholder alone on its line stands for such a block.

Use the [build driver protocol](rules_godot/docs/driver.md) when changing how actions invoke Godot.

# Code Health (CodeScene)

Aim for Code Health 10.0. When a hook fails on a declining file, refactor it rather than
accept the finding. Measure only with `aspect code-health`, not the CodeHealth MCP tools or
CodeScene plugin skills. The hooks' thresholds, the directive that accepts a finding, the
survey for refactoring targets and setup are in [Code Health](docs/internal/code-health.md).
