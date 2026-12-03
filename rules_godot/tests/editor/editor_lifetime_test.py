"""Exercise the generated godot_editor launcher in a controlling PTY."""

import fcntl
import json
import os
import pty
import signal
import subprocess
import sys
import tempfile
import termios
import time
import unittest
from contextlib import ExitStack, contextmanager
from pathlib import Path

from python.runfiles import runfiles


def wait_for(check, description, timeout=4):
    deadline = time.monotonic() + timeout
    while not check():
        if time.monotonic() >= deadline:
            raise AssertionError(f"timed out waiting for {description}")
        time.sleep(0.02)


class EditorRun:
    def __init__(self, base, process, output):
        self.base = base
        self.process = process
        self.output_fd = output
        self.output = bytearray()
        os.set_blocking(output, False)

    def drain_output(self):
        while True:
            try:
                chunk = os.read(self.output_fd, 4096)
            except OSError:
                # The PTY is empty, or its last slave has closed.
                return
            if not chunk:
                return
            self.output.extend(chunk)

    def wait(self):
        self.await_condition(lambda: self.process.poll() is not None, "launcher exit")
        return self.process.returncode

    def await_condition(self, check, description):
        def drain_and_check():
            self.drain_output()
            return check()

        try:
            wait_for(drain_and_check, description)
        except AssertionError as error:
            raise AssertionError(
                f"{error}\n{self.output.decode(errors='replace')}"
            ) from error

    def args(self):
        ready = self.base / "args.json"
        self.await_condition(ready.is_file, "editor and child startup")
        return json.loads(ready.read_text(encoding="utf-8"))

    def running(self, process):
        # A file lock is released even when the exited process is still a zombie.
        with (self.base / (process + ".lock")).open() as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
        return False

    def wait_stopped(self):
        processes = [
            process
            for process in ("editor", "child")
            if (self.base / (process + ".lock")).exists()
        ]
        self.await_condition(
            lambda: not any(self.running(process) for process in processes),
            "editor and child exit",
        )


def set_controlling_terminal():
    fcntl.ioctl(0, termios.TIOCSCTTY, 0)
    signal.signal(signal.SIGINT, signal.SIG_DFL)


@contextmanager
def launch(base, *args, terminal=False, during_import=False):
    base.mkdir()
    env = dict(os.environ, EDITOR_FIXTURE_DIR=str(base), TMPDIR=str(base))
    if during_import:
        env["EDITOR_FIXTURE_IMPORT"] = "1"
    command = [LAUNCHER, *args]
    with ExitStack() as resources:
        if terminal:
            output, slave = pty.openpty()
            resources.callback(os.close, output)
            with os.fdopen(slave, "rb") as tty:
                # The test is single-threaded. The child claims the PTY after setsid.
                process = subprocess.Popen(
                    command,
                    env=env,
                    stdin=tty,
                    stdout=tty,
                    stderr=tty,
                    start_new_session=True,
                    preexec_fn=set_controlling_terminal,  # noqa: PLW1509
                )
        else:
            # A PTY session leader's exit can send SIGHUP to its foreground
            # group. Check the launcher PID signals without that side effect.
            process = subprocess.Popen(
                command,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            output = resources.enter_context(process.stdout).fileno()
        run = EditorRun(base, process, output)
        try:
            yield run
        finally:
            (base / "stop").touch()
            try:
                run.wait_stopped()
                run.wait()
            finally:
                if process.poll() is None:
                    resources.close()
                    process.kill()
                    process.wait(timeout=4)


class EditorLifetimeTest(unittest.TestCase):
    def test_cancellation_is_scoped_to_one_run(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TEST_TMPDIR")) as temp:
            base = Path(temp)
            with launch(base / "independent", terminal=True) as independent:
                self.assertIn("--editor", independent.args())
                for name, sig, during_import in (
                    ("ctrl-c", signal.SIGINT, False),
                    ("term", signal.SIGTERM, False),
                    ("kill", signal.SIGKILL, False),
                    ("kill-import", signal.SIGKILL, True),
                ):
                    with (
                        self.subTest(case=name),
                        launch(
                            base / name,
                            "--game",
                            "--headless",
                            "--",
                            "--sample",
                            terminal=sig == signal.SIGINT,
                            during_import=during_import,
                        ) as victim,
                    ):
                        args = victim.args()
                        if during_import:
                            self.assertIn("--import", args)
                        else:
                            self.assertEqual(args[2:], ["--headless", "--", "--sample"])
                        self.assertTrue(victim.running("editor"))
                        self.assertTrue(victim.running("child"))
                        if sig == signal.SIGINT:
                            os.write(victim.output_fd, b"\x03")
                        else:
                            victim.process.send_signal(sig)
                        self.assertEqual(
                            victim.wait(), -sig, victim.output.decode(errors="replace")
                        )
                        victim.wait_stopped()
                        if sig == signal.SIGINT:
                            self.assertFalse(
                                Path(args[1]).exists(),
                                "temporary project survived Ctrl-C",
                            )
                        self.assertIsNone(independent.process.poll())
                        self.assertTrue(independent.running("editor"))
                        self.assertTrue(independent.running("child"))
                os.write(independent.output_fd, b"quit\n")
                self.assertEqual(
                    independent.wait(), 23, independent.output.decode(errors="replace")
                )
                self.assertFalse(independent.running("editor"))
                self.assertFalse(independent.running("child"))


if __name__ == "__main__":
    LAUNCHER = runfiles.Create().Rlocation(sys.argv.pop(1))
    unittest.main()
