"""Extract only the addon subtree into a manifest-backed Bazel TreeArtifact."""

import argparse
import hashlib
import json
from pathlib import Path
import zipfile

from prepare_frameworks import SOURCES

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("tree", type=Path)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("addon")
    args = parser.parse_args()
    digest = SOURCES[args.archive.name][1]
    if hashlib.sha256(args.archive.read_bytes()).hexdigest() != digest:
        raise ValueError(f"SHA-256 mismatch for {args.archive}")
    args.tree.mkdir(exist_ok=True)
    out = {}
    with zipfile.ZipFile(args.archive) as z:
        for member in z.infolist():
            parts = member.filename.split("/")
            if member.is_dir() or parts[1:3] != ["addons", args.addon]:
                continue
            relative = parts[3:]
            if any(not p or p in {".", ".."} or "\\" in p or ":" in p for p in relative):
                raise ValueError(f"invalid zip member {member.filename}")
            rel = "/".join(relative)
            if rel in out:
                raise ValueError(f"duplicate zip member {member.filename}")
            file = args.tree / rel
            file.parent.mkdir(parents=True, exist_ok=True)
            data = z.read(member)
            file.write_bytes(data)
            out[rel] = dict(
                file=rel,
                path=f"res://addons/{args.addon}/{rel}",
                sha256=hashlib.sha256(data).hexdigest(),
            )
    if not out:
        raise ValueError(f"{args.archive} contains no {args.addon} addon")
    args.manifest.write_text(
        json.dumps({"schema": 1, "entries": [out[k] for k in sorted(out)]}),
        encoding="utf-8",
    )
