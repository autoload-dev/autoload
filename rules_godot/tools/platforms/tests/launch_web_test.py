"""Tests of the web launcher with a stand-in browser that plays the page's part."""

import io
import os
import shutil
import stat
import sys
import tempfile
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

import launch_common
import launch_web
from launch_common import LaunchError, parse_options

_HEADLESS = launch_common.Options(headless=True)

# A stand-in for a Chromium browser: it loads the page it is given, checks the launcher's
# hook, and posts the engine's events out of order, as concurrent requests may arrive.
_BROWSER = """#!{python}
import json, sys, urllib.error, urllib.request
url = sys.argv[-1]
page = urllib.request.urlopen(url).read().decode()
assert "window.__rulesGodot(GODOT_CONFIG)" in page, page
assert '"args": ["level=3"]' in page, page
origin = url.rsplit("/", 1)[0]
assert urllib.request.urlopen(origin + "/__rules_godot/hook.js").read()
def post(events, body=None):
    request = urllib.request.Request(
        origin + "/__rules_godot/events",
        body if body is not None else json.dumps(events).encode(),
    )
    try:
        return urllib.request.urlopen(request).status
    except urllib.error.HTTPError as error:
        return error.code
# Posts that are no events are turned away.
assert post(None, body=b"not json") == 400
assert post([{{"kind": "exit", "code": 1}}]) == 400
post([{{"seq": 2, "kind": "exit", "code": 42}}])
post([{{"seq": 0, "kind": "stdout", "text": "first\x1b[31m"}}, {{"seq": 1, "kind": "stderr", "text": "second"}}])
"""

# A stand-in for a page that never exits.
_SILENT_BROWSER = """#!{python}
import time
time.sleep(60)
"""

_PAGE = """<html><script src="index.js"></script>
<script>const GODOT_CONFIG = {"args":[],"serviceWorker":"index.service.worker.js"};
const engine = new Engine(GODOT_CONFIG);</script></html>
"""


class BrowsersTest(unittest.TestCase):
    def test_chromium_browsers_come_first(self) -> None:
        paths = {"firefox": "/usr/bin/firefox", "chromium": "/usr/bin/chromium"}
        found = launch_web.browsers(which=paths.get, applications=(), system="Linux")
        self.assertEqual(["Chromium", "Firefox"], [browser.name for browser in found])

    def test_headless_without_chromium_names_what_it_looked_for(self) -> None:
        firefox = launch_web.Browser("Firefox", "/usr/bin/firefox", False)
        with self.assertRaisesRegex(
            LaunchError,
            "No Chromium browser found on this host for --headless. Looked for: Google Chrome, Chromium, Microsoft Edge, chrome-headless-shell",
        ):
            launch_web.choose_browser(None, True, [firefox])

    def test_without_device_a_visible_run_takes_the_system_browser(self) -> None:
        self.assertIsNone(launch_web.choose_browser(None, False, []))

    def test_device_names_a_browser_or_its_path(self) -> None:
        chromium = launch_web.Browser("Chromium", "/usr/bin/chromium", True)
        self.assertEqual(
            chromium, launch_web.choose_browser("chromium", False, [chromium])
        )
        named = launch_web.choose_browser("/opt/edge/msedge", True, [])
        assert named is not None
        self.assertEqual("/opt/edge/msedge", named.path)
        with self.assertRaisesRegex(LaunchError, "no browser safari on this host"):
            launch_web.choose_browser("safari", False, [chromium])

    def test_headless_chromium_renders_in_software(self) -> None:
        chromium = launch_web.Browser("Chromium", "/usr/bin/chromium", True)
        command = launch_web.browser_command(
            chromium, "http://127.0.0.1:8060/index.html", "/tmp/p", _HEADLESS
        )
        self.assertIn("--use-angle=swiftshader", command)
        self.assertIn("--user-data-dir=/tmp/p", command)
        self.assertEqual("http://127.0.0.1:8060/index.html", command[-1])

    def test_the_sandbox_stays_on_outside_a_bazel_test(self) -> None:
        chromium = launch_web.Browser("Chromium", "/usr/bin/chromium", True)
        url = "http://127.0.0.1:8060/index.html"
        with mock.patch.dict(os.environ, clear=True):
            run = launch_web.browser_command(chromium, url, "/tmp/p", _HEADLESS)
        self.assertNotIn("--no-sandbox", run)
        with mock.patch.dict(os.environ, {"TEST_TMPDIR": "/tmp/t"}):
            test = launch_web.browser_command(chromium, url, "/tmp/p", _HEADLESS)
        self.assertIn("--no-sandbox", test)

    def test_browser_arguments_reach_the_browser(self) -> None:
        chromium = launch_web.Browser("Chromium", "/usr/bin/chromium", True)
        options = launch_common.Options(headless=True, browser_args=("--lang=de",))
        command = launch_web.browser_command(chromium, "http://x/", "/tmp/p", options)
        self.assertIn("--lang=de", command)
        self.assertEqual("http://x/", command[-1])
        firefox = launch_web.Browser("Firefox", "/usr/bin/firefox", False)
        command = launch_web.browser_command(firefox, "http://x/", "/tmp/p", options)
        self.assertEqual(
            [
                "/usr/bin/firefox",
                "--new-instance",
                "--profile",
                "/tmp/p",
                "--lang=de",
                "http://x/",
            ],
            command,
        )


