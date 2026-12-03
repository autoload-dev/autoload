"""
unique-extension-names: add-on modules' GDExtensions have distinct entry symbols.
Apple's static linkage registers every bound extension by its entry symbol.
"""

import ast
from collections.abc import Iterable
from pathlib import Path

from tools.conventions.context import BUILD_FILES, Context, Location, Workspace
from tools.conventions.framework import Finding, RuleInfo
from tools.setup.modules import is_addon_module


def entry_symbols(tree: ast.Module) -> Iterable[tuple[int, str | None]]:
    """Read direct GDExtension declarations using literal symbols or local constants."""
    constants: dict[str, str | None] = {}
    for statement in tree.body:
        match statement:
            case ast.Assign(targets=[ast.Name(id=name)], value=value):
                constants[name] = (
                    value.value
                    if isinstance(value, ast.Constant) and isinstance(value.value, str)
                    else None
                )
            case ast.Expr(value=ast.Call(func=ast.Name(id="godot_gdextension")) as call):
                value = next(
                    (item.value for item in call.keywords if item.arg == "entry_symbol"),
                    None,
                )
                match value:
                    case ast.Constant(value=str(symbol)):
                        yield call.lineno, symbol
                    case ast.Name(id=name):
                        yield call.lineno, constants.get(name)
                    case _:
                        yield call.lineno, None


def declared_entry_symbols(workspace: Workspace) -> Iterable[tuple[Location, str | None]]:
    """Locate the entry symbols declared in BUILD files owned by add-on modules."""
    for build in workspace.files:
        if Path(build).name not in BUILD_FILES:
            continue
        if not is_addon_module(workspace.owner(build)):
            continue
        for line, symbol in entry_symbols(workspace.syntax(build)):
            yield Location(build, line), symbol


class UniqueExtensionNames:
    info = RuleInfo(
        "unique-extension-names",
        "Add-on modules' GDExtensions have distinct entry symbols",
    )

    def evaluate(self, context: Context) -> Iterable[Finding]:
        owners: dict[str, str] = {}
        for location, symbol in declared_entry_symbols(context.workspace):
            if symbol is None:
                yield Finding(
                    location,
                    "cannot read the entry_symbol of this godot_gdextension",
                    "not_checked",
                )
            elif symbol in owners:
                yield Finding(
                    location,
                    f"extension entry symbol {symbol} is taken by {owners[symbol]}",
                )
            else:
                owners[symbol] = location.path
