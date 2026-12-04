"""Extract and verify the official Godot 4.7.2 macOS universal release template."""

import argparse
import hashlib
from pathlib import Path
import shutil
import tempfile
import zipfile


def extract(source, member, name, digest):
    output = Path(__file__).parent / "upstream" / name
    with (
        source.open(member) as src,
        tempfile.NamedTemporaryFile(dir=output.parent, delete=False) as tmp,
    ):
        shutil.copyfileobj(src, tmp)
    temp = Path(tmp.name)
    try:
        if hashlib.sha256(temp.read_bytes()).hexdigest() != digest:
            raise ValueError(f"{member} differs from the official 4.7.2 product")
        temp.chmod(0o755)
        temp.replace(output)
    finally:
        temp.unlink(missing_ok=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("export_templates_tpz")
    args = cli.parse_args()
    with (
        zipfile.ZipFile(args.export_templates_tpz) as archive,
        tempfile.TemporaryFile() as temp,
    ):
        with archive.open("templates/macos.zip") as src:
            shutil.copyfileobj(src, temp)
        with zipfile.ZipFile(temp) as mac:
            extract(
                mac,
                "macos_template.app/Contents/MacOS/godot_macos_release.universal",
                "template",
                "6135ad137facbb26cd73a5f7f7d541d334a84fc81650e870ef075cdd14a129cd",
            )
