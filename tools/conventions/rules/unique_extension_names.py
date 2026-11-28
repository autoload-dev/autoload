"""
unique-extension-names: no two add-on modules' extension libraries share a name, since on
iOS it names the library's framework and an application's frameworks share one directory.
"""

from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path

from tools.conventions.addon_modules import addon_module_paths
from tools.conventions.context import Call, Context
from tools.conventions.framework import Finding, RuleInfo

# The rule of an add-on's extension library, whose library_name, or else its name, names
# its framework on iOS.
LIBRARY = "godot_extension_library"


def library_name(call: Call) -> str | None:
    """The library name of the call, or None where it is no string literal."""
    if "library_name" in call.attrs:
        return call.literals.get("library_name")
    return call.literal_name


def in_modules(name: str, modules: list[Path]) -> bool:
    return any(Path(name).is_relative_to(module) for module in modules)


def extension_owners(
    calls: Iterable[Call], modules: list[Path]
) -> dict[str | None, list[Call]]:
    """The calls in the modules that declare each extension library, by name, in their order."""
    owners: dict[str | None, list[Call]] = defaultdict(list)
    for call in calls:
        if call.kind == LIBRARY and in_modules(call.location.path, modules):
            owners[library_name(call)].append(call)
    return owners


class UniqueExtensionNames:
    info = RuleInfo(
        "unique-extension-names",
        "No two add-on modules' extension libraries share a name",
    )

    def evaluate(self, context: Context) -> Iterable[Finding]:
        modules = addon_module_paths(context.workspace)
        owners = extension_owners(context.calls, modules)
        for call in owners.pop(None, []):
            yield Finding(
                call.location,
                f"cannot read the library name of this {LIBRARY}",
                "not_checked",
            )
        for extension, owning in sorted(owners.items()):
            first = owning[0].location.path
            for call in owning[1:]:
                yield Finding(
                    call.location,
                    f"extension library name {extension} is taken by {first}",
                )
