"""Publish owned edits from live and retained editor project views."""

import json
import os
import sys
import tempfile
from contextlib import suppress
from pathlib import Path
from time import monotonic

from autoload_rules_godot_tools.editor_config import _enabled_setting, _settings_text
from autoload_rules_godot_tools.editor_view import _digest, _rel, _write_json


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


def _undeclared_sidecars(root, installed, editable):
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
            yield spec, spec["file"] + suffix, staged


def _publish_sidecar(workspace, spec, relative, staged):
    source = _workspace_path(workspace, spec["file"])
    if _file_state(source) != spec["sha256"]:
        raise ValueError(f"source changed since staging: {source}")
    destination = _workspace_path(workspace, relative)
    if destination.exists():
        print(f"declare existing sidecar {relative} beside {spec['file']}")
        return
    # link() installs the completed file only if no other writer created it.
    with tempfile.NamedTemporaryFile(dir=destination.parent) as temp:
        temp.write(staged.read_bytes())
        temp.flush()
        os.chmod(temp.name, 0o644)
        with suppress(FileExistsError):
            os.link(temp.name, destination)
    print(f"declare sidecar {relative} beside {spec['file']}")


def _generated_sidecars(root, installed, editable, workspace):
    missing = []
    for spec, relative, staged in _undeclared_sidecars(root, installed, editable):
        missing.append(relative)
        if workspace is not None:
            _publish_sidecar(workspace, spec, relative, staged)
    if missing and workspace is None:
        raise ValueError(
            "declare generated sidecars in the owning content targets: "
            + ", ".join(missing)
            + ". Run the editor target with --sidecars write to create missing checkout files."
        )


def _retained_files(root):
    paths = set()
    for directory, subdirs, files in os.walk(root):
        subdirs[:] = [name for name in subdirs if not name.startswith(".")]
        folder = Path(directory)
        paths.update(
            (folder / name).relative_to(root).as_posix()
            for name in files
            if not name.startswith(".") and not name.endswith((".import", ".uid"))
        )
        paths.update(
            (folder / name).relative_to(root).as_posix()
            for name in subdirs
            if (folder / name).is_symlink()
        )
    return paths


def _track_uids(workspace, editable, installed):
    for logical, spec in editable.items():
        # Godot may generate a UID only for a neighboring authoring source.
        uid = logical + ".uid"
        if Path(logical).suffix not in {".gd", ".gdshader", ".gdshaderinc"}:
            continue
        if "res://" + uid in installed:
            continue
        relative = spec["file"] + ".uid"
        if not _workspace_path(workspace, relative).exists():
            yield uid, {"file": relative, "sha256": None}


def _snapshot_edits(workspace, root, editable, installed):
    tracked = {rel: dict(spec) for rel, spec in editable.items()}
    tracked.update(_track_uids(workspace, editable, installed))
    for spec in tracked.values():
        ws = _workspace_path(workspace, spec["file"])
        if _file_state(ws) != spec["sha256"]:
            raise ValueError(f"workspace changed since this view's Bazel build: {ws}")
    if "project.godot" in tracked:
        # Plugin activation during staging is not a user edit.
        tracked["project.godot"]["view_sha256"] = _file_state(root / "project.godot")
    _write_json(
        root.parent / "ownership.json",
        {
            "workspace": str(workspace),
            "entries": tracked,
            "project_files": sorted(_retained_files(root)),
        },
    )


def _check_retained_additions(root, snapshot):
    baseline = snapshot.get("project_files")
    if baseline is None:
        raise ValueError(
            f"no edits applied: {root.parent} predates retained file tracking. "
            "Copy edits to the worktree manually, including new files, then create a fresh --view."
        )
    new_files = _retained_files(root) - set(baseline)
    if new_files:
        paths = "\n".join(f"  res://{path}" for path in sorted(new_files))
        raise ValueError(
            f"no edits applied: new files in {root}:\n{paths}\n"
            "Copy new files and their related edits to the worktree manually, "
            "declare the new files in Bazel, then create a fresh --view."
        )


def _keep_plugin_activation(data, original):
    edited = data.decode("utf-8-sig")
    enabled = _enabled_setting(original.decode("utf-8-sig"))
    if _enabled_setting(edited) == enabled:
        return data
    restored = _settings_text(edited, {"editor_plugins": {"enabled": enabled}})
    if _enabled_setting(restored) != enabled:
        raise ValueError(
            "no edits applied: could not preserve project.godot plugin activation"
        )
    return restored.encode("utf-8")


def _edit_conflict(dst, base, edited):
    if edited is None:
        return f"{dst} deleted in view (delete the workspace file explicitly)"
    if _file_state(dst) != base:
        return f"{dst} changed in workspace after staging"
    return None


def _pending_edits(workspace, root, entries):
    pending = []
    errors = []
    for rel, spec in entries.items():
        src = _workspace_path(root, rel)
        dst = _workspace_path(workspace, spec["file"])
        base = spec["sha256"]
        edited = _file_state(src)
        if edited == spec.get("view_sha256", base):
            continue
        conflict = _edit_conflict(dst, base, edited)
        if conflict:
            errors.append(conflict)
            continue
        settings = (
            _keep_plugin_activation(src.read_bytes(), dst.read_bytes())
            if "view_sha256" in spec
            else None
        )
        pending.append((src, dst, spec, edited, settings))
    if errors:
        raise ValueError("no edits applied:\n" + "\n".join(errors))
    return pending