class PageTest(unittest.TestCase):
    def test_hook_wraps_the_engine_configuration(self) -> None:
        page = launch_web.instrumented_page(_PAGE, ["--headless"])
        assert page is not None
        self.assertIn('<script src="/__rules_godot/hook.js"></script>', page)
        self.assertIn("new Engine(window.__rulesGodot(GODOT_CONFIG))", page)

    def test_by_default_the_page_registers_no_service_worker(self) -> None:
        page = launch_web.instrumented_page(_PAGE, [])
        assert page is not None
        self.assertIn('"serviceWorker":""', page)
        self.assertNotIn("index.service.worker.js", page)

    def test_with_service_worker_the_page_keeps_its_worker(self) -> None:
        page = launch_web.instrumented_page(_PAGE, [], service_worker=True)
        assert page is not None
        self.assertIn('"serviceWorker":"index.service.worker.js"', page)

    def test_only_the_runs_first_page_clears_earlier_service_workers(self) -> None:
        for service_worker in (False, True):
            site = launch_web.Site(
                Path("."),
                launch_web.instrumented_page(_PAGE, [], service_worker),
                b"",
                {},
                launch_web.instrumented_page(_PAGE, [], service_worker, first=False),
            )
            server = launch_web.serve(launch_web._handler(site, launch_web.Run()), 0)
            self.addCleanup(server.shutdown)
            url = f"http://127.0.0.1:{server.server_address[1]}/index.html"
            pages = [urllib.request.urlopen(url).read().decode() for _ in range(2)]
            with self.subTest(service_worker=service_worker):
                self.assertIn('"clearServiceWorkers": true', pages[0])
                self.assertIn('"clearServiceWorkers": false', pages[1])

    def test_a_removed_service_worker_is_reported_in_one_line(self) -> None:
        err = io.StringIO()
        run = launch_web.Run(io.StringIO(), io.StringIO())
        with mock.patch.object(sys, "stderr", err):
            run.add(
                [
                    {
                        "seq": 0,
                        "kind": "service-worker-removed",
                        "text": "http://127.0.0.1:8060",
                    }
                ]
            )
        self.assertEqual(
            "rules_godot: removed the service worker and caches an earlier run left at "
            "http://127.0.0.1:8060\n",
            err.getvalue(),
        )

    def test_a_page_without_godots_markers_is_served_as_it_is(self) -> None:
        self.assertIsNone(launch_web.instrumented_page("<html></html>", []))

    def test_events_print_in_the_pages_order(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        run = launch_web.Run(out, err)
        run.add([{"seq": 1, "kind": "stdout", "text": "two"}])
        run.add(
            [
                {"seq": 0, "kind": "stdout", "text": "one"},
                {"seq": 2, "kind": "exit", "code": 3},
            ]
        )
        self.assertEqual("one\ntwo\n", out.getvalue())
        assert run.exit is not None
        self.assertEqual(3, run.exit["code"])

    def test_a_new_load_starts_over_and_an_earlier_ones_late_batch_is_dropped(
        self,
    ) -> None:
        out = io.StringIO()
        run = launch_web.Run(out, io.StringIO())
        run.add([{"load": 1, "seq": 0, "kind": "notice", "text": "failed"}])
        run.add([{"load": 2, "seq": 0, "kind": "stdout", "text": "reloaded"}])
        self.assertIsNone(run.notice)
        run.add([{"load": 1, "seq": 1, "kind": "exit", "code": 9}])
        self.assertIsNone(run.exit)
        run.add([{"load": 2, "seq": 1, "kind": "exit", "code": 0}])
        self.assertEqual("reloaded\n", out.getvalue())
        assert run.exit is not None
        self.assertEqual(0, run.exit["code"])

    def test_page_text_loses_terminal_control_sequences(self) -> None:
        out = io.StringIO()
        run = launch_web.Run(out, io.StringIO())
        run.add(
            [
                {
                    "seq": 0,
                    "kind": "stdout",
                    "text": "\x1b[2Jred\x1b]0;title\x07\x08 text\tend",
                }
            ]
        )
        self.assertEqual("red text\tend\n", out.getvalue())


class ServeTest(unittest.TestCase):
    def test_a_named_port_is_used_exactly(self) -> None:
        handler = launch_web._handler(
            launch_web.Site(Path("."), None, b"", {}), launch_web.Run()
        )
        server = launch_web.serve(handler, 0)
        self.addCleanup(server.shutdown)
        taken = server.server_address[1]
        with self.assertRaisesRegex(LaunchError, f"port {taken} on 127.0.0.1 is taken"):
            launch_web.serve(handler, taken)

    def test_a_port_out_of_range_fails_without_a_traceback(self) -> None:
        handler = launch_web._handler(
            launch_web.Site(Path("."), None, b"", {}), launch_web.Run()
        )
        with self.assertRaisesRegex(LaunchError, "--port=70000 is no port"):
            launch_web.serve(handler, 70000)


class LaunchTest(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.directory, True)
        site = self.directory / "site"
        site.mkdir()
        (site / "index.html").write_text(_PAGE)
        (self.directory / "hook.js").write_text("// hook")
        browser = self.directory / "chrome-headless-shell"
        browser.write_text(_BROWSER.format(python=sys.executable))
        browser.chmod(browser.stat().st_mode | stat.S_IXUSR)
        self.browser = browser
        self.manifest = {
            "site": "site",
            "entry_point": "index.html",
            "hook": "hook.js",
            "headers": {},
        }

    def test_exits_with_the_applications_code_after_its_log(self) -> None:
        options = parse_options(
            ["--headless", f"--device={self.browser}", "--port=0", "--", "level=3"],
            "web",
            launch_web.OPTIONS,
        )
        out = io.StringIO()
        with (
            mock.patch.object(sys, "stdout", out),
            mock.patch.object(launch_web, "browsers", return_value=[]),
        ):
            code = launch_web.launch(
                self.manifest, options, lambda path: str(self.directory / path)
            )
        self.assertEqual(42, code)
        self.assertEqual("first\n", out.getvalue())

    def test_timeout_ends_a_run_that_does_not_exit(self) -> None:
        self.browser.write_text(_SILENT_BROWSER.format(python=sys.executable))
        options = parse_options(
            ["--headless", f"--device={self.browser}", "--port=0", "--timeout=1"],
            "web",
            launch_web.OPTIONS,
        )
        with mock.patch.object(launch_web, "browsers", return_value=[]):
            code = launch_web.launch(
                self.manifest, options, lambda path: str(self.directory / path)
            )
        self.assertEqual(launch_web.TIMED_OUT, code)

    def test_service_worker_applies_only_to_the_web(self) -> None:
        options = parse_options(["--service-worker"], "web", launch_web.OPTIONS)
        self.assertTrue(options.service_worker)
        with self.assertRaises(LaunchError):
            parse_options(["--service-worker"], "linux", frozenset())

    def test_fresh_and_env_do_not_apply(self) -> None:
        for option in ("--fresh", "--env=A=B", "--detach"):
            with self.subTest(option=option), self.assertRaises(LaunchError):
                parse_options([option], "web", launch_web.OPTIONS)


if __name__ == "__main__":
    os.environ.pop("BROWSER", None)
    unittest.main()
