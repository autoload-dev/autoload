"""Resolve declared Bazel C++ actions for Godot’s Linux SCons build."""

import shlex
from pathlib import Path

LINK_MARKER = "linux-executable-linked"
_LINK_LAUNCHER = "link_executable"

_LINUX_LINK_TOOL = """\
from SCons.Script import ARGUMENTS
from SCons.Tool.gnulink import exists, generate as generate_gnulink

def generate(env):
    generate_gnulink(env)
    env.Replace(LINK=ARGUMENTS["LINK"])
"""


def _absolute_flag(flag, prefixes, execroot):
    for prefix in prefixes:
        remainder = flag.removeprefix(prefix)
        if remainder == flag:
            continue
        if remainder and not remainder.startswith("="):
            return prefix + str(execroot / remainder)
    return flag


def _path_argument(arguments, flag, execroot):
    try:
        return str(execroot / next(arguments))
    except StopIteration:
        raise ValueError(f"missing C++ toolchain path after {flag}") from None


def _compiler_flags(flags, sysroot, execroot):
    separate = {
        "--sysroot",
        "-isysroot",
        "-I",
        "-isystem",
        "-iquote",
        "-idirafter",
        "-L",
        "-B",
    }
    joined = (
        "--sysroot=",
        "--gcc-toolchain=",
        "-isysroot",
        "-isystem",
        "-iquote",
        "-idirafter",
        "-I",
        "-L",
        "-B",
    )
    result = []
    arguments = iter(flags)
    for flag in arguments:
        if flag in separate:
            result.extend((flag, _path_argument(arguments, flag, execroot)))
        else:
            result.append(_absolute_flag(flag, joined, execroot))
    if sysroot and not any(
        flag.startswith(("--sysroot", "-isysroot")) for flag in result
    ):
        result.append("--sysroot=" + str(execroot / sysroot))
    return result


def _compiler_command(action, sysroot, execroot, role):
    program = execroot / action["path"]
    if not program.is_file():
        raise ValueError(f"C++ toolchain {role} is unavailable: {program}")
    flags = _compiler_flags(action["flags"], sysroot, execroot)
    argument_index = action.get("argument_index", len(flags))
    invocation = [
        "env",
        *[f"{key}={value}" for key, value in sorted(action["env"].items())],
        str(program),
        *flags[:argument_index],
    ]
    command = [shlex.join(invocation), '"$@"']
    if trailing_flags := flags[argument_index:]:
        command.append(shlex.join(trailing_flags))
    return " ".join(command)


def _launcher_names(spec, use_llvm):
    if not spec:
        raise ValueError(
            "Linux engine-build requires explicit C, C++, and executable-link toolchain actions"
        )
    # Godot recognizes LLVM from the C++ command basename and otherwise
    # substitutes bare clang/clang++ when use_llvm is enabled. Keep its
    # compiler mode without allowing that substitution to bypass Bazel.
    llvm = use_llvm or "clang" in Path(spec["tools"]["CXX"]["path"]).name
    c_name, cxx_name = (
        ("bazel-clang", "bazel-clang++") if llvm else ("compile_c", "compile_cxx")
    )
    return {"CC": c_name, "CXX": cxx_name, "LINK": _LINK_LAUNCHER}


def _write_launcher(spec, staging, role, name):
    command = _compiler_command(spec["tools"][role], spec["sysroot"], Path.cwd(), role)
    launcher = staging / name
    header = "#!/bin/sh\n"
    if role == "LINK":
        header += ": > " + shlex.quote(str(staging / LINK_MARKER)) + "\n"
    launcher.write_text(header + "exec " + command + "\n", encoding="utf-8")
    launcher.chmod(0o755)
    return launcher


def compilers(spec, staging, use_llvm):
    return {
        role: _write_launcher(spec, staging, role, name)
        for role, name in _launcher_names(spec, use_llvm).items()
    }


def replay_compiler(request, staging):
    spec = request["linux_toolchain"]
    names = _launcher_names(spec, request["use_llvm"])
    program = request["arguments"][0]
    for role in ("CC", "CXX"):
        if program == "@STAGING@/" + names[role]:
            return str(_write_launcher(spec, staging, role, names[role]))
    raise ValueError(f"unrecognized Linux compiler {program!r}")


def replay_linker(request, staging):
    if request["arguments"][0] != "@STAGING@/" + _LINK_LAUNCHER:
        raise ValueError("expected the declared Linux linker")
    return str(
        _write_launcher(request["linux_toolchain"], staging, "LINK", _LINK_LAUNCHER)
    )


def configure_linker(source):
    # Godot reads LINK before loading the SCons tools. The GNU linker tool
    # replaces it with $SMARTLINK, which would use the compile wrapper to link.
    site_tools = source / "site_scons" / "site_tools"
    tool = site_tools / "gnulink.py"
    if not (tool.exists() or (site_tools / "gnulink").is_dir()):
        site_tools.mkdir(parents=True, exist_ok=True)
        tool.write_text(_LINUX_LINK_TOOL, encoding="utf-8")
