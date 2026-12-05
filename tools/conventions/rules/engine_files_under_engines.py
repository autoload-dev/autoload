"""
engine-files-under-engines: a consumer's engine modules, patches and lock files sit under
engines/<name>/.
"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from tools.conventions.context import (
    BUILD_FILES,
    Context,
    Location,
    Workspace,
    nearest,
)
from tools.conventions.framework import Finding, RuleInfo

PATCH_SUFFIXES = frozenset({".patch", ".diff"})
MODULE_FILES = frozenset({"config.py", "SCsub"})
ENGINES = "engines"
# An engine's lock file, as its godot_engines.engine names it: <engine>.lock.json.
LOCK_SUFFIX = ".lock.json"
ENGINE_INPUT_DIRS = frozenset({"modules", "patches"})


def is_module(files: Iterable[str]) -> bool:
    """
    Recognize an engine module placed anywhere: config.py beside SCsub or
    register_types.*. Under engines/<name>/modules/ the complete pair is required.
    """
    names = set(files)
    return "config.py" in names and (
        "SCsub" in names or any(name.startswith("register_types.") for name in names)
    )


def engine_directory(path: Path) -> Path | None:
    """The engines/<name>/ directory a file lies in, wherever engines/ is, or None."""
    for index, part in enumerate(path.parts[:-2]):
        if part == ENGINES:
            return Path(*path.parts[: index + 2])
    return None


def is_patch_file(path: Path) -> bool:
    """A file engines/<name>/patches/ may hold: a patch or its BUILD file."""
    return path.suffix in PATCH_SUFFIXES or path.name in BUILD_FILES


@dataclass(frozen=True)
class Entry:
    """One entry of an engine's modules/ or patches/ directory."""

    engine: Path
    key: tuple[str, ...]
    first: Path
    own_files: frozenset[str]

    @property
    def is_directory(self) -> bool:
        return len(self.first.parts) > len(self.key)

    @property
    def shown(self) -> str:
        suffix = "/" if self.is_directory else ""
        return f"{ENGINES}/{self.engine.name}/" + "/".join(self.key) + suffix


def module_problem(entry: Entry) -> str | None:
    if not entry.is_directory:
        return (
            "engines/<name>/modules/ holds only engine module directories; "
            f"unexpected entry: {entry.shown}"
        )
    if MODULE_FILES <= entry.own_files:
        return None
    return (
        "engine module directory must own config.py and SCsub: "
        f"{(entry.engine / Path(*entry.key)).as_posix()}"
    )


def patch_problem(entry: Entry) -> str | None:
    if not entry.is_directory and is_patch_file(entry.first):
        return None
    return (
        "engines/<name>/patches/ holds only .patch and .diff files and a BUILD file; "
        f"unexpected entry: {entry.shown}"
    )


def entry_problem(entry: Entry) -> str | None:
    """What is wrong with an entry in an engine input directory, or None."""
    if entry.key[0] == "modules":
        return module_problem(entry)
    return patch_problem(entry)


def entries_of(engine: Path, files: list[Path]) -> list[Entry]:
    """
    The entries in modules/ and patches/, given their files relative to the engine.
    """
    directories: dict[Path, set[str]] = defaultdict(set)
    grouped: dict[tuple[str, ...], list[Path]] = defaultdict(list)
    for relative in files:
        directories[relative.parent].add(relative.name)
        grouped[relative.parts[:2]].append(relative)
    return [
        Entry(engine, key, paths[0], frozenset(directories[Path(*key)]))
        for key, paths in sorted(grouped.items())
    ]


def misplaced_file(path: Path, projects: list[Path]) -> str | None:
    """Diagnose engine patches and lock files outside the reserved input directories."""
    engine = engine_directory(path)
    if engine is None and nearest(path, projects) is None:
        return None
    if path.suffix in PATCH_SUFFIXES:
        return "engine patch must live under engines/<name>/patches/"
    if path.name.endswith(LOCK_SUFFIX) and path.parent != engine:
        return "an engine's lock file must live directly under engines/<name>/"
    return None


def misplaced_modules(files: list[Path]) -> Iterable[Path]:
    """The engine module directories among files outside the reserved input directories."""
    directories: dict[Path, set[str]] = defaultdict(set)
    for path in files:
        directories[path.parent].add(path.name)
    return [
        directory for directory, names in sorted(directories.items()) if is_module(names)
    ]


def partition(workspace: Workspace) -> tuple[dict[Path, list[Path]], list[Path]]:
    """
    Split the consumer files into those in each engine's modules/ and patches/ directories,
    relative to the engine, and the rest.
    """
    engines: dict[Path, list[Path]] = defaultdict(list)
    outside: list[Path] = []
    for name in workspace.files:
        path = Path(name)
        if workspace.consumer_root(path) is None:
            continue
        engine = engine_directory(path)
        if engine is not None and path.parts[len(engine.parts)] in ENGINE_INPUT_DIRS:
            engines[engine].append(path.relative_to(engine))
        else:
            outside.append(path)
    return engines, outside


def finding(path: Path, message: str) -> Finding:
    return Finding(Location(path.as_posix(), 1), message)


class EngineLayout:
    info = RuleInfo(
        "engine-files-under-engines",
        "Engine modules, patches and lock files live under engines/<name>/",
    )

    def evaluate(self, context: Context) -> Iterable[Finding]:
        workspace = context.workspace
        engines, outside = partition(workspace)
        projects = sorted(
            config.parent
            for config in workspace.godot_configurations
            if workspace.consumer_root(config) is not None
        )
        yield from self.check_outside(sorted(outside), projects)
        for engine, files in sorted(engines.items()):
            for entry in entries_of(engine, sorted(files)):
                if (message := entry_problem(entry)) is not None:
                    yield finding(engine / entry.first, message)

    @staticmethod
    def check_outside(files: list[Path], projects: list[Path]) -> Iterable[Finding]:
        """Report engine inputs outside their prescribed locations."""
        for path in files:
            if (message := misplaced_file(path, projects)) is not None:
                yield finding(path, message)
        for directory in misplaced_modules(files):
            yield finding(
                directory / "config.py",
                "engine module must live under engines/<name>/modules/: "
                f"{directory.as_posix()}",
            )
