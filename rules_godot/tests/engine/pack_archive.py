"""Create POSIX ZIP and TAR fixtures from a Bazel Godot source filegroup."""

import sys
import tarfile
import zipfile
from pathlib import Path


def main():
    root, entries, output = map(Path, sys.argv[1:4])
    paths = sorted(map(Path, entries.read_text().splitlines()))
    if output.suffix == ".zip":
        with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            if sys.argv[4:] == ["--invalid-path"]:
                archive.writestr("../escaped", "invalid ZIP entry")
                return
            for path in paths:
                archive.write(path, path.relative_to(root))
    else:
        with tarfile.open(output, "w:gz") as archive:
            for path in paths:
                archive.add(path, path.relative_to(root))


if __name__ == "__main__":
    main()
