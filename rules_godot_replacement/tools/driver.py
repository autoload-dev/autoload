"""Public build tool entry point. All request paths are execroot-relative."""
import argparse
import json
import subprocess
import sys
from pathlib import Path
from pack import pack, sandbox_roots_for_request


_CAPABILITIES = [
    "export-prepared-imports",
    "import-sidecar-replacement",
    "linux-toolchain-actions",
    "macos-link-closure",
]

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation")
    parser.add_argument("--request", type=Path, required=True)
    args = parser.parse_args()
    try:
        dispatch(args.operation, args.request)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"Godot {args.operation}: {error}")


def dispatch(operation, request_file):
    request = json.loads(request_file.read_bytes())
    if request["schema"] != 1:
        raise ValueError("unsupported driver request schema")
    if operation == "capabilities":
        print(json.dumps({"schema": 1, "capabilities": _CAPABILITIES}))
    elif operation == "pack":
        pack(request, sandbox_roots=sandbox_roots_for_request(request_file))
    elif operation in ("engine-build", "inspect"):
        from engine import build, editor_api
        (build if operation == "engine-build" else editor_api)(request)
    elif operation in ("import", "export-pack"):
        from editor import import_project, export_pack
        run = import_project if operation == "import" else export_pack
        run(request, sandbox_roots=sandbox_roots_for_request(request_file))
    elif operation == "stage":
        from desktop import stage
        stage(request)
    else:
        raise ValueError(f"unsupported driver operation {operation}")


if __name__ == "__main__":
    main()
