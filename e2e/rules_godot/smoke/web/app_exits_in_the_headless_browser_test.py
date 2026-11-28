"""The web application starts in a headless Chromium browser, logs and exits with its code."""

import os
import subprocess
import sys
import unittest

from python.runfiles import runfiles

LAUNCHER = ""


class WebSmokeTest(unittest.TestCase):
    def test_app_exits_with_its_code_after_its_log(self) -> None:
        files = runfiles.Create()
        launcher = files.Rlocation(LAUNCHER) if files else None
        if launcher is None:
            self.fail("the test runs with `bazel test`, which supplies the launcher")
        # Port 0: any free port, so parallel tests do not wait for each other's. The
        # launcher's own timeout ends a hung run below Bazel's, so it ends its browser.
        process = subprocess.Popen(
            [launcher, "--headless", "--port=0", "--timeout=120"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=dict(os.environ),
        )
        try:
            stdout, stderr = process.communicate(timeout=150)
        except subprocess.TimeoutExpired:
            process.terminate()
            stdout, stderr = process.communicate()
        result = subprocess.CompletedProcess(
            process.args, process.returncode, stdout, stderr
        )
        self.assertEqual(7, result.returncode, result.stdout + result.stderr)
        self.assertIn("web smoke started on Web", result.stdout)
        self.assertIn("web smoke quits", result.stdout)
        self.assertLess(result.stdout.index("started"), result.stdout.index("quits"))


if __name__ == "__main__":
    LAUNCHER = sys.argv.pop(1)
    unittest.main()
