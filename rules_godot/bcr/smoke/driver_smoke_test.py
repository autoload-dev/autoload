"""Call the released driver from a Python consumer with its own tools package."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from python.runfiles import runfiles

import tools


class DriverSmokeTest(unittest.TestCase):
    def test_driver_in_consumer_runfiles(self) -> None:
        self.assertEqual(tools.OWNER, "consumer")
        with tempfile.TemporaryDirectory() as temporary:
            request = Path(temporary) / "request.json"
            request.write_text('{"schema": 1}', encoding="utf-8")
            result = subprocess.run(
                [DRIVER, "capabilities", "--request", str(request)],
                cwd=temporary,
                env={**os.environ, **RUNFILES.EnvVars()},
                capture_output=True,
                text=True,
                check=False,
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["schema"], 1)


if __name__ == "__main__":
    RUNFILES = runfiles.Create()
    DRIVER = RUNFILES.Rlocation(sys.argv[1])
    unittest.main(argv=[sys.argv[0]])
