"""Produce and validate a pack with a declared Godot export preset."""

import hashlib
import io
import json
import re
import shutil
import struct
import tempfile
from pathlib import Path

from autoload_rules_godot_tools.editor_config import (
    _cfg_string,
    _parse_sections,
    _sections,
)
from autoload_rules_godot_tools.editor_import import _check_texture_sidecar
from autoload_rules_godot_tools.editor_process import _editor_proc, _prepare
from autoload_rules_godot_tools.editor_view import (
    _digest,
    _rel,
    _texture_families,
    _view,
    _write_json,
)
from autoload_rules_godot_tools.pack import validate_capability_ids, validate_profile


def _check_script_mode(name, values, profile):
    script_mode = int(values.get("script_export_mode", "2"))
    if script_mode not in (0, 1, 2) or (script_mode == 0) != (
        profile["script_mode"] == "text"
    ):
        raise ValueError(
            f"export preset {name!r} script_export_mode conflicts with {profile['script_mode']}"
        )


def _check_preset_options(name, values, profile):
    _check_script_mode(name, values, profile)
    tags = {
        t.strip()
        for t in _cfg_string(values.get("custom_features", '""')).split(",")
        if t.strip()
    }
    if tags != set(profile["feature_tags"]):
        raise ValueError(
            f"export preset {name!r} custom_features conflict with profile: {sorted(tags)}"
        )
    for key in ("encrypt_pck", "encrypt_directory", "seed"):
        if values.get(key, "false") not in {"false", "0"}:
            raise ValueError(
                f"export preset {name!r} must emit an inspectable, unencrypted pack ({key})"
            )


def _check_preset_textures(name, options, profile):
    expected = _texture_families(set(profile["texture_formats"]))
    desktop = (
        "texture_format/s3tc_bptc",
        "vram_texture_compression/for_desktop",
        "texture_format/s3tc",
    )
    mobile = (
        "texture_format/etc2_astc",
        "vram_texture_compression/for_mobile",
        "texture_format/etc2",
    )
    for enabled, keys in zip(expected, (desktop, mobile)):
        actual = next((options[k] == "true" for k in keys if k in options), False)
        if actual != enabled:
            raise ValueError(f"export preset {name!r} {keys[0]} conflicts with profile")


def _preset_profile(path, name, profile):
    sections = _sections(path)
    matches = [
        (section, values)
        for section, values in sections.items()
        if re.fullmatch(r"preset\.\d+", section)
        and _cfg_string(values.get("name", '""')) == name
    ]
    if len(matches) != 1:
        raise ValueError(f"expected exactly one export preset named {name!r}")
    section, values = matches[0]
    _check_preset_options(name, values, profile)
    _check_preset_textures(name, sections.get(section + ".options", {}), profile)


def _encode_uid(number):
    if number >= 2**63:
        raise ValueError(f"Godot UID outside the 63-bit range: {number}")
    alphabet = "abcdefghijklmnopqrstuvwxy012345678"
    chars = []
    while number:
        number, remainder = divmod(number, len(alphabet))
        chars.append(alphabet[remainder])
    return "uid://" + ("".join(reversed(chars)) or "a")


def _stable_uid(logical):
    """Use a content-path-derived 63-bit ID for unpinned staged resources."""
    number = (
        int.from_bytes(
            hashlib.sha256(("rules_godot/export_uid/v1:" + logical).encode()).digest()[
                :8
            ],
            "little",
        )
        >> 1
    )
    return _encode_uid(number)


def _seed_text_resource_uid(source, rel):
    text = source.read_text(encoding="utf-8-sig")
    header = text.split("\n", 1)[0].strip()
    if not re.fullmatch(r"\[gd_(?:scene|resource) .*\]", header):
        return
    if re.search(r'\buid="uid://', header):
        return
    end = text.index("]")
    source.write_text(
        text[:end] + f' uid="{_stable_uid(rel)}"' + text[end:],
        encoding="utf-8",
    )


def _seed_script_uid(source, rel):
    uid = source.with_name(source.name + ".uid")
    if not uid.exists():
        uid.write_text(_stable_uid(rel) + "\n", encoding="utf-8")


def _seed_export_uids(root):
    # Godot assigns missing UIDs randomly. Keep checked-in IDs intact and
    # supply deterministic defaults only in this isolated build view.
    for source in sorted(root.rglob("*")):
        if not source.is_file():
            continue
        rel = source.relative_to(root).as_posix()
        if source.suffix in {".gd", ".gdshader", ".gdshaderinc"}:
            _seed_script_uid(source, rel)
        elif source.suffix in {".tscn", ".tres"}:
            _seed_text_resource_uid(source, rel)


