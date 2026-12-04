"""Check the direct Bazel content graph and run Godot's GDScript compiler."""

import hashlib
import sys
import tempfile
from pathlib import Path

from autoload_rules_godot_tools.content_dependencies import check_dependencies
from autoload_rules_godot_tools.content_references import EMBEDDED_GDSCRIPT
from autoload_rules_godot_tools.pck import inspect_pck


def _script_resource(path, read):
    if path.startswith("res://.godot/"):
        return False
    if path.endswith(".gd"):
        return True
    return path.endswith((".tscn", ".tres")) and EMBEDDED_GDSCRIPT.search(read(path))


def _check_base_pck(spec, base_inventory):
    base_pck = spec.get("base_pck")
    if base_inventory is None:
        return base_pck
    if not base_pck:
        raise ValueError(
            f"{spec['owner']}: GDScript validation requires the base project. "
            "Set validation_base to the PCK matching the archived against inventory."
        )
    with Path(base_pck).open("rb") as handle:
        if (
            hashlib.file_digest(handle, "sha256").hexdigest()
            != base_inventory["pck_sha256"]
        ):
            raise ValueError(
                f"{spec['owner']}: the validation base PCK does not match the against inventory."
            )
    return base_pck


def _stage_validation_project(project, payloads, base_pck):
    project.mkdir()
    staged = dict(inspect_pck(base_pck), **payloads) if base_pck else payloads
    for path, data in staged.items():
        destination = project / path[6:]
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(data)
    return staged


def _validation_project(root, scratch, spec, staging):
    if root is not None:
        return root
    payloads, base_pck, bindings = staging
    project = scratch / "project"
    staged = _stage_validation_project(project, payloads, base_pck)
    if bindings:
        from autoload_rules_godot_tools.editor_view import _install_editor_bindings

        _install_editor_bindings(
            project, spec, lambda p: Path(p).absolute(), staged, require_all=False
        )
    return project


def _ensure_project_config(project):
    config = project / "project.godot"
    if not config.exists():
        # Godot detects the editor project by this path. Its settings
        # loader prefers project.binary when the base was exported.
        config.write_text("config_version=5\n", encoding="utf-8")


def _script_diagnostics(editor, project, scripts, scratch):
    from autoload_rules_godot_tools.gdscript_validation import analyze

    return analyze(editor, project, scripts, scratch)


class ContentValidation:
    def __init__(self, spec):
        self.spec = spec
        self.modes = spec["modes"]
        if self.modes.keys() != {
            "gdscript_errors",
            "indirect_deps",
            "unused_deps",
        } or any(level not in ("error", "warn", "off") for level in self.modes.values()):
            raise ValueError(f"{spec['owner']}: invalid content validation modes")
        self.failures = []

    def report(self, check, message):
        level = self.modes[check]
        if level == "error":
            self.failures.append(f"[{check}] {message}")
        elif level == "warn":
            print(f"WARNING: [{check}] {message}", file=sys.stderr, flush=True)

    def dependencies(self, owners, read, scanned=None):
        check_dependencies(self.spec, (owners, read, scanned), self.report)

    def _report_diagnostics(self, owners, diagnostics):
        from autoload_rules_godot_tools.gdscript_validation import containing_resource

        for path, line, message in diagnostics:
            source = containing_resource(path)
            if source not in owners:
                continue
            labels = ", ".join(owners[source])
            self.report(
                "gdscript_errors",
                f"{labels}: {path}:{line}: {message} Correct the script's GDScript types or syntax.",
            )

    def scripts(
        self,
        owners,
        editor,
        *,
        root=None,
        payloads=None,
        base_inventory=None,
        bindings=(),
    ):
        if self.modes["gdscript_errors"] == "off":
            return
        read = (
            payloads.__getitem__
            if root is None
            else lambda path: (root / path[6:]).read_bytes()
        )
        scripts = sorted(path for path in owners if _script_resource(path, read))
        if not scripts:
            return
        if error := self.spec.get("editor_capability_error"):
            raise ValueError(error)
        base_pck = _check_base_pck(self.spec, base_inventory)
        with tempfile.TemporaryDirectory(
            prefix="godot-validate-", dir=Path.cwd()
        ) as temp:
            scratch = Path(temp)
            project = _validation_project(
                root, scratch, self.spec, (payloads, base_pck, bindings)
            )
            _ensure_project_config(project)
            try:
                diagnostics = _script_diagnostics(editor, project, scripts, scratch)
            except (OSError, ValueError) as error:
                raise ValueError(f"{self.spec['owner']}: {error}") from error
            self._report_diagnostics(owners, diagnostics)

    def finish(self):
        if self.failures:
            raise ValueError("\n".join(self.failures))