def _replace_edit(dst, data):
    with tempfile.NamedTemporaryFile(dir=dst.parent, delete=False) as temp:
        temporary = Path(temp.name)
        temp.write(data)
    try:
        temporary.chmod(dst.stat().st_mode & 0o777 if dst.exists() else 0o644)
        temporary.replace(dst)
    finally:
        temporary.unlink(missing_ok=True)


def _apply_edits(workspace, view):
    view = view.resolve()
    snapshot = json.loads((view / "ownership.json").read_text(encoding="utf-8"))
    if Path(snapshot["workspace"]) != workspace:
        raise ValueError("the editor view belongs to a different workspace")
    root = view / "project"
    _check_retained_additions(root, snapshot)
    for src, dst, spec, edited, settings in _pending_edits(
        workspace, root, snapshot["entries"]
    ):
        digest = edited if settings is None else _digest(settings)
        if digest != spec["sha256"]:
            _replace_edit(dst, src.read_bytes() if settings is None else settings)
            spec["sha256"] = digest
            print(f"applied {dst}")
        if "view_sha256" in spec:
            spec["view_sha256"] = edited
    _write_json(view / "ownership.json", snapshot)


def _new_live_view(workspace):
    view = Path(tempfile.mkdtemp(prefix="godot-view-")).resolve()
    if view.stat().st_dev == workspace.stat().st_dev:
        return view
    # Godot prepares an atomic save next to the resource in its view and
    # renames it to the symlink's target. Rename needs a shared filesystem.
    view.rmdir()
    return Path(tempfile.mkdtemp(prefix=".godot-view-", dir=workspace))


_FULL_RESOURCE_SCAN_INTERVAL = 2.0

_NEW_RESOURCE_EXTENSIONS = (
    ".tscn",
    ".scn",
    ".tres",
    ".res",
    ".gd",
    ".gdshader",
    ".gdshaderinc",
    ".uid",
)


class _WorktreeEdits:
    def __init__(self, root, workspace, new_source_root):
        self.root = root
        self.workspace = workspace
        self.new_source_root = new_source_root
        self.directories = {}
        # Files created by preparation (including plugin import output) stay
        # in the view alongside the generated and external Bazel inputs.
        self.staged = set(self._changed_resources())
        self.next_full_scan = monotonic() + _FULL_RESOURCE_SCAN_INTERVAL
        self.created = set()
        self.failed = set()

    def _scan_directory(self, directory):
        # New files and atomic replacements change the containing directory's
        # mtime. Skip reading directory entries until that happens.
        modified = directory.stat().st_mtime_ns
        cached = self.directories.get(directory)
        if cached and cached[0] == modified:
            return cached[1], []
        subdirs = []
        resources = []
        with os.scandir(directory) as entries:
            for entry in entries:
                if entry.name.startswith("."):
                    continue
                if entry.is_dir(follow_symlinks=False):
                    subdirs.append(Path(entry.path))
                elif entry.name.endswith(_NEW_RESOURCE_EXTENSIONS):
                    resources.append(Path(entry.path).relative_to(self.root))
        self.directories[directory] = (modified, subdirs)
        return subdirs, resources

    def _changed_resources(self):
        pending = [self.root]
        while pending:
            directory = pending.pop()
            with suppress(FileNotFoundError, NotADirectoryError):
                subdirs, resources = self._scan_directory(directory)
                pending.extend(subdirs)
                yield from resources

    def link_owned(self, editable, *, isolated_settings):
        device = self.root.stat().st_dev
        for logical, spec in editable.items():
            if isolated_settings and logical in {"project.godot", "override.cfg"}:
                continue
            source = _workspace_path(self.workspace, spec["file"])
            if not source.is_file() or source.stat().st_dev != device:
                raise ValueError(
                    f"live editor requires a worktree file on the same filesystem: {source}"
                )
            dest = self.root / logical
            dest.unlink()
            dest.symlink_to(source)

    def _publish(self, src, dest):
        dest.parent.mkdir(parents=True, exist_ok=True)
        # Commit only to a vacant path. In particular, never overwrite a
        # checkout file that wasn't declared in this project's content.
        os.link(src, dest, follow_symlinks=False)
        with tempfile.TemporaryDirectory(prefix=".godot-link-", dir=src.parent) as temp:
            link = Path(temp) / "source"
            link.symlink_to(dest)
            if not src.samefile(dest):
                raise ValueError("resource changed while saving it to the worktree")
            link.replace(src)

    def _publish_candidate(self, rel):
        source = self.root / rel
        if source.is_symlink() or not source.is_file():
            return
        try:
            if self.new_source_root is None:
                raise ValueError("the project has no Bazel package in this worktree")
            dest = _workspace_path(
                self.workspace, (self.new_source_root / rel).as_posix()
            )
            self._publish(source, dest)
        except (OSError, ValueError) as error:
            print(
                f"rules_godot: could not save res://{rel} to the worktree: {error}. "
                f"Recover it from {source}",
                file=sys.stderr,
                flush=True,
            )
            self.failed.add(rel)
        else:
            self.created.add(rel)

    def publish_new(self, *, final=False):
        now = monotonic()
        if final or now >= self.next_full_scan:
            # Several saves can share a directory timestamp. Revisit unchanged
            # directories periodically and before the launcher discards the view.
            self.directories.clear()
            self.next_full_scan = now + _FULL_RESOURCE_SCAN_INTERVAL
        # Publish each resource before its optional UID, including on exit.
        candidates = (
            set(self._changed_resources()) - self.staged - self.created - self.failed
        )
        for rel in sorted(candidates):
            if rel.suffix != ".uid" or rel.with_suffix("") in self.created:
                self._publish_candidate(rel)
