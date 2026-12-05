"""Godot editor process environments and isolated scratch directories."""

import os
import tempfile
from contextlib import contextmanager, suppress
from pathlib import Path


def editor_env(home, *, scratch=None):
    if scratch is None:
        scratch = home / "tmp"
    scratch.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.update(
        GODOT_SILENCE_ROOT_WARNING="1",
        TMPDIR=str(scratch),
        TMP=str(scratch),
        TEMP=str(scratch),
    )
    if home is not None:
        env.update(
            HOME=str(home),
            XDG_CONFIG_HOME=str(home / "config"),
            XDG_CACHE_HOME=str(home / "cache"),
            XDG_DATA_HOME=str(home / "data"),
            XDG_STATE_HOME=str(home / "state"),
        )
    return env


def _prepare_state_home(scope, home):
    if scope == "local" and home.is_symlink():
        raise ValueError(
            f"local Godot state must be a directory in the workspace: {home}"
        )
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    if scope == "local":
        # Git ignores the contents of this private directory, including this file.
        with (
            suppress(FileExistsError),
            (home / ".gitignore").open("x", encoding="utf-8") as ignore,
        ):
            ignore.write("*\n")


@contextmanager
def run_env(scope, home):
    """Give the final Godot process its selected user state and fresh scratch."""
    if home is not None:
        _prepare_state_home(scope, home)
    with tempfile.TemporaryDirectory(prefix="godot-state-") as directory:
        scratch = Path(directory)
        if scope == "session":
            home = scratch
        yield editor_env(home, scratch=scratch / "tmp")
