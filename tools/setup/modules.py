"""
The checkout's Bazel modules and what their declaration files say, for the setup checks.

The root module ignores each consumer module nested in the checkout, so `.bazelignore`
names them; it ignores `addons/` as a whole, whose modules are found by their files.
Declarations are read with Python's ast, without evaluating Starlark.

Sections: Modules, Declarations, Bazelrc.
"""

import ast
import os
import shlex
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# ==== Modules =================================================================

# The add-on modules, each a directory below it; the root module holds their examples.
ADDONS = "addons"
# Where the root module keeps each add-on module's example application, examples/addons/<module>/
# (one project, or one per scenario), and its end-to-end tests, e2e/addons/<module>/.
EXAMPLES = Path("examples")
ADDON_EXAMPLES = EXAMPLES / "addons"
ADDON_E2E = Path("e2e/addons")
# The directory of a released module's registry test modules, bcr/<name>/
# (registry-test-module-in-bcr), which its .bazelignore lists.
BCR = "bcr"
# The add-on generator's self-test module (tools/addons/selftest.py), addons/selftest/ with
# examples/addons/selftest/ while it runs: never released, and none of the add-on modules.
SELFTEST = "selftest"
# The ruleset's directory: its module, and below .bcr/ its registry templates.
RULESET = Path("rules_godot")
# Remove the split checkout mapping once the replacement owns the released ruleset directory.
REPLACEMENT_RULESET = Path("rules_godot_replacement")
CHECKOUT_RULESETS = {
    "autoload_rules_godot": RULESET,
    "rules_godot": REPLACEMENT_RULESET,
}
# The root module's name; the released modules are named autoload_<directory>.
ROOT_MODULE = "autoload_dev"
RELEASED_PREFIX = "autoload_"


def module_directory(name: str) -> Path:
    """
    The directory of a module of the checkout, by its name, relative to the root: the root
    module, the ruleset, or an add-on module.
    """
    if name == ROOT_MODULE:
        return Path(".")
    if name in CHECKOUT_RULESETS:
        return CHECKOUT_RULESETS[name]
    return Path(ADDONS) / name.removeprefix(RELEASED_PREFIX)


def addon_modules(root: Path) -> tuple[str, ...]:
    """
    The add-on modules of `addons/`, each `addons/<name>` with a `MODULE.bazel`, by name,
    but the generator's self-test module.
    """
    return tuple(
        f"{ADDONS}/{path.parent.name}"
        for path in sorted((root / ADDONS).glob("*/MODULE.bazel"))
        if path.parent.name != SELFTEST
    )


def bazelignore_entries(text: str) -> tuple[str, ...]:
    """The directories a `.bazelignore` names, without its blank lines and comments."""
    lines = (line.strip() for line in text.splitlines())
    return tuple(line for line in lines if line and not line.startswith("#"))


def ignored_modules(root: Path, module: str = ".") -> tuple[str, ...]:
    """
    The modules nested in a module: each directory of its `.bazelignore` that holds a
    MODULE.bazel, with the modules nested in those, relative to the repository root.
    A directory with UPSTREAM_REVISION is a source snapshot. It retains its upstream lockfiles
    until the module joins the repository's normal generation and checks.
    """
    ignore = root / module / ".bazelignore"
    nested = (
        (Path(module) / name).as_posix()
        for name in bazelignore_entries(ignore.read_text() if ignore.is_file() else "")
    )
    return tuple(
        found
        for path in nested
        if (root / path / "MODULE.bazel").is_file()
        and not (root / path / "UPSTREAM_REVISION").is_file()
        for found in (path, *ignored_modules(root, path))
    )


def is_addon_module(module: str | Path) -> bool:
    """Whether a module directory is an add-on module, `addons/<module>`."""
    return Path(module).parent == Path(ADDONS)


def is_released(module: str | Path) -> bool:
    """Whether a module has release archives: the ruleset and every add-on module."""
    return Path(module) in CHECKOUT_RULESETS.values() or is_addon_module(module)


def released_modules(modules: Iterable[Path]) -> tuple[Path, ...]:
    """Those of the modules with release archives."""
    return tuple(module for module in modules if is_released(module))


def is_registry_test_module(module: str | Path) -> bool:
    """
    Whether a module is a registry test module, bcr/<name>/ of a released module
    (registry-test-module-in-bcr).
    """
    return Path(module).parent.name == BCR and is_released(Path(module).parent.parent)


def module_paths(root: Path) -> tuple[str, ...]:
    """
    The root module, every module its `.bazelignore` names, with the modules nested in those,
    and each add-on module of `addons/`: the root ignores `addons` as a whole.
    """
    return (".", *ignored_modules(root), *addon_modules(root))


def release_paths(root: Path) -> tuple[str, ...]:
    """The release roots present in this checkout, including the upstream snapshot."""
    rulesets = (path.as_posix() for path in CHECKOUT_RULESETS.values())
    return tuple(
        path
        for path in (*rulesets, *addon_modules(root))
        if (root / path / "MODULE.bazel").is_file()
    )


