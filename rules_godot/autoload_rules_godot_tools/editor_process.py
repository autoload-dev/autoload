"""Prepare a project with an isolated Godot subprocess."""

import json
import re
import subprocess

from autoload_rules_godot_tools.editor_env import editor_env
from autoload_rules_godot_tools.godot_version import version_matches


def _editor_proc(editor, args, home, *, extra_env=None):
    home.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [str(editor), *args],
        env=dict(editor_env(home), **(extra_env or {})),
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


def _identity_versions(request, resolve):
    versions = [request.get("version")]
    for field in ("version_file", "api"):
        if (path := request.get(field)) is not None:
            data = json.loads(resolve(path).read_text(encoding="utf-8"))
            if data.get("schema") != 1 or not isinstance(data.get("version"), str):
                raise ValueError(f"invalid Godot editor identity metadata: {path}")
            versions.append(data["version"])
    return versions


def _verify_version(editor, home, request, resolve):
    # Godot may report optional system libraries on stderr before writing its version.
    actual = subprocess.run(
        [str(editor), "--version"],
        env=editor_env(home),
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
