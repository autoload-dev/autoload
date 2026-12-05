"""Preserve an otherwise valid archive while damaging one release attribute."""

import io
import sys
import tarfile

source, output, damage = sys.argv[1:]
with (
    tarfile.open(source, "r:gz") as src,
    tarfile.open(output, "w:gz", compresslevel=1) as dst,
):
    for member in src:
        body = src.extractfile(member) if member.isfile() else None
        if damage == "mode" and member.name == "game":
            member.mode = 0o644
        if damage == "pck" and member.name == "game.pck":
            body = io.BytesIO(b"wrong released pack")
            member.size = len(body.getvalue())
        dst.addfile(member, body)
