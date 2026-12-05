"""Launch Godot with the declared project, forwarding process lifetime and signals."""

import argparse
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import xml.etree.ElementTree as ET
from contextlib import suppress
from pathlib import Path

from autoload_rules_godot_tools.editor_adapter import editor_test
from autoload_rules_godot_tools.editor_edits import (
    _apply_edits,
    _generated_sidecars,
    _new_live_view,
    _snapshot_edits,
    _WorktreeEdits,
)
from autoload_rules_godot_tools.editor_env import run_env
from autoload_rules_godot_tools.editor_process import _prepare
from autoload_rules_godot_tools.editor_state import launch_state
from autoload_rules_godot_tools.editor_view import _rel, _runfile, _view


def _run_live_editor(command, env, edits):
    try:
        with subprocess.Popen(command, env=env) as process:
            while True:
                try:
                    return process.wait(timeout=0.25)
                except subprocess.TimeoutExpired:
                    edits.publish_new()
    finally:
        edits.publish_new(final=True)


def _launch_worktree(request, workspace, forwarded, state):
    editor = _runfile(request["editor"])
    view = _new_live_view(workspace)
    edits = None
    try:
        root, home = view / "project", view / "home"
        _, editable = _view(root, request, _runfile, "run", writeback=True)
        _prepare(editor, root, home, request, _runfile)
        package = request.get("new_source_root")
        new_source_root = (
            Path(_rel(package) if package else "") if package is not None else None
        )
        edits = _WorktreeEdits(root, workspace, new_source_root)
        edits.link_owned(editable, isolated_settings=bool(request["plugins"]))
        with run_env(*state) as env:
            status = _run_live_editor(
                [str(editor), "--path", str(root), "--editor", *forwarded], env, edits
            )
        return status or int(bool(edits.failed))
    finally:
        if edits is None or not edits.failed:
            shutil.rmtree(view)


def _editor_arguments(argv):
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--game", action="store_true")
    parser.add_argument("--state-scope", choices=("branch", "local", "global", "session"))
    parser.add_argument("--view", type=Path)
    parser.add_argument("--apply-edits", type=Path)
    parser.add_argument("--sidecars", choices=["check", "write"])
    # Godot reserved -- separates the game's user arguments. Never parse those.
    split = argv.index("--") if "--" in argv else len(argv)
    options = argv[:split]
    opts, forwarded = parser.parse_known_args(options)
    forwarded.extend(argv[split:])
    if opts.sidecars and any(
        (opts.view, opts.apply_edits, opts.game, opts.state_scope, forwarded)
    ):
        raise ValueError("--sidecars takes only check or write")
    return opts, forwarded, options


def _launch_workspace(opts):
    workspace_path = os.environ.get("BUILD_WORKSPACE_DIRECTORY")
    workspace = Path(workspace_path).resolve() if workspace_path else None
    edits_source = any((opts.view, opts.apply_edits, opts.sidecars == "write"))
    live = workspace is not None and not any((edits_source, opts.sidecars, opts.game))
    if not (live or edits_source):
        return workspace, None, False
    if workspace is None:
        raise ValueError("source editing requires bazel run in the owning workspace")
    return workspace, Path(os.environ.get("BUILD_WORKING_DIRECTORY", workspace)), live


def _prepare_launch_view(view, request, editor, *, writeback):
    root = view / "project"
    installed, editable = _view(root, request, _runfile, "run", writeback=writeback)
    _prepare(editor, root, view / "home", request, _runfile)
    return root, installed, editable


