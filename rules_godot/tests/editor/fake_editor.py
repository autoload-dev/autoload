"""Godot CLI fixture with one child that shares its process group."""

import fcntl
import json
import os
import select
import subprocess
import sys
import time
from pathlib import Path


def main(argv):
    if argv == ["--version"]:
        print("4.7.2.stable.official")
        return 0
    if "--import" in argv and not os.environ.get("EDITOR_FIXTURE_IMPORT"):
        return 0

    fixture = Path(os.environ["EDITOR_FIXTURE_DIR"])
    stop = fixture / "stop"
    deadline = time.monotonic() + 20
    if argv == ["--fixture-child"]:
        with (fixture / "child.lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            (fixture / "child-ready").touch()
            while not stop.exists() and time.monotonic() < deadline:
                time.sleep(0.02)
        return 0

    with (fixture / "editor.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with subprocess.Popen([sys.executable, __file__, "--fixture-child"]) as child:
            try:
                while not (fixture / "child-ready").exists() and child.poll() is None:
                    time.sleep(0.02)
                ready = fixture / "ready"
                ready.write_text(json.dumps(argv), encoding="utf-8")
                ready.rename(fixture / "args.json")
                input_sources = [sys.stdin]
                while not stop.exists() and time.monotonic() < deadline:
                    if select.select(input_sources, [], [], 0.02)[0]:
                        line = sys.stdin.readline()
                        if line == "quit\n":
                            return 23
                        if not line:
                            input_sources.clear()
                return 0
            finally:
                stop.touch()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
