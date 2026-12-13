"""Replay one recorded compile, archive or link in a private engine tree."""

import json
import os
import subprocess
import tempfile
from pathlib import Path

import engine_linux


def _tree_path(root, name, role):
    relative = Path(name)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError(f"{role} outside the engine tree: {name}")
    return root / relative


def _mount(root, inputs):
    execroot = Path.cwd()
    parents = set()
    for relative, actual in inputs.items():
        path = _tree_path(root, relative, "input")
        parent = path.parent
        if parent not in parents:
            parent.mkdir(parents=True, exist_ok=True)
            parents.add(parent)
        path.symlink_to(execroot / actual)


def _output(cwd, name):
    path = _tree_path(cwd, name, "output")
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _compile_paths(args, root, cwd, linux):
    # Source names feed __FILE__. Prefix maps instead match the compiler's
    # absolute working directory, including Godot's debug_paths_relative map.
    prefix = os.path.relpath(root, cwd)
    maps = ("-ffile-prefix-map=", "-fdebug-prefix-map=")
    args = [
        arg.replace("@STAGING@", str(root) if arg.startswith(maps) else prefix)
        for arg in args
    ]
    if linux and any(arg.startswith("-g") for arg in args):
        # Keep the private compile sandbox out of DW_AT_comp_dir.
        mapped = tuple(f"{flag}{cwd}=" for flag in maps)
        if not any(arg.startswith(mapped) for arg in args):
            args.insert(1, f"-fdebug-prefix-map={cwd}=.")
    return args


def compile_object(request):
    """Run one recorded compile with the action's own execroot and toolchain."""
    output = Path(request["object"]).absolute()
    args = request["arguments"].copy()
    output_index = args.index("-o") + 1
    if args[output_index] != request["output"]:
        raise ValueError("unexpected SCons object output")
    args[output_index] = str(output)
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as temp:
        if request["linux_toolchain"]:
            args[0] = engine_linux.replay_compiler(request, Path(temp))
        root = Path(temp) / "tree"
        # A self-contained module can have no inputs under the working directory.
        cwd = _tree_path(root, request["directory"], "working directory")
        cwd.mkdir(parents=True)
        _mount(root, request["inputs"])
        args = _compile_paths(args, root, cwd, request["linux_toolchain"])
        subprocess.run(args, cwd=cwd, check=True)


def archive(request):
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as temp:
        root = Path(temp)
        _mount(root, request["inputs"])
        cwd = root / request["directory"]
        output = _output(cwd, request["output"])
        for command in request["commands"]:
            args = [arg.replace("@STAGING@", temp) for arg in command]
            subprocess.run(
                args, cwd=cwd, check=True, env=dict(os.environ, ZERO_AR_DATE="1")
            )
        output.replace(request["artifact"])


def link(request):
    outputs = request["artifacts"]
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as temp:
        cwd = Path(temp)
        _mount(cwd, request["inputs"])
        executable = _output(cwd, request["output"])
        args = [arg.replace("@STAGING@", temp) for arg in request["arguments"]]
        if request["linux_toolchain"]:
            args[0] = engine_linux.replay_linker(request, cwd)
        subprocess.run(args, cwd=cwd, check=True)
        if "engine_archive" in outputs:
            from macos_link import write_closure

            write_closure(
                request["closure"], outputs, cwd, dict(os.environ, ZERO_AR_DATE="1")
            )
        executable.replace(outputs["executable"])
    Path(request["version_file"]).write_text(
        json.dumps({"schema": 1, "version": request["version"]}) + "\n"
    )
