"""
godot-process-tests-tagged: a test that starts a Godot process carries the godot_process
tag.

Identify tests that run Godot or build resources through an editor action. Legacy
Godot tests have their own tagging macro. Other tests may declare process use explicitly.
"""

from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor

from tools.conventions.context import Context, Target
from tools.conventions.framework import Finding, RuleInfo
from tools.conventions.operations import TEST_RULE

# The tag that keeps a test out of the fast tests, `--config=fast`.
TAG = "godot_process"

# Root rules that invoke Godot. A portable godot_pack only writes a PCK.
PROCESS_RULES = frozenset(
    {"godot_test", "godot_pack_test", "godot_import", "godot_export_pack"}
)
PROCESS_INPUTS = (
    "kind('^(" + "|".join(sorted(PROCESS_RULES)) + ") rule$', deps($tests))",
    # Existing legacy tests still reach these toolchain types. Select matching graph nodes
    # so query works even in modules with no apparent repository for the embedded ruleset.
    (
        "filter('(/godot:(editor|runtime)_toolchain_type|"
        "/godot/private/config:target_execution_toolchain_type)$', deps($tests))"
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
                if target.kind == TEST_RULE:
                    continue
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
