"""
Whether a pull request reaches the source-engine tests, for the Source engine workflow
(.github/workflows/source-engine.yml), which runs them on such a pull request by itself.

A change reaches the workflow when it touches the engine build code and driver, their
Bazel configuration, pinned sources, example engines, the patched-engine scenario or
the named source-engine work. The workflow also watches packages with a source_engine
test and their subpackages.
For examples it watches the whole example, including the project the test uses. Each
explicitly watched path must exist so the list follows a move.

    python3 -m tools.ci.source_engine_changes <base> <head>

prints the files that reach the tests and, in a GitHub Actions step, sets the step's output
`reaches` to `true` or `false`.
"""

import os
import subprocess
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path

from tools.setup.modules import RULESET

# A directory ends with a slash so it also selects changes below it.
_RULESET = RULESET.as_posix()
_DRIVER = f"{_RULESET}/tools/autoload_rules_godot_tools"
ENGINE_PATHS = (
    f"{_RULESET}/engine_support/",
    f"{_RULESET}/godot/defs.bzl",
    f"{_RULESET}/godot/providers.bzl",
    f"{_RULESET}/godot/private/content.bzl",
    f"{_RULESET}/godot/private/desktop.bzl",
    f"{_RULESET}/godot/private/editor.bzl",
    f"{_RULESET}/godot/private/engine.bzl",
    f"{_RULESET}/godot/private/engine_runtime.bzl",
    f"{_RULESET}/godot/private/engine_source.bzl",
    f"{_RULESET}/godot/private/features.bzl",
    f"{_RULESET}/godot/private/pack.bzl",
    f"{_RULESET}/apple/defs.bzl",
    f"{_RULESET}/toolchains/",
    f"{_RULESET}/tools/BUILD.bazel",
    f"{_RULESET}/tools/driver.py",
    f"{_DRIVER}/__init__.py",
    f"{_DRIVER}/binary_data.py",
    f"{_DRIVER}/bindings.py",
    f"{_DRIVER}/content_dependencies.py",
    f"{_DRIVER}/content_references.py",
    f"{_DRIVER}/content_validation.py",
    f"{_DRIVER}/desktop.py",
    f"{_DRIVER}/driver.py",
    f"{_DRIVER}/driver_guard.py",
    f"{_DRIVER}/editor.py",
    f"{_DRIVER}/editor_adapter.py",
    f"{_DRIVER}/editor_config.py",
    f"{_DRIVER}/editor_edits.py",
    f"{_DRIVER}/editor_env.py",
    f"{_DRIVER}/editor_export.py",
    f"{_DRIVER}/editor_import.py",
    f"{_DRIVER}/editor_process.py",
    f"{_DRIVER}/editor_state.py",
    f"{_DRIVER}/editor_view.py",
    f"{_DRIVER}/elf.py",
    f"{_DRIVER}/engine.py",
    f"{_DRIVER}/engine_artifacts.py",
    f"{_DRIVER}/engine_linux.py",
    f"{_DRIVER}/engine_source.py",
    f"{_DRIVER}/gdscript_validation.py",
    f"{_DRIVER}/godot_version.py",
    f"{_DRIVER}/linux_archive.py",
    f"{_DRIVER}/macho.py",
    f"{_DRIVER}/native_symbols.py",
    f"{_DRIVER}/pack.py",
    f"{_DRIVER}/pack_inputs.py",
    f"{_DRIVER}/pack_inventory.py",
    f"{_DRIVER}/pack_metadata.py",
    f"{_DRIVER}/pack_schema.py",
    f"{_DRIVER}/pack_script.py",
    f"{_DRIVER}/pack_symbols.py",
    f"{_DRIVER}/pck.py",
    f"{_DRIVER}/pe.py",
    f"{_DRIVER}/validate_gdscript.gd",
    f"{_DRIVER}/wasm.py",
    f"{_RULESET}/MODULE.bazel",
    ".bazelignore",
    ".bazelrc",
    ".bazelversion",
    "MODULE.bazel",
    "MODULE.bazel.lock",
    "addons.MODULE.bazel",
    "buildbuddy.bazelrc",
    "shared.bazelrc",
    "engines.MODULE.bazel",
    "examples/engines/",
    "e2e/rules_godot/patched_engine/",
    ".github/workflows/source-engine.yml",
    "tools/ci/source_engine_changes.py",
    "tools/ci/work.py",
)

# The tag of the tests that build an engine from source (shared.bazelrc).
_TAG = '"source_engine"'


def _git(root: Path, *arguments: str, codes: tuple[int, ...] = (0,)) -> list[str]:
    """The NUL-separated paths Git prints."""
    result = subprocess.run(
        ["git", *arguments], cwd=root, capture_output=True, text=True, check=False
    )
    if result.returncode not in codes:
        raise subprocess.CalledProcessError(
            result.returncode, result.args, result.stdout, result.stderr
        )
    return [path for path in result.stdout.split("\0") if path]


def _covers(path: str, file: str) -> bool:
    """Whether a watched path, a directory with its trailing slash or a file, covers a file."""
    return file.startswith(path) if path.endswith("/") else file == path


def _scope(package: str) -> str:
    """
    What a tagged package's tests read: the whole example for one of an example's packages,
    whose tests build its applications, else the package with its subpackages.
    """
    parts = package.split("/")
    return "/".join(parts[:2]) + "/" if parts[0] == "examples" else package


def watched(root: Path) -> list[str]:
    """The watched paths of the checkout at `root`: the engine paths and the tagged packages."""
    present = _git(root, "ls-files", "-z", "--", *ENGINE_PATHS)
    missing = [p for p in ENGINE_PATHS if not any(_covers(p, f) for f in present)]
    if missing:
        raise FileNotFoundError(
            f"watched paths that no longer exist: {', '.join(missing)}"
        )
    # Exit code 1: no BUILD file names the tag.
    tagged = _git(
        root, "grep", "-l", "-z", "-F", _TAG, "--", "*BUILD.bazel", codes=(0, 1)
    )
    return [*ENGINE_PATHS, *(_scope(path.removesuffix("BUILD.bazel")) for path in tagged)]


def reaching(changed: Iterable[str], paths: Sequence[str]) -> list[str]:
    """The changed files that a watched path covers."""
    return [file for file in changed if any(_covers(path, file) for path in paths)]


def main(argv: list[str]) -> int:
    base, head = argv
    root = Path.cwd()
    # Both sides of a move, so that moving a file out of a watched directory reaches the tests.
    changed = _git(root, "diff", "-z", "--name-only", "--no-renames", f"{base}...{head}")
    found = reaching(changed, watched(root))
    print("\n".join(found) if found else "No change reaches the source-engine tests.")
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a") as file:
            file.write(f"reaches={'true' if found else 'false'}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