def _read_exact(handle, size):
    contents = handle.read(size)
    if len(contents) != size:
        raise ValueError("truncated Godot export metadata")
    return contents


def _u32(handle):
    return struct.unpack("<I", _read_exact(handle, 4))[0]


def _blob(handle):
    return _read_exact(handle, _u32(handle))


def _settings_binary(data):
    stream = io.BytesIO(data)
    if _read_exact(stream, 4) != b"ECFG":
        raise ValueError("unrecognized Godot project.binary")
    records = {}
    for _ in range(_u32(stream)):
        key = _blob(stream).decode("utf-8")
        if key in records:
            raise ValueError(f"duplicate project setting {key}")
        records[key] = _blob(stream)
    if stream.read(1):
        raise ValueError("trailing bytes in Godot project.binary")
    return records


def _variant_string(data):
    stream = io.BytesIO(data)
    if _u32(stream) != 4:  # Variant::STRING
        raise ValueError("expected binary project setting of type String")
    return _blob(stream).decode("utf-8")


def _project_references(settings):
    for key, value in settings.items():
        if key != "application/run/main_scene" and not key.startswith(
            ("application/run/main_scene.", "autoload/", "autoload_prepend/")
        ):
            continue
        resource = _variant_string(value).removeprefix("*")
        if resource:
            yield {"source": "res://project.binary", "path": resource, "kind": "static"}


def _binary_references(settings, feature_tags):
    tags = settings.get("_custom_features")
    actual_tags = set(_variant_string(tags).split(",")) if tags is not None else set()
    if not set(feature_tags) <= actual_tags:
        raise ValueError(
            "exported PCK is missing custom feature tags declared in its profile"
        )
    return _project_references(settings)


def _read_export_metadata(inventory, payloads, owners):
    from autoload_rules_godot_tools.pack import validate_references

    if "res://project.binary" in payloads:
        settings = _settings_binary(payloads["res://project.binary"])
        inventory["references"].extend(
            _binary_references(settings, inventory["profile"]["feature_tags"])
        )
    validate_references(
        inventory["references"],
        payloads,
        inventory["uids"],
        owners=owners,
        missing_hint="Add the target that provides the resource to the project content's deps. "
        "If the resource is already declared, include it in the export preset or correct the reference.",
    )
    inventory["references"].sort(key=lambda row: (row["source"], row["path"]))


def _stage_prepared_payload(root, name, data):
    member = root / _rel(name, scheme=True)
    member.parent.mkdir(parents=True, exist_ok=True)
    member.write_bytes(data)
    if name.endswith(".import"):
        # Godot recognizes the staged sidecar directly, even with no
        # importer plugin active. A raw source would start reimporting.
        raw = root / _rel(name.removesuffix(".import"), scheme=True)
        raw.unlink(missing_ok=True)


def _prepared_export_inputs(root, manifest_specs, installed, sandbox_roots):
    """Provide ready runtime resources to hooks without rerunning importers."""
    from autoload_rules_godot_tools.pack import collect

    if not manifest_specs:
        return {}, {}
    manifests = {"entries": [], "manifests": manifest_specs}
    prepared, _ = collect(manifests, sandbox_roots=sandbox_roots)
    # Reuse pack's exact owner-and-digest replacement rules for authored
    # sidecars. Other resources cannot be replaced by an import.
    for name in prepared.keys() & installed.keys():
        source, owners = installed[name]
        manifests["entries"].extend(
            {"file": str(source), "path": name, "owner": owner}
            for owner in sorted(owners)
        )
    compiled, owners = collect(manifests, sandbox_roots=sandbox_roots)
    reserved = {
        "res://project.godot",
        "res://project.binary",
        "res://export_presets.cfg",
        "res://.godot/uid_cache.bin",
        "res://.godot/global_script_class_cache.cfg",
        "res://.godot/extension_list.cfg",
    }
    if compiled.keys() & reserved:
        raise ValueError(
            f"prepared import claims reserved export paths: {sorted(compiled.keys() & reserved)}"
        )
    payloads = {name: path.read_bytes() for name, path in compiled.items()}
    for name, data in payloads.items():
        _stage_prepared_payload(root, name, data)
    return payloads, owners


def _merge_exported_imports(payloads, owners, prepared_imports, request):
    from autoload_rules_godot_tools.pack import base_metadata, inventory_for

    prepared, prepared_owners = prepared_imports
    for name, data in prepared.items():
        if name in payloads and payloads[name] != data:
            raise ValueError(
                f"{name}: Godot export output conflicts with the prepared import owned by {prepared_owners[name]}"
            )
        payloads[name] = data
        owners[name] = prepared_owners[name]
    if prepared:
        import_uids = inventory_for(
            payloads, owners, request["profile"], request["requires"]
        )["uids"]
        cache_name = "res://.godot/uid_cache.bin"
        payloads[cache_name] = base_metadata(import_uids, {}, [])[".godot/uid_cache.bin"]
        owners.setdefault(
            cache_name,
            sorted({owner for labels in prepared_owners.values() for owner in labels}),
        )


