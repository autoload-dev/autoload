"""Turn SCons's scanned dependencies into a Bazel action template input tree."""

import json
import os
import shutil
from contextlib import suppress
from pathlib import Path


def _publish(source, dest):
    # SCons has exited. The private staged copies now live only until cleanup.
    # A symlink must be materialized before its target disappears.
    if not source.is_symlink():
        # Fall back to copying across filesystems and on read-only mounts.
        with suppress(OSError):
            dest.hardlink_to(source)
            return
    shutil.copyfile(source, dest)


def _stage_files(records, staging, plan, originals):
    files = sorted({path for item in records.values() for path in item["inputs"]})
    paths = {}
    for path in files:
        dest = plan / "files" / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        _publish(staging / path, dest)
        paths[path] = originals[path] if path in originals else str(dest)
    return paths


def _markers(directory, indices):
    # The template can inspect paths only. Pack indices into bounded filenames
    # so a large translation unit does not cost one empty file per header.
    directory.mkdir(parents=True)
    for start in range(0, len(indices), 32):
        (directory / ",".join(map(str, indices[start : start + 32]))).touch()


def _write_command(directory, name, payload):
    command = directory / (name + ".json")
    command.parent.mkdir(parents=True, exist_ok=True)
    command.write_text(json.dumps(payload, sort_keys=True))


def _records(staging):
    root = staging / "records"
    records = {
        path.relative_to(root).as_posix().removesuffix(".json"): json.loads(
            path.read_bytes()
        )
        for path in root.rglob("*.json")
    }
    if not records:
        raise ValueError("incremental engine build found no native objects")
    return records


def _toolchain(request):
    return {
        "schema": 1,
        "linux_toolchain": request.get("linux_toolchain"),
        "sdk_identity": request.get("sdk_identity"),
        "use_llvm": request["options"].get("use_llvm") == "yes",
    }


def _write_objects(request, staging, directory, direct):
    records = _records(staging)
    plan = Path(request["plan"])
    paths = _stage_files(records, staging, plan, request.get("originals", {}))
    indices = {path: i for i, path in enumerate(paths)}
    common = _toolchain(request)
    members = []
    for obj, record in records.items():
        is_direct = record["output"] in direct
        if not is_direct:
            members.append(obj)
        output = Path(request["direct" if is_direct else "objects"]) / obj
        inputs = record["inputs"]
        _markers(plan / "inputs" / obj, [indices[path] for path in inputs])
        _write_command(
            plan / ("direct" if is_direct else "commands"),
            obj,
            dict(
                record,
                directory=directory,
                object=str(output),
                inputs={path: paths[path] for path in inputs},
                **common,
            ),
        )
    return {name: i for i, name in enumerate(sorted(members))}


def _write_archive(request, item, directory, indices):
    name = item["output"]
    inputs = {}
    members = []
    for path in item["sources"]:
        obj = os.path.normpath(directory + "/" + path)
        if obj not in indices:
            raise ValueError(f"{name}: unsupported archive member {path}")
        members.append(indices[obj])
        inputs[obj] = str(Path(request["objects"]) / obj)
    plan = Path(request["archive_plan"])
    _markers(plan / "inputs" / name, members)
    _write_command(
        plan / "commands",
        name,
        dict(
            item,
            inputs=inputs,
            directory=directory,
            schema=1,
            sdk_identity=request.get("sdk_identity"),
            artifact=str(Path(request["libraries"]) / name),
        ),
    )


def _direct_objects(link, archives):
    members = {obj for item in archives for obj in item["sources"]}
    direct = {path for path in link["sources"] if path.endswith(".o")}
    if members.intersection(direct):
        raise ValueError(
            "an object cannot be both an archive member and a direct link input"
        )
    return direct


def _link_inputs(request, archives, directory, direct):
    inputs = {
        item["output"]: str(Path(request["libraries"]) / item["output"])
        for item in archives
    }
    for path in direct:
        inputs[path] = str(Path(request["direct"]) / directory / path)
    return inputs


def _clang_link_options(arguments):
    args = iter(arguments)
    for arg in args:
        if arg == "-Xlinker":
            yield next(args, "")
        elif arg.startswith("-Wl,"):
            yield from arg[4:].split(",")
        else:
            yield arg


def _link_arguments(platform, arguments):
    # Xcode's linker can vary the layout even for identical object files.
    # Leave explicit linker and UUID choices to the SCons configuration.
    if platform != "macos" or arguments[0] not in ("clang", "clang++"):
        return arguments
    overrides = ("-fuse-ld=", "--ld-path=", "-ld_", "-random_uuid", "-reproducible")
    if any(arg.startswith(overrides) for arg in _clang_link_options(arguments)):
        return arguments
    return [*arguments, "-Wl,-reproducible"]


def write_plan(request, staging, source, version):
    program = staging / "program.json"
    if not program.is_file():
        raise ValueError("incremental build requires one native Godot executable")
    link = json.loads(program.read_bytes())
    directory = source.relative_to(staging).as_posix()
    archives = [
        json.loads(p.read_bytes()) for p in sorted((staging / "archives").rglob("*.json"))
    ]
    direct = _direct_objects(link, archives)
    indices = _write_objects(request, staging, directory, direct)
    Path(request["archive_plan"]).mkdir(exist_ok=True)
    for item in archives:
        _write_archive(request, item, directory, indices)
    link.update(
        arguments=_link_arguments(request["platform"], link["arguments"]),
        inputs=_link_inputs(request, archives, directory, direct),
        version=version,
        artifacts=request["artifacts"],
        version_file=request["version_file"],
        **_toolchain(request),
    )
    Path(request["link_request"]).write_text(json.dumps(link, sort_keys=True))
