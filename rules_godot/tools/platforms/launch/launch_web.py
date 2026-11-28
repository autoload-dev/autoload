"""
Serve a web application on this host, open it in a browser and exit with its exit code.

The server serves the application's directory on 127.0.0.1 and inserts a script into its
page that sends the engine's log and exit code back, without the DevTools protocol. The
browser is the host's: the system's default, the one --device names, or with --headless a
Chromium browser without a window. Nothing is downloaded.

Sections: Browsers, Page, Server, Launch.
"""

from __future__ import annotations

import dataclasses
import functools
import http.server
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

import launch_common

OPTIONS = frozenset(
    {
        "device",
        "list_devices",
        "headless",
        "port",
        "browser_args",
        "timeout",
        "service_worker",
    }
)

# Godot's port for "Run in browser"; the next free one when it is taken.
DEFAULT_PORT = 8060
_PORTS_TRIED = 20

# What the launcher exits with when the page shows Godot's notice instead of the engine.
PAGE_FAILED = 126

# What the launcher exits with when the application does not exit within --timeout.
TIMED_OUT = 124

# How long the page may stay quiet after its notice before the launcher gives up waiting for
# an exit: the page shows the notice just before a non-zero exit too.
_NOTICE_QUIET_SECONDS = 10

# Terminal control sequences and control characters but tab and newline, which page text
# must not bring to the terminal.
_CONTROL = re.compile(
    r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|[\x00-\x08\x0b-\x1f\x7f]"
)

# ==== Browsers ================================================================


@dataclasses.dataclass(frozen=True)
class Browser:
    """A browser of this host: its name, its executable and whether it is a Chromium."""

    name: str
    path: str
    chromium: bool


_MACOS_APPLICATIONS = (
    ("Google Chrome", "Google Chrome.app/Contents/MacOS/Google Chrome", True),
    ("Chromium", "Chromium.app/Contents/MacOS/Chromium", True),
    ("Microsoft Edge", "Microsoft Edge.app/Contents/MacOS/Microsoft Edge", True),
    ("Firefox", "Firefox.app/Contents/MacOS/firefox", False),
)

_COMMANDS = (
    ("Google Chrome", ("google-chrome", "google-chrome-stable"), True),
    ("Chromium", ("chromium", "chromium-browser"), True),
    ("Microsoft Edge", ("microsoft-edge", "microsoft-edge-stable"), True),
    ("chrome-headless-shell", ("chrome-headless-shell",), True),
    ("Firefox", ("firefox",), False),
)

HEADLESS_CANDIDATES = "Google Chrome, Chromium, Microsoft Edge, chrome-headless-shell"


def _first_existing(directories: Sequence[Path], relative: str) -> Path | None:
    return next(
        (
            directory / relative
            for directory in directories
            if (directory / relative).exists()
        ),
        None,
    )


def _first_command(
    which: Callable[[str], str | None], commands: Sequence[str]
) -> str | None:
    return next((path for path in map(which, commands) if path), None)


def browsers(
    which: Callable[[str], str | None] = shutil.which,
    applications: Sequence[Path] = (Path("/Applications"), Path.home() / "Applications"),
    system: str = platform.system(),
) -> list[Browser]:
    """Return the browsers found on this host, Chromium browsers first."""
    candidates: list[Browser] = []
    for name, relative, chromium in _MACOS_APPLICATIONS if system == "Darwin" else ():
        path = _first_existing(applications, relative)
        candidates += [Browser(name, str(path), chromium)] if path else []
    for name, commands, chromium in _COMMANDS:
        command = _first_command(which, commands)
        candidates += [Browser(name, command, chromium)] if command else []
    # The first of each name: an application before a command of the same browser.
    found = {browser.name: browser for browser in reversed(candidates)}
    return sorted(
        found.values(),
        key=lambda browser: (not browser.chromium, candidates.index(browser)),
    )


def _named_browser(device: str, found: Sequence[Browser]) -> Browser:
    """The browser --device names: a path, or the name of a browser found on this host."""
    if os.path.sep in device or os.path.exists(device):
        name = os.path.basename(device).lower()
        return Browser(device, device, "firefox" not in name and "safari" not in name)
    names = device.lower()
    for browser in found:
        if names in (browser.name.lower(), Path(browser.path).name.lower()):
            return browser
    raise launch_common.LaunchError(
        f"no browser {device} on this host; --list-devices lists those it has, or name a "
        "browser's executable with --device=<path>"
    )


def _first_chromium(found: Sequence[Browser]) -> Browser:
    chromium = next((browser for browser in found if browser.chromium), None)
    if chromium is None:
        raise launch_common.LaunchError(
            f"No Chromium browser found on this host for --headless. Looked for: {HEADLESS_CANDIDATES}. "
            "Install one, or name its path with --device=<path>."
        )
    return chromium


