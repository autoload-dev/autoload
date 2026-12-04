"""Locate and install the selected outputs from a Godot engine build."""

import shutil
import stat

from autoload_rules_godot_tools.engine_source import only_file

_PLATFORM = {"linux": "linuxbsd"}


def _copy_output(source, output):
    output.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, output)


def _android_artifact(source, binaries, variant):
    candidates = [
        binaries / f"godot-lib.{variant}.aar",
        source
        / "platform/android/java/lib/build/outputs/aar"
        / f"godot-lib.{variant}.aar",
    ]
    artifact = next((path for path in candidates if path.is_file()), None)
    if artifact is None:
        raise ValueError(f"Android Gradle packaging produced no {variant} AAR")
    return artifact


def _is_engine_executable(file):
    if not file.is_file():
        return False
    if file.suffix in (".dll", ".so", ".dylib", ".pdb", ".debug", ".obj"):
        return False
    if file.name.endswith(".console.exe"):
        return False
    return bool(file.stat().st_mode & stat.S_IXUSR or file.suffix == ".exe")


def _desktop_artifact(binaries, platform, variant):
    prefix = f"godot.{_PLATFORM.get(platform, platform)}.{variant}."
    candidates = (
        file for file in binaries.glob(prefix + "*") if _is_engine_executable(file)
    )
    artifact = only_file(candidates, f"{platform} {variant} executable")
    return artifact


def _macos_closure(binaries, outputs):
    for name, file in [
        ("engine_archive", "rules-godot.a"),
        ("engine_link_args", "rules-godot-link.rsp"),
    ]:
        _copy_output(binaries / file, outputs[name])


def install(source, request, outputs):
    binaries = source / "bin"
    platform = request["platform"]
    variant = request["variant"]
    abi = request["abi"]
    if platform == "web":
        for output in outputs.values():
            _copy_output(binaries / ".web_zip" / output.name, output)
        return
    if platform == "android":
        role = "android_aar"
        artifact = _android_artifact(source, binaries, variant)
    elif platform in ("ios", "tvos", "visionos"):
        role = "engine_archive"
        artifact = only_file(
            binaries.glob(f"libgodot.{platform}.{variant}.{abi}*.a"),
            f"{platform} SDK archive",
        )
    else:
        role = "executable"
        artifact = _desktop_artifact(binaries, platform, variant)
    if platform == "macos" and "engine_archive" in outputs:
        _macos_closure(binaries, outputs)
    output = outputs[role]
    _copy_output(artifact, output)
    if role == "executable":
        output.chmod(0o755)
