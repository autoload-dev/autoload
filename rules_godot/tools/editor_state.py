"""Select Godot user state from the launch mode and Git workspace."""

import hashlib
import os
import sys
from pathlib import Path
from subprocess import CalledProcessError, run


def _git_output(workspace, *args):
    env = os.environ.copy()
    # Git hooks can set these variables to their own repository. Rediscover
    # the repository from the Bazel workspace for each launch.
    for variable in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR"):
        env.pop(variable, None)
    try:
        return run(
            ["git", "-C", str(workspace), *args], env=env, capture_output=True, check=True
        ).stdout.rstrip(b"\n")
    except (OSError, CalledProcessError):
        return b""


def _branch_identity(workspace):
    # Read the symbolic ref directly so a new branch works before its first commit.
    branch = _git_output(workspace, "symbolic-ref", "--quiet", "HEAD")
    if not branch.startswith(b"refs/heads/"):
        return None
    common_dir = _git_output(
        workspace, "rev-parse", "--path-format=absolute", "--git-common-dir"
    )
    if not common_dir:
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


def _workspace_state(scope, workspace):
    if workspace is None:
        raise ValueError(f"--state-scope={scope} requires bazel run in a workspace")
    if scope != "local":
        identity = _branch_identity(workspace)
        if identity:
            return "branch", _branch_home(*identity)
        if scope == "branch":
            raise ValueError(
                "--state-scope=branch requires a named Git branch in the workspace"
            )
    return "local", workspace / ".autoload_rules_godot"


def launch_state(scope, workspace, *, game):
    """Select the scope and persistent home before preparing an editor or game."""
    if scope is None:
        if not game:
            return "global", None
        if workspace is None:
            return "session", None
    elif scope in {"global", "session"}:
        return scope, None
    return _workspace_state(scope, workspace)
