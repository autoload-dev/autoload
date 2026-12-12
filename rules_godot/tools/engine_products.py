"""Record and replay SCons archives and the final link without an engine source tree."""

import json
import os
import subprocess
import tempfile
from pathlib import Path

import engine_linux


def _archives(staging):
    return [
        json.loads(p.read_bytes()) for p in sorted((staging / "archives").rglob("*.json"))
    ]


def _write_archive(request, item, directory, indices):
    name = item["output"]
    tree = Path(request["archive_plan"])
    command = tree / "commands" / (name + ".json")
    command.parent.mkdir(parents=True, exist_ok=True)
    inputs = {}
    members = []
    for path in item["sources"]:
        obj = os.path.normpath(directory + "/" + path)
        if obj not in indices:
            raise ValueError(f"{name}: unsupported archive member {path}")
        members.append(indices[obj])
        inputs[obj] = str(Path(request["objects"]) / obj)
    markers = tree / "inputs" / name
    markers.mkdir(parents=True)
    for start in range(0, len(members), 32):
        (markers / ",".join(map(str, members[start : start + 32]))).touch()
    command.write_text(
        json.dumps(
            dict(
                item,
                inputs=inputs,
                directory=directory,
                schema=1,
                sdk_identity=request.get("sdk_identity"),
                artifact=str(Path(request["libraries"]) / name),
            ),
            sort_keys=True,
        )
    )


def _direct_objects(link, archives):
    members = {obj for item in archives for obj in item["sources"]}
    direct = [path for path in link["sources"] if path.endswith(".o")]
    if members.intersection(direct):
        raise ValueError(
            "an object cannot be both an archive member and a direct link input"
        )
    return direct


def _index_members(staging, direct):
    root = staging / "records"
    objects = sorted(
        p.relative_to(root).as_posix().removesuffix(".json")
        for p in root.rglob("*.json")
        if json.loads(p.read_bytes())["output"] not in direct
    )
    return {obj: i for i, obj in enumerate(objects)}


def _link_inputs(request, archives, directory):
    direct = request["direct_objects"]
    inputs = {
        item["output"]: str(Path(request["libraries"]) / item["output"])
        for item in archives
    }
    for path in direct:
        inputs[path] = str(Path(request["direct"]) / directory / path)
    return inputs


def write_products(request, staging, source, version):
    program = staging / "program.json"
    if not program.is_file():
        raise ValueError("incremental build requires one native Godot executable")
    link = json.loads(program.read_bytes())
    directory = source.relative_to(staging).as_posix()
    archives = _archives(staging)
    direct = _direct_objects(link, archives)
    request["direct_objects"] = direct
    indices = _index_members(staging, direct)
    Path(request["archive_plan"]).mkdir(exist_ok=True)
    for item in archives:
        _write_archive(request, item, directory, indices)
    link.update(
        schema=1,
        inputs=_link_inputs(request, archives, directory),
        version=version,
        artifacts=request["artifacts"],
        version_file=request["version_file"],
        linux_toolchain=request.get("linux_toolchain"),
        use_llvm=request["options"].get("use_llvm") == "yes",
        sdk_identity=request.get("sdk_identity"),
    )
    Path(request["link_request"]).write_text(json.dumps(link, sort_keys=True))


def mount(root, inputs):
    for relative, actual in inputs.items():
        path = root / relative
        if ".." in Path(relative).parts or Path(relative).is_absolute():
            raise ValueError(f"input outside the engine tree: {relative}")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.symlink_to(Path(actual).absolute())


def _output(cwd, name):
    if Path(name).is_absolute() or ".." in Path(name).parts:
        raise ValueError(f"output outside the engine tree: {name}")
    path = cwd / name
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def archive(request):
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as temp:
        root = Path(temp)
        mount(root, request["inputs"])
        cwd = root / request["directory"]
        output = _output(cwd, request["output"])
        for command in request["commands"]:
            args = [arg.replace("@STAGING@", temp) for arg in command]
            subprocess.run(
                args, cwd=cwd, check=True, env=dict(os.environ, ZERO_AR_DATE="1")
            )
        output.replace(request["artifact"])


def _apple_closure(closure, outputs, cwd):
    response = Path(outputs["engine_link_args"])
    response.write_text("\n".join(closure["system"]) + "\n")
    archive = Path(outputs["engine_archive"]).absolute()
    subprocess.run(
        ["xcrun", "libtool", "-static", "-o", archive, *closure["native"]],
        cwd=cwd,
        check=True,
        env=dict(os.environ, ZERO_AR_DATE="1"),
    )
    exports = subprocess.check_output(["xcrun", "nm", "-gU", archive], text=True)
    if sum(line.endswith(" T _main") for line in exports.splitlines()) != 1:
        raise ValueError("the macOS closure must contain exactly one native main")


def link(request):
    outputs = request["artifacts"]
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as temp:
        cwd = Path(temp)
        mount(cwd, request["inputs"])
        executable = _output(cwd, request["output"])
        args = [arg.replace("@STAGING@", temp) for arg in request["arguments"]]
        if request["linux_toolchain"]:
            tools = engine_linux.compilers(
                request["linux_toolchain"], cwd, request["use_llvm"]
            )
            if args[0] != str(tools["LINK"]):
                raise ValueError("expected the declared Linux linker")
        subprocess.run(args, cwd=cwd, check=True)
        if "engine_archive" in outputs:
            _apple_closure(request["closure"], outputs, cwd)
        executable.replace(outputs["executable"])
    Path(request["version_file"]).write_text(
        json.dumps({"schema": 1, "version": request["version"]}) + "\n"
    )
