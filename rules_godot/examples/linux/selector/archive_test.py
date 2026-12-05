"""Check the published release entries and their installed modes."""

import sys
import tarfile

from python.runfiles import runfiles

resolver = runfiles.Create()
with tarfile.open(resolver.Rlocation(sys.argv[1]), "r:gz") as archive:
    assert archive.getnames() == ["game", "game.pck", "runtime_data.txt"], (
        archive.getnames()
    )
    assert archive.getmember("game").mode & 0o111 != 0

with tarfile.open(resolver.Rlocation(sys.argv[2]), "r:gz") as archive:
    members = set(archive.getnames())
    assert {"native/specific.so", "native/libselector_value.so"} <= members, members
    assert "native/generic.so" not in members
    assert archive.getmember("game").mode & 0o111 != 0
