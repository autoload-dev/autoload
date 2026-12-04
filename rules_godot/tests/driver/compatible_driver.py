"""Independent schema-1 capability advertisement for the protocol fixture."""

import json
from pathlib import Path
import sys

from alternate_driver import main as legacy_main


def main():
    if sys.argv[1] == "capabilities":
        if json.loads(Path(sys.argv[3]).read_bytes())["schema"] != 1:
            raise ValueError("the fixture implements schema 1")
        print(
            json.dumps(
                {
                    "schema": 1,
                    "capabilities": [
                        "content-validation",
                        "macos-link-closure",
                        "export-prepared-imports",
                        "import-sidecar-replacement",
                        "linux-toolchain-actions",
                        "linux-toolchain-link-arguments",
                    ],
                }
            )
        )
        return
    legacy_main()


if __name__ == "__main__":
    main()
