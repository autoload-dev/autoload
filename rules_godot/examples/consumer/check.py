"""Check the inventory and archive of the consumer's //game:base target."""

import argparse
import hashlib
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pack", type=Path)
    parser.add_argument("inventory", type=Path)
    args = parser.parse_args()
    inventory = json.loads(args.inventory.read_bytes())
    assert inventory["pck_sha256"] == hashlib.sha256(args.pack.read_bytes()).hexdigest()
    rows = {e["path"]: e for e in inventory["entries"]}
    assert (
        rows["res://models/triangle.json"]["sha256"]
        == hashlib.sha256(b'{"vertices":3}').hexdigest()
    )
    owners = rows["res://data/palette.json"]["owners"]
    assert {name.split("//")[-1] for name in owners} == {"game:first", "game:second"}
    assert len(rows) == len(inventory["entries"])
    print(
        f"{len(rows)} distinct resources, generated tree and both palette owners verified."
    )


if __name__ == "__main__":
    main()
