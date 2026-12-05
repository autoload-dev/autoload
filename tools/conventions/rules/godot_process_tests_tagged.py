"""
godot-process-tests-tagged: a test that starts a Godot process carries the godot_process
tag.

Identify tests that run Godot or build resources through an editor action.
Other tests may declare process use explicitly.
"""

from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor

from tools.conventions.context import Context, Target
from tools.conventions.framework import Finding, RuleInfo

# The tag that keeps a test out of the fast tests, `--config=fast`.
TAG = "godot_process"

# Rules that run Godot in the test itself or while building its inputs.
PROCESS_RULES = frozenset(
    {"godot_test", "godot_pack_test", "godot_import", "godot_export_pack"}
)
PROCESS_INPUTS = (
    "kind('^(" + "|".join(sorted(PROCESS_RULES)) + ") rule$', deps($tests))",
    # The editor attribute alone proves nothing: even data-only packs get its default.
    # Project and DLC content with scripts, scenes, resources or manifests can use it
    # when GDScript diagnostics are enabled. Query sees possible select() branches.
    # Keep only packs from rdeps(), which also returns the matching content nodes.
    (
        "(let packs = attr(gdscript_errors, '^(warn|error)$', "
        "kind('^godot_pack rule$', deps($tests))) in "
        "let content = deps(labels(project, $packs) + labels(deps, $packs)) in "
        "$packs intersect rdeps($packs, "
        "filter('[.](gd|tscn|tres)$', kind('file$', $content)) + "
        "kind('^godot_asset_set rule$', $content) + "
        "attr(remap, 'res://[^, ]+[.](gd|tscn|tres)[\"},]', $content)))"
    ),
)

# Analysis tests, rules_testing's and those tagged analysis_only that read what analysis
# reports of their dependencies, build none of them; manual and source-engine tests run only
# when named or selected (`--config=source-engine`), and loading the latter's graph would
# fetch engine sources.
EXEMPT = frozenset({"analysis_only", "manual", "source_engine", "starlark_analysis_test"})


class GodotProcessTests:
    info = RuleInfo(
        "godot-process-tests-tagged",
        "Tests that start a Godot process carry the godot_process tag",
    )

    def evaluate(self, context: Context) -> Iterable[Finding]:
        modules = context.workspace.loaded_modules
        # The ruleset and the root module load in workspaces of their own: query concurrently.
        with ThreadPoolExecutor() as pool:
            godot = list(
                pool.map(
                    lambda module: context.bazel.dependent_tests(
                        module, PROCESS_INPUTS, tuple(sorted(EXEMPT))
                    ),
                    modules,
                )
            )
        for module, tests in zip(modules, godot, strict=True):
            for target in context.bazel.rules(module):
                starts_godot = target.kind in PROCESS_RULES or target.label in tests
                message = target.is_test and self.problem(target, starts_godot)
                if message:
                    yield Finding(target.origin, f"{target.label} {message}")

    @staticmethod
    def problem(target: Target, starts_godot: bool) -> str | None:
        tags = frozenset(target.string_lists.get("tags", ()))
        if tags & EXEMPT:
            return None
        if "smoke" in tags and TAG in tags:
            return f"is a smoke test, which runs with the fast tests: remove {TAG}"
        if starts_godot and not tags & {"smoke", TAG}:
            return f"starts a Godot process: tag it {TAG}"
        return None
