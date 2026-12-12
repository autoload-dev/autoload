"""Intercept native objects in pinned SCons and record the archive and program commands."""

import json
import os
import re
import shlex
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


def _command(executor, root, command):
    env = executor.get_build_env()
    (args,) = env.subst_list(command, executor=executor)
    # SCons's POSIX spawn joins escaped arguments for the shell. Preserve
    # quoted defines while making the command independent of this sandbox.
    args = escape_list(args, env.get("ESCAPE", str))
    return shlex.split(" ".join(map(str, args)).replace(str(root), "@STAGING@"))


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


@cache
def _input(path, root):
    # The same header is a child of many objects in one SCons run. SCons
    # schedules its producer before the consumer, so inspect it only once.
    file = Path(path)
    if file.suffix in (".o", ".a") or not file.is_relative_to(root):
        return None
    if not file.is_file():
        return None
    return file.relative_to(root).as_posix(), _macro_include(file)


def _dependencies(executor, root, arguments):
    inputs = set()
    for node in executor.get_all_children():
        if hasattr(node, "get_abspath"):
            entry = _input(node.get_abspath(), root)
            if entry:
                inputs.add(entry)
    paths = {path for path, _ in inputs}
    if any(macro for _, macro in inputs):
        paths.update(_scan(arguments, root))
    return sorted(paths)


def _object(executor, target, root):
    obj = _relative(target, root)
    output = Path(target.get_abspath())
    output.parent.mkdir(parents=True, exist_ok=True)
    record = Path(os.environ["RULES_GODOT_RECORDS"]) / (obj + ".json")
    record.parent.mkdir(parents=True, exist_ok=True)
    source = Path(str(executor.get_all_sources()[0]))
    arguments = _command(executor, root, _compiler(executor, source))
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


def _archive_commands(executor, root):
    env = executor.get_build_env()
    commands = [_command(executor, root, "$ARCOM")]
    if env.get("RANLIBCOM") and env.get("RANLIB"):
        commands.append(_command(executor, root, "$RANLIBCOM"))
    return commands


def _product(executor, root, kind):
    (target,) = executor.get_all_targets()
    sources = executor.get_all_sources()
    env = executor.get_build_env()
    record = {
        "output": str(target),
        "sources": [str(item) for item in sources],
    }
    directory = Path(os.environ["RULES_GODOT_RECORDS"]).parent
    if kind == "archive":
        record["commands"] = _archive_commands(executor, root)
        dest = directory / "archives" / (_relative(target, root) + ".json")
    else:
        record["arguments"] = _command(executor, root, "$LINKCOM")
        capture = getattr(target.attributes, "rules_godot_closure", None)
        if capture:
            record["closure"] = capture([target], sources, env)
        dest = directory / "program.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("x") as stream:
        json.dump(record, stream)
    output = Path(target.get_abspath())
    output.parent.mkdir(parents=True, exist_ok=True)
    output.touch()


def _execute(executor, target, **kwargs):
    targets = executor.get_all_targets()
    root = Path(os.environ["RULES_GODOT_STAGING"])
    if _native_object(targets, executor.get_all_sources()):
        _object(executor, targets[0], root)
        return 0
    if str(target).endswith(".a"):
        _product(executor, root, "archive")
        return 0
    if str(target).startswith("bin/godot."):
        _product(executor, root, "program")
        return 0
    status = _EXECUTE(executor, target, **kwargs)
    for output in targets:
        if str(output).endswith((".gen.cpp", ".gen.h")):
            _relocate(Path(output.get_abspath()), root)
    return status


def install():
    Executor.__call__ = _execute
