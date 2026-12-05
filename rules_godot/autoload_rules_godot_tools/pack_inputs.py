"""Resolve Bazel content and validate TreeArtifact manifests for a pack."""

import os
import stat
from pathlib import Path

from autoload_rules_godot_tools.pack_schema import (
    _load_json,
    _string_list,
    _valid_hash,
    digest,
    relative,
    uri,
)


def _sandbox_mirror_origin(request, workspace):
    relative_request = request.relative_to(workspace)
    target = Path(os.path.abspath(request.parent / request.readlink()))
    if target.parts[-len(relative_request.parts) :] != relative_request.parts:
        return None
    origin = target.parents[len(relative_request.parts) - 1]
    if origin == workspace or origin.parent.name != "execroot":
        return None
    if origin.name != workspace.name:
        return None
    return origin


def sandbox_roots_for_request(request_path, workspace=None):
    """Locate Bazel's input mirror from the action's own generated request."""
    workspace = workspace or Path.cwd()
    request = Path(os.path.abspath(request_path))
    if workspace.parent.name != "execroot":
        return None
    if not request.is_relative_to(workspace / "bazel-out") or not request.is_symlink():
        return None
    origin = _sandbox_mirror_origin(request, workspace)
    return (workspace, origin) if origin is not None else None


def _is_bazel_link(link, expected, origin, mode_check):
    # A producer symlink is a second hop (even if it targets another member
    # of this tree). Only the sandbox's exact mirror of an artifact is legal.
    if expected is None or (link.parent / link.readlink()) != expected:
        return False
    try:
        return mode_check(expected.lstat().st_mode) and expected.resolve().is_relative_to(
            origin.resolve()
        )
    except (OSError, RuntimeError):
        return False


def _tree_origin(tree, sandbox_roots):
    if not sandbox_roots:
        return None
    workspace, execroot = sandbox_roots
    if tree.is_relative_to(workspace / "bazel-out"):
        return execroot / tree.relative_to(workspace)
    return None


def _mirrored_member(member, origin, rel, mode):
    if not stat.S_ISLNK(mode) or origin is None:
        return False
    return _is_bazel_link(member, origin / rel, origin, stat.S_ISREG)


def _validate_tree_directory(tree, origin):
    if tree.is_symlink() and not _is_bazel_link(tree, origin, origin, stat.S_ISDIR):
        raise ValueError(f"asset tree root is an unexpected symlink: {tree}")
    if not tree.is_dir():
        raise ValueError(f"asset tree is not a directory: {tree}")


def tree_files(tree, sandbox_roots=None):
    tree = tree.absolute()
    origin = _tree_origin(tree, sandbox_roots)
    _validate_tree_directory(tree, origin)
    files = set()
    for member in tree.rglob("*"):
        mode = member.lstat().st_mode
        rel = member.relative_to(tree)
        if stat.S_ISREG(mode) or _mirrored_member(member, origin, rel, mode):
            files.add(rel.as_posix())
        elif not stat.S_ISDIR(mode):
            raise ValueError(f"asset tree contains a symlink or special file: {member}")
    return files


def _tree_manifest_rows(manifest):
    problem = "expected a schema-1 tree manifest with an entries array"
    if not isinstance(manifest, dict) or type(manifest.get("schema")) is not int:
        raise ValueError(problem)
    if manifest["schema"] != 1 or not isinstance(manifest.get("entries"), list):
        raise ValueError(problem)
    return manifest["entries"]


def _valid_replacement(replace):
    if not isinstance(replace, dict) or not _valid_hash(replace.get("sha256")):
        return False
    return _string_list(replace.get("owners"), nonempty=True)


def _replacement(entry, dest, processed_import):
    if "replaces" not in entry:
        return None
    problem = f"invalid import replacement at {dest}"
    if not processed_import or not dest.endswith(".import"):
        raise ValueError(problem)
    replace = entry["replaces"]
    if not _valid_replacement(replace):
        raise ValueError(problem)
    return replace


def _manifest_location(entry):
    if not isinstance(entry, dict) or not {"file", "path", "sha256"} <= entry.keys():
        raise ValueError(f"invalid manifest entry: {entry!r}")
    return relative(entry["file"]), uri(entry["path"])


def _manifest_paths(entry, actual, seen):
    names, destinations = seen
    name, dest = _manifest_location(entry)
    if name in names or dest in destinations:
        raise ValueError(f"duplicate asset tree member or resource URI: {name} -> {dest}")
    if name not in actual:
        raise ValueError(f"missing asset tree member: {name} -> {dest}")
    return name, dest


def _read_manifest_member(tree, entry, actual, seen):
    name, dest = _manifest_paths(entry, actual, seen)
    src = tree / name
    data = src.read_bytes()
    if not _valid_hash(entry["sha256"]) or digest(data) != entry["sha256"]:
        raise ValueError(f"manifest SHA-256 disagrees for {name} -> {dest}")
    return name, dest, src, data


def manifest_entries(
    tree, manifest_path, owner, *, processed_import=False, sandbox_roots=None
):
    """Read the schema-1 tree contract shared by pack and authoring views."""
    try:
        manifest = _load_json(manifest_path)
    except (OSError, ValueError) as error:
        raise ValueError(f"{owner}: tree manifest {error}") from error
    try:
        rows = _tree_manifest_rows(manifest)
        actual = tree_files(tree, sandbox_roots)
        seen, destinations = set(), set()
        for entry in rows:
            name, dest, src, data = _read_manifest_member(
                tree, entry, actual, (seen, destinations)
            )
            replace = _replacement(entry, dest, processed_import)
            seen.add(name)
            destinations.add(dest)
            yield dest, src, data, replace
        if actual != seen:
            raise ValueError(f"manifest differs from tree: {sorted(actual ^ seen)}")
    except (OSError, ValueError) as error:
        raise ValueError(f"{owner}: tree manifest {manifest_path}: {error}") from error


def _remove_replaced_sources(entries, changes):
    # Multiple import actions cannot claim the same runtime sidecar,
    # even if they both processed the same authoring input.
    if len(changes) != 1:
        return
    generated, replace = changes[0]
    for source, labels in list(entries.items()):
        if source == generated or not labels.intersection(replace["owners"]):
            continue
        if digest(source.read_bytes()) != replace["sha256"]:
            continue
        labels.difference_update(replace["owners"])
        if not labels:
            del entries[source]


def _resolve_candidates(candidates, replacements):
    files, owners = {}, {}
    for dest, entries in candidates.items():
        _remove_replaced_sources(entries, replacements.get(dest, []))
        if len(entries) != 1:
            details = ", ".join(
                f"{sorted(labels)} ({file})" for file, labels in entries.items()
            )
            raise ValueError(f"duplicate ownership for {dest}: {details}")
        ((files[dest], labels),) = entries.items()
        owners[dest] = sorted(labels)
    return files, owners


def collect(request, *, sandbox_roots=None):
    candidates = {}
    replacements = {}

    def add(dest, src, owner):
        uri(dest)
        candidates.setdefault(dest, {}).setdefault(src, set()).add(owner)

    for entry in request["entries"]:
        add(entry["path"], Path(entry["file"]), entry["owner"])
    for item in request["manifests"]:
        for dest, src, _, replace in manifest_entries(
            Path(item["tree"]),
            item["manifest"],
            item["owner"],
            processed_import=item.get("processed_import", False),
            sandbox_roots=sandbox_roots,
        ):
            if replace is not None:
                replacements.setdefault(dest, []).append((src, replace))
            add(dest, src, item["owner"])
    return _resolve_candidates(candidates, replacements)
