"""Collect the runtime files produced by an isolated Godot import."""

import json
import re
import tempfile
from pathlib import Path

from autoload_rules_godot_tools.editor_config import _cfg_string, _sections
from autoload_rules_godot_tools.editor_process import _prepare
from autoload_rules_godot_tools.editor_view import _digest, _rel, _view, _write_json
from autoload_rules_godot_tools.pack import validate_capability_ids, validate_profile


def _remap_path(key):
    return key == "path" or key.startswith("path.")


def _texture_payload_formats(remap):
    actual = {key.removeprefix("path.") for key in remap if key.startswith("path.")}
    for key, value in remap.items():
        if not _remap_path(key):
            continue
        match = re.search(r"\.(s3tc|bptc|etc2|astc)\.ctex$", _cfg_string(value))
        if match:
            actual.add(match[1])
    return actual


def _check_texture_sidecar(path, settings, profile):
    remap = settings.get("remap", {})
    if remap.get("importer") != '"texture"':
        return
    requested = set(profile["texture_formats"])
    allowed = requested.copy()
    if "s3tc_bptc" in requested:
        allowed.update(("s3tc", "bptc"))
    if "etc2_astc" in requested:
        allowed.update(("etc2", "astc"))
    if unexpected := sorted(_texture_payload_formats(remap) - allowed):
        raise ValueError(
            f"{path}: stock texture importer produced formats {unexpected} outside the selected "
            f"texture_formats {sorted(requested)}. Its host VRAM fallback cannot honor this profile. "
            "Choose a profile that includes the emitted formats or use a portable import mode."
        )


def _runtime_paths(settings, path):
    remap = settings.get("remap", {})
    if remap.get("valid") == "false" or remap.get("importer") in {'"keep"', '"skip"'}:
        raise ValueError(f"import root {path} has no runtime representation")
    dests = {_cfg_string(value) for key, value in remap.items() if _remap_path(key)}
    deps = settings.get("deps", {})
    if "dest_files" in deps:
        dests.update(re.findall(r'"(res://[^"]+)"', deps["dest_files"]))
    if not dests:
        raise ValueError(f"import root {path} produced no runtime payload")
    return sorted(dests)


def _import_members(root, path, profile):
    source = root / _rel(path, scheme=True)
    sidecar = source.with_name(source.name + ".import")
    if not sidecar.is_file():
        raise ValueError(
            f"import root {path} produced no .import sidecar; no importer is active"
        )
    settings = _sections(sidecar)
    _check_texture_sidecar(path, settings, profile)
    members = [(path + ".import", sidecar)]
    for dest in _runtime_paths(settings, path):
        f = root / _rel(dest, scheme=True)
        if not f.is_file() or not f.resolve().is_relative_to(root.resolve()):
            raise ValueError(
                f"import root {path} references missing or escaping output {dest}"
            )
        members.append((dest, f))
    return members


def _authored_sidecars(root, roots, installed):
    inputs = {}
    for path in roots:
        sidecar_path = path + ".import"
        if sidecar_path in installed:
            before = root / _rel(sidecar_path, scheme=True)
            inputs[sidecar_path] = {
                "owners": sorted(installed[sidecar_path][1]),
                "sha256": _digest(before.read_bytes()),
            }
    return inputs


def _import_output(root, roots, profile):
    output = {}
    for path in roots:
        for dest, src in _import_members(root, path, profile):
            data = src.read_bytes()
            if output.setdefault(dest, data) != data:
                raise ValueError(f"multiple roots produce different data for {dest}")
    return output


def _write_import_members(tree, output, inputs):
    records = []
    for dest, data in sorted(output.items()):
        rel = _rel(dest, scheme=True)
        out = tree / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
        record = dict(path=dest, file=rel, sha256=_digest(data))
        if dest in inputs:
            record["replaces"] = inputs[dest]
        records.append(record)
    return records


def import_project(request, *, sandbox_roots=None):
    validate_profile(request["profile"])
    validate_capability_ids(request["requires"])
    resolve = lambda value: Path(value).absolute()
    tree, manifest = resolve(request["tree"]), resolve(request["manifest"])
    with tempfile.TemporaryDirectory(prefix="godot-import-", dir=Path.cwd()) as temp:
        base = Path(temp)
        root = base / "project"
        installed, _ = _view(
            root, request, resolve, "import", sandbox_roots=sandbox_roots
        )
        inputs = _authored_sidecars(root, request["roots"], installed)
        _prepare(
            resolve(request["editor"]),
            root,
            base / "home",
            request,
            resolve,
            {
                "RULES_GODOT_CONTENT_PROFILE": json.dumps(
                    request["profile"], sort_keys=True
                )
            },
        )
        tree.mkdir(parents=True, exist_ok=True)
        output = _import_output(root, request["roots"], request["profile"])
        records = _write_import_members(tree, output, inputs)
        _write_json(manifest, {"schema": 1, "entries": records})
