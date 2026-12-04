"""Isolated SCons engine builds and editor identity checks."""

import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import stat
import subprocess
import tarfile
import tempfile
import zipfile

from autoload_rules_godot_tools.godot_version import version_matches


_PLATFORM = {"linux": "linuxbsd"}
_APPLE_SDK_OPTIONS = {
    "ios": ("APPLE_SDK_PATH", "IOS_SDK_PATH"),
    "macos": ("MACOS_SDK_PATH",),
    "tvos": ("APPLE_SDK_PATH", "TVOS_SDK_PATH"),
    "visionos": ("APPLE_SDK_PATH", "VISIONOS_SDK_PATH"),
}
_LINUX_LINK_MARKER = "linux-executable-linked"

_LINUX_LINK_TOOL = """\
from SCons.Script import ARGUMENTS
from SCons.Tool.gnulink import exists, generate as generate_gnulink

def generate(env):
    generate_gnulink(env)
    env.Replace(LINK=ARGUMENTS["LINK"])
"""


def _only(items, description):
    matches = sorted(items)
    if len(matches) != 1:
        raise ValueError(f"expected one {description}, found {matches}")
    return matches[0]


def _extract_zip(archive, directory):
    with zipfile.ZipFile(archive) as source:
        for member in source.infolist():
            name = member.filename.removesuffix("/")
            if any(part in ("", ".", "..") for part in name.split("/")) or any(
                c in name for c in ("\\", ":")
            ):
                raise ValueError(f"invalid source ZIP path: {member.filename!r}")
            mode = member.external_attr >> 16 if member.create_system == 3 else 0
            if stat.S_IFMT(mode) not in (0, stat.S_IFDIR, stat.S_IFREG):
                raise ValueError(
                    f"unsupported source ZIP member type: {member.filename!r}"
                )
            extracted = Path(source.extract(member, directory))
            if not member.is_dir():
                extracted.chmod(0o644 | (mode & 0o111))


def _copy_tree_file(source, destination):
    executable = Path(source).stat().st_mode & 0o111
    shutil.copyfile(source, destination)
    Path(destination).chmod(0o600 | executable)


def _copy_source_tree(source, directory):
    # TreeArtifact inputs can have Bazel-owned read-only modes. Stage real
    # copies, preserving executability while leaving all writes private.
    shutil.copytree(source, directory, copy_function=_copy_tree_file)
    for folder, _, _ in os.walk(directory, followlinks=False):
        Path(folder).chmod(0o700)


def _bundle(spec, directory, marker):
    if spec.get("archive"):
        archive = Path(spec["archive"]).absolute()
        if zipfile.is_zipfile(archive):
            _extract_zip(archive, directory)
        else:
            with tarfile.open(archive, "r:*") as source:
                source.extractall(directory, filter="data")
        if (directory / marker).is_file():
            return directory
        return _only(
            directory.glob(f"*/{marker}"), f"top-level {marker} in {archive}"
        ).parent
    if spec.get("tree"):
        _copy_source_tree(Path(spec["tree"]).absolute(), directory)
    else:
        directory.mkdir()
        for item in spec["files"]:
            destination = directory / item["destination"]
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(item["source"], destination)
            executable = Path(item["source"]).stat().st_mode & 0o111
            destination.chmod(0o644 | executable)
    if not (directory / marker).is_file():
        raise ValueError(f"engine bundle does not supply {marker} at its root")
    return directory


def _modules(specs, staging):
    roots = set()
    for index, spec in enumerate(specs):
        root = _bundle(spec, staging / f"module-{index}", "SCsub")
        name = (
            root.name
            if spec.get("archive") and root != staging / f"module-{index}"
            else spec["name"]
        )
        if not (root / "config.py").is_file() or not name.isidentifier():
            raise ValueError(
                f"invalid Godot module {name!r}: expected a Python identifier, SCsub and config.py"
            )
        if name in roots:
            raise ValueError(f"duplicate Godot module name: {name}")
        roots.add(name)
        owner = staging / "modules"
        owner.mkdir(exist_ok=True)
        root.rename(owner / name)
    return staging / "modules" if roots else None


def _version(source, environment):
    text = (source / "version.py").read_text(encoding="utf-8")
    fields = dict(
        re.findall(r"^(major|minor|patch)\s*=\s*(\d+)\s*$", text, flags=re.MULTILINE)
    )
    if len(fields) != 3:
        raise ValueError(
            "Godot version.py must declare numeric major, minor and patch values"
        )
    release = ".".join(fields[field] for field in ("major", "minor", "patch"))
    declared_status = re.search(
        r"""^status\s*=\s*["']([A-Za-z][A-Za-z0-9_-]*)["']\s*$""",
        text,
        flags=re.MULTILINE,
    )
    status = environment.get(
        "GODOT_VERSION_STATUS", declared_status[1] if declared_status else "stable"
    )
    return release if status == "stable" else f"{release}.{status}"


