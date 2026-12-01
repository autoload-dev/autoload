"""Archive an assembled desktop bundle."""

import argparse
from pathlib import Path

from tools.platforms.package_desktop import archive_tree


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--operating-system", choices=["linux", "macos"], required=True)
    args = parser.parse_args()
    archive_tree(args.bundle, args.archive, args.operating_system)


if __name__ == "__main__":
    main()
