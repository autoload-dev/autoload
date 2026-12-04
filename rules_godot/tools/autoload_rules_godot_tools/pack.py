"""Compose base and add-on PCKs from declared Godot project content."""

import json
import re
from pathlib import Path

from autoload_rules_godot_tools.pack_inputs import collect as collect
from autoload_rules_godot_tools.pack_inputs import manifest_entries as manifest_entries
from autoload_rules_godot_tools.pack_inputs import (
    sandbox_roots_for_request as sandbox_roots_for_request,
)
from autoload_rules_godot_tools.pack_inventory import (
    _validate_symbols,
    inventory_for,
    read_inventory,
    validate_references,
)
from autoload_rules_godot_tools.pack_metadata import base_metadata as base_metadata
from autoload_rules_godot_tools.pack_schema import (
    DESKTOP_TEXTURE_FORMATS as DESKTOP_TEXTURE_FORMATS,
)
from autoload_rules_godot_tools.pack_schema import (
    MOBILE_TEXTURE_FORMATS as MOBILE_TEXTURE_FORMATS,
)
from autoload_rules_godot_tools.pack_schema import (
    digest,
    validate_capability_ids,
    validate_profile,
)
from autoload_rules_godot_tools.pack_schema import relative as relative
from autoload_rules_godot_tools.pack_schema import uri as uri
from autoload_rules_godot_tools.pack_script import _CFG_STRING as _CFG_STRING
from autoload_rules_godot_tools.pack_script import _GD_TOKEN as _GD_TOKEN
from autoload_rules_godot_tools.pack_script import _literal as _literal
from autoload_rules_godot_tools.pack_symbols import _settings, symbols
from autoload_rules_godot_tools.pck import inspect_pck as inspect_pck
from autoload_rules_godot_tools.pck import write_pck


def _verify_declared_features(header, declaration_count, tags):
    problem = "project.godot _custom_features conflicts with the pack profile"
    values = [value for _, key, value in _settings(header) if key == "_custom_features"]
    if declaration_count != 1 or len(values) != 1:
        raise ValueError(problem)
    declared_tags = values[0].split(",") if values[0] else []
    if sorted(declared_tags) != sorted(tags):
        raise ValueError(problem)


def _insert_project_features(data, header, tags):
    # Godot reads _custom_features from the root section as a single string.
    newline = b"\r\n" if b"\r\n" in data else b"\n"
    position = len(header.encode("utf-8")) + (
        3 if data.startswith(b"\xef\xbb\xbf") else 0
    )
    prefix = data[:position]
    if header and not prefix.endswith(b"\n"):
        prefix += newline
    declaration = "_custom_features=" + json.dumps(
        ",".join(sorted(tags)), ensure_ascii=False
    )
    return prefix + declaration.encode("utf-8") + newline + data[position:]


def _project_feature_tags(data, tags):
    text = data.decode("utf-8-sig")
    first_section = re.search(r"(?m)^[^\S\r\n]*\[", text)
    header = text[: first_section.start()] if first_section else text
    declarations = re.findall(r"(?m)^[^\S\r\n]*_custom_features[^\S\r\n]*=", header)
    if declarations:
        _verify_declared_features(header, len(declarations), tags)
        return data
    return _insert_project_features(data, header, tags) if tags else data


def _logical_namespace(paths):
    logical_paths = set(paths)
    for path in paths:
        for ending in (".import", ".remap"):
            if path.endswith(ending):
                logical_paths.add(path.removesuffix(ending))
    return logical_paths


def _validate_dlc_profile(profile, base_profile):
    if base_profile["script_mode"] != profile["script_mode"]:
        raise ValueError("DLC profile differs from base inventory")
    for field in ("feature_tags", "texture_formats"):
        if set(base_profile[field]) != set(profile[field]):
            raise ValueError("DLC profile differs from base inventory")


def _base_inventory(against, profile):
    prior = read_inventory(against)
    if "against" in prior:
        raise ValueError("against must name a base inventory, not a DLC inventory")
    base_paths = {e["path"] for e in prior["entries"]}
    if not base_paths.intersection(("res://project.godot", "res://project.binary")):
        raise ValueError("released base inventory does not contain project settings")
    _validate_dlc_profile(profile, prior["profile"])
    return prior, base_paths