def registry_test_modules(root: Path) -> tuple[str, ...]:
    """
    The registry test modules covered by the checkout setup checks. The release archive
    tool uses release_paths to also run the upstream snapshot's own registry test module.
    """
    return tuple(
        found.parent.relative_to(root).as_posix()
        for module in module_paths(root)
        if is_released(module)
        for found in sorted((root / module / BCR).glob("*/MODULE.bazel"))
    )


# ==== Declarations ============================================================


@dataclass(frozen=True)
class Declaration:
    """
    One call of a MODULE.bazel, such as `bazel_dep` or an extension tag.

    `kind` is the called name; an extension tag is `<extension>.<tag>` and a repository
    rule is its rule name, whatever the local variable is called. `arguments` are its
    positional arguments, such as the label of an `include`.
    """

    kind: str
    keywords: dict[str, ast.expr]
    arguments: tuple[ast.expr, ...] = ()


def _imported(call: ast.expr, function: str) -> str | None:
    match call:
        case ast.Call(
            func=ast.Name(id=name), args=[_, ast.Constant(value=str(imported))]
        ) if name == function:
            return imported
    return None


def declarations(source: str) -> list[Declaration]:
    """Every call of one MODULE.bazel, including those in comprehensions, in source order."""
    tree = ast.parse(source)
    extensions: dict[str, str] = {}
    rules: dict[str, str] = {}
    for statement in tree.body:
        match statement:
            case ast.Assign(targets=[ast.Name(id=variable)], value=value):
                if (extension := _imported(value, "use_extension")) is not None:
                    extensions[variable] = extension
                elif (rule := _imported(value, "use_repo_rule")) is not None:
                    rules[variable] = rule
    calls = sorted(
        (node for node in ast.walk(tree) if isinstance(node, ast.Call)),
        key=lambda node: (node.lineno, node.col_offset),
    )
    found = []
    for call in calls:
        match call.func:
            case ast.Name(id=name):
                kind = rules.get(name, name)
            case ast.Attribute(value=ast.Name(id=proxy), attr=tag) if proxy in extensions:
                kind = f"{extensions[proxy]}.{tag}"
            case _:
                continue
        keywords = {
            keyword.arg: keyword.value
            for keyword in call.keywords
            if keyword.arg is not None
        }
        found.append(Declaration(kind, keywords, tuple(call.args)))
    return found


def literals(keywords: dict[str, ast.expr]) -> dict[str, Any]:
    """The keywords of a declaration whose values are literals; computed ones are left out."""
    values = {}
    for keyword, value in keywords.items():
        try:
            values[keyword] = ast.literal_eval(value)
        except ValueError:
            # A computed value, such as a comprehension's variable.
            continue
    return values


def declared_name(source: str) -> str | None:
    """The name that a MODULE.bazel's module() declares, if any."""
    for declaration in declarations(source):
        if declaration.kind == "module":
            return literals(declaration.keywords).get("name")
    return None


def ruleset_dependencies(module: Path, *, include_dev: bool = True) -> set[str]:
    """The checkout's ruleset module names directly declared by this consumer."""
    dependencies = set()
    for declaration in declarations((module / "MODULE.bazel").read_text()):
        if declaration.kind != "bazel_dep":
            continue
        attrs = literals(declaration.keywords)
        if not include_dev and attrs.get("dev_dependency"):
            continue
        name = attrs.get("name")
        if name in CHECKOUT_RULESETS:
            dependencies.add(name)
    return dependencies


def registry_rulesets(addon: Path, smoke: Path) -> set[str]:
    """The smoke's direct rulesets and the released add-on's regular dependencies."""
    return ruleset_dependencies(smoke) | ruleset_dependencies(addon, include_dev=False)


def label_path(root: Path, label: str) -> Path:
    """The file a label of the module at root names, such as //pkg:file or //pkg for //pkg:pkg."""
    package, _, name = label.removeprefix("//").partition(":")
    return root / package / (name or Path(package).name)


# ==== Bazelrc =================================================================


def bazelrc_import(words: list[str], workspace: Path) -> Path | None:
    """The file an `import` line of a `.bazelrc` names, with `%workspace%` as the module."""
    if words[:1] == ["import"] and len(words) == 2:
        return Path(words[1].replace("%workspace%", str(workspace)))
    return None


def bazelrc_options(root: Path, module: str) -> Iterator[tuple[str, str]]:
    """
    Each word of a module's `.bazelrc` and the files it imports, with its `file:line`.

    `import` lines are followed, with `%workspace%` as the module directory; `try-import`
    files are optional and untracked, such as `user.bazelrc`, so they are skipped.
    """
    workspace = root / module

    def read(path: Path) -> Iterator[tuple[str, str]]:
        location = Path(os.path.normpath(path.relative_to(root))).as_posix()
        for number, line in enumerate(path.read_text().splitlines(), 1):
            words = shlex.split(line, comments=True)
            if (imported := bazelrc_import(words, workspace)) is not None:
                yield from read(imported)
            elif words[:1] != ["try-import"]:
                yield from ((f"{location}:{number}", word) for word in words)

    yield from read(workspace / ".bazelrc")
