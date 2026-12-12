"""Intercept native objects in pinned SCons while retaining Godot's generators and link."""

import json
import os
import re
import shlex
import shutil
import subprocess
from functools import cache
from pathlib import Path

from SCons.Executor import Executor
from SCons.Subst import escape_list

_EXECUTE = Executor.__call__
_NATIVE = {".c", ".cc", ".cpp", ".cxx", ".m", ".mm", ".s", ".S"}


def _relative(node, root):
    return Path(node.get_abspath()).relative_to(root).as_posix()


def _compiler(executor, source):
    if source.suffix in (".s", ".S"):
        return "$ASCOM" if source.suffix == ".s" else "$ASPPCOM"
    target = executor.get_all_targets()[0]
    shared = target.get_builder().get_name(executor.get_build_env()) == "SharedObject"
    variable = "CXXCOM" if source.suffix in (".cc", ".cpp", ".cxx", ".mm") else "CCCOM"
    return ("$SH" if shared else "$") + variable


def _command(executor, root):
    env = executor.get_build_env()
    source = Path(str(executor.get_all_sources()[0]))
    command = _compiler(executor, source)
    (args,) = env.subst_list(command, executor=executor)
    # SCons's POSIX spawn joins escaped arguments for the shell. Preserve
    # quoted defines while making the command independent of this sandbox.
    args = escape_list(args, env.get("ESCAPE", str))
    return shlex.split(" ".join(map(str, args)).replace(str(root), "@STAGING@"))


@cache
def _macro_include(path):
    return re.search(rb"(?m)^\s*#\s*include\s+[A-Za-z_]", path.read_bytes()) is not None


def _scan(arguments, root):
    # SCons's C scanner sees literal includes. Let the compiler resolve
    # computed includes such as FreeType's FT_FREETYPE_H when present.
    command = [arg.replace("@STAGING@", str(root)) for arg in arguments]
    command.remove("-c")
    index = command.index("-o")
    command[index : index + 2] = ["-MM", "-MT", "object"]
    output = subprocess.check_output(command, text=True)
    names = shlex.split(output.replace("\\\n", " ").split(":", 1)[1])
    for name in names:
        path = Path(os.path.abspath(name))
        if path.is_relative_to(root):
            yield path.relative_to(root).as_posix()


def _dependencies(executor, root, arguments):
    paths = set()
    for node in executor.get_all_children():
        if not hasattr(node, "get_abspath"):
            continue
        path = Path(node.get_abspath())
        if path.suffix in (".o", ".a"):
            continue
        if path.is_relative_to(root) and path.is_file():
            paths.add(path.relative_to(root).as_posix())
    if any(_macro_include(root / path) for path in paths):
        paths.update(_scan(arguments, root))
    return sorted(paths)


def _object(executor, target, root):
    obj = _relative(target, root)
    output = Path(target.get_abspath())
    output.parent.mkdir(parents=True, exist_ok=True)
    if os.environ.get("RULES_GODOT_OBJECTS"):
        shutil.copyfile(Path(os.environ["RULES_GODOT_OBJECTS"]) / obj, output)
        return
    record = Path(os.environ["RULES_GODOT_RECORDS"]) / (obj + ".json")
    record.parent.mkdir(parents=True, exist_ok=True)
    arguments = _command(executor, root)
    data = {
        "arguments": arguments,
        "inputs": _dependencies(executor, root, arguments),
        "output": str(target),
    }
    record.write_text(json.dumps(data))
    output.touch()


def _native_object(targets, sources):
    return (
        len(targets) == 1
        and len(sources) == 1
        and Path(str(targets[0])).suffix == ".o"
        and Path(str(sources[0])).suffix in _NATIVE
    )


def _relocate(path, root):
    # Godot embeds the absolute custom module directory in generated includes.
    # A relative include survives staging the generated file in another action.
    text = path.read_text()
    prefix = os.path.relpath(root, path.parent)
    relocated = re.sub(
        r'(?m)^(\s*#\s*include\s*")' + re.escape(str(root)) + "/",
        lambda match: match[1] + prefix + "/",
        text,
    )
    if relocated != text:
        path.write_text(relocated)


def _placeholder(targets):
    for output in targets:
        path = Path(output.get_abspath())
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()


def _execute(executor, target, **kwargs):
    targets = executor.get_all_targets()
    root = Path(os.environ["RULES_GODOT_STAGING"])
    if _native_object(targets, executor.get_all_sources()):
        _object(executor, targets[0], root)
        return 0
    if "RULES_GODOT_RECORDS" not in os.environ:
        return _EXECUTE(executor, target, **kwargs)
    if str(target).endswith(".a") or str(target).startswith(
        ("bin/godot.", "bin/libgodot.")
    ):
        _placeholder(targets)
        return 0
    status = _EXECUTE(executor, target, **kwargs)
    for output in targets:
        if str(output).endswith((".gen.cpp", ".gen.h")):
            _relocate(Path(output.get_abspath()), root)
    return status


def install():
    Executor.__call__ = _execute