def _stage_export_inputs(request, base, resolve):
    """Stage hook inputs outside res:// and return the corresponding editor environment."""
    # Extra inputs are not implicitly part of res:// or exported. A hook
    # can read them using the separately declared rules-godot input root.
    for item in request["extra_inputs"]:
        src = resolve(item["file"])
        rel = item["path"]
        rel = "external/" + rel[3:] if rel.startswith("../") else rel
        dst = base / "inputs" / _rel(rel)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
    (base / "inputs").mkdir(exist_ok=True)
    return {
        "RULES_GODOT_EXPORT_INPUTS": str(base / "inputs"),
        "RULES_GODOT_CONTENT_PROFILE": json.dumps(request["profile"], sort_keys=True),
    }


def _check_export_payloads(payloads, profile):
    """Check the exported project configuration and script format before merging imports."""
    if "res://project.binary" not in payloads and "res://project.godot" not in payloads:
        raise ValueError("export pack has no ProjectSettings")
    text = profile["script_mode"] == "text"
    unexpected = ".gdc" if text else ".gd"
    if any(name.endswith(unexpected) for name in payloads):
        raise ValueError(
            f"{profile['script_mode']} profile export produced {unexpected} payloads"
        )


def _validate_export_sources(request, root, installed, resolve):
    """Validate the authored sources in the export view, when the request enables it."""
    if not (spec := request.get("validation")):
        return
    from autoload_rules_godot_tools.content_validation import ContentValidation

    validation = ContentValidation(spec)
    owners = {name: sorted(installed[name][1]) for name in installed}
    validation.dependencies(
        owners, lambda name: (root / _rel(name, scheme=True)).read_bytes()
    )
    validation.scripts(
        owners,
        resolve(request["editor"]),
        root=root,
        bindings=request["bindings"],
    )
    validation.finish()


def _describe_export(pck, request, installed, prepared_imports):
    from autoload_rules_godot_tools.pack import inspect_pck, inventory_for, write_pck

    payloads = inspect_pck(pck)
    profile = request["profile"]
    _check_export_payloads(payloads, profile)
    owners = {
        name: sorted(installed[name][1]) if name in installed else [request["owner"]]
        for name in payloads
    }
    _merge_exported_imports(payloads, owners, prepared_imports, request)
    for name, data in payloads.items():
        if name.endswith(".import"):
            _check_texture_sidecar(
                name.removesuffix(".import"),
                _parse_sections(data.decode("utf-8-sig")),
                profile,
            )
    prepared, _ = prepared_imports
    if prepared:
        write_pck(pck, payloads)
    inventory = inventory_for(payloads, owners, profile, request["requires"])
    _read_export_metadata(inventory, payloads, owners)
    inventory["pck_sha256"] = _digest(pck.read_bytes())
    return inventory


def export_pack(request, *, sandbox_roots=None):
    validate_profile(request["profile"])
    validate_capability_ids(request["requires"])
    resolve = lambda value: Path(value).absolute()
    _preset_profile(resolve(request["presets"]), request["preset"], request["profile"])
    with tempfile.TemporaryDirectory(prefix="godot-export-", dir=Path.cwd()) as temp:
        base = Path(temp)
        root = base / "project"
        installed, _ = _view(
            root, request, resolve, "export", sandbox_roots=sandbox_roots
        )
        prepared_imports = _prepared_export_inputs(
            root,
            request.get("imported_manifests", []),
            installed,
            sandbox_roots,
        )
        _seed_export_uids(root)
        export_preset = root / "export_presets.cfg"
        if export_preset.exists():
            raise ValueError("export_presets.cfg is reserved for the presets attribute")
        shutil.copyfile(resolve(request["presets"]), export_preset)
        extra_env = _stage_export_inputs(request, base, resolve)
        _prepare(
            resolve(request["editor"]), root, base / "home", request, resolve, extra_env
        )
        pck = base / "export.pck"
        _editor_proc(
            resolve(request["editor"]),
            [
                "--headless",
                "--path",
                str(root),
                "--export-pack",
                request["preset"],
                str(pck),
            ],
            base / "home",
            extra_env=extra_env,
        )
        inv = _describe_export(pck, request, installed, prepared_imports)
        _validate_export_sources(request, root, installed, resolve)
        shutil.copyfile(pck, resolve(request["pck"]))
        _write_json(resolve(request["inventory"]), inv)
