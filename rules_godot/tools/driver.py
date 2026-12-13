"""Public build tool entry point. All request paths are execroot-relative."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

_CAPABILITIES = [
    "content-validation",
    "export-prepared-imports",
    "import-sidecar-replacement",
    "incremental-engine",
    "linux-toolchain-actions",
    "linux-toolchain-link-arguments",
    "macos-link-closure",
]


def _read_request(request_file):
    request = json.loads(request_file.read_bytes())
    if not isinstance(request, dict):
        raise ValueError("driver request must be a JSON object")
    schema = request.get("schema")
    if type(schema) is not int or schema != 1:
        raise ValueError("unsupported driver request schema: expected integer 1")
    return request


def dispatch(operation, request_file):
    request = _read_request(request_file)
    if operation == "capabilities":
        print(json.dumps({"schema": 1, "capabilities": _CAPABILITIES}))
    elif operation == "pack":
        from pack import pack, sandbox_roots_for_request

        pack(request, sandbox_roots=sandbox_roots_for_request(request_file))
    elif operation in ("engine-build", "engine-prepare"):
        from engine import build

        build(request, operation)
    elif operation == "engine-scan":
        from engine_scan import scan

        scan(request)
    elif operation in ("engine-compile", "engine-archive", "engine-link"):
        import engine_products

        operations = {
            "engine-compile": engine_products.compile_object,
            "engine-archive": engine_products.archive,
            "engine-link": engine_products.link,
        }
        operations[operation](request)
    elif operation == "inspect":
        from engine import editor_api

        editor_api(request)
    elif operation in ("import", "export-pack"):
        from editor_export import export_pack
        from editor_import import import_project
        from pack_inputs import sandbox_roots_for_request

        run = import_project if operation == "import" else export_pack
        run(request, sandbox_roots=sandbox_roots_for_request(request_file))
    elif operation == "stage":
        from desktop import stage

        stage(request)
    else:
        raise ValueError(f"unsupported driver operation {operation}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation")
    parser.add_argument("--request", type=Path, required=True)
    args = parser.parse_args()
    try:
        dispatch(args.operation, args.request)
    except KeyError as error:
        sys.exit(f"Godot {args.operation}: missing required field {error}")
    except (OSError, TypeError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"Godot {args.operation}: {error}")


if __name__ == "__main__":
    main()
