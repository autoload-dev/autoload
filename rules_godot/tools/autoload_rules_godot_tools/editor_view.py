"""Resolve and stage an editor view from its declared inputs."""

import hashlib
import json
import os
import platform
import re
import subprocess
import tempfile
from pathlib import Path

from autoload_rules_godot_tools.editor_config import _activate_plugins, _set_settings
from autoload_rules_godot_tools.editor_env import editor_env
from autoload_rules_godot_tools.editor_process import _identity_versions
from autoload_rules_godot_tools.pack import (
    DESKTOP_TEXTURE_FORMATS,
    MOBILE_TEXTURE_FORMATS,
    manifest_entries,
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
    invalid_elements = {"", ".", ".."}.intersection(path.split("/"))
    if invalid_elements or any(separator in path for separator in (":", "\\")):
        raise ValueError(f"invalid project path: {path!r}")
    return path


def _manifest_runfile(manifest, value):
    # A TreeArtifact may be represented by one entry for the root.
    for line in Path(manifest).read_text(encoding="utf-8").splitlines():
        if line.startswith(" "):
            key, _, dest = line[1:].partition(" ")
            key, dest = (
                re.sub(r"\\([snb])", lambda m: {"s": " ", "n": "\n", "b": "\\"}[m[1]], p)
                for p in (key, dest)
            )
        else:
            key, _, dest = line.partition(" ")
        if key == value:
            return Path(dest or key).absolute()
    return None


def _directory_runfile(value):
    directory = os.environ.get("RUNFILES_DIR") or os.environ.get("TEST_SRCDIR")
    if not directory:
        return None
    candidate = Path(directory).absolute() / value
    return candidate if candidate.exists() else None


def _runfile(value):
    if candidate := _directory_runfile(value):
        return candidate
    if (manifest := os.environ.get("RUNFILES_MANIFEST_FILE")) and (
        candidate := _manifest_runfile(manifest, value)
    ):
        return candidate
    raise ValueError(f"runfile not found: {value}")


def _validate_edit_paths(editable):
    destinations = {}
    for rel, record in editable.items():
        source = record["file"]
        if source in destinations:
            raise ValueError(
                f"source {source} has two editable paths: res://{destinations[source]} and res://{rel}. "
                "Map the source to one path for editing, or use --game for an isolated preview."
            )
        destinations[source] = rel


def _resolved_manifest(manifest, resolve, sandbox_roots):
    tree = resolve(manifest["tree"])
    # Bazel's runfiles tree can symlink the artifact root. Validate all
    # members of that artifact with the usual producer symlink checks.
    if resolve is _runfile:
        tree = tree.resolve()
    return manifest_entries(
        tree,
        resolve(manifest["manifest"]),
        manifest["owner"],
        sandbox_roots=sandbox_roots,
    )


class _StagedFiles:
    """Track installed files and editable paths while populating a project view."""

    def __init__(self, root):
        self.root = root
        self.installed = {}
        self.editable = {}

    def _add(self, src, logical, owner, data):
        rel = _rel(logical, scheme=True)
        if rel == ".godot" or rel.startswith(".godot/"):
            raise ValueError(f"{owner}: .godot is reserved in authoring views: {logical}")
        existing = self.installed.get(logical)
        if existing and existing[0] != src:
            raise ValueError(
                f"duplicate ownership for {logical}: {sorted(existing[1])} vs {owner}"
            )
        if data is None:
            data = src.read_bytes()
        self.installed.setdefault(logical, (src, set()))[1].add(owner)
        dest = self.root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        return rel, data

    def add_entry(self, entry, resolve):
        rel, data = self._add(resolve(entry["file"]), entry["path"], entry["owner"], None)
        if (edit := entry.get("edit")) is not None:
            self.editable[rel] = {"file": _rel(edit), "sha256": _digest(data)}

    def add_manifest(self, manifest, resolve, sandbox_roots):
        for logical, src, data, _ in _resolved_manifest(manifest, resolve, sandbox_roots):
            self._add(src, logical, manifest["owner"], data)


def _stage(root, request, resolve, *, writeback=False, sandbox_roots=None):
    files = _StagedFiles(root)
    for entry in request["entries"]:
        files.add_entry(entry, resolve)
    if writeback:
        _validate_edit_paths(files.editable)
    for manifest in request["manifests"]:
        files.add_manifest(manifest, resolve, sandbox_roots)
    return files.installed, files.editable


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
            env=editor_env(home),
            check=True,
            stdout=subprocess.PIPE,
        )
        api = json.loads((home / "extension_api.json").read_text(encoding="utf-8"))
    precision = api.get("header", {}).get("precision")
    if precision not in ("single", "double"):
        raise ValueError("the Godot editor API did not identify its precision")
    return precision


