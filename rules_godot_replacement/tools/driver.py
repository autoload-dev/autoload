"""Public build tool entry point. All request paths are execroot-relative."""
import argparse
import json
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
    request = json.loads(args.request.read_bytes())
    if request["schema"] != 1:
        raise ValueError("unsupported driver request schema")
    if args.operation == "capabilities":
        print(json.dumps({"schema": 1, "capabilities": _CAPABILITIES}))
    elif args.operation == "pack":
        pack(request, sandbox_roots=sandbox_roots_for_request(args.request))
    elif args.operation in ("engine-build", "inspect"):
        from engine import build, editor_api
        (build if args.operation == "engine-build" else editor_api)(request)
    elif args.operation in ("import", "export-pack"):
        from editor import import_project, export_pack
        run = import_project if args.operation == "import" else export_pack
        run(request, sandbox_roots=sandbox_roots_for_request(args.request))
    elif args.operation == "stage":
        from desktop import stage
        stage(request)
    else:
        raise ValueError(f"unsupported driver operation {args.operation}")


if __name__ == "__main__":
    main()
