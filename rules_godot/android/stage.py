"""Materialize the engine AAR and the assets consumed by Android packaging."""

import json
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from autoload_rules_godot_tools.bindings import destination, native_features
from autoload_rules_godot_tools.mobile_pack import check_descriptors
from autoload_rules_godot_tools.native_symbols import elf_header, verify_library


def write_file(archive, name, source):
    entry = ZipInfo(name)
    entry.compress_type = ZIP_DEFLATED
    with archive.open(entry, "w") as out:
        shutil.copyfileobj(source, out)


def check_jni_abi(source, architecture):
    try:
        elf_header(source.read(64), architecture)
    except ValueError as error:
        raise ValueError(f"{source.name}: {error}") from error
    source.seek(0)


def write_jni_library(archive, names, name, source):
    if name in names:
        raise ValueError(
            f"ambiguous JNI destination: {name} ({names[name]} and {source.name})"
        )
    names[name] = source.name
    write_file(archive, name, source)


def engine_members(original, prefix):
    for item in sorted(original.infolist(), key=lambda entry: entry.filename):
        if item.is_dir():
            continue
        if item.filename.startswith("jni/") and not item.filename.startswith(prefix):
            continue
        yield item


def check_engine_path(name):
    if set(name).intersection("\\:"):
        raise ValueError(f"unsafe engine AAR member: {name}")
    if set(name.split("/")).intersection(("", ".", "..")):
        raise ValueError(f"unsafe engine AAR member: {name}")


def check_engine_member(name, request, names):
    check_engine_path(name)
    if request.get("inventory") and name == "assets/assets.sparsepck":
        raise ValueError(f"{request['pack_context']}: engine AAR already contains {name}")
    if name in names:
        raise ValueError(f"duplicate engine AAR member: {name}")


def write_engine_members(request, original, output, prefix):
    architecture = request["architecture"]
    names = {}
    for item in engine_members(original, prefix):
        name = item.filename
        check_engine_member(name, request, names)
        names[name] = f"{request['source']}:{name}"
        with original.open(item) as source:
            if name.startswith(prefix) and name.endswith(".so"):
                check_jni_abi(source, architecture)
            write_file(output, name, source)

    for required in (
        "AndroidManifest.xml",
        "classes.jar",
        prefix + "libgodot_android.so",
    ):
        if required not in names:
            raise ValueError(f"missing engine AAR member for {architecture}: {required}")
    return names


def is_jni_library(name):
    return name.startswith("lib") and name.endswith(".so")


def checked_companions(binding):
    for file, companion in binding.get("companions", {}).items():
        if not is_jni_library(companion) or any(
            char in companion for char in ("/", "\\", ":", "\0")
        ):
            raise ValueError(
                f"{binding['path']}: companion {file} has destination {companion!r}; "
                "use a plain lib*.so filename for a JNI companion, or package "
                "non-JNI files with the Android application."
            )
        yield file, companion


@dataclass(frozen=True)
class JniLayout:
    prefix: str
    architecture: str
    tags: list[str]


def write_binding(output, names, binding, layout):
    source = Path(binding["native"])
    library = Path(destination(binding, layout.tags)).name
    if not is_jni_library(library):
        raise ValueError(f"Android JNI libraries must be named lib*.so: {library}")
    verify_library(source, "android", layout.architecture, binding["entry_symbol"])
    with source.open("rb") as stream:
        write_jni_library(output, names, layout.prefix + library, stream)
    for file, companion in checked_companions(binding):
        with Path(file).open("rb") as stream:
            check_jni_abi(stream, layout.architecture)
            write_jni_library(output, names, layout.prefix + companion, stream)


def runtime(request_path):
    request = json.loads(Path(request_path).read_text())
    version = request["version"]
    if request["version_file"]:
        version = json.loads(Path(request["version_file"]).read_text())["version"]
    for binding in request["extensions"]:
        binding["version"] = version
    inventory = request.get("inventory")
    if inventory:
        try:
            check_descriptors(
                inventory,
                {
                    binding["path"]: binding["descriptor"]
                    for binding in request["extensions"]
                },
            )
        except ValueError as error:
            raise ValueError(f"{request['pack_context']}: {error}") from error
    architecture = request["architecture"]
    prefix = f"jni/{request['abi']}/"
    tags = native_features(
        "android", architecture, request["variant"], request.get("capabilities", [])
    )
    layout = JniLayout(prefix, architecture, tags)
    with (
        ZipFile(request["source"]) as original,
        ZipFile(request["output"], "w") as output,
    ):
        names = write_engine_members(request, original, output, prefix)
        for binding in request["extensions"]:
            write_binding(output, names, binding, layout)


if __name__ == "__main__":
    try:
        runtime(*sys.argv[1:])
    except (OSError, ValueError, KeyError) as error:
        sys.exit(f"Godot Android staging: {error}")
