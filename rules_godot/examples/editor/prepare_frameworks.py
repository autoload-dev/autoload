"""Download the pinned public framework sources used by the examples."""

import hashlib
from pathlib import Path
import tempfile
from urllib.request import urlretrieve

SOURCES = {
    "gdunit.zip": (
        "https://codeload.github.com/godot-gdunit-labs/gdUnit4/zip/refs/tags/v6.2.3",
        "8fb1a298af110be6d73067af66132bf036049deb6d5929d4a16756e18d2228bb",
    ),
    "gut.zip": (
        "https://codeload.github.com/bitwes/Gut/zip/refs/tags/v9.7.1",
        "14969aa46adc84aa08cdd21b9f6d1a64addd92ae60b36f02d0521ed305aa4086",
    ),
}

if __name__ == "__main__":
    root = Path(__file__).parent
    with tempfile.TemporaryDirectory() as work:
        for name, (url, digest) in SOURCES.items():
            dest = root / name
            if dest.exists() and hashlib.sha256(dest.read_bytes()).hexdigest() == digest:
                continue
            fetched = Path(work) / name
            urlretrieve(url, fetched)
            if hashlib.sha256(fetched.read_bytes()).hexdigest() != digest:
                raise ValueError(f"SHA-256 mismatch for {name}")
            dest.write_bytes(fetched.read_bytes())
