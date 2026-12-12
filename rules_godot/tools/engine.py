"""Isolated SCons engine builds and editor identity checks."""

import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

import engine_incremental
import engine_linux
import engine_products
import engine_scan
import engine_source
from engine_artifacts import install as _artifacts
from godot_version import version_matches

_PLATFORM = {"linux": "linuxbsd"}
_APPLE_SDK_OPTIONS = {
    "ios": ("APPLE_SDK_PATH", "IOS_SDK_PATH"),
    "macos": ("MACOS_SDK_PATH",),
    "tvos": ("APPLE_SDK_PATH", "TVOS_SDK_PATH"),
    "visionos": ("APPLE_SDK_PATH", "VISIONOS_SDK_PATH"),
}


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
        "RULES_GODOT_STAGING",
        "RULES_GODOT_OBJECTS",
        "RULES_GODOT_RECORDS",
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
import os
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
    if "RULES_GODOT_RECORDS" in os.environ:
        return {"native": [os.path.relpath(item) for item in native], "system": system}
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

if "RULES_GODOT_RECORDS" in os.environ:
    prog[0].attributes.rules_godot_closure = rules_godot_link_inputs
else:
    env.AddPostAction(prog, env.Run(rules_godot_link_inputs))
"""


def _capture_macos_link_inputs(source):
    build = source / "platform" / "macos" / "SCsub"
    with build.open("a", encoding="utf-8") as script:
        script.write("\n" + _MACOS_LINK_CAPTURE)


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


def _build_options(request):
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
    return options


def _configure_linux(request, staging, source, options):
    if "linux_toolchain" in request:
        options.update(
            engine_linux.compilers(
                request["linux_toolchain"],
                staging,
                options.get("use_llvm") == "yes",
            )
        )
        engine_linux.configure_linker(source)
    elif compiler := request.get("compiler"):
        path = Path(compiler).absolute()
        cxx_name = (
            path.name.replace("gcc", "g++")
            if "gcc" in path.name
            else path.name.replace("clang", "clang++")
        )
        options.update(CC=path, CXX=path.with_name(cxx_name))


def _verify_linux_link(request, staging):
    if "linux_toolchain" not in request:
        return
    if not (staging / engine_linux.LINK_MARKER).is_file():
        raise ValueError(
            "SCons did not use the Bazel C++ toolchain's LINK action to build the Linux executable"
        )


def _assemble_aar(source, request, environment, jobs):
    launcher = Path(request["scons"]).absolute()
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


def _stage_engine(request, staging, environment):
    options = _build_options(request)
    if request["platform"] == "ios":
        options["simulator"] = "yes" if request["simulator"] else "no"
    _apple_sdk_options(request["platform"], options, environment)
    source = engine_source.bundle(request["source"], staging / "source", "SConstruct")
    if request["platform"] == "macos" and "engine_archive" in request["artifacts"]:
        options["library_type"] = "executable"
        _capture_macos_link_inputs(source)
    modules = engine_source.modules(request["modules"], staging)
    if modules:
        options["custom_modules"] = modules
    if request["platform"] == "linux":
        _configure_linux(request, staging, source, options)
    return source, [f"{key}={value}" for key, value in sorted(options.items())]


def _job_count(request):
    jobs = request.get("jobs", 8)
    if type(jobs) is not int or jobs < 1:
        raise ValueError("engine-build jobs must be a positive integer")
    return jobs


def build(request, phase="engine-build"):
    """Build one Godot variant with declared source, module and tool inputs."""
    launcher = Path(request["scons"]).absolute()
    jobs = _job_count(request)
    with tempfile.TemporaryDirectory(prefix="godot-engine-", dir=Path.cwd()) as directory:
        staging = Path(directory).absolute()
        environment = _build_env(staging)
        if phase == "engine-prepare":
            engine_scan.configure(request, staging, environment)
        source, arguments = _stage_engine(request, staging, environment)
        subprocess.run(
            [launcher, f"-j{jobs}", *arguments], cwd=source, env=environment, check=True
        )
        if phase == "engine-prepare":
            engine_products.write_products(
                request, staging, source, _version(source, environment)
            )
            engine_incremental.write_plan(request, staging, source)
            return
        if request["platform"] == "linux":
            _verify_linux_link(request, staging)
        if request["platform"] == "android":
            _assemble_aar(source, request, environment, jobs)
        outputs = {
            key: Path(value).absolute() for key, value in request["artifacts"].items()
        }
        _artifacts(source, request, outputs)
        Path(request["version_file"]).write_text(
            json.dumps({"schema": 1, "version": _version(source, environment)}) + "\n",
            encoding="utf-8",
        )


def _inspect_editor(executable, expected):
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
    return version, api


def _check_declared_classes(api, capabilities):
    classes = {item["name"] for item in api.get("classes", [])}
    required = {
        value.removeprefix("class:")
        for value in capabilities
        if value.startswith("class:")
    }
    if missing := sorted(required - classes):
        raise ValueError(f"Godot editor API lacks declared classes: {', '.join(missing)}")


def _check_precision(api, capabilities):
    precision = api.get("header", {}).get("precision")
    declared = (value for value in capabilities if value.startswith("precision:"))
    for capability in declared:
        if capability != f"precision:{precision}":
            raise ValueError(
                f"Godot editor API reports precision {precision!r}, expected {capability}"
            )
    return precision


def editor_api(request):
    """Record the selected editor's version and API identity."""
    executable = Path(request["binary"]).absolute()
    expected = request.get("version")
    if version_file := request.get("version_file"):
        expected = json.loads(Path(version_file).read_bytes())["version"]
    version, api = _inspect_editor(executable, expected)
    capabilities = request.get("capabilities", [])
    _check_declared_classes(api, capabilities)
    precision = _check_precision(api, capabilities)
    digest = hashlib.sha256(
        json.dumps(api, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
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