def _build_env(staging):
    environment = os.environ.copy()
    for name in (
        "RUNFILES_DIR",
        "RUNFILES_MANIFEST_FILE",
        "JAVA_RUNFILES",
        "PYTHON_RUNFILES",
        "SCONSFLAGS",
    ):
        environment.pop(name, None)
    if not environment.get("PATH"):
        environment["PATH"] = os.defpath
    home = staging / "home"
    home.mkdir()
    temp = staging / "tmp"
    temp.mkdir()
    environment.update(
        HOME=str(home),
        TMPDIR=str(temp),
        TEMP=str(temp),
        TMP=str(temp),
        XDG_CACHE_HOME=str(home / ".cache"),
        PYTHONDONTWRITEBYTECODE="1",
        LC_ALL="C",
        TZ="UTC",
        ZERO_AR_DATE="1",
    )
    return environment


# Run after SCons's normal executable link, while its compile objects and library
# nodes are still available. The archive preserves precisely that executable's
# sources, including the platform main.
_MACOS_LINK_CAPTURE = r"""
import re
import subprocess
from pathlib import Path

def rules_godot_link_inputs(target, source, env):
    native = [str(item.get_abspath()) for item in source]
    system = []
    for library in env.Flatten(env.get("LIBS", [])):
        if hasattr(library, "get_abspath"):
            native.append(str(library.get_abspath()))
        elif re.fullmatch(r"[a-zA-Z0-9._+-]+", str(library)):
            system.append("-l" + str(library))
        else:
            raise ValueError(f"undeclared Godot link library: {library}")
    flags = iter(map(str, env.subst_list("$LINKFLAGS")[0]))
    for flag in flags:
        if flag in ("-arch", "-isysroot", "-target"):
            next(flags)
        elif flag.startswith("-mmacosx-version-min="):
            continue
        elif flag == "-L" or flag.startswith("-L"):
            raise ValueError(f"external SDK libraries must come from the native Apple link inputs: {flag}")
        else:
            system.append(flag)
    bin_dir = Path(target[0].get_abspath()).parent
    response = bin_dir / "rules-godot-link.rsp"
    # apple_support's wrapped_clang expands one argument per response-file line.
    response.write_text("\n".join(system) + "\n")
    archive = bin_dir / "rules-godot.a"
    subprocess.run(
        ["xcrun", "libtool", "-static", "-o", archive, *native],
        check=True,
        env=env["ENV"],
    )
    exports = subprocess.check_output(["xcrun", "nm", "-gU", archive], text=True, env=env["ENV"])
    if sum(line.endswith(" T _main") for line in exports.splitlines()) != 1:
        raise ValueError("the macOS closure must contain exactly one native main")

env.AddPostAction(prog, env.Run(rules_godot_link_inputs))
"""


def _capture_macos_link_inputs(source):
    build = source / "platform" / "macos" / "SCsub"
    with build.open("a", encoding="utf-8") as script:
        script.write("\n" + _MACOS_LINK_CAPTURE)


def _artifacts(source, request, outputs):
    binaries = source / "bin"
    platform = request["platform"]
    variant = request["variant"]
    abi = request["abi"]
    if platform == "web":
        for name, output in outputs.items():
            output.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(binaries / ".web_zip" / output.name, output)
        return
    if platform == "android":
        candidates = [
            binaries / f"godot-lib.{variant}.aar",
            source
            / "platform/android/java/lib/build/outputs/aar"
            / f"godot-lib.{variant}.aar",
        ]
        role = "android_aar"
        artifact = next((path for path in candidates if path.is_file()), None)
        if artifact is None:
            raise ValueError(f"Android Gradle packaging produced no {variant} AAR")
    elif platform in ("ios", "tvos", "visionos"):
        sdk = "ios" if platform == "ios" else platform
        role = "engine_archive"
        artifact = _only(
            binaries.glob(f"libgodot.{sdk}.{variant}.{abi}*.a"), f"{platform} SDK archive"
        )
    else:
        role = "executable"
        prefix = f"godot.{_PLATFORM.get(platform, platform)}.{variant}."
        candidates = (
            file
            for file in binaries.glob(prefix + "*")
            if file.is_file()
            and (file.stat().st_mode & stat.S_IXUSR or file.suffix == ".exe")
            and file.suffix not in (".dll", ".so", ".dylib", ".pdb", ".debug", ".obj")
            and not file.name.endswith(".console.exe")
        )
        artifact = _only(candidates, f"{platform} {variant} executable")
    if platform == "macos" and "engine_archive" in outputs:
        for name, file in [
            ("engine_archive", "rules-godot.a"),
            ("engine_link_args", "rules-godot-link.rsp"),
        ]:
            path = outputs[name]
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(binaries / file, path)
    output = outputs[role]
    output.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(artifact, output)
    if role == "executable":
        output.chmod(0o755)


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
    expect_path = False
    for flag in flags:
        if expect_path:
            result.append(str(execroot / flag))
            expect_path = False
            continue
        if flag in separate:
            result.append(flag)
            expect_path = True
            continue
        for prefix in joined:
            if (
                flag.startswith(prefix)
                and len(flag) > len(prefix)
                and not flag[len(prefix) :].startswith("=")
            ):
                flag = prefix + str(execroot / flag[len(prefix) :])
                break
        result.append(flag)
    if expect_path:
        raise ValueError(f"missing C++ toolchain path after {result[-1]}")
    if sysroot and not any(
        flag.startswith(("--sysroot", "-isysroot")) for flag in result
    ):
        result.append("--sysroot=" + str(execroot / sysroot))
    return result


