"""Stage declared Godot source and module files for an isolated build."""

import os
import shutil
import stat
import tarfile
import zipfile
from pathlib import Path


def only_file(items, description):
    matches = sorted(items)
    if len(matches) != 1:
        raise ValueError(f"expected one {description}, found {matches}")
    return matches[0]


def _zip_member_mode(member):
    name = member.filename.removesuffix("/")
    invalid_parts = any(part in ("", ".", "..") for part in name.split("/"))
    if invalid_parts or any(c in name for c in ("\\", ":")):
        raise ValueError(f"invalid source ZIP path: {member.filename!r}")
    mode = member.external_attr >> 16 if member.create_system == 3 else 0
    if stat.S_IFMT(mode) not in (0, stat.S_IFDIR, stat.S_IFREG):
        raise ValueError(f"unsupported source ZIP member type: {member.filename!r}")
    return mode


def _extract_zip(archive, directory):
    with zipfile.ZipFile(archive) as source:
        for member in source.infolist():
            mode = _zip_member_mode(member)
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


def _archive_bundle(archive, directory, marker):
    if zipfile.is_zipfile(archive):
        _extract_zip(archive, directory)
    else:
        with tarfile.open(archive, "r:*") as source:
            source.extractall(directory, filter="data")
    if (directory / marker).is_file():
        return directory
    return only_file(
        directory.glob(f"*/{marker}"), f"top-level {marker} in {archive}"
    ).parent


def _copy_declared_files(files, directory):
    directory.mkdir()
    for item in files:
        destination = directory / item["destination"]
        destination.parent.mkdir(parents=True, exist_ok=True)
        if "projection" in item:
            destination.write_bytes(item["projection"])
            continue
        shutil.copyfile(item["source"], destination)
        executable = Path(item["source"]).stat().st_mode & 0o111
        destination.chmod(0o644 | executable)


def bundle(spec, directory, marker):
    if spec.get("archive"):
        return _archive_bundle(Path(spec["archive"]).absolute(), directory, marker)
    if spec.get("tree"):
        _copy_source_tree(Path(spec["tree"]).absolute(), directory)
    else:
        _copy_declared_files(spec["files"], directory)
    if not (directory / marker).is_file():
        raise ValueError(f"engine bundle does not supply {marker} at its root")
    return directory


def modules(specs, staging):
    roots = set()
    for index, spec in enumerate(specs):
        destination = staging / f"module-{index}"
        root = bundle(spec, destination, "SCsub")
        name = root.name if spec.get("archive") and root != destination else spec["name"]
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
