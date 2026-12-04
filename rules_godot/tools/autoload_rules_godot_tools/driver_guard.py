"""Negotiate schema-1 extensions before sending a request to a selected driver."""

import json
import os
from pathlib import Path
import subprocess
import sys


def required_capabilities(operation, request):
    required = set()
    if operation == "engine-build":
        if "engine_link_args" in request["artifacts"]:
            required.add("macos-link-closure")
        linux_toolchain = request.get("linux_toolchain")
        if linux_toolchain is not None:
            required.add("linux-toolchain-actions")
            if "argument_index" in linux_toolchain["tools"]["LINK"]:
                required.add("linux-toolchain-link-arguments")
    if operation in ("import", "export-pack", "pack"):
        if request.get("validation"):
            required.add("content-validation")
        import_sidecars = {root + ".import" for root in request.get("roots", [])}
        paths = {entry["path"] for entry in request["entries"]}
        if paths & import_sidecars:
            required.add("import-sidecar-replacement")
        imported = request.get("imported_manifests", [])
        if imported:
            required.add("export-prepared-imports")
        for manifest in request["manifests"] + imported:
            for entry in json.loads(Path(manifest["manifest"]).read_bytes())["entries"]:
                if "replaces" in entry or entry["path"] in import_sidecars:
                    required.add("import-sidecar-replacement")
    return required


def negotiate(driver, path, required, env):
    probe = subprocess.run(
        [driver, "capabilities", "--request", path],
        env=env,
        capture_output=True,
        check=False,
    )
    available = []
    if probe.returncode == 0:
        try:
            advertisement = json.loads(probe.stdout)
            capabilities = advertisement["capabilities"]
            if (
                advertisement["schema"] == 1
                and isinstance(capabilities, list)
                and all(isinstance(capability, str) for capability in capabilities)
            ):
                available = capabilities
        except (ValueError, KeyError, TypeError):
            pass
    if missing := sorted(required.difference(available)):
        raise ValueError(
            f"selected Godot driver lacks required capabilities: {', '.join(missing)}"
        )


def main():
    driver, operation, _, request_path = sys.argv[1:]
    path = Path(request_path)
    request = json.loads(path.read_bytes())
    # The selected driver resolves its own runfiles, independently of this guard.
    env = {
        key: value
        for key, value in os.environ.items()
        if key
        not in (
            "RUNFILES_DIR",
            "RUNFILES_MANIFEST_FILE",
            "JAVA_RUNFILES",
            "PYTHON_RUNFILES",
        )
    }
    required = required_capabilities(operation, request)
    if required:
        negotiate(driver, path, required, env)
    os.execvpe(driver, [driver, operation, "--request", str(path)], env)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError) as error:
        sys.exit(f"Godot driver negotiation: {error}")
