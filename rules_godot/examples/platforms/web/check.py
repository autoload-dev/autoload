"""Serve the built distribution and require the Godot marker from Chromium."""

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
from threading import Thread


class Handler(SimpleHTTPRequestHandler):
    def end_headers(self):
        if self.server.isolated:
            self.send_header("Cross-Origin-Opener-Policy", "same-origin")
            self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
        super().end_headers()

    def do_POST(self):
        if self.path != "/_probe":
            self.send_error(404)
            return
        self.server.markers.put(
            json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        )
        self.send_response(204)
        self.end_headers()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("distribution", type=Path)
    parser.add_argument("--chromium", type=Path, required=True)
    parser.add_argument("--isolated", action="store_true")
    parser.add_argument(
        "--expected", type=Path, help="override the expected browser marker"
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as work:
        handler = partial(Handler, directory=args.distribution.resolve())
        with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            server.isolated = args.isolated
            server.markers = queue.Queue()
            Thread(target=server.serve_forever, daemon=True).start()
            url = f"http://127.0.0.1:{server.server_port}/index.html"
            with subprocess.Popen(
                [
                    args.chromium,
                    "--headless",
                    "--use-angle=swiftshader",
                    "--enable-unsafe-swiftshader",
                    *(["--use-mock-keychain"] if sys.platform == "darwin" else []),
                    "--disable-background-networking",
                    "--autoplay-policy=no-user-gesture-required",
                    f"--user-data-dir={work}",
                    url,
                ]
            ) as browser:
                try:
                    result = server.markers.get(timeout=45)
                    expected = (
                        json.loads(args.expected.read_text(encoding="utf-8"))
                        if args.expected
                        else {"os": "Web", "extension": True, "dlc": True}
                    )
                    if result != expected:
                        raise SystemExit(f"expected {expected}, got {result}")
                    print(json.dumps(result, sort_keys=True))
                finally:
                    browser.terminate()
                    server.shutdown()


if __name__ == "__main__":
    main()
