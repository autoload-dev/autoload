"""Godot editor-based producers and isolated application/test views."""

import argparse
import hashlib
import io
import json
import os
import platform
import re
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import xml.etree.ElementTree as ET
from contextlib import suppress
from pathlib import Path

from autoload_rules_godot_tools.godot_version import version_matches
from autoload_rules_godot_tools.pack import (
    DESKTOP_TEXTURE_FORMATS,
    MOBILE_TEXTURE_FORMATS,
    manifest_entries,
    validate_capability_ids,
    validate_profile,
)


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _write_json(path, value):
    Path(path).write_text(
        json.dumps(value, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )


def _rel(path, scheme=False):
    if scheme:
        if not path.startswith("res://"):
            raise ValueError(f"expected a res:// path: {path!r}")
        path = path[6:]
    if any(p in {"", ".", ".."} for p in path.split("/")) or ":" in path or "\\" in path:
        raise ValueError(f"invalid project path: {path!r}")
    return path


def _cfg_line(line, depth=0):
    """Remove unquoted comments and count open Variant delimiters."""
    quoted = escaped = False
    for i, char in enumerate(line):
        if quoted:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quoted = False
        elif char == '"':
            quoted = True
        elif char in ";#":
            return line[:i].rstrip(), depth
        elif char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
    return line.rstrip(), depth


def _parse_sections(text):
    sections = {}
    section = sections.setdefault("", {})
    depth = 0
    for line in text.splitlines():
        fixed, new_depth = _cfg_line(line.strip(), depth)
        if depth:
            value += "\n" + fixed
            if new_depth == 0:
                section[key] = value
        elif fixed.startswith("[") and fixed.endswith("]"):
            section = sections.setdefault(fixed[1:-1], {})
        elif "=" in fixed:
            key, value = (part.strip() for part in fixed.split("=", 1))
            if new_depth == 0:
                section[key] = value
        depth = new_depth
    return sections


def _sections(path):
    return _parse_sections(path.read_text(encoding="utf-8-sig"))


def _cfg_string(value):
    return json.loads(value)


def _set_settings(path, changes):
    """Change exact section+key pairs without reserializing Godot Variant values."""
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    for name, updates in changes.items():
        updates = dict(updates)
        header = f"[{name}]"
        if header not in lines:
            lines += ["", header]
        start = lines.index(header) + 1
        end = next(
            (
                i
                for i in range(start, len(lines))
                if re.fullmatch(r"\[[\w/.-]+\]", lines[i])
            ),
            len(lines),
        )
        fixed = []
        skipping = 0
        for line in lines[start:end]:
            if skipping:
                _, skipping = _cfg_line(line, skipping)
                continue
            if re.match(r"^\s*[^;#\s][^=]*=", line):
                key, value = (part.strip() for part in line.split("=", 1))
                if key in updates:
                    fixed.append(f"{key}={updates.pop(key)}")
                    _, skipping = _cfg_line(value)
                    continue
            fixed.append(line)
        lines[start:end] = [f"{k}={v}" for k, v in updates.items()] + fixed
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _runfile(value):
    directory = os.environ.get("RUNFILES_DIR") or os.environ.get("TEST_SRCDIR")
    if directory:
        candidate = Path(directory).absolute() / value
        if candidate.exists():
            return candidate
    manifest = os.environ.get("RUNFILES_MANIFEST_FILE")
    if manifest:
        # A TreeArtifact may be represented by one entry for the root.
        for line in Path(manifest).read_text(encoding="utf-8").splitlines():
            if line.startswith(" "):
                key, _, dest = line[1:].partition(" ")
                key, dest = (
                    re.sub(
                        r"\\([snb])", lambda m: {"s": " ", "n": "\n", "b": "\\"}[m[1]], p
                    )
                    for p in (key, dest)
                )
            else:
                key, _, dest = line.partition(" ")
            if key == value:
                return Path(dest or key).absolute()
    raise ValueError(f"runfile not found: {value}")


def _stage(root, request, resolve, *, writeback=False, sandbox_roots=None):
    installed = {}
    editable = {}

    def add(src, logical, owner, edit=None, data=None):
        rel = _rel(logical, scheme=True)
        if rel == ".godot" or rel.startswith(".godot/"):
            raise ValueError(f"{owner}: .godot is reserved in authoring views: {logical}")
        existing = installed.get(logical)
        if existing and existing[0] != src:
            raise ValueError(
                f"duplicate ownership for {logical}: {sorted(existing[1])} vs {owner}"
            )
        if data is None:
            data = src.read_bytes()
        installed.setdefault(logical, (src, set()))[1].add(owner)
        dest = root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        if edit is not None:
            editable[rel] = {"file": _rel(edit), "sha256": _digest(data)}

    for e in request["entries"]:
        add(resolve(e["file"]), e["path"], e["owner"], e.get("edit"))
    if writeback:
        destinations = {}
        for rel, record in editable.items():
            source = record["file"]
            if source in destinations:
                raise ValueError(
                    f"source {source} has two editable paths: res://{destinations[source]} and res://{rel}. "
                    "Map the source to one path for writeback, or run without --view or --sidecars write."
                )
            destinations[source] = rel
    for m in request["manifests"]:
        tree = resolve(m["tree"])
        # Bazel's runfiles tree can symlink the artifact root. Validate all
        # members of that artifact with the usual producer symlink checks.
        if resolve is _runfile:
            tree = tree.resolve()
        for logical, src, data, _ in manifest_entries(
            tree,
            resolve(m["manifest"]),
            m["owner"],
            sandbox_roots=sandbox_roots,
        ):
            add(src, logical, m["owner"], data=data)
    return installed, editable


def _host_identity():
    os_tag = {"Darwin": "macos", "Linux": "linux", "Windows": "windows"}.get(
        platform.system()
    )
    arch = {
        "aarch64": "arm64",
        "AMD64": "x86_64",
        "armv7l": "arm32",
        "i386": "x86_32",
        "i686": "x86_32",
        "x86": "x86_32",
        "ppc64": "ppc64le",
        "rv64": "riscv64",
    }.get(platform.machine(), platform.machine())
    return os_tag, arch


def _env(home, isolated=True):
    env = dict(os.environ)
    env["GODOT_SILENCE_ROOT_WARNING"] = "1"
    if isolated:
        scratch = home / "tmp"
        scratch.mkdir(parents=True, exist_ok=True)
        env.update(
            TMPDIR=str(scratch),
            TMP=str(scratch),
            TEMP=str(scratch),
            HOME=str(home),
            XDG_CONFIG_HOME=str(home / "config"),
            XDG_CACHE_HOME=str(home / "cache"),
            XDG_DATA_HOME=str(home / "data"),
        )
    return env


def _editor_precision(request, resolve, staging):
    if path := request.get("api"):
        identity = json.loads(resolve(path).read_text(encoding="utf-8"))
        if identity.get("precision") in ("single", "double"):
            return identity["precision"]
    # Original schema-1 inspectors do not publish precision. Query the actual
    # editor in an isolated directory before choosing a binding.
    with tempfile.TemporaryDirectory(prefix="godot-precision-", dir=staging) as work:
        home = Path(work)
        subprocess.run(
            [resolve(request["editor"]).absolute(), "--headless", "--dump-extension-api"],
            cwd=home,
            env=_env(home),
            check=True,
            stdout=subprocess.PIPE,
        )
        api = json.loads((home / "extension_api.json").read_text(encoding="utf-8"))
    precision = api.get("header", {}).get("precision")
    if precision not in ("single", "double"):
        raise ValueError("the Godot editor API did not identify its precision")
    return precision


def _identity_versions(request, resolve):
    versions = [request.get("version")]
    for field in ("version_file", "api"):
        if (path := request.get(field)) is not None:
            data = json.loads(resolve(path).read_text(encoding="utf-8"))
            if data.get("schema") != 1 or not isinstance(data.get("version"), str):
                raise ValueError(f"invalid Godot editor identity metadata: {path}")
            versions.append(data["version"])
    return versions


def _install_editor_bindings(root, request, resolve, installed, *, require_all):
    specs = [
        dict(
            binding,
            companions={
                str(resolve(file)): dest
                for file, dest in binding.get("companions", {}).items()
            },
            descriptor=str(resolve(binding["descriptor"])),
            native=str(resolve(binding["native"])),
        )
        for binding in request["bindings"]
    ]
    if require_all or specs:
        host, abi = _host_identity()
        identities = _identity_versions(request, resolve)
        version = next((v for v in identities if v), None)
        descriptors = {name for name in installed if name.endswith(".gdextension")}
        for bound in specs:
            name = bound["path"]
            if name not in descriptors:
                raise ValueError(f"editor binding has no declared descriptor at {name}")
            if (root / _rel(name, scheme=True)).read_bytes() != Path(
                bound["descriptor"]
            ).read_bytes():
                raise ValueError(f"editor binding descriptor bytes disagree at {name}")
            if bound["target_abi"] != abi:
                raise ValueError(
                    f"editor binding ABI {bound['target_abi']} does not match {abi} for {name}"
                )
        observed = {bound["path"] for bound in specs}
        if require_all and observed != descriptors:
            raise ValueError(
                f"missing explicit editor bindings for {sorted(descriptors - observed)}"
            )
        if specs:
            from autoload_rules_godot_tools.bindings import (
                install_bindings,
                native_features,
            )

            tags = native_features(
                host,
                abi,
                "editor",
                precision=_editor_precision(request, resolve, root.parent),
            )
            if abi == "arm32" and platform.machine() == "armv7l":
                tags.extend(["armv7", "armv7a"])
            install_bindings(root, [dict(b, version=version) for b in specs], tags)
            # Load native classes at startup, before Godot scans scripts and plugins.
            cache = root / ".godot"
            cache.mkdir(exist_ok=True)
            (cache / "extension_list.cfg").write_text(
                "\n".join(sorted(observed)) + "\n", encoding="utf-8"
            )


def _texture_families(formats):
    return bool(formats & DESKTOP_TEXTURE_FORMATS), bool(formats & MOBILE_TEXTURE_FORMATS)


def _view(root, request, resolve, mode, *, writeback=False, sandbox_roots=None):
    root.mkdir()
    installed, editable = _stage(
        root,
        request,
        resolve,
        writeback=writeback,
        sandbox_roots=sandbox_roots,
    )
    config = root / "project.godot"
    if request.get("config"):
        data = resolve(request["config"]).read_bytes()
        if config.exists() and config.read_bytes() != data:
            raise ValueError(
                "config and Content Closure supply different project.godot files"
            )
        config.write_bytes(data)
    if not config.exists():
        if mode != "import":
            raise ValueError("project.godot missing from authoring view")
        config.write_text(
            'config_version=5\n\n[application]\nconfig/name="rules_godot import"\n',
            encoding="utf-8",
        )
    plugins = request["plugins"]
    if len(set(plugins)) != len(plugins):
        raise ValueError("duplicate plugin roots in the declared plugin list")
    if mode == "run":
        settings = _sections(config).get("editor_plugins", {})
        enabled = settings.get("enabled", "")
        if enabled:
            active = re.findall(r'"([^"]+)"', enabled)
            undeclared = set(active) - set(plugins)
            if undeclared:
                raise ValueError(
                    f"project.godot enables undeclared plugins: {sorted(undeclared)}"
                )
    elif mode in {"import", "export"}:
        _set_settings(
            config,
            {
                "editor_plugins": {
                    "enabled": "PackedStringArray("
                    + ", ".join(map(json.dumps, plugins))
                    + ")"
                }
            },
        )
    if "profile" in request:
        formats = set(request["profile"]["texture_formats"])
        desktop, mobile = _texture_families(formats)
        _set_settings(
            config,
            {
                "rendering": {
                    "textures/vram_compression/import_s3tc_bptc": str(desktop).lower(),
                    "textures/vram_compression/import_etc2_astc": str(mobile).lower(),
                }
            },
        )
    _install_editor_bindings(
        root, request, resolve, installed, require_all=mode != "test"
    )
    return installed, editable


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
    actual = set()
    for key, value in remap.items():
        if key.startswith("path."):
            actual.add(key.removeprefix("path."))
        if key == "path" or key.startswith("path."):
            match = re.search(r"\.(s3tc|bptc|etc2|astc)\.ctex$", _cfg_string(value))
            if match:
                actual.add(match[1])
    if unexpected := sorted(actual - allowed):
        raise ValueError(
            f"{path}: stock texture importer produced formats {unexpected} outside the selected "
            f"texture_formats {sorted(requested)}. Its host VRAM fallback cannot honor this profile. "
            "Choose a profile that includes the emitted formats or use a portable import mode."
        )


def _editor_proc(editor, args, home, *, extra_env=None):
    home.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [str(editor), *args],
        env=dict(_env(home), **(extra_env or {})),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
    )
    if result.stdout:
        print(result.stdout, end="", flush=True)
    # The pinned macOS editor queries host keychains even for an offline
    # headless import. A restricted worker can deny that query.
    checked = re.sub(
        r'(?m)^ERROR: Condition "ret != noErr" is true\. Returning: ""\n'
        r"[^\S\n]*at: get_system_ca_certificates \(platform/macos/os_macos\.mm:\d+\)\n",
        "",
        result.stdout,
    )
    if result.returncode or re.search(r"(?m)^(?:SCRIPT ERROR|ERROR):", checked):
        raise ValueError(
            f"Godot editor command failed (status {result.returncode}): {' '.join(args)}"
        )


