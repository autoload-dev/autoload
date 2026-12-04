"""Godot editor environment and user state for interactive launches."""

import hashlib
import os
import sys
import tempfile
from contextlib import contextmanager, suppress
from pathlib import Path
from subprocess import run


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


def _branch_identity(workspace):
    env = os.environ.copy()
    # Git hooks can set these variables to their own repository. Rediscover
    # the repository from the Bazel workspace for each launch.
    for variable in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR"):
        env.pop(variable, None)
    try:
        result = run(
            [
                "git",
                "-C",
                str(workspace),
                "rev-parse",
                "--path-format=absolute",
                "--git-common-dir",
                "--symbolic-full-name",
                "HEAD",
            ],
            env=env,
            capture_output=True,
        )
    except OSError:
        return None
    if result.returncode:
        return None
    common_dir, _, branch = result.stdout.rstrip(b"\n").rpartition(b"\n")
    if not common_dir or not branch.startswith(b"refs/heads/"):
        return None
    return Path(os.fsdecode(common_dir)).resolve(), branch


def _branch_home(common_dir, branch):
    if sys.platform == "darwin":
        state = Path.home() / "Library" / "Application Support"
    else:
        state = Path(os.environ.get("XDG_STATE_HOME", ""))
        if not state.is_absolute():
            state = Path.home() / ".local" / "state"
    # The common Git directory identifies the clone across linked worktrees.
    key = hashlib.sha256(os.fsencode(common_dir) + b"\0" + branch).hexdigest()
    return state / "autoload_rules_godot" / "branches" / key


def launch_state(scope, workspace, *, game):
    """Select the scope and persistent home before preparing an editor or game."""
    if scope is None and not game:
        return "global", None
    if scope is None and workspace is None:
        return "session", None
    if scope in {"global", "session"}:
        return scope, None
    if workspace is None:
        raise ValueError(f"--state-scope={scope} requires bazel run in a workspace")
    if scope != "local" and (identity := _branch_identity(workspace)):
        return "branch", _branch_home(*identity)
    if scope == "branch":
        raise ValueError(
            "--state-scope=branch requires a named Git branch in the workspace"
        )
    return "local", workspace / ".autoload_rules_godot"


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
