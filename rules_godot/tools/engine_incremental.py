"""Turn SCons's scanned dependencies into a Bazel action template input tree."""

import json
import shutil
import subprocess
import tempfile
from contextlib import suppress
from pathlib import Path

import engine_linux


def configure(request, phase, staging, environment):
    environment["RULES_GODOT_STAGING"] = str(staging)
    if phase == "engine-prepare":
        environment["RULES_GODOT_RECORDS"] = str(staging / "records")
    else:
        environment["RULES_GODOT_OBJECTS"] = str(Path(request["objects"]).absolute())


def _publish(source, dest):
    # SCons has exited. The private staged copies now live only until cleanup.
    # A symlink must be materialized before its target disappears.
    if not source.is_symlink():
        # Fall back to copying across filesystems and on read-only mounts.
        with suppress(OSError):
            dest.hardlink_to(source)
            return
    shutil.copyfile(source, dest)


def _stage_files(records, staging, plan):
    files = sorted({path for item in records.values() for path in item["inputs"]})
    for path in files:
        dest = plan / "files" / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        _publish(staging / path, dest)
    return {path: i for i, path in enumerate(files)}


def _markers(directory, indices):
    # The template can inspect paths only. Pack indices into bounded filenames
    # so a large translation unit does not cost one empty file per header.
    directory.mkdir(parents=True)
    for start in range(0, len(indices), 32):
        (directory / ",".join(map(str, indices[start : start + 32]))).touch()


def write_plan(request, staging, source):
    root = staging / "records"
    records = {
        path.relative_to(root).as_posix().removesuffix(".json"): json.loads(
            path.read_bytes()
        )
        for path in root.rglob("*.json")
    }
    if not records:
        raise ValueError("incremental engine build found no native objects")
    plan = Path(request["plan"])
    indices = _stage_files(records, staging, plan)
    for obj, record in records.items():
        inputs = [indices[path] for path in record.pop("inputs")]
        _markers(plan / "inputs" / obj, inputs)
        command = plan / "commands" / (obj + ".json")
        command.parent.mkdir(parents=True, exist_ok=True)
        record.update(
            schema=1,
            root=str(plan / "files"),
            directory=source.relative_to(staging).as_posix(),
            object=str(Path(request["objects"]) / obj),
            linux_toolchain=request.get("linux_toolchain"),
            sdk_identity=request.get("sdk_identity"),
            use_llvm=request["options"].get("use_llvm") == "yes",
        )
        command.write_text(json.dumps(record, sort_keys=True))


def _linux_compiler(request, temp, program):
    tools = engine_linux.compilers(
        request["linux_toolchain"], Path(temp), request["use_llvm"]
    )
    for role in ("CC", "CXX"):
        tool = tools.get(role)
        if tool and program == "@STAGING@/" + tool.name:
            return str(tool)
    raise ValueError(f"unrecognized Linux compiler {program!r}")


def compile_object(request):
    """Run one recorded compile with the action's own execroot and toolchain."""
    root = Path(request["root"]).absolute()
    output = Path(request["object"]).absolute()
    args = request["arguments"].copy()
    output_index = args.index("-o") + 1
    if args[output_index] != request["output"]:
        raise ValueError("unexpected SCons object output")
    args[output_index] = str(output)
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as temp:
        if request["linux_toolchain"]:
            args[0] = _linux_compiler(request, temp, args[0])
        args = [arg.replace("@STAGING@", str(root)) for arg in args]
        subprocess.run(args, cwd=root / request["directory"], check=True)