def choose_browser(
    device: str | None, headless: bool, found: Sequence[Browser]
) -> Browser | None:
    """
    Return the browser that --device names, the first Chromium for --headless, or None.

    None stands for the system's default browser.

    Raises:
        LaunchError: No browser fits, or --headless names one that is no Chromium.
    """
    browser = _named_browser(device, found) if device else None
    if not headless:
        return browser
    browser = browser or _first_chromium(found)
    if not browser.chromium:
        raise launch_common.LaunchError(
            f"--headless needs a Chromium browser, not {browser.name}"
        )
    return browser


# Flags for a browser the launcher starts: no first-run dialogs, and no throttling of a
# page whose window is hidden. Without a GPU, WebGL 2 needs SwiftShader: Godot's page checks
# for it before the engine starts.
_COMMON_FLAGS = (
    "--no-first-run",
    "--no-default-browser-check",
    "--disable-background-timer-throttling",
    "--disable-renderer-backgrounding",
    "--disable-backgrounding-occluded-windows",
    "--autoplay-policy=no-user-gesture-required",
    # The fresh profile stores nothing worth protecting: no keychain prompt on macOS, no
    # keyring on Linux.
    "--use-mock-keychain",
    "--password-store=basic",
)
_HEADLESS_FLAGS = (
    "--headless=new",
    "--disable-gpu",
    "--use-angle=swiftshader",
    "--enable-unsafe-swiftshader",
    # A container's /dev/shm is often too small for the renderer.
    "--disable-dev-shm-usage",
)


# Chromium's own sandbox cannot start inside a Bazel test's sandbox; a test runs the page of
# its own application, served from this host. Bazel sets TEST_TMPDIR for every test.
_IN_TEST_FLAGS = ("--no-sandbox",)


def browser_command(
    browser: Browser, url: str, profile: str, options: launch_common.Options
) -> list[str]:
    """Return the command that opens url in a browser the launcher starts."""
    extra = list(options.browser_args)
    if not browser.chromium:
        return [browser.path, "--new-instance", "--profile", profile, *extra, url]
    flags = list(_COMMON_FLAGS) + (list(_HEADLESS_FLAGS) if options.headless else [])
    if "TEST_TMPDIR" in os.environ:
        flags += _IN_TEST_FLAGS
    return [browser.path, *flags, *extra, "--user-data-dir=" + profile, url]


# ==== Page ====================================================================

_ENGINE_SCRIPT = '<script src="index.js"></script>'
_ENGINE = "new Engine(GODOT_CONFIG)"
_HOOK_PATH = "/__rules_godot/hook.js"

# The service worker in the page's configuration, which both Godot's engine and its page
# register.
_SERVICE_WORKER = re.compile(r'"serviceWorker"\s*:\s*"[^"]*"')


def instrumented_page(
    page: str, args: Sequence[str], service_worker: bool = False, first: bool = True
) -> str | None:
    """
    Return the page with the launcher's hook, or None for a page without Godot's markers.

    Without service_worker, the page registers no service worker: Godot's serves its cache
    first, so a later run would get this run's page and arguments. The first page of a run
    removes a service worker an earlier run left at its origin.
    """
    if _ENGINE_SCRIPT not in page or _ENGINE not in page:
        return None
    if not service_worker:
        page = _SERVICE_WORKER.sub('"serviceWorker":""', page)
    launch = json.dumps({"args": list(args), "clearServiceWorkers": first})
    hook = (
        f"{_ENGINE_SCRIPT}\n<script>window.__RULES_GODOT__ = {launch};</script>\n"
        f'<script src="{_HOOK_PATH}"></script>'
    )
    return page.replace(_ENGINE_SCRIPT, hook, 1).replace(
        _ENGINE, "new Engine(window.__rulesGodot(GODOT_CONFIG))", 1
    )


# The page's events the launcher reports on its own lines.
_LOGGED = {
    "page-error": "page error: {}",
    "service-worker-removed": "removed the service worker and caches an earlier run left at {}",
}