def _verify_version(editor, home, request, resolve):
    # Godot may report optional system libraries on stderr before writing its version.
    actual = subprocess.run(
        [str(editor), "--version"],
        env=_env(home),
        stdout=subprocess.PIPE,
        text=True,
        check=True,
    ).stdout.strip()
    for version in _identity_versions(request, resolve):
        if version and not version_matches(actual, version):
            raise ValueError(
                f"Godot editor version mismatch: expected {version}, got {actual}"
            )
    if not re.match(r"^4\.\d+\.", actual):
        raise ValueError(f"expected a Godot 4 editor but received {actual!r}")


def _prepare(editor, root, home, request, resolve, extra_env=None):
    _verify_version(editor, home, request, resolve)
    _editor_proc(
        editor,
        [
            "--headless",
            "--path",
            str(root),
            "--import",
            "--log-file",
            str(home / "import.log"),
        ],
        home,
        extra_env=extra_env,
    )


def _import_members(root, path, profile):
    source = root / _rel(path, scheme=True)
    sidecar = source.with_name(source.name + ".import")
    if not sidecar.is_file():
        raise ValueError(
            f"import root {path} produced no .import sidecar; no importer is active"
        )
    settings = _sections(sidecar)
    _check_texture_sidecar(path, settings, profile)
    remap = settings.get("remap", {})
    if remap.get("valid") == "false" or remap.get("importer") in {'"keep"', '"skip"'}:
        raise ValueError(f"import root {path} has no runtime representation")
    members = [(path + ".import", sidecar)]
    dests = {
        _cfg_string(v) for k, v in remap.items() if k == "path" or k.startswith("path.")
    }
    deps = settings.get("deps", {})
    if "dest_files" in deps:
        dests.update(re.findall(r'"(res://[^"]+)"', deps["dest_files"]))
    if not dests:
        raise ValueError(f"import root {path} produced no runtime payload")
    for dest in sorted(dests):
        f = root / _rel(dest, scheme=True)
        if not f.is_file() or not f.resolve().is_relative_to(root.resolve()):
            raise ValueError(
                f"import root {path} references missing or escaping output {dest}"
            )
        members.append((dest, f))
    return members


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
        inputs = {}
        for path in request["roots"]:
            sidecar_path = path + ".import"
            if sidecar_path in installed:
                before = root / _rel(sidecar_path, scheme=True)
                inputs[sidecar_path] = {
                    "owners": sorted(installed[sidecar_path][1]),
                    "sha256": _digest(before.read_bytes()),
                }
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
        output = {}
        for path in request["roots"]:
            for dest, src in _import_members(root, path, request["profile"]):
                data = src.read_bytes()
                if dest in output and output[dest] != data:
                    raise ValueError(f"multiple roots produce different data for {dest}")
                output[dest] = data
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
        _write_json(manifest, {"schema": 1, "entries": records})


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
    script_mode = int(values.get("script_export_mode", "2"))
    if script_mode not in (0, 1, 2) or (script_mode == 0) != (
        profile["script_mode"] == "text"
    ):
        raise ValueError(
            f"export preset {name!r} script_export_mode conflicts with {profile['script_mode']}"
        )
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
    options = sections.get(section + ".options", {})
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


