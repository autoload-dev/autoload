"""Stage pinned stock Android example dependencies from Maven and the SDK."""

import argparse
from hashlib import file_digest
import json
import os
from pathlib import Path
import shutil
import tempfile
from urllib.request import urlopen


GODOT_AAR_SHA256 = "8791eecfe7c96a4de2d188a0bccfe9b83b92589a5a6825847473416a990e8629"


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def maven_download(coordinate, name, sha256, target):
    if target.exists() and digest(target) == sha256:
        return
    group, artifact, version = coordinate.split(":")
    root = (
        "https://dl.google.com/dl/android/maven2"
        if group.startswith("androidx.")
        else "https://repo.maven.apache.org/maven2"
    )
    url = f"{root}/{group.replace('.', '/')}/{artifact}/{version}/{name}"
    with tempfile.TemporaryDirectory(dir=target.parent) as work:
        candidate = Path(work) / name
        with urlopen(url, timeout=60) as response, candidate.open("wb") as stream:
            shutil.copyfileobj(response, stream)
        if digest(candidate) != sha256:
            raise SystemExit(f"checksum mismatch for {coordinate}")
        candidate.replace(target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--godot-aar", type=Path, required=True)
    parser.add_argument("--gdextension-header", type=Path, required=True)
    parser.add_argument(
        "--android-home", default=os.environ.get("ANDROID_HOME"), type=Path
    )
    args = parser.parse_args()
    if args.android_home is None:
        parser.error("set ANDROID_HOME or pass --android-home")
    if digest(args.godot_aar) != GODOT_AAR_SHA256:
        raise SystemExit("use the pinned Godot 4.7.2 stock AAR")
    root = Path(__file__).parent
    inputs = root / "inputs"
    inputs.mkdir(exist_ok=True)
    for dependency in json.loads((root / "dependencies.json").read_text()):
        name = dependency["filename"]
        maven_download(
            dependency["coordinate"], name, dependency["sha256"], inputs / name
        )
    for source, name in [
        (args.godot_aar, "godot.aar"),
        (args.gdextension_header, "gdextension_interface.gen.h"),
        (
            args.android_home / "platforms" / "android-35" / "android.jar",
            "android_api_35.jar",
        ),
    ]:
        dest = inputs / name
        if not dest.exists() or not dest.samefile(source):
            dest.unlink(missing_ok=True)
            shutil.copyfile(source, dest)


if __name__ == "__main__":
    main()