def editor_run(request, argv):
    opts, forwarded, options = _editor_arguments(argv)
    workspace, workspace_cwd, live = _launch_workspace(opts)
    if opts.apply_edits:
        if any((opts.view, opts.game, opts.state_scope, forwarded)):
            raise ValueError(
                "--apply-edits cannot be combined with editor or game arguments"
            )
        _apply_edits(workspace, workspace_cwd / opts.apply_edits)
        return 0
    if any(v in {"--path", "--editor", "-e", "--import", "--main-pack"} for v in options):
        raise ValueError(
            "--path, --editor, --import and --main-pack are controlled by the launcher"
        )
    state = launch_state(opts.state_scope, workspace, game=opts.game)
    if live:
        return _launch_worktree(request, workspace, forwarded, state)
    editor = _runfile(request["editor"])

    def launch(view, persistent):
        root, installed, editable = _prepare_launch_view(
            view, request, editor, writeback=persistent or opts.sidecars == "write"
        )
        if persistent:
            _snapshot_edits(workspace, root, editable, installed)
            print(f"Retaining editor project view at {view}", flush=True)
        if opts.sidecars:
            _generated_sidecars(root, installed, editable, workspace)
            return 0
        args = [] if opts.game else ["--editor"]
        with run_env(*state) as env:
            return subprocess.run(
                [str(editor), "--path", str(root), *args, *forwarded], env=env
            ).returncode

    if opts.view:
        target = (workspace_cwd / opts.view).absolute()
        target.mkdir()
        return launch(target, persistent=True)
    with tempfile.TemporaryDirectory(prefix="godot-view-") as temp:
        return launch(Path(temp), persistent=False)


def _relaunch_command(*args):
    # Keep the interpreter arguments and entry point, including Bazel's Python bootstrap.
    prefix_length = len(sys.orig_argv) - len(sys.argv) + 1
    return [sys.executable, *sys.orig_argv[1:prefix_length], *args]


def _launch_supervised(args):
    owner, guard = socket.socketpair()
    with owner, guard:
        supervisor = subprocess.Popen(
            _relaunch_command("_supervise_run", str(guard.fileno()), *args),
            pass_fds=(guard.fileno(),),
            start_new_session=True,
        )
        # The supervisor sees EOF when this launcher dies, including with SIGKILL.
        guard.close()
        try:
            status = supervisor.wait()
        except KeyboardInterrupt:
            with suppress(BrokenPipeError):
                owner.sendall(b"\x03")
            supervisor.wait()
            raise
        outcome = owner.recv(32)
        return int(outcome) if outcome else status


def _watch_launcher(owner):
    try:
        if owner.recv(1):
            # Ctrl-C goes to the launcher. Allow the worker to unwind its view.
            os.killpg(0, signal.SIGINT)
            owner.settimeout(1.0)
            with suppress(TimeoutError):
                owner.recv(1)
    finally:
        os.killpg(0, signal.SIGKILL)


def _supervise_run(owner_fd, args):
    if os.getsid(0) != os.getpid():
        raise ValueError("the editor supervisor must lead its own session")
    with socket.socket(fileno=owner_fd) as owner:
        worker = subprocess.Popen(_relaunch_command("_run_worker", *args))
        try:
            signal.signal(signal.SIGINT, signal.SIG_IGN)
            threading.Thread(target=_watch_launcher, args=(owner,), daemon=True).start()
            with suppress(BrokenPipeError):
                owner.sendall(str(worker.wait()).encode())
        finally:
            # The supervisor keeps the group ID reserved until cleanup.
            # Signal it too, after reporting the worker's exit status.
            os.killpg(0, signal.SIGKILL)


def main():
    mode, *args = sys.argv[1:]
    if mode == "run":
        return _launch_supervised(args)
    if mode == "_supervise_run":
        owner_fd, *args = args
        return _supervise_run(int(owner_fd), args)
    spec, *argv = args
    request = json.loads(Path(spec).read_text(encoding="utf-8"))
    if request.get("schema") != 1:
        raise ValueError("unsupported launcher request schema")
    return {"_run_worker": editor_run, "test": editor_test}[mode](request, argv)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, ET.ParseError) as error:
        print(f"rules_godot: {error}", file=sys.stderr)
        sys.exit(1)