def _linux_compilers(spec, staging, use_llvm):
    if not spec:
        raise ValueError(
            "Linux engine-build requires explicit C, C++, and executable-link toolchain actions"
        )
    execroot = Path.cwd()
    result = {}
    # Godot recognizes LLVM from the C++ command basename and otherwise
    # substitutes bare clang/clang++ when use_llvm is enabled. Keep its
    # compiler mode without allowing that substitution to bypass Bazel.
    llvm = use_llvm or "clang" in Path(spec["tools"]["CXX"]["path"]).name
    c_name, cxx_name = (
        ("bazel-clang", "bazel-clang++") if llvm else ("compile_c", "compile_cxx")
    )
    for role, name in (("CC", c_name), ("CXX", cxx_name), ("LINK", "link_executable")):
        action = spec["tools"][role]
        program = execroot / action["path"]
        if not program.is_file():
            raise ValueError(f"C++ toolchain {role} is unavailable: {program}")
        flags = _compiler_flags(action["flags"], spec["sysroot"], execroot)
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
        launcher = staging / name
        header = "#!/bin/sh\n"
        if role == "LINK":
            header += ": > " + shlex.quote(str(staging / _LINUX_LINK_MARKER)) + "\n"
        launcher.write_text(header + "exec " + " ".join(command) + "\n", encoding="utf-8")
        launcher.chmod(0o755)
        result[role] = launcher
    return result


def _configure_linux_linker(source):
    # Godot reads LINK before loading the SCons tools. The GNU linker tool
    # replaces it with $SMARTLINK, which would use the compile wrapper to link.
    site_tools = source / "site_scons" / "site_tools"
    tool = site_tools / "gnulink.py"
    if not (tool.exists() or (site_tools / "gnulink").is_dir()):
        site_tools.mkdir(parents=True, exist_ok=True)
        tool.write_text(_LINUX_LINK_TOOL, encoding="utf-8")


def _apple_sdk_options(platform, options, environment):
    if platform not in _APPLE_SDK_OPTIONS or not environment.get(
        "XCODE_VERSION_OVERRIDE"
    ):
        return
    sdkroot = environment.get("SDKROOT")
    if not sdkroot or not environment.get("DEVELOPER_DIR"):
        raise ValueError(
            "the Bazel Apple action must resolve the selected Xcode and SDK to DEVELOPER_DIR and SDKROOT"
        )
    sdk_options = _APPLE_SDK_OPTIONS[platform]
    if not any(options.get(option) for option in sdk_options):
        options[sdk_options[0]] = sdkroot
    # Godot passes only explicitly imported variables to SCons's build commands.
    inherited = options.get("import_env_vars", "").split(",")
    options["import_env_vars"] = ",".join(
        dict.fromkeys([*filter(None, inherited), "DEVELOPER_DIR", "SDKROOT"])
    )


