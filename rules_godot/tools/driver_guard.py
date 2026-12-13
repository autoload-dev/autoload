"""Check that the selected build driver can handle the request, then run it."""

import json
import os
import subprocess
import sys
from pathlib import Path


def _engine_capabilities(request):
    required = set()
    if "engine_link_args" in request["artifacts"]:
        required.add("macos-link-closure")
    linux_toolchain = request.get("linux_toolchain")
    if linux_toolchain is None:
        return required
    required.add("linux-toolchain-actions")
    if "argument_index" in linux_toolchain["tools"]["LINK"]:
        required.add("linux-toolchain-link-arguments")
    return required


def _required_sidecar_rules(entries, sidecars):
    required = set()
    for entry in entries:
        if "replaces" in entry or entry["path"] in sidecars:
            required.add("import-sidecar-replacement")
    return required


def _content_capabilities(request):
    required = set()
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
        entries = json.loads(Path(manifest["manifest"]).read_bytes())["entries"]
        required.update(_required_sidecar_rules(entries, import_sidecars))
    return required


def required_capabilities(operation, request):
    if operation == "engine-prepare":
        return _engine_capabilities(request) | {"incremental-engine"}
    if operation == "engine-build":
        return _engine_capabilities(request)
    if operation in ("import", "export-pack", "pack"):
        return _content_capabilities(request)
    return set()


def _advertised_capabilities(probe):
    if probe.returncode:
        return []
    try:
        advertisement = json.loads(probe.stdout)
        capabilities = advertisement["capabilities"]
        if advertisement["schema"] != 1 or not isinstance(capabilities, list):
            return []
        if all(isinstance(capability, str) for capability in capabilities):
            return capabilities
    except (ValueError, KeyError, TypeError):
        pass
    return []


def _check_capabilities(driver, path, required, env):
    probe = subprocess.run(
        [driver, "capabilities", "--request", path],
        env=env,
        capture_output=True,
        check=False,
    )
    if missing := sorted(required.difference(_advertised_capabilities(probe))):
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
        _check_capabilities(driver, path, required, env)
    os.execvpe(driver, [driver, operation, "--request", str(path)], env)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError) as error:
        sys.exit(f"Godot driver: {error}")