def _binding_specs(request, resolve):
    return [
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


def _check_bound_descriptor(root, bound, descriptors, abi):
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


def _write_extension_list(root, observed):
    # Load native classes at startup, before Godot scans scripts and plugins.
    cache = root / ".godot"
    cache.mkdir(exist_ok=True)
    (cache / "extension_list.cfg").write_text(
        "\n".join(sorted(observed)) + "\n", encoding="utf-8"
    )


def _editor_features(host, abi, precision):
    from autoload_rules_godot_tools.bindings import native_features

    tags = native_features(host, abi, "editor", precision=precision)
    if abi == "arm32" and platform.machine() == "armv7l":
        tags.extend(["armv7", "armv7a"])
    return tags


def _binding_descriptors(root, specs, installed, abi):
    declared = {name for name in installed if name.endswith(".gdextension")}
    for bound in specs:
        _check_bound_descriptor(root, bound, declared, abi)
    resolved = {bound["path"] for bound in specs}
    return resolved, declared - resolved


def _install_editor_bindings(root, request, resolve, installed, *, require_all):
    specs = _binding_specs(request, resolve)
    if not require_all and not specs:
        return
    host, abi = _host_identity()
    identities = _identity_versions(request, resolve)
    version = next((v for v in identities if v), None)
    observed, missing = _binding_descriptors(root, specs, installed, abi)
    if require_all and missing:
        raise ValueError(f"missing explicit editor bindings for {sorted(missing)}")
    if not specs:
        return
    from autoload_rules_godot_tools.bindings import install_bindings

    precision = _editor_precision(request, resolve, root.parent)
    install_bindings(
        root,
        [dict(b, version=version) for b in specs],
        _editor_features(host, abi, precision),
    )
    _write_extension_list(root, observed)


def _texture_families(formats):
    return bool(formats & DESKTOP_TEXTURE_FORMATS), bool(formats & MOBILE_TEXTURE_FORMATS)


def _copy_project_settings(config, source):
    data = source.read_bytes()
    if config.exists() and config.read_bytes() != data:
        raise ValueError(
            "config and Content Closure supply different project.godot files"
        )
    config.write_bytes(data)


def _ensure_project_settings(config, mode):
    if config.exists():
        return
    if mode != "import":
        raise ValueError("project.godot missing from authoring view")
    config.write_text(
        'config_version=5\n\n[application]\nconfig/name="rules_godot import"\n',
        encoding="utf-8",
    )


def _configure_project(config, request, resolve, mode):
    if request.get("config"):
        _copy_project_settings(config, resolve(request["config"]))
    _ensure_project_settings(config, mode)
    _activate_plugins(config, request["plugins"], mode)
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


def _view(root, request, resolve, mode, *, writeback=False, sandbox_roots=None):
    root.mkdir()
    installed, editable = _stage(
        root,
        request,
        resolve,
        writeback=writeback,
        sandbox_roots=sandbox_roots,
    )
    _configure_project(root / "project.godot", request, resolve, mode)
    _install_editor_bindings(
        root, request, resolve, installed, require_all=mode != "test"
    )
    return installed, editable