def build(request):
    """Build one Godot variant with declared source, module and tool inputs."""
    launcher = Path(request["scons"]).absolute()
    version_file = Path(request["version_file"]).absolute()
    outputs = {key: Path(value).absolute() for key, value in request["artifacts"].items()}
    options = dict(request["options"])
    options.update(
        platform=_PLATFORM.get(request["platform"], request["platform"]),
        arch={"riscv64": "rv64", "ppc64le": "ppc64"}.get(request["abi"], request["abi"]),
        target=request["variant"],
    )
    if request["profile"]:
        profile = Path(request["profile"]).absolute()
        overrides = json.loads(profile.read_bytes()).get("disabled_build_options", {})
        if conflicts := sorted(
            overrides.keys() & {"precision", "threads", "dlink_enabled"}
        ):
            raise ValueError(
                f"{request['profile']}: set {', '.join(conflicts)} in godot_engine.build_options instead of disabled_build_options"
            )
        options["build_profile"] = profile
    jobs = request.get("jobs", 8)
    if type(jobs) is not int or jobs < 1:
        raise ValueError("engine-build jobs must be a positive integer")
    if request["platform"] == "ios":
        options["simulator"] = "yes" if request["simulator"] else "no"
    with tempfile.TemporaryDirectory(prefix="godot-engine-", dir=Path.cwd()) as directory:
        staging = Path(directory).absolute()
        environment = _build_env(staging)
        _apple_sdk_options(request["platform"], options, environment)
        source = _bundle(request["source"], staging / "source", "SConstruct")
        if request["platform"] == "macos" and "engine_archive" in outputs:
            options["library_type"] = "executable"
            _capture_macos_link_inputs(source)
        modules = _modules(request["modules"], staging)
        if modules:
            options["custom_modules"] = modules
        if request["platform"] == "linux":
            if "linux_toolchain" in request:
                options.update(
                    _linux_compilers(
                        request["linux_toolchain"],
                        staging,
                        options.get("use_llvm") == "yes",
                    )
                )
                _configure_linux_linker(source)
            elif compiler := request.get("compiler"):
                path = Path(compiler).absolute()
                cxx_name = (
                    path.name.replace("gcc", "g++")
                    if "gcc" in path.name
                    else path.name.replace("clang", "clang++")
                )
                options.update(CC=path, CXX=path.with_name(cxx_name))
        arguments = [f"{key}={value}" for key, value in sorted(options.items())]
        subprocess.run(
            [launcher, f"-j{jobs}", *arguments], cwd=source, env=environment, check=True
        )
        if (
            request["platform"] == "linux"
            and "linux_toolchain" in request
            and not (staging / _LINUX_LINK_MARKER).is_file()
        ):
            raise ValueError(
                "SCons did not use the Bazel C++ toolchain's LINK action to build the Linux executable"
            )
        if request["platform"] == "android":
            java = source / "platform/android/java"
            gradle = [java / "gradlew.bat"] if os.name == "nt" else [java / "gradlew"]
            build_type = request["variant"].removeprefix("template_").capitalize()
            # Godot 4.7 discovers SCons while configuring the Gradle project.
            # Skip its Android Studio default ARM64 SCons task: the selected
            # target ABI and options already produced the JNI libraries above.
            gradle_env = dict(
                environment, PATH=str(launcher.parent) + os.pathsep + environment["PATH"]
            )
            subprocess.run(
                [
                    *gradle,
                    "--no-daemon",
                    f"--max-workers={jobs}",
                    "-x",
                    f":lib:compileGodotNativeLibsTemplate{build_type}Arm64",
                    f":lib:assembleTemplate{build_type}",
                ],
                cwd=java,
                env=gradle_env,
                check=True,
            )
        _artifacts(source, request, outputs)
        version_file.write_text(
            json.dumps({"schema": 1, "version": _version(source, environment)}) + "\n",
            encoding="utf-8",
        )


def editor_api(request):
    """Record the selected editor's version and API identity."""
    executable = Path(request["binary"]).absolute()
    expected = request.get("version")
    if version_file := request.get("version_file"):
        expected = json.loads(Path(version_file).read_bytes())["version"]
    with tempfile.TemporaryDirectory(
        prefix="godot-editor-api-", dir=Path.cwd()
    ) as directory:
        staging = Path(directory)
        env = _build_env(staging)
        version = subprocess.run(
            [executable, "--headless", "--version"],
            cwd=staging,
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            check=True,
        ).stdout.strip()
        if expected and not version_matches(version, expected):
            raise ValueError(
                f"Godot editor version mismatch: expected {expected}, got {version}"
            )
        subprocess.run(
            [executable, "--headless", "--dump-extension-api"],
            cwd=staging,
            env=env,
            check=True,
        )
        api = json.loads((staging / "extension_api.json").read_text(encoding="utf-8"))
    classes = {item["name"] for item in api.get("classes", [])}
    required = {
        value.removeprefix("class:")
        for value in request.get("capabilities", [])
        if value.startswith("class:")
    }
    if missing := sorted(required - classes):
        raise ValueError(f"Godot editor API lacks declared classes: {', '.join(missing)}")
    digest = hashlib.sha256(
        json.dumps(api, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    precision = api.get("header", {}).get("precision")
    for capability in request.get("capabilities", []):
        if capability.startswith("precision:") and capability != f"precision:{precision}":
            raise ValueError(
                f"Godot editor API reports precision {precision!r}, expected {capability}"
            )
    Path(request["output"]).write_text(
        json.dumps(
            {
                "schema": 1,
                "version": version,
                "sha256": digest,
                "precision": precision,
            },
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
