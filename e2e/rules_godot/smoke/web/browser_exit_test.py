"""Run a packaged Godot Web product and assert the browser's real exit event."""

import argparse
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from typing import NotRequired, TypedDict
from urllib.parse import urlencode


class BrowserResult(TypedDict):
    code: NotRequired[int]
    error: NotRequired[str]
    logs: list[str]


class ResultServer(ThreadingHTTPServer):
    results: queue.Queue[BrowserResult]


class Handler(SimpleHTTPRequestHandler):
    server: ResultServer

    def end_headers(self) -> None:
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
        super().end_headers()

    def do_POST(self) -> None:
        if self.path != "/_result":
            self.send_error(404)
            return
        result = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.results.put(result)
        self.send_response(204)
        self.end_headers()


def chromium() -> str | Path:
    configured = os.environ.get("CHROME_BIN")
    if configured:
        return configured
    names = (
        "google-chrome",
        "google-chrome-stable",
        "chromium",
        "chromium-browser",
        "chrome-headless-shell",
    )
    for name in names:
        if path := shutil.which(name):
            return path
    chrome = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    if chrome.is_file():
        return chrome
    raise SystemExit("Install Chromium or set CHROME_BIN for the Web test.")


def chromium_command(profile: str, url: str) -> list[str | Path]:
    args = [
        chromium(),
        "--headless",
        "--use-angle=swiftshader",
        "--enable-unsafe-swiftshader",
        "--disable-background-networking",
        "--autoplay-policy=no-user-gesture-required",
        f"--user-data-dir={profile}",
    ]
    if sys.platform == "darwin":
        args.append("--use-mock-keychain")
    elif sys.platform == "linux":
        args.append("--password-store=basic")
    return [*args, url]


def run(directory: Path, args: list[str]) -> BrowserResult:
    with tempfile.TemporaryDirectory() as work:
        handler = partial(Handler, directory=directory.resolve())
        with ResultServer(("127.0.0.1", 0), handler) as server:
            server.results = queue.Queue()
            Thread(target=server.serve_forever, daemon=True).start()
            query = urlencode([("arg", arg) for arg in args])
            url = f"http://127.0.0.1:{server.server_port}/?{query}"
            with subprocess.Popen(chromium_command(work, url)) as browser:
                try:
                    return server.results.get(timeout=40)
                except queue.Empty as error:
                    raise RuntimeError(
                        f"Godot did not report an exit event for {args}"
                    ) from error
                finally:
                    browser.terminate()
                    try:
                        browser.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        browser.kill()
                    server.shutdown()


def check(result: BrowserResult, code: int, messages: list[str]) -> None:
    if result.get("code") != code:
        raise ValueError(f"expected exit code {code}, got {result}")
    logs = "\n".join(result["logs"])
    position = 0
    for message in messages:
        found = logs.find(message, position)
        if found < 0:
            raise ValueError(f"missing ordered log {message!r}: {result}")
        position = found + len(message)
    print(json.dumps(result, sort_keys=True))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product", type=Path)
    parser.add_argument("--code", type=int, default=0)
    parser.add_argument("--log", action="append", default=[])
    parser.add_argument("--early", action="store_true")
    args = parser.parse_args()
    if args.early:
        for code, frames in [(0, 0), (3, 0), (42, 2), (5, 2)]:
            check(
                run(args.product, ["--", f"code={code}", f"frames={frames}"]),
                code,
                [f"early quit after {frames} frames with {code}"],
            )
    else:
        check(run(args.product, []), args.code, args.log)


if __name__ == "__main__":
    main()
