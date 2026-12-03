"""Materialize the engine AAR and the assets consumed by Android packaging."""

from hashlib import sha256
import json
from pathlib import Path
import shutil
import struct
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from tools.bindings import destination, native_features
from tools.native_symbols import elf_header, verify_library


def write_file(archive, name, source):
    entry = ZipInfo(name)
    entry.compress_type = ZIP_DEFLATED
    with archive.open(entry, "w") as out:
        shutil.copyfileobj(source, out)


def check_jni_abi(source, architecture):
    try:
        elf_header(source.read(20), architecture)
    except ValueError as error:
        raise ValueError(f"{source.name}: {error}") from error
    source.seek(0)


def write_jni_library(archive, names, name, source):
    if name in names:
        raise ValueError(f"ambiguous JNI destination: {name} ({names[name]} and {source.name})")
    names[name] = source.name
    write_file(archive, name, source)


def runtime(request_path):
    request = json.loads(Path(request_path).read_text())
    version = request["version"]
    if request["version_file"]:
        version = json.loads(Path(request["version_file"]).read_text())["version"]
    for binding in request["extensions"]:
        binding["version"] = version
    architecture = request["architecture"]
    prefix = f"jni/{request['abi']}/"
    tags = native_features("android", architecture, request["variant"], request.get("capabilities", []))
    with ZipFile(request["source"]) as original, ZipFile(request["output"], "w") as output:
        names = {}
        for item in sorted(original.infolist(), key=lambda entry: entry.filename):
            name = item.filename
            if item.is_dir() or name.startswith("jni/") and not name.startswith(prefix):
                continue
            if "\\" in name or ":" in name or any(part in ("", ".", "..") for part in name.split("/")):
                raise ValueError(f"unsafe engine AAR member: {name}")
            if name in names:
                raise ValueError(f"duplicate engine AAR member: {name}")
            names[name] = f"{request['source']}:{name}"
            with original.open(item) as source:
                if name.startswith(prefix) and name.endswith(".so"):
                    check_jni_abi(source, architecture)
                write_file(output, name, source)

        for required in ("AndroidManifest.xml", "classes.jar", prefix + "libgodot_android.so"):
            if required not in names:
                raise ValueError(f"missing engine AAR member for {architecture}: {required}")
        for binding in request["extensions"]:
            source = Path(binding["native"])
            library = Path(destination(binding, tags)).name
            name = prefix + library
            if not library.startswith("lib") or not library.endswith(".so"):
                raise ValueError(f"Android JNI libraries must be named lib*.so: {library}")
            verify_library(source, "android", architecture, binding["entry_symbol"])
            with source.open("rb") as stream:
                write_jni_library(output, names, name, stream)
            for file, companion in binding.get("companions", {}).items():
                if (not companion.startswith("lib") or not companion.endswith(".so")
                        or any(char in companion for char in ("/", "\\", ":", "\0"))):
                    raise ValueError(
                        f"{binding['path']}: companion {file} has destination {companion!r}; "
                        "use a plain lib*.so filename for a JNI companion, or package "
                        "non-JNI files with the Android application."
                    )
                with Path(file).open("rb") as stream:
                    check_jni_abi(stream, architecture)
                    write_jni_library(output, names, prefix + companion, stream)


def assets(pack, inventory, output):
    metadata = json.loads(Path(inventory).read_text())
    if metadata["schema"] != 1 or "against" in metadata:
        raise ValueError("Android assets require a base PCK with a schema-1 inventory")
    with Path(pack).open("rb") as source:
        header = source.read(24)
        if len(header) != 24 or header[:4] != b"GDPC":
            raise ValueError("invalid Android PCK header")
        if struct.unpack_from("<I", header, 20)[0] & 4:
            raise ValueError("an Android sparse PCK requires external payloads")
        source.seek(0)
        if metadata["pck_sha256"] != sha256_file(source):
            raise ValueError("Android PCK does not match the inventory")
    shutil.copyfile(pack, output)


def sha256_file(stream):
    digest = sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        digest.update(chunk)
    return digest.hexdigest()


if __name__ == "__main__":
    try:
        {"runtime": runtime, "assets": assets}[sys.argv[1]](*sys.argv[2:])
    except (OSError, ValueError, KeyError, struct.error) as error:
        sys.exit(f"Godot Android staging: {error}")
