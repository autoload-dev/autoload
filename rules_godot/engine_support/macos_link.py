"""Capture the native inputs of a Godot macOS executable for relinking."""

import os
import re
import subprocess
from pathlib import Path


def _link_flags(env):
    flags = iter(map(str, env.subst_list("$LINKFLAGS")[0]))
    for flag in flags:
        if flag in ("-arch", "-isysroot", "-target"):
            next(flags)
        elif flag.startswith("-mmacosx-version-min="):
            continue
        elif flag.startswith("-L"):
            raise ValueError(
                f"external SDK libraries must come from the native Apple link inputs: {flag}"
            )
        else:
            yield flag


def _inputs(source, env):
    native = [str(item.get_abspath()) for item in source]
    system = []
    for library in env.Flatten(env.get("LIBS", [])):
        if hasattr(library, "get_abspath"):
            native.append(str(library.get_abspath()))
        elif re.fullmatch(r"[a-zA-Z0-9._+-]+", str(library)):
            system.append("-l" + str(library))
        else:
            raise ValueError(f"undeclared Godot link library: {library}")
    system.extend(_link_flags(env))
    return {"native": native, "system": system}


def _record(source, env):
    closure = _inputs(source, env)
    closure["native"] = [os.path.relpath(item) for item in closure["native"]]
    return closure


def write_closure(closure, outputs, cwd, env):
    response = Path(outputs["engine_link_args"])
    # apple_support expands one argument per response-file line.
    response.write_text("\n".join(closure["system"]) + "\n")
    archive = Path(outputs["engine_archive"]).absolute()
    subprocess.run(
        ["xcrun", "libtool", "-static", "-o", archive, *closure["native"]],
        cwd=cwd,
        check=True,
        env=env,
    )
    exports = subprocess.check_output(
        ["xcrun", "nm", "-gU", archive], text=True, cwd=cwd, env=env
    )
    if sum(line.endswith(" T _main") for line in exports.splitlines()) != 1:
        raise ValueError("the macOS closure must contain exactly one native main")


def _post_link(target, source, env):
    directory = Path(target[0].get_abspath()).parent
    outputs = {
        "engine_archive": directory / "rules-godot.a",
        "engine_link_args": directory / "rules-godot-link.rsp",
    }
    write_closure(_inputs(source, env), outputs, Path.cwd(), env["ENV"])


def register(prog, env):
    if "RULES_GODOT_STAGING" in os.environ:
        prog[0].attributes.rules_godot_closure = _record
    else:
        env.AddPostAction(prog, env.Run(_post_link))