class Run:
    """The events of one page load, printed in the order the page sent them."""

    def __init__(self, out: Any = None, err: Any = None) -> None:
        self.condition = threading.Condition()
        self.events: dict[int, dict[str, Any]] = {}
        self.printed = 0
        self.received = 0
        self.load: object = None
        self.loads: set[object] = set()
        self.exit: dict[str, Any] | None = None
        self.notice: str | None = None
        # The streams at the time of the run, not of the import.
        self._out = out or sys.stdout
        self._err = err or sys.stderr

    def add(self, events: Sequence[Mapping[str, Any]]) -> None:
        with self.condition:
            for event in events:
                if self._follow_load(event.get("load")):
                    self.events[event["seq"]] = dict(event)
            while self.printed in self.events:
                self._show(self.events[self.printed])
                self.printed += 1
            self.received += 1
            self.condition.notify_all()

    def _follow_load(self, load: object) -> bool:
        """
        Start over for a reloaded page, which numbers its events anew; return whether the
        event belongs to the current load. A late batch of an earlier load is dropped.
        """
        if load == self.load:
            return True
        if load in self.loads:
            return False
        self.loads.add(load)
        self.load = load
        self.events.clear()
        self.printed = 0
        self.exit = None
        self.notice = None
        return True

    def _show(self, event: Mapping[str, Any]) -> None:
        kind = event["kind"]
        text = _CONTROL.sub("", str(event.get("text", "")))
        if kind in ("stdout", "stderr"):
            stream = self._out if kind == "stdout" else self._err
            stream.write(text.rstrip("\n") + "\n")
            stream.flush()
        elif kind == "exit":
            self.exit = dict(event)
        elif kind == "notice" and text.strip():
            self.notice = text.strip()
        elif kind in _LOGGED:
            launch_common.log(_LOGGED[kind].format(text))


# ==== Server ==================================================================


@dataclasses.dataclass(frozen=True)
class Site:
    """
    What the server serves: the application's directory, its page with the hook for the
    run's first load and for later ones, and the hook.
    """

    directory: Path
    page: str | None
    hook: bytes
    headers: Mapping[str, str]
    later_page: str | None = None


def _numbered(event: object) -> bool:
    return isinstance(event, dict) and isinstance(event.get("seq"), int)


def _events(body: bytes) -> list[dict[str, Any]] | None:
    """The events a post carries, or None for one that is no list of numbered events."""
    try:
        events = json.loads(body)
    except ValueError:
        return None
    if not isinstance(events, list):
        return None
    return events if all(map(_numbered, events)) else None


def _post_status(path: str, body: bytes) -> tuple[int, list[dict[str, Any]]]:
    """The status that answers a post to the server, with the events it carries."""
    if path != "/__rules_godot/events":
        return 404, []
    events = _events(body)
    return (400, []) if events is None else (204, events)


def _handler(site: Site, run: Run) -> Any:
    # The run's first load gets the page that clears earlier service workers.
    first = iter([site.page])

    class Handler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            pass

        def end_headers(self) -> None:
            self.send_header("Cache-Control", "no-store")
            for name, value in site.headers.items():
                self.send_header(name, value)
            super().end_headers()

        def _send(self, body: bytes, content_type: str) -> None:
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            path = self.path.split("?", 1)[0]
            if path == _HOOK_PATH:
                return self._send(site.hook, "text/javascript")
            if site.page is not None and path in ("/", "/index.html"):
                served = next(first, site.later_page) or site.page
                return self._send(served.encode("utf-8"), "text/html; charset=utf-8")
            return super().do_GET()

        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            status, events = _post_status(self.path, body)
            self.send_response(status)
            self.send_header("Content-Length", "0")
            self.end_headers()
            if events:
                run.add(events)

    Handler.extensions_map = {
        **http.server.SimpleHTTPRequestHandler.extensions_map,
        ".js": "text/javascript",
        ".wasm": "application/wasm",
        ".pck": "application/octet-stream",
    }
    return functools.partial(Handler, directory=str(site.directory))


def _candidates(port: int | None) -> Sequence[int]:
    """The ports to try: the one named, or Godot's and those after it."""
    if port is None:
        return range(DEFAULT_PORT, DEFAULT_PORT + _PORTS_TRIED)
    if not 0 <= port <= 65535:
        raise launch_common.LaunchError(
            f"--port={port} is no port; name one from 0 to 65535"
        )
    return [port]


def serve(handler: Any, port: int | None) -> http.server.ThreadingHTTPServer:
    """
    Start serving on 127.0.0.1: at port exactly, or without one at Godot's port or the next
    free one after it. Port 0 lets the system choose.
    """
    http.server.ThreadingHTTPServer.request_queue_size = 128
    for candidate in _candidates(port):
        try:
            server = http.server.ThreadingHTTPServer(("127.0.0.1", candidate), handler)
        except OSError:
            continue
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server
    if port is not None:
        raise launch_common.LaunchError(
            f"port {port} on 127.0.0.1 is taken; name another with --port"
        )
    raise launch_common.LaunchError(
        f"no free port among {DEFAULT_PORT} to {DEFAULT_PORT + _PORTS_TRIED - 1}; "
        "name one with --port"
    )


# ==== Launch ==================================================================