def _seed_export_uids(root):
    # Godot assigns missing UIDs randomly. Keep checked-in IDs intact and
    # supply deterministic defaults only in this isolated build view.
    for source in sorted(root.rglob("*")):
        if not source.is_file():
            continue
        rel = source.relative_to(root).as_posix()
        if source.suffix in {".gd", ".gdshader", ".gdshaderinc"}:
            uid = source.with_name(source.name + ".uid")
            if not uid.exists():
                uid.write_text(_stable_uid(rel) + "\n", encoding="utf-8")
        elif source.suffix in {".tscn", ".tres"}:
            text = source.read_text(encoding="utf-8-sig")
            header = text.split("\n", 1)[0].strip()
            if re.fullmatch(r"\[gd_(?:scene|resource) .*\]", header) and not re.search(
                r'\buid="uid://', header
            ):
                end = text.index("]")
                source.write_text(
                    text[:end] + f' uid="{_stable_uid(rel)}"' + text[end:],
                    encoding="utf-8",
                )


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


def _read_export_metadata(inventory, payloads, owners):
    from autoload_rules_godot_tools.pack import validate_references

    if "res://project.binary" in payloads:
        settings = _settings_binary(payloads["res://project.binary"])
        tags = settings.get("_custom_features")
        actual_tags = set(_variant_string(tags).split(",")) if tags is not None else set()
        if not set(inventory["profile"]["feature_tags"]) <= actual_tags:
            raise ValueError(
                "exported PCK is missing custom feature tags declared in its profile"
            )
        for key, value in settings.items():
            if key != "application/run/main_scene" and not key.startswith(
                ("application/run/main_scene.", "autoload/", "autoload_prepend/")
            ):
                continue
            resource = _variant_string(value).removeprefix("*")
            if resource:
                inventory["references"].append(
                    {"source": "res://project.binary", "path": resource, "kind": "static"}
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
        member = root / _rel(name, scheme=True)
        member.parent.mkdir(parents=True, exist_ok=True)
        member.write_bytes(data)
        if name.endswith(".import"):
            # Godot recognizes the staged sidecar directly, even with no
            # importer plugin active. A raw source would start reimporting.
            raw = root / _rel(name.removesuffix(".import"), scheme=True)
            raw.unlink(missing_ok=True)
    return payloads, owners


def _merge_exported_imports(
    payloads, owners, prepared, prepared_owners, profile, requires
):
    from autoload_rules_godot_tools.pack import base_metadata, inventory_for

    for name, data in prepared.items():
        if name in payloads and payloads[name] != data:
            raise ValueError(
                f"{name}: Godot export output conflicts with the prepared import owned by {prepared_owners[name]}"
            )
        payloads[name] = data
        owners[name] = prepared_owners[name]
    if prepared:
        import_uids = inventory_for(payloads, owners, profile, requires)["uids"]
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


def export_pack(request, *, sandbox_roots=None):
    from autoload_rules_godot_tools.pack import inspect_pck, inventory_for, write_pck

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
        prepared, prepared_owners = _prepared_export_inputs(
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
        payloads = inspect_pck(pck)
        _check_export_payloads(payloads, request["profile"])
        owners = {
            name: sorted(installed[name][1]) if name in installed else [request["owner"]]
            for name in payloads
        }
        _merge_exported_imports(
            payloads,
            owners,
            prepared,
            prepared_owners,
            request["profile"],
            request["requires"],
        )
        for name, data in payloads.items():
            if name.endswith(".import"):
                _check_texture_sidecar(
                    name.removesuffix(".import"),
                    _parse_sections(data.decode("utf-8-sig")),
                    request["profile"],
                )
        if prepared:
            write_pck(pck, payloads)
        inv = inventory_for(payloads, owners, request["profile"], request["requires"])
        _read_export_metadata(inv, payloads, owners)
        inv["pck_sha256"] = _digest(pck.read_bytes())
        _validate_export_sources(request, root, installed, resolve)
        shutil.copyfile(pck, resolve(request["pck"]))
        _write_json(resolve(request["inventory"]), inv)


def _file_state(path):
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError(f"not an editable regular file: {path}")
    if not path.exists():
        return None
    return _digest(path.read_bytes())


def _workspace_path(workspace, rel):
    path = workspace / _rel(rel)
    if path.resolve() != path or not path.is_relative_to(workspace):
        raise ValueError(f"not a regular workspace path: {path}")
    return path


def _generated_sidecars(root, installed, editable, workspace):
    missing = []
    for logical, spec in sorted(editable.items()):
        for suffix in (".uid", ".import"):
            sidecar = logical + suffix
            staged = root / sidecar
            if "res://" + sidecar in installed or not staged.is_file():
                continue
            if staged.resolve() != root.resolve() / sidecar:
                raise ValueError(
                    f"generated sidecar is not a regular project file: {sidecar}"
                )
            relative = spec["file"] + suffix
            missing.append(relative)
            if workspace is None:
                continue
            source = _workspace_path(workspace, spec["file"])
            if _file_state(source) != spec["sha256"]:
                raise ValueError(f"source changed since staging: {source}")
            destination = _workspace_path(workspace, relative)
            if destination.exists():
                print(f"declare existing sidecar {relative} beside {spec['file']}")
                continue
            # link() installs the completed file only if no other writer created it.
            with tempfile.NamedTemporaryFile(dir=destination.parent) as temp:
                temp.write(staged.read_bytes())
                temp.flush()
                os.chmod(temp.name, 0o644)
                try:
                    os.link(temp.name, destination)
                except FileExistsError:
                    pass
            print(f"declare sidecar {relative} beside {spec['file']}")
    if missing and workspace is None:
        raise ValueError(
            "declare generated sidecars in the owning content targets: "
            + ", ".join(missing)
            + ". Run the editor target with --sidecars write to create missing checkout files."
        )


def _snapshot_edits(workspace, root, editable):
    tracked = dict(editable)
    for logical, spec in editable.items():
        # Godot may generate a UID only for a neighboring authoring source.
        uid = logical + ".uid"
        if (
            Path(logical).suffix in {".gd", ".gdshader", ".gdshaderinc"}
            and uid not in editable
        ):
            source_uid = _workspace_path(workspace, spec["file"] + ".uid")
            if not (root / uid).exists() and not source_uid.exists():
                tracked[uid] = {"file": spec["file"] + ".uid", "sha256": None}
    # If Bazel did not run against the bytes we intend to edit, fail early.
    for rel, spec in tracked.items():
        ws = _workspace_path(workspace, spec["file"])
        if _file_state(ws) != spec["sha256"]:
            raise ValueError(f"workspace changed since this view's Bazel build: {ws}")
    _write_json(
        root.parent / "ownership.json", {"workspace": str(workspace), "entries": tracked}
    )


def _apply_edits(workspace, view):
    view = view.resolve()
    snapshot = json.loads((view / "ownership.json").read_text(encoding="utf-8"))
    if Path(snapshot["workspace"]) != workspace:
        raise ValueError("the editor view belongs to a different workspace")
    pending = []
    errors = []
    for rel, spec in snapshot["entries"].items():
        src = _workspace_path(view / "project", rel)
        dst = _workspace_path(workspace, spec["file"])
        base = spec["sha256"]
        edited = _file_state(src)
        if edited == base:
            continue
        if edited is None:
            errors.append(f"{dst} deleted in view (delete the workspace file explicitly)")
        elif _file_state(dst) != base:
            errors.append(f"{dst} changed in workspace after staging")
        else:
            pending.append((src, dst, spec, edited))
    if errors:
        raise ValueError("no edits applied:\n" + "\n".join(errors))
    for src, dst, spec, edited in pending:
        with tempfile.NamedTemporaryFile(dir=dst.parent, delete=False) as temp:
            temporary = Path(temp.name)
            temp.write(src.read_bytes())
        try:
            if dst.exists():
                temporary.chmod(dst.stat().st_mode & 0o777)
            else:
                temporary.chmod(0o644)
            temporary.replace(dst)
        finally:
            temporary.unlink(missing_ok=True)
        spec["sha256"] = edited
        print(f"applied {dst}")
    _write_json(view / "ownership.json", snapshot)


def editor_run(request, argv):
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--game", action="store_true")
    parser.add_argument("--view", type=Path)
    parser.add_argument("--apply-edits", type=Path)
    parser.add_argument("--sidecars", choices=["check", "write"])
    # Godot reserved -- separates the game's user arguments. Never parse those.
    if "--" in argv:
        split = argv.index("--")
        options, app_args = argv[:split], argv[split:]
    else:
        options, app_args = argv, []
    opts, forwarded = parser.parse_known_args(options)
    forwarded += app_args
    if opts.sidecars and (opts.view or opts.apply_edits or opts.game or forwarded):
        raise ValueError("--sidecars takes only check or write")
    workspace = None
    if opts.view or opts.apply_edits or opts.sidecars == "write":
        if not os.environ.get("BUILD_WORKSPACE_DIRECTORY"):
            raise ValueError("source editing requires bazel run in the owning workspace")
        workspace = Path(os.environ["BUILD_WORKSPACE_DIRECTORY"]).resolve()
        workspace_cwd = Path(os.environ.get("BUILD_WORKING_DIRECTORY", workspace))
    if opts.apply_edits:
        if opts.view or opts.game or forwarded:
            raise ValueError(
                "--apply-edits cannot be combined with editor or game arguments"
            )
        _apply_edits(workspace, workspace_cwd / opts.apply_edits)
        return 0
    if any(v in {"--path", "--editor", "-e", "--import", "--main-pack"} for v in options):
        raise ValueError(
            "--path, --editor, --import and --main-pack are controlled by the launcher"
        )
    editor = _runfile(request["editor"])

    def launch(view, persistent):
        root = view / "project"
        installed, editable = _view(
            root,
            request,
            _runfile,
            "run",
            writeback=persistent or opts.sidecars == "write",
        )
        if persistent:
            _snapshot_edits(workspace, root, editable)
            print(f"Retaining editor project view at {view}", flush=True)
        _prepare(editor, root, view / "home", request, _runfile)
        if opts.sidecars:
            _generated_sidecars(root, installed, editable, workspace)
            return 0
        args = [] if opts.game else ["--editor"]
        return subprocess.run(
            [str(editor), "--path", str(root), *args, *forwarded],
            env=_env(view / "home", isolated=not persistent),
        ).returncode

    if opts.view:
        target = (workspace_cwd / opts.view).absolute()
        target.mkdir()
        return launch(target, persistent=True)
    with tempfile.TemporaryDirectory(prefix="godot-view-") as temp:
        return launch(Path(temp), persistent=False)


def _check_report(report):
    if not report.is_file():
        raise ValueError(f"test adapter did not produce JUnit XML at {report}")
    root = ET.parse(report).getroot()
    if root.tag not in ("testsuite", "testsuites"):
        raise ValueError(f"invalid JUnit root {root.tag!r}")
    ran = [case for case in root.iter("testcase") if case.find("skipped") is None]
    if not ran:
        raise ValueError("test adapter did not execute any test cases")
    if any(node.tag.rsplit("}", 1)[-1] in ("failure", "error") for node in root.iter()):
        return 1
    return 0


def _relaunch_command(*args):
    # Keep the interpreter arguments and entry point, including Bazel's Python bootstrap.
    prefix_length = len(sys.orig_argv) - len(sys.argv) + 1
    return [sys.executable, *sys.orig_argv[1:prefix_length], *args]


def _launch_supervised(args):
    owner, guard = socket.socketpair()
    with owner, guard:
        supervisor = subprocess.Popen(
            _relaunch_command("_supervise_run", str(guard.fileno()), *args),
            pass_fds=(guard.fileno(),),
            start_new_session=True,
        )
        # The supervisor sees EOF when this launcher dies, including with SIGKILL.
        guard.close()
        try:
            status = supervisor.wait()
        except KeyboardInterrupt:
            with suppress(BrokenPipeError):
                owner.sendall(b"\x03")
            supervisor.wait()
            raise
        outcome = owner.recv(32)
        return int(outcome) if outcome else status


def _watch_launcher(owner):
    try:
        if owner.recv(1):
            # Ctrl-C goes to the launcher. Allow the worker to unwind its view.
            os.killpg(0, signal.SIGINT)
            owner.settimeout(1.0)
            with suppress(TimeoutError):
                owner.recv(1)
    finally:
        os.killpg(0, signal.SIGKILL)


def _supervise_run(owner_fd, args):
    if os.getsid(0) != os.getpid():
        raise ValueError("the editor supervisor must lead its own session")
    with socket.socket(fileno=owner_fd) as owner:
        worker = subprocess.Popen(_relaunch_command("_run_worker", *args))
        try:
            signal.signal(signal.SIGINT, signal.SIG_IGN)
            threading.Thread(target=_watch_launcher, args=(owner,), daemon=True).start()
            with suppress(BrokenPipeError):
                owner.sendall(str(worker.wait()).encode())
        finally:
            # The supervisor keeps the group ID reserved until cleanup.
            # Signal it too, after reporting the worker's exit status.
            os.killpg(0, signal.SIGKILL)


def editor_test(request, argv):
    sharded = int(os.environ.get("TEST_TOTAL_SHARDS", "1")) != 1
    manages_selection = request.get("adapter_manages_selection", False)
    if sharded and not manages_selection:
        raise ValueError(
            "godot_test does not shard with this adapter; use separate godot_test targets"
        )
    with tempfile.TemporaryDirectory(
        prefix="godot-test-", dir=os.environ.get("TEST_TMPDIR")
    ) as temp:
        base = Path(temp)
        root = base / "project"
        _view(root, request, _runfile, "test")
        editor = _runfile(request["editor"])
        _verify_version(editor, base / "home", request, _runfile)
        reports = base / "reports"
        reports.mkdir()
        report = reports / "junit.xml"
        args = [
            "--project",
            str(root),
            "--editor",
            str(editor),
            "--reports",
            str(reports),
            "--junit",
            str(report),
        ]
        selector = os.environ.get("TESTBRIDGE_TEST_ONLY")
        if selector is not None:
            args += ["--filter", selector]
        empty_selection = base / "empty-selection"
        can_select_none = manages_selection and (sharded or bool(selector))
        if can_select_none:
            args += ["--empty-selection", str(empty_selection)]
        adapter = _runfile(request["adapter"])
        result = subprocess.run(
            [str(adapter), *args, "--", *argv], env=_env(base / "home"), cwd=root
        ).returncode
        if report.is_file() and os.environ.get("XML_OUTPUT_FILE"):
            shutil.copyfile(report, os.environ["XML_OUTPUT_FILE"])
        if (
            result == 0
            and can_select_none
            and empty_selection.is_file()
            and not report.exists()
        ):
            return 0
        return result or _check_report(report)


def main():
    mode, *args = sys.argv[1:]
    if mode == "run":
        return _launch_supervised(args)
    if mode == "_supervise_run":
        owner_fd, *args = args
        return _supervise_run(int(owner_fd), args)
    spec, *argv = args
    request = json.loads(Path(spec).read_text(encoding="utf-8"))
    if request.get("schema") != 1:
        raise ValueError("unsupported launcher request schema")
    return {"_run_worker": editor_run, "test": editor_test}[mode](request, argv)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, ET.ParseError) as error:
        print(f"rules_godot: {error}", file=sys.stderr)
        sys.exit(1)