def _dlc_visibility(base, available, scanned):
    prior, base_paths = base
    uids, classes, _ = scanned
    collisions = (
        (_logical_namespace(base_paths) & _logical_namespace(available))
        | (prior["uids"].keys() & uids)
        | (prior["global_classes"].keys() & classes)
    )
    if collisions:
        raise ValueError(f"DLC overrides existing paths or symbols: {sorted(collisions)}")
    if available.intersection(("res://project.godot", "res://project.binary")):
        raise ValueError("DLC cannot introduce project settings")
    return available | base_paths, dict(uids, **prior["uids"])


def _add_dlc_metadata(payloads, owners, prior, scanned):
    uids, classes, _ = scanned
    # Godot 4.7 reloads these shared indices on mount. Emit an index only
    # when extending it, keeping the entries from the released base.
    merged = base_metadata(
        dict(prior["uids"], **uids), dict(prior["global_classes"], **classes), []
    )
    for name, additions in [
        (".godot/uid_cache.bin", uids),
        (".godot/global_script_class_cache.cfg", classes),
    ]:
        if additions:
            dest = "res://" + name
            payloads[dest], owners[dest] = merged[name], ["rules_godot"]


def _add_base_metadata(payloads, owners, profile, scanned):
    config = "res://project.godot"
    if config not in payloads:
        raise ValueError("missing project.godot")
    payloads[config] = _project_feature_tags(payloads[config], profile["feature_tags"])
    uids, classes, _ = scanned
    extensions = [p for p in payloads if p.endswith(".gdextension")]
    for name, data in base_metadata(uids, classes, extensions).items():
        dest = "res://" + name
        if dest in payloads:
            raise ValueError(f"reserved pack metadata path: {dest}")
        payloads[dest], owners[dest] = data, ["rules_godot"]


def _validate_content(spec, payloads, owners, context):
    if not spec:
        return
    from autoload_rules_godot_tools.content_validation import ContentValidation

    prior, scanned = context
    validation = ContentValidation(spec)
    validation.dependencies(owners, payloads.__getitem__, scanned=scanned)
    validation.scripts(
        owners,
        spec.get("editor"),
        payloads=payloads,
        base_inventory=prior,
        bindings=spec.get("bindings", ()),
    )
    validation.finish()


def _validate_pack_references(refs, owners, visibility, against):
    available, visible_uids = visibility
    hint = (
        "Add the target that provides the resource to the referring target's deps, "
        "or correct the reference to match the resource's res:// path or UID."
    )
    if against:
        hint += " For a resource shipped in the base, use an against inventory that contains it."
    validate_references(refs, available, visible_uids, owners=owners, missing_hint=hint)


def _check_pack_script_mode(profile, files):
    if profile["script_mode"] == "bytecode" and any(p.endswith(".gd") for p in files):
        raise ValueError(
            "bytecode from source scripts requires godot_export_pack and the matching script export preset"
        )


def _prepare_pack(payloads, owners, request, scanned):
    uids, classes, refs = scanned
    available = set(payloads)
    _validate_symbols(available, uids, classes)
    prior = None
    against = request["against"]
    profile = request["profile"]
    if against:
        prior, base_paths = _base_inventory(against, profile)
        visibility = _dlc_visibility((prior, base_paths), available, scanned)
        _add_dlc_metadata(payloads, owners, prior, scanned)
    else:
        visibility = available, uids
        _add_base_metadata(payloads, owners, profile, scanned)
    _validate_pack_references(refs, owners, visibility, against)
    _validate_content(request.get("validation"), payloads, owners, (prior, scanned))
    return prior


def _write_pack(request, payloads, inventory):
    write_pck(request["pck"], payloads)
    inventory["pck_sha256"] = digest(Path(request["pck"]).read_bytes())
    Path(request["inventory"]).write_text(
        json.dumps(inventory, sort_keys=True, indent=2) + "\n"
    )


def pack(request, *, sandbox_roots=None):
    files, owners = collect(request, sandbox_roots=sandbox_roots)
    profile = request["profile"]
    validate_profile(profile)
    validate_capability_ids(request["requires"])
    payloads = {p: f.read_bytes() for p, f in files.items()}
    _check_pack_script_mode(profile, files)
    scanned = symbols(payloads)
    prior = _prepare_pack(payloads, owners, request, scanned)
    inventory = inventory_for(
        payloads,
        owners,
        profile,
        request["requires"],
        validate_ownership=prior is None,
        scanned=scanned,
    )
    if prior is not None:
        uids, classes, _ = scanned
        inventory.update(against=prior["pck_sha256"], uids=uids, global_classes=classes)
    _write_pack(request, payloads, inventory)