def _browser_failure(browser: subprocess.Popen, log: Path) -> launch_common.LaunchError:
    output = log.read_text(errors="replace").strip().splitlines()[-20:]
    return launch_common.LaunchError(
        f"the browser exited with code {browser.returncode} before the application did:\n"
        + "\n".join(output)
    )


def _quiet(run: Run) -> bool:
    """
    Whether the page sent nothing for a while after its notice.

    The page also shows its notice just before a non-zero exit, so the exit may still be on
    its way while events arrive; only a page that stays quiet has stopped.
    """
    received = run.received
    run.condition.wait_for(
        lambda: run.exit is not None or run.received != received, _NOTICE_QUIET_SECONDS
    )
    return run.exit is None and run.received == received


def _stopped(
    run: Run, browser: subprocess.Popen | None, browser_log: Path, deadline: float | None
) -> int | None:
    """The launcher's own exit code when the run ended without the application's, else None."""
    if deadline is not None and time.monotonic() >= deadline:
        launch_common.log("the application did not exit within --timeout")
        return TIMED_OUT
    if browser is not None and browser.poll() is not None:
        raise _browser_failure(browser, browser_log)
    if run.notice is not None and _quiet(run):
        launch_common.log(f"the page stopped with: {run.notice}")
        return PAGE_FAILED
    return None


def _wait(
    run: Run,
    browser: subprocess.Popen | None,
    browser_log: Path,
    timeout: float | None = None,
) -> int:
    """Wait for the application's exit code, or the page's notice, and return the code."""
    deadline = None if timeout is None else time.monotonic() + timeout
    with run.condition:
        while run.exit is None:
            stopped = _stopped(run, browser, browser_log, deadline)
            if stopped is not None:
                return stopped
            run.condition.wait(0.1)
        return int(run.exit["code"])


def _list(found: Sequence[Browser]) -> int:
    for browser in found:
        note = "" if browser.chromium else "\t(no --headless)"
        print(f"{browser.name}\t{browser.path}{note}")
    return 0


def _site(
    manifest: Mapping[str, Any],
    options: launch_common.Options,
    runfile: Callable[[str], str],
) -> Site:
    directory = Path(runfile(manifest["site"]))
    built = (directory / manifest["entry_point"]).read_text(encoding="utf-8")
    args = list(options.godot_args)
    page = instrumented_page(built, args, options.service_worker)
    if page is None and options.headless:
        raise launch_common.LaunchError(
            f"the page {manifest['entry_point']} has no {_ENGINE_SCRIPT} and no {_ENGINE} to report "
            "the log and the exit code through, which --headless needs"
        )
    if page is None:
        launch_common.log(
            "the page has no Godot engine script to report through, so the launcher shows no log "
            "and waits for Ctrl-C"
        )
    hook = Path(runfile(manifest["hook"])).read_bytes()
    later = instrumented_page(built, args, options.service_worker, first=False)
    return Site(directory, page, hook, manifest.get("headers", {}), later)


def _open(
    browser: Browser | None, url: str, profile: str, options: launch_common.Options
) -> subprocess.Popen | None:
    """Open url in the system's default browser, or start the browser and return its process."""
    if browser is None:
        if not webbrowser.open(url):
            raise launch_common.LaunchError(
                f"this host has no default browser to open {url}; name one with --device"
            )
        return None
    try:
        with (Path(profile) / "browser.log").open("w") as log:
            return subprocess.Popen(
                browser_command(browser, url, profile, options),
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
    except OSError as error:
        raise launch_common.LaunchError(
            f"cannot start the browser {browser.path}: {error}"
        ) from error


def launch(
    manifest: Mapping[str, Any],
    options: launch_common.Options,
    runfile: Callable[[str], str],
) -> int:
    found = browsers()
    if options.list_devices:
        return _list(found)
    browser = choose_browser(options.device, options.headless, found)
    site = _site(manifest, options, runfile)
    run = Run()
    server = serve(_handler(site, run), options.port)
    url = f"http://127.0.0.1:{server.server_address[1]}/{manifest['entry_point']}"
    launch_common.log(f"serving {site.directory} at {url}")
    # Chromium keeps a socket in its profile, whose path must stay short: a test's TMPDIR
    # is too long for it.
    profile = tempfile.mkdtemp(
        prefix="rules_godot_browser_", dir="/tmp" if os.path.isdir("/tmp") else None
    )
    process = None
    try:
        process = _open(browser, url, profile, options)
        if site.page is None:
            # Nothing reports the exit; only --timeout or Ctrl-C ends the run.
            threading.Event().wait(options.timeout)
            return TIMED_OUT
        return _wait(run, process, Path(profile) / "browser.log", options.timeout)
    finally:
        if process is not None:
            launch_common.end(process, group=True)
        server.shutdown()
        shutil.rmtree(profile, ignore_errors=True)
